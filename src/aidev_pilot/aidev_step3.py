"""
AIDev 3단계: 테스트 검증 강도의 월별 추이

입력: out/cumulative_classified_v5.parquet  (aidev_step2.py build 결과)
실행: uv run aidev_step3.py           (저자 규칙 그대로)
      uv run aidev_step3.py --clean   (보정: 자동 생성 파일·테스트 구조 없는 새 파일 제외, 파일 이름에 _clean이 붙음)
      uv run aidev_step3.py --v2      (보정 + 규칙 v2, 파일 이름에 _v2가 붙음)

만드는 파일 (엑셀로 열 것, 행 = 월, 열 = 에이전트):
  out/trend_strong_pct.csv        건드린 테스트 파일 중 강함 비율(%)
  out/trend_newfile_strong_pct.csv  새로 추가된 테스트 파일 중 강함 비율(%)
  out/trend_patch_count.csv       건드린 테스트 파일 수
  out/trend_mix.csv               전체 강함 비율이 오른 이유 나누기 (아래 설명)

trend_mix.csv 읽는 법:
  실제_전체_강함      = 그 달의 실제 전체 강함 비율
  비중고정_전체_강함  = 에이전트별 사용 비중이 바뀌지 않았다고 가정했을 때의 전체 강함 비율
                        (각 에이전트의 그 달 강함 비율을, 전체 기간 평균 비중으로 가중평균)
  → 두 값이 비슷하면: 전체 변화는 에이전트 자체의 변화 때문
  → 실제가 비중고정보다 높으면: 강한 에이전트를 더 많이 쓰게 된 효과가 있음
"""
import sys
from pathlib import Path

import pandas as pd

OUT = Path("out")
SRC = OUT / "cumulative_classified_v5.parquet"
AGENTS = ["Claude_Code", "OpenAI_Codex", "Copilot", "Cursor", "Devin"]   # All Smoke와 같은 5종
MIN_N = 100          # 테스트 파일이 이보다 적은 칸은 비율이 불안정하므로 비워 둔다
MIX_FROM = "2025-06"  # 5개 에이전트가 모두 데이터에 있는 첫 달


def pct(s):
    return round(100 * s.mean(), 1)


def wide(df, value_fn, min_n=MIN_N):
    g = df.groupby(["month", "agent"])
    val = g.apply(value_fn, include_groups=False).unstack("agent")
    n = g.size().unstack("agent")
    val = val.where(n >= min_n)                       # 표본이 작은 칸은 비움
    total = df.groupby("month").apply(value_fn, include_groups=False)
    val["전체"] = total.where(df.groupby("month").size() >= min_n)
    return val.reindex(columns=[a for a in AGENTS if a in val.columns] + ["전체"])


def main():
    v2 = "--v2" in sys.argv
    clean = "--clean" in sys.argv
    cols = ["agent", "created_at", "status", "oracle"]
    if clean:
        cols += ["is_generated", "no_test_structure"]
    if v2:
        cols += ["is_generated", "oracle_v2", "no_test_structure_v2"]
    d = pd.read_parquet(SRC, columns=list(dict.fromkeys(cols)))
    d = d[d["agent"].isin(AGENTS)].copy()
    if v2:
        d = d[~d["is_generated"] & ~d["no_test_structure_v2"] & (d["oracle_v2"] != "NA")]
        d["oracle"] = d["oracle_v2"]
    elif clean:
        d = d[~d["is_generated"] & ~d["no_test_structure"]]
    tag = "_v2" if v2 else "_clean" if clean else ""
    d["month"] = d["created_at"].str.slice(0, 7)
    d["strong"] = ~d["oracle"].str.startswith("W")

    strong = wide(d, lambda s: pct(s["strong"]))
    newfile = wide(d[d["status"] == "added"], lambda s: pct(s["strong"]))
    count = d.groupby(["month", "agent"]).size().unstack("agent").reindex(columns=AGENTS)
    count["전체"] = d.groupby("month").size()

    # 비중 고정 비교: 전체 기간(MIX_FROM 이후)의 에이전트 비중으로 각 달의 에이전트별 강함 비율을 가중평균
    m = d[d["month"] >= MIX_FROM]
    weight = m["agent"].value_counts(normalize=True)
    rate = m.groupby(["month", "agent"])["strong"].mean().unstack("agent")
    fixed = (rate[weight.index] * weight).sum(axis=1) / rate[weight.index].notna().mul(weight).sum(axis=1)
    mix = pd.DataFrame({
        "실제_전체_강함": (100 * m.groupby("month")["strong"].mean()).round(1),
        "비중고정_전체_강함": (100 * fixed).round(1),
    })
    share = (100 * m.groupby("month")["agent"].value_counts(normalize=True)).round(1).unstack()
    mix = mix.join(share.add_prefix("비중_"))

    OUT.mkdir(exist_ok=True)
    for name, t in [("trend_strong_pct", strong), ("trend_newfile_strong_pct", newfile),
                    ("trend_patch_count", count), ("trend_mix", mix)]:
        t.to_csv(OUT / f"{name}{tag}.csv", encoding="utf-8-sig")

    pd.set_option("display.width", 200)
    print("건드린 테스트 파일 중 강함 비율(%) — 빈칸은 테스트 파일이 100개 미만인 달\n", strong.to_string())
    print("\n새로 추가된 테스트 파일 중 강함 비율(%)\n", newfile.to_string())
    print("\n전체 강함 비율: 실제 vs 에이전트 비중 고정\n",
          mix[["실제_전체_강함", "비중고정_전체_강함"]].to_string())
    print(f"\n저장: out/trend_strong_pct{tag}.csv, out/trend_newfile_strong_pct{tag}.csv, "
          f"out/trend_patch_count{tag}.csv, out/trend_mix{tag}.csv")


if __name__ == "__main__":
    main()
