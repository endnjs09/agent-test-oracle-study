"""
AIDev 2단계: All Smoke, No Alarm (Banik et al., 2026) RQ1 재현

분류 규칙(classify)과 테스트 파일 판별은 저자 재현 패키지
(doi:10.6084/m9.figshare.32032107)의 00_data_preparation.py를 그대로 옮겼다.
바꾼 것은 입력 처리뿐이다: 12GB 테이블을 pandas로 통째로 읽지 않고 DuckDB로 필요한 부분만 읽는다.

준비 (aidev-pilot 폴더에서):
  - aidev_step1.py로 데이터(data/)를 이미 받아둔 상태여야 한다.
  - 저자 패키지의 output/cumulative_classified.parquet 를 allsmoke/ 폴더에 복사해 둔다.

실행 순서:
  uv run aidev_step2.py verify allsmoke/cumulative_classified.parquet
        # 1) 옮긴 분류기가 저자 결과와 100% 같은지 확인 (저자 데이터에 다시 돌려봄)
  uv run aidev_step2.py build
        # 2) v5 데이터에서 테스트 패치를 모아 누적 패치를 만들고 분류 (시간이 좀 걸림)
  uv run aidev_step2.py rq1 allsmoke/cumulative_classified.parquet
        # 3) 저자 결과(그림 1)와 우리 결과를 같은 형식의 표로 비교
"""
import os
import re
import sys
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

DATA = Path("data")
OUT = Path("out")
OURS = OUT / "cumulative_classified_v5.parquet"
CATS = ["W1", "W2", "W3", "W4", "W5", "S1", "S2", "S3"]
AGENTS = ["Claude_Code", "Copilot", "Cursor", "Devin", "OpenAI_Codex"]   # 저자가 본 5종
PAPER_END = "2025-07-31"   # 저자 데이터의 마지막 PR 생성일은 2025-07-30

# ---- 저자 코드 그대로: 테스트 파일 판별 ----
CODE_EXT = {
    '.py', '.js', '.ts', '.tsx', '.jsx', '.go', '.java', '.kt',
    '.rb', '.rs', '.cs', '.c', '.cpp', '.cc', '.h', '.hpp',
    '.swift', '.php', '.dart', '.lua', '.ex', '.exs', '.zig',
    '.scala', '.clj', '.r', '.m', '.mm', '.fs', '.fsx'
}
TEST_RE = (r'test[_/]|[_/]test\.|_test\.|\.test\.|\.spec\.'
           r'|_spec\.|tests/|__tests__|testing/')


# ---- 저자 코드 그대로: 오라클 신호 분류 (Table I) ----
def classify(patch):
    if pd.isna(patch):
        return 'W1'
    lines = [l for l in patch.split('\n') if l.startswith('+') and not l.startswith('+++')]
    if not lines:
        return 'W1'
    txt = '\n'.join(lines)

    hit = {
        'existence':  bool(re.search(r'assertNotNull|assertIsNotNone|\.toBeDefined|\.not\.toBeNull|assertNotNil', txt, re.I)),
        'boolean':    bool(re.search(r'assertTrue|assertFalse|assert\s+(True|False)|\.toBeTruthy|\.toBeFalsy', txt, re.I)),
        'equality':   bool(re.search(r'assertEqual|assertEquals|assert_eq|expect.*\.toBe\(|expect.*\.toEqual\(|expect.*to\.equal|assert\s+.*==|Assert\.Equal|assert_equal', txt, re.I)),
        'comparison': bool(re.search(r'assertGreater|assertLess|\.toBeGreater|\.toBeLess|\.above|\.below', txt, re.I)),
        'contain':    bool(re.search(r'assertIn|assertContains|assert.*\bin\b|\.toContain|\.include|assert_includes', txt, re.I)),
        'error':      bool(re.search(r'assertRaises|assertThrows|assert_raises|\.toThrow|\.rejects|pytest\.raises|should_panic', txt, re.I)),
        'typecheck':  bool(re.search(r'assertIsInstance|isinstance|\.toBeInstanceOf|assert_kind_of', txt, re.I)),
        'mock':       bool(re.search(r'\.toHaveBeenCalled|\.assert_called|\.called_with|verify\(.*\)\.called|expect.*mock', txt, re.I)),
        'snapshot':   bool(re.search(r'\.toMatchSnapshot|\.toMatchInlineSnapshot', txt, re.I)),
        'go':         bool(re.search(r't\.Error[f]?\(|t\.Fatal[f]?\(|require\.\w+|assert\.\w+\(', txt)),
    }

    found = {k for k, v in hit.items() if v}
    if not found:
        return 'W1'

    strong = found & {'equality', 'comparison', 'contain', 'error', 'typecheck', 'go'}
    if len(strong) >= 2:                                    return 'S3'
    if found & {'error', 'typecheck', 'contain'}:           return 'S2'
    if found & {'equality', 'comparison', 'go'}:            return 'S1'
    if 'snapshot' in found:                                 return 'W5'
    if 'mock' in found:                                     return 'W4'
    if 'boolean' in found:                                  return 'W3'
    if 'existence' in found:                                return 'W2'
    return 'W1'


