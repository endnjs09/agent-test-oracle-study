"""
AIDev 4단계: 자동 판정 수동 확인

자동 판정(정규식 등급 + 보정 필터)이 실제로 맞는지, 무작위 표본을 사람이 직접 보고 확인한다.

입력: out/cumulative_classified_v5.parquet, out/test_patches.parquet  (aidev_step2.py build 결과)
      data/ 의 pull_request  (PR 링크용)

실행:
  uv run aidev_step4.py sample     # 1) 표본 70개 뽑기 → out/review/ 에 파일 2개 생성
  (review.html 을 브라우저로 열어 보면서 labels.csv 의 '사람판정' 칸을 채운다)
  uv run aidev_step4.py score      # 2) 사람 판정과 자동 판정의 일치율 계산

표본 구성 (seed 고정 → 다시 뽑아도 같은 표본):
  A. 보정 후 남은 '새 테스트 파일' 중 자동 판정 '약함' 25개
  B. 보정 후 남은 '새 테스트 파일' 중 자동 판정 '강함' 25개
  C. 필터로 뺀 '자동 생성 파일' 10개
  D. 필터로 뺀 '테스트 구조 없는 새 파일' 10개

사람판정 칸에 쓸 값 (셋 중 하나):
  강함      결과(값·에러·타입 등)를 확인하는 코드가 있는 테스트
  약함      테스트이긴 한데 결과를 확인하지 않음 (실행만, null 아닌지만, 호출됐는지만 등)
  테스트아님  테스트 코드가 아님 (데이터, 출력물, 설정, 헬퍼, 자동 생성 파일 등)
"""
import html
import sys
from pathlib import Path

import duckdb
import pandas as pd

OUT = Path("out")
REVIEW = OUT / "review"
CUM = OUT / "cumulative_classified_v5.parquet"
TMP = OUT / "test_patches.parquet"
AGENTS = ["Claude_Code", "OpenAI_Codex", "Copilot", "Cursor", "Devin"]
SEED = 42
PLAN = [("A", "새 파일, 자동=약함", 25), ("B", "새 파일, 자동=강함", 25),
        ("C", "제외: 자동 생성 파일", 10), ("D", "제외: 테스트 구조 없는 새 파일", 10)]
MAX_LINES = 120     # 화면에 보여줄 diff 최대 줄 수


def pr_glob():
    files = [f for f in sorted(Path("data").glob("**/pull_request*.parquet")) if not f.name.startswith("all_")]
    return [str(f) for f in files]


def cmd_sample():
    d = pd.read_parquet(CUM)
    d = d[d["agent"].isin(AGENTS)]
    d["strong"] = ~d["oracle"].str.startswith("W")
    kept_new = d[(d["status"] == "added") & ~d["is_generated"] & ~d["no_test_structure"]]
    pools = {
        "A": kept_new[~kept_new["strong"]],
        "B": kept_new[kept_new["strong"]],
        "C": d[d["is_generated"]],
        "D": d[d["no_test_structure"] & ~d["is_generated"]],
    }
    picks = []
    for g, desc, n in PLAN:
        s = pools[g].sample(min(n, len(pools[g])), random_state=SEED).assign(group=g, group_desc=desc)
        picks.append(s)
    smp = pd.concat(picks).reset_index(drop=True)
    smp.insert(0, "id", [f"{g}{i + 1:02d}" for g, i in zip(smp["group"], smp.groupby("group").cumcount())])

    # 표본의 diff를 다시 이어 붙이고, PR 링크를 붙인다
    con = duckdb.connect()
    con.register("smp", smp[["pr_id", "filename"]])
    patches = con.sql(f"""
      SELECT t.pr_id, t.filename, string_agg(t.patch, chr(10) ORDER BY t.src, t.rn) AS patch
      FROM '{TMP}' t JOIN smp USING (pr_id, filename)
      GROUP BY t.pr_id, t.filename
    """).df()
    urls = con.sql(f"SELECT id AS pr_id, html_url FROM read_parquet({pr_glob()})").df()
    smp = smp.merge(patches, on=["pr_id", "filename"], how="left").merge(urls, on="pr_id", how="left")

    auto = smp["oracle"].where(smp["group"].isin(["A", "B"]), "테스트아님(필터)")
    auto = auto.mask(smp["group"] == "A", "약함(" + smp["oracle"] + ")").mask(smp["group"] == "B", "강함(" + smp["oracle"] + ")")
    smp["자동판정"] = auto

    REVIEW.mkdir(parents=True, exist_ok=True)
    smp[["id", "group_desc", "agent", "filename", "자동판정", "html_url"]].assign(사람판정="", 메모="") \
        .to_csv(REVIEW / "labels.csv", index=False, encoding="utf-8-sig")
    write_html(smp)
    print(f"표본 {len(smp)}개 저장:\n  {REVIEW / 'review.html'}  ← 브라우저로 열어서 읽기\n"
          f"  {REVIEW / 'labels.csv'}   ← '사람판정' 칸 채우기 (강함 / 약함 / 테스트아님)")


