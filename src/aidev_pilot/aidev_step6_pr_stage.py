"""
AIDev step 6: PR-level test-evidence stage (levels 0-2)

Gives every agent PR in AIDev-pop one evidence stage, as input for the SZZ pilot.

  stage 2  at least one kept test file in the PR has a strong check (classifier v2: S1-S3)
  stage 1  the PR has kept test files, but all of them are weak (W1-W5)
  stage 0  the PR changes no test file, or only files dropped as non-tests
           (generated files, files without test structure, deletion-only patches)

Inputs
  data/**/pull_request*.parquet           AIDev v5 (downloaded by aidev_step1.py)
  out/cumulative_classified_v5.parquet    per test file classification (aidev_step2.py build)

Run (from the repo root)
  uv run src/aidev_pilot/aidev_step6_pr_stage.py

Outputs (out/pr_stage/)
  pr_stage.parquet / pr_stage.csv   one row per PR
  stage_by_agent.csv                stage shares per agent (all PRs and merged PRs)
  stage_by_month.csv                stage shares per month (merged PRs)
"""
import os
import sys
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aidev_step2 as s2  # noqa: E402  (reuse glob_of / mem_limit_gb)

OUT = Path("out/pr_stage")
CLASSIFIED = Path("out/cumulative_classified_v5.parquet")


def load_prs() -> pd.DataFrame:
    prs = s2.glob_of("pull_request")
    con = duckdb.connect()
    con.sql(f"SET memory_limit = '{s2.mem_limit_gb()}GB'")
    cols = {r[0] for r in con.sql(f"DESCRIBE SELECT * FROM read_parquet({prs})").fetchall()}
    want = ["id", "agent", "repo_id", "state", "created_at", "merged_at", "html_url", "number"]
    sel = ", ".join(c for c in want if c in cols)
    return con.sql(f"SELECT {sel} FROM read_parquet({prs})").df().rename(columns={"id": "pr_id"})


def per_pr_tests() -> pd.DataFrame:
    t = pd.read_parquet(CLASSIFIED, columns=["pr_id", "filename", "status", "oracle_v2",
                                             "is_generated", "no_test_structure_v2"])
    t["kept"] = ~t["is_generated"] & ~t["no_test_structure_v2"] & (t["oracle_v2"] != "NA")
    t["strong"] = t["kept"] & t["oracle_v2"].str.startswith("S")
    t["new_kept"] = t["kept"] & (t["status"] == "added")
    t["new_strong"] = t["strong"] & (t["status"] == "added")
    return t.groupby("pr_id").agg(
        n_test_files=("filename", "size"),
        n_kept=("kept", "sum"),
        n_strong=("strong", "sum"),
        n_new_kept=("new_kept", "sum"),
        n_new_strong=("new_strong", "sum"),
    ).reset_index()


def assign_stage(d: pd.DataFrame) -> pd.DataFrame:
    for c in ["n_test_files", "n_kept", "n_strong", "n_new_kept", "n_new_strong"]:
        d[c] = d[c].fillna(0).astype(int)
    d["stage"] = 0
    d.loc[d["n_kept"] > 0, "stage"] = 1
    d.loc[d["n_strong"] > 0, "stage"] = 2
    d["stage_detail"] = "no_test_file"
    d.loc[(d["n_test_files"] > 0) & (d["n_kept"] == 0), "stage_detail"] = "only_dropped_files"
    d.loc[d["stage"] == 1, "stage_detail"] = "weak_only"
    d.loc[d["stage"] == 2, "stage_detail"] = "strong"
    d["merged"] = d["merged_at"].notna()
    return d


def shares(d: pd.DataFrame, by: str) -> pd.DataFrame:
    n = d.groupby(by).size().rename("n_prs")
    pct = (d.groupby(by)["stage"].value_counts(normalize=True).mul(100).round(1)
             .unstack(fill_value=0).rename(columns=lambda s: f"stage{s}_pct"))
    return pd.concat([n, pct], axis=1)


def main():
    if not CLASSIFIED.exists():
        sys.exit(f"{CLASSIFIED} not found. Run aidev_step2.py build first.")
    OUT.mkdir(parents=True, exist_ok=True)

    prs = load_prs()
    tests = per_pr_tests()
    unmatched = len(set(tests["pr_id"]) - set(prs["pr_id"]))
    d = assign_stage(prs.merge(tests, on="pr_id", how="left"))

    d.to_parquet(OUT / "pr_stage.parquet", index=False)
    d.to_csv(OUT / "pr_stage.csv", index=False, encoding="utf-8-sig")

    by_agent = pd.concat({"all": shares(d, "agent"), "merged": shares(d[d["merged"]], "agent")}, axis=1)
    by_agent.to_csv(OUT / "stage_by_agent.csv", encoding="utf-8-sig")
    m = d[d["merged"]].assign(month=lambda x: x["created_at"].astype(str).str.slice(0, 7))
    shares(m, "month").to_csv(OUT / "stage_by_month.csv", encoding="utf-8-sig")

    print(f"PRs: {len(d):,}  (merged {d['merged'].sum():,})")
    print(f"test-file PRs not found in pull_request: {unmatched}")
    print("\nstage_detail, all PRs:")
    print(d["stage_detail"].value_counts().to_string())
    print("\nstage share (%) per agent, merged PRs:")
    print(shares(d[d["merged"]], "agent").to_string())
    print(f"\nsaved: {OUT}/pr_stage.parquet, pr_stage.csv, stage_by_agent.csv, stage_by_month.csv")


if __name__ == "__main__":
    main()