def n_added(patch) -> int:
    """추가된 줄 수 (삭제만 있는 패치를 따로 보기 위한 보조 정보, 분류에는 안 씀)."""
    if not isinstance(patch, str):
        return 0
    return sum(1 for l in patch.split('\n') if l.startswith('+') and not l.startswith('+++'))


# ---------------------------------------------------------------- 1) verify
def cmd_verify(path):
    d = pd.read_parquet(path, columns=["pr_id", "filename", "patch", "oracle"])
    mine = d["patch"].map(classify)
    same = (mine == d["oracle"])
    print(f"저자 패치 {len(d):,}개 중 분류 일치 {same.sum():,}개 ({100 * same.mean():.2f}%)")
    if not same.all():
        print(d.loc[~same, ["pr_id", "filename", "oracle"]].assign(mine=mine[~same]).head(20).to_string())


# ---------------------------------------------------------------- 2) build
def glob_of(table):
    files = sorted(DATA.glob(f"**/{table}*.parquet")) or sorted(DATA.glob(f"**/*{table}*.parquet"))
    files = [f for f in files if not f.name.startswith("all_")]
    if not files:
        sys.exit(f"[{table}] data/ 아래에서 파일을 못 찾음. aidev_step1.py로 먼저 받을 것.")
    return [str(f) for f in files]


