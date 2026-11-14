"""
AIDev 4단계: 규칙 v2 검증 (새 표본 70개)

1차 수동 확인(out/review/, 70개)은 규칙 v2를 만들 때 이미 본 표본이라 검증에 다시 쓸 수 없다.
그래서 겹치지 않는 새 표본을 뽑아, 자동 판정을 숨긴 채 사람과 LLM이 따로 판정한다.

입력: out/cumulative_classified_v5.parquet (oracle_v2 열 포함, aidev_step2.py build 결과)
      out/test_patches.parquet, data/ 의 pull_request
      out/review/labels.csv (1차 표본, 있으면 겹치지 않게 제외)

실행:
  uv run src/aidev_pilot/aidev_step4.py sample   # 1) 새 표본 70개 → out/review2/ (review_blind.html, labels.csv, key.csv)
  (labels.csv 의 '사람판정' 칸을 채운다. 1차 확인 v1과 같은 방식)
  uv run src/aidev_pilot/aidev_step4.py score    # 2) 규칙 v2 정확도

labels.csv 열 (v1과 같음): id, group_desc, agent, filename, 자동판정, html_url, 사람판정, 메모

표본 구성 (seed 고정, v1과 같은 70개 구성, 묶음은 화면에 표시하지 않음):
  규칙 v2 = 약함인 새 테스트 파일 25 / 규칙 v2 = 강함인 새 테스트 파일 25
  필터로 뺀 파일 20 (자동 생성 10, 테스트 구조 없음 10)
  → 섞어서 R01~R70. 그중 20개(약함 8, 강함 8, 뺀 것 4)를 사람이 먼저 판정한다.

판정 값 (셋 중 하나):
  강함      결과(값·에러·타입·포함 여부 등)를 확인해서, 코드가 틀리면 실패하는 테스트
  약함      테스트이긴 한데 결과를 확인하지 않음 (실행만, null 아닌지만, 호출됐는지만 등)
  테스트아님  테스트 코드가 없음 (데이터, 출력물, 설정, 헬퍼, 픽스처, 자동 생성 파일 등)

"""
import html
import math
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

OUT = Path("out")
REVIEW = OUT / "review2"
CUM = OUT / "cumulative_classified_v5.parquet"
TMP = OUT / "test_patches.parquet"
PREV = OUT / "review" / "labels.csv"
AGENTS = ["Claude_Code", "OpenAI_Codex", "Copilot", "Cursor", "Devin"]
SEED = 2026
PLAN = {"W": 25, "S": 25, "G": 10, "N": 10}        # 약함 / 강함 / 자동 생성 / 구조 없음 (v1과 같은 구성)
HUMAN = {"W": 8, "S": 8, "G": 2, "N": 2}           # 그중 사람이 먼저 판정할 수
LABELS = ["강함", "약함", "테스트아님"]
COLS = ["id", "group_desc", "agent", "filename", "자동판정", "html_url", "사람판정", "메모"]
GROUP_DESC = {"W": "새 파일, 자동=약함", "S": "새 파일, 자동=강함",
              "G": "제외: 자동 생성 파일", "N": "제외: 테스트 구조 없는 새 파일"}
MAX_LINES = 400


def pr_glob():
    return [str(f) for f in sorted(Path("data").glob("**/pull_request*.parquet")) if not f.name.startswith("all_")]