def write_html(smp):
    css = """
    body{font-family:system-ui,'Malgun Gothic',sans-serif;max-width:1100px;margin:24px auto;padding:0 16px;
         background:#fcfcfb;color:#0b0b0b}
    h1{font-size:20px} .guide{background:#f1f0ec;padding:12px 16px;border-radius:8px;font-size:14px;line-height:1.6}
    .card{border:1px solid #e4e3df;border-radius:8px;margin:20px 0;overflow:hidden}
    .head{background:#f6f5f2;padding:10px 14px;font-size:14px;line-height:1.6}
    .id{font-weight:700;font-size:16px;margin-right:8px} .auto{font-weight:700}
    pre{margin:0;padding:10px 14px;font-size:12.5px;line-height:1.45;overflow-x:auto;background:#fff}
    .add{background:#e6f4ea} .del{background:#fbe9e7;color:#8a2a1f}
    .hunk{color:#52514e} .ln{display:block;white-space:pre} a{color:#2a78d6}
    """
    parts = [f"<!doctype html><meta charset='utf-8'><title>수동 확인 표본</title><style>{css}</style>",
             "<h1>자동 판정 수동 확인 — 표본 %d개</h1>" % len(smp),
             "<div class='guide'><b>판정 기준</b> (labels.csv의 '사람판정' 칸에 셋 중 하나)<br>"
             "<b>강함</b>: 결과(값·에러·타입 등)를 확인하는 코드가 있는 테스트<br>"
             "<b>약함</b>: 테스트이긴 한데 결과를 확인하지 않음 (실행만, null 아닌지만, 호출됐는지만 등)<br>"
             "<b>테스트아님</b>: 데이터, 출력물, 설정, 헬퍼, 자동 생성 파일 등<br>"
             "초록 줄 = 이 PR에서 추가된 줄. 자동 판정은 초록 줄만 보고 했다. 판단이 애매하면 PR 링크에서 전체 파일을 볼 것.</div>"]
    for r in smp.itertuples():
        lines = (r.patch or "(diff 없음)").split("\n")
        body = []
        for l in lines[:MAX_LINES]:
            e = html.escape(l)
            cls = "add" if l.startswith("+") else "del" if l.startswith("-") else "hunk" if l.startswith("@@") else ""
            body.append(f"<span class='ln {cls}'>{e or ' '}</span>")   # 한 줄 = 블록 하나
        more = f"\n… ({len(lines) - MAX_LINES}줄 더 있음, PR 링크에서 확인)" if len(lines) > MAX_LINES else ""
        link = f"<a href='{html.escape(str(r.html_url))}' target='_blank'>PR 열기</a>" if isinstance(r.html_url, str) else ""
        parts.append(
            f"<div class='card'><div class='head'><span class='id'>{r.id}</span>{html.escape(r.group_desc)} · "
            f"{r.agent} · 자동판정 <span class='auto'>{html.escape(r.자동판정)}</span> · {link}<br>"
            f"<code>{html.escape(r.filename)}</code></div><pre>{''.join(body)}{more}</pre></div>")
    (REVIEW / "review.html").write_text("\n".join(parts), encoding="utf-8")


def cmd_score():
    lab = pd.read_csv(REVIEW / "labels.csv", encoding="utf-8-sig", dtype=str).fillna("")
    lab["사람판정"] = lab["사람판정"].str.strip()
    done = lab[lab["사람판정"].isin(["강함", "약함", "테스트아님"])]
    if done.empty:
        sys.exit("labels.csv의 '사람판정' 칸이 비어 있음. 강함 / 약함 / 테스트아님 중 하나를 채울 것.")
    expect = done["자동판정"].str.split("(").str[0]          # 강함 / 약함 / 테스트아님
    done = done.assign(일치=(expect == done["사람판정"]))
    print(f"판정 완료 {len(done)}/{len(lab)}개\n")
    rows = []
    for g, part in done.groupby("group_desc", sort=False):
        rows.append({"묶음": g, "개수": len(part), "일치": int(part["일치"].sum()),
                     "일치율(%)": round(100 * part["일치"].mean(), 1),
                     "사람판정 분포": part["사람판정"].value_counts().to_dict()})
    t = pd.DataFrame(rows)
    print(t.to_string(index=False))
    print(f"\n전체 일치율: {100 * done['일치'].mean():.1f}%")
    miss = done[~done["일치"]][["id", "자동판정", "사람판정", "filename", "메모"]]
    if len(miss):
        print("\n불일치 목록:\n" + miss.to_string(index=False))
    t.to_csv(REVIEW / "score.csv", index=False, encoding="utf-8-sig")
    print(f"\n저장: {REVIEW / 'score.csv'}")


if __name__ == "__main__":
    {"sample": cmd_sample, "score": cmd_score}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: print(__doc__))()