def mem_limit_gb() -> int:
    """WSL(리눅스)이 보는 전체 메모리의 절반 (GB, 최소 2)."""
    try:
        kb = int(next(l for l in open("/proc/meminfo") if l.startswith("MemTotal")).split()[1])
        return max(2, kb // 1024 // 1024 // 2)
    except Exception:
        return 3


def batches(rel, size=20_000):
    """DuckDB 결과를 조금씩 읽는다. DuckDB 버전에 따라 함수 이름이 다름."""
    return rel.to_arrow_reader(size) if hasattr(rel, "to_arrow_reader") else rel.fetch_record_batch(size)


def cmd_build():
    OUT.mkdir(exist_ok=True)
    con = duckdb.connect()
    # WSL에 잡힌 메모리의 절반만 쓰고, 넘치면 디스크(duckdb_tmp/)를 씀. 스레드는 최대 4개.
    con.sql(f"SET memory_limit = '{mem_limit_gb()}GB'")
    con.sql(f"SET threads = {min(4, os.cpu_count() or 2)}")
    con.sql("SET temp_directory = 'duckdb_tmp'")
    con.sql("SET preserve_insertion_order = false")

    det = glob_of("pr_commit_details")
    prs = glob_of("pull_request")
    exts = ", ".join(f"'{e}'" for e in sorted(CODE_EXT))
    tmp = OUT / "test_patches.parquet"

    # 1) 테스트 파일 + 소스 확장자 + patch 있음 (저자 규칙) 인 행만 걸러 디스크에 저장. 메모리를 거의 안 씀.
    #    저자는 pandas 행 순서(_idx)로 패치를 이어 붙였으므로, 원래 순서를 (원본 파일 이름, 파일 내 행 번호)로 기록해 둔다.
    print("1/2 테스트 패치 거르는 중 (몇 분 걸림)...")
    con.sql(f"""
      COPY (
        SELECT d.pr_id, d.filename, d.patch, d.status, d.src, d.file_row_number AS rn
        FROM read_parquet({det}, filename = 'src', file_row_number = true) AS d
        WHERE d.patch IS NOT NULL
          AND regexp_matches(d.filename, '{TEST_RE}', 'i')
          AND lower(regexp_extract(d.filename, '(\\.[^.]+)$', 1)) IN ({exts})
      ) TO '{tmp}' (FORMAT parquet)
    """)
    n_rows = con.sql(f"SELECT count(*) FROM '{tmp}'").fetchall()[0][0]
    print(f"  테스트 패치 {n_rows:,}행")

    # 2) (PR, 파일) 순으로 정렬해서 조금씩 읽으며, 같은 (PR, 파일)의 패치를 원래 순서대로 이어 붙이고 바로 분류.
    #    정렬은 DuckDB가 디스크를 써서 처리하므로 메모리가 부족해도 된다.
    print("2/2 누적 패치 만들고 분류하는 중...")
    rel = con.sql(f"SELECT pr_id, filename, patch, status FROM '{tmp}' ORDER BY pr_id, filename, src, rn")
    results, key, parts, last_status, k, done = [], None, [], None, 0, 0

    def flush():
        p = "\n".join(parts)
        results.append((key[0], key[1], last_status, k, classify(p), n_added(p)))

    for batch in batches(rel):
        cols = batch.to_pydict()
        for pid, fn, patch, st in zip(cols["pr_id"], cols["filename"], cols["patch"], cols["status"]):
            if (pid, fn) != key:
                if key is not None:
                    flush()
                key, parts, k = (pid, fn), [], 0
            parts.append(patch)
            last_status, k = st, k + 1
        done += batch.num_rows
        print(f"  {done:,} / {n_rows:,}", end="\r")
    if key is not None:
        flush()

    cum = pd.DataFrame(results, columns=["pr_id", "filename", "status", "n_patches", "oracle", "n_added"])
    meta = con.sql(f"SELECT id AS pr_id, agent, created_at, merged_at, state, repo_id FROM read_parquet({prs})").df()
    cum = cum.merge(meta, on="pr_id", how="inner")
    cum.to_parquet(OURS, index=False)
    print(f"\n누적 패치 {len(cum):,}개 분류 완료. 저장: {OURS}")
    print(f"(중간 파일 {tmp} 는 다음 단계에서 다시 쓸 수 있으니 지우지 말 것)")


# ---------------------------------------------------------------- 3) rq1
def summary(cum: pd.DataFrame, label: str) -> pd.DataFrame:
    """저자 그림 1과 같은 형식: 에이전트별 범주 비율(%) + 강함 비율 + 새 파일 강함 비율."""
    cum = cum.assign(strong=~cum["oracle"].str.startswith("W"))
    rows = []
    for ag in AGENTS + ["전체"]:
        s = cum if ag == "전체" else cum[cum["agent"] == ag]
        if s.empty:
            continue
        added = s[s["status"] == "added"]
        row = {"데이터": label, "에이전트": ag, "패치수": len(s)}
        row.update({c: round(100 * (s["oracle"] == c).mean(), 1) for c in CATS})
        row["약함_W1-W5"] = round(100 * (~s["strong"]).mean(), 1)
        row["강함_S1-S3"] = round(100 * s["strong"].mean(), 1)
        row["새파일_수"] = len(added)
        row["새파일_강함"] = round(100 * added["strong"].mean(), 1) if len(added) else None
        rows.append(row)
    return pd.DataFrame(rows)


def cmd_rq1(paper_path):
    paper = pd.read_parquet(paper_path, columns=["pr_id", "agent", "status", "oracle", "created_at"])
    ours = pd.read_parquet(OURS)
    ours5 = ours[ours["agent"].isin(AGENTS)]
    same_period = ours5[ours5["created_at"].str.slice(0, 10) <= PAPER_END]

    table = pd.concat([
        summary(paper, "① 저자 (구버전)"),
        summary(same_period, "② 우리 v5, 같은 기간"),
        summary(ours5, "③ 우리 v5, 전체 기간"),
    ])
    table.to_csv(OUT / "allsmoke_rq1_compare.csv", index=False, encoding="utf-8-sig")
    print(table.to_string(index=False))

    # 삭제만 있는 패치(추가된 줄 0개)는 저자 규칙상 W1이 된다. 그 비중을 따로 보고한다.
    empty = (ours5["n_added"] == 0)
    print(f"\n[참고] 추가된 줄이 없는 패치(삭제만 있음): {empty.sum():,}개 "
          f"({100 * empty.mean():.1f}%) — 저자 규칙에서는 전부 W1로 분류됨")
    print(f"저장: {OUT / 'allsmoke_rq1_compare.csv'}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "verify":
        cmd_verify(sys.argv[2])
    elif cmd == "build":
        cmd_build()
    elif cmd == "rq1":
        cmd_rq1(sys.argv[2])
    else:
        print(__doc__)