# ---------------------------------------------------------------- 1) sample
def cmd_sample():
    if REVIEW.exists() and any(REVIEW.iterdir()) and "--force" not in sys.argv:
        sys.exit(f"{REVIEW} 에 이미 표본이 있음. 판정한 내용을 덮어쓰지 않으려고 멈춤. 새로 뽑으려면: sample --force")

    d = pd.read_parquet(CUM)
    if "oracle_v2" not in d:
        sys.exit("oracle_v2 열이 없음. 새 aidev_step2.py로 build를 다시 돌릴 것.")
    d = d[d["agent"].isin(AGENTS) & (d["oracle_v2"] != "NA")]

    con = duckdb.connect()
    urls = con.sql(f"SELECT id AS pr_id, html_url FROM read_parquet({pr_glob()})").df()
    d = d.merge(urls, on="pr_id", how="left")

    if PREV.exists():                                   # 1차 표본과 겹치지 않게
        prev = pd.read_csv(PREV, encoding="utf-8-sig", dtype=str)
        seen = set(zip(prev["html_url"], prev["filename"]))
        d = d[[(u, f) not in seen for u, f in zip(d["html_url"], d["filename"])]]

    kept_new = d[(d["status"] == "added") & ~d["is_generated"] & ~d["no_test_structure_v2"]]
    pools = {
        "W": kept_new[kept_new["oracle_v2"].str.startswith("W")],
        "S": kept_new[kept_new["oracle_v2"].str.startswith("S")],
        "G": d[d["is_generated"]],
        "N": d[d["no_test_structure_v2"] & ~d["is_generated"]],
    }
    rng = np.random.default_rng(SEED)
    picks = []
    for g, n in PLAN.items():
        s = pools[g].sample(n, random_state=SEED).assign(group=g)
        s["human"] = False
        s.iloc[: HUMAN[g], s.columns.get_loc("human")] = True
        picks.append(s)
    smp = pd.concat(picks).sample(frac=1, random_state=SEED).reset_index(drop=True)   # 묶음이 드러나지 않게 섞기
    # 사람이 판정할 20개가 앞쪽에 오도록 정렬 (순서는 섞인 상태 유지)
    smp = pd.concat([smp[smp["human"]], smp[~smp["human"]]]).reset_index(drop=True)
    smp.insert(0, "id", [f"R{i + 1:02d}" for i in range(len(smp))])

    con.register("smp", smp[["pr_id", "filename"]])
    patches = con.sql(f"""
      SELECT t.pr_id, t.filename, string_agg(t.patch, chr(10) ORDER BY t.src, t.rn) AS patch
      FROM '{TMP}' t JOIN smp USING (pr_id, filename) GROUP BY t.pr_id, t.filename
    """).df()
    smp = smp.merge(patches, on=["pr_id", "filename"], how="left")

    auto = np.where(smp["group"].isin(["G", "N"]), "테스트아님",
                    np.where(smp["oracle_v2"].str.startswith("S"), "강함", "약함"))
    smp["자동판정_v2"] = auto

    REVIEW.mkdir(parents=True, exist_ok=True)
    auto_txt = np.where(smp["group"].isin(["G", "N"]), "테스트아님(필터)",
                        smp["자동판정_v2"] + "(" + smp["oracle_v2"] + ")")
    lab = smp[["id", "agent", "filename", "html_url"]].assign(
        group_desc=smp["group"].map(GROUP_DESC), 자동판정=auto_txt, 사람판정="", 메모="")
    lab[COLS].to_csv(REVIEW / "labels.csv", index=False, encoding="utf-8-sig")
    smp[["id", "group", "agent", "status", "oracle", "oracle_v2", "is_generated",
         "no_test_structure_v2", "자동판정_v2", "human", "pr_id", "filename", "html_url"]] \
        .to_csv(REVIEW / "key.csv", index=False, encoding="utf-8-sig")
    write_html(smp)
    print(f"표본 {len(smp)}개 저장 ({REVIEW}/)\n"
          f"  review_blind.html  ← 브라우저로 열어 읽기 (자동 판정·묶음은 숨김)\n"
          f"  labels.csv         ← '사람판정' 칸 채우기\n"
          f"  key.csv            ← 계산용 정답지")


def write_html(smp):
    css = """
    body{font-family:system-ui,'Malgun Gothic',sans-serif;max-width:1100px;margin:24px auto;padding:0 16px;
         background:#fcfcfb;color:#0b0b0b}
    h1{font-size:20px} .guide{background:#f1f0ec;padding:12px 16px;border-radius:8px;font-size:14px;line-height:1.7}
    .card{border:1px solid #e4e3df;border-radius:8px;margin:20px 0;overflow:hidden}
    .head{background:#f6f5f2;padding:10px 14px;font-size:14px;line-height:1.6}
    .id{font-weight:700;font-size:16px;margin-right:8px} .who{font-size:12px;color:#52514e;margin-left:6px}
    pre{margin:0;padding:10px 14px;font-size:12.5px;line-height:1.45;overflow-x:auto;background:#fff}
    .ln{display:block;white-space:pre} .add{background:#e6f4ea} .del{background:#fbe9e7;color:#8a2a1f}
    .hunk{color:#52514e} a{color:#2a78d6}
    """
    parts = [f"<!doctype html><meta charset='utf-8'><title>규칙 v2 검증 표본</title><style>{css}</style>",
             f"<h1>규칙 v2 검증 — 표본 {len(smp)}개 (블라인드)</h1>",
             "<div class='guide'><b>순서</b>: 1) 테스트인가? (test(, it(, describe(, def test, [Test], @Test, main에서 비교 후 실패 처리 등) "
             "아니면 <b>테스트아님</b> → 2) 결과를 확인하나? 코드가 틀리면 실패하면 <b>강함</b>, 아니면 <b>약함</b><br>"
             "<b>강함</b>: 값·크기 비교, 에러 확인, 포함 여부, 타입, 특정 텍스트·속성 확인 (toBe(3), assertEquals, .to eq, Assert.That(.., Is.EqualTo), "
             "toHaveValue('x'), pytest.raises, assert x is y, RuleTester의 기대 출력 등)<br>"
             "<b>약함</b>: 실행만 함, null 아닌지만, 호출됐는지만(toHaveBeenCalled), 스냅샷만, assert True 같은 상수, 건너뜀(skip)<br>"
             "<b>테스트아님</b>: 헬퍼·픽스처·데이터·설정·출력물·자동 생성 파일<br>"
             "초록 줄 = 이 PR에서 추가된 줄. 판단이 어려우면 PR 링크에서 전체 파일 확인. "
             "<b>R01~R20</b>은 labels.csv의 '사람판정' 칸에 직접 판정.</div>"]
    for r in smp.itertuples():
        lines = (r.patch or "(diff 없음)").split("\n")
        body = []
        for l in lines[:MAX_LINES]:
            e = html.escape(l)
            cls = "add" if l.startswith("+") else "del" if l.startswith("-") else "hunk" if l.startswith("@@") else ""
            body.append(f"<span class='ln {cls}'>{e or ' '}</span>")
        more = f"\n… ({len(lines) - MAX_LINES}줄 더 있음, PR 링크에서 확인)" if len(lines) > MAX_LINES else ""
        link = f"<a href='{html.escape(str(r.html_url))}' target='_blank'>PR 열기</a>" if isinstance(r.html_url, str) else ""
        who = "<span class='who'>[사람 판정 대상]</span>" if r.human else ""
        parts.append(f"<div class='card'><div class='head'><span class='id'>{r.id}</span>{who} · {link}<br>"
                     f"<code>{html.escape(r.filename)}</code></div><pre>{''.join(body)}{more}</pre></div>")
    (REVIEW / "review_blind.html").write_text("\n".join(parts), encoding="utf-8")


# ---------------------------------------------------------------- 2) score
def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(100 * (c - h), 1), round(100 * (c + h), 1)


def cmd_score():
    lab = pd.read_csv(REVIEW / "labels.csv", encoding="utf-8-sig", dtype=str).fillna("")
    key = pd.read_csv(REVIEW / "key.csv", encoding="utf-8-sig", dtype=str)[["id", "group", "자동판정_v2"]]
    # 사람판정은 '강함/약함/테스트아님' 또는 범주 코드(S1~S3, W1~W5), '테스트 아님' 모두 허용
    def norm(v):
        v = v.strip().replace(" ", "")
        if v[:1] == "S" and v[1:2].isdigit():
            return "강함"
        if v[:1] == "W" and v[1:2].isdigit():
            return "약함"
        return v
    lab["사람판정"] = lab["사람판정"].map(norm)
    done = lab[lab["사람판정"].isin(LABELS)].merge(key, on="id")
    print(f"판정 완료 {len(done)}/{len(lab)}개\n")
    if done.empty:
        sys.exit("labels.csv 의 '사람판정' 칸이 비어 있음. 강함 / 약함 / 테스트아님 중 하나를 채울 것.")
    done = done.assign(일치=done["자동판정_v2"] == done["사람판정"])
    rows = []
    for g in ["W", "S", "G", "N"]:
        part = done[done["group"] == g]
        if len(part):
            n_ok = int(part["일치"].sum())
            rows.append({"묶음": GROUP_DESC[g], "개수": len(part), "일치": n_ok,
                         "일치율(%)": round(100 * n_ok / len(part), 1), "95% CI": wilson(n_ok, len(part)),
                         "사람판정 분포": part["사람판정"].value_counts().to_dict()})
    t = pd.DataFrame(rows)
    print(t.to_string(index=False))
    n_ok = int(done["일치"].sum())
    print(f"\n전체 일치율: {n_ok}/{len(done)} = {100 * n_ok / len(done):.1f}%  (95% CI {wilson(n_ok, len(done))})")
    tests = done[done["group"].isin(["W", "S"]) & (done["사람판정"] != "테스트아님")]
    if len(tests):
        n_ok = int((tests["자동판정_v2"] == tests["사람판정"]).sum())
        print(f"테스트 파일만, 강함/약함 일치: {n_ok}/{len(tests)} = {100 * n_ok / len(tests):.1f}%")
    miss = done[~done["일치"]][["id", "자동판정", "사람판정", "filename", "메모"]]
    if len(miss):
        print("\n불일치 목록:\n" + miss.to_string(index=False))
    t.to_csv(REVIEW / "score.csv", index=False, encoding="utf-8-sig")
    print(f"\n저장: {REVIEW / 'score.csv'}")


if __name__ == "__main__":
    {"sample": cmd_sample, "score": cmd_score}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: print(__doc__))()
