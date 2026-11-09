"""
AIDev 1단계: 파일 목록 → 구조 보기 → Haque et al. (MSR'26) 표 1 재현 시도

설치 (WSL):
  uv init aidev-pilot && cd aidev-pilot
  uv add pandas pyarrow duckdb huggingface_hub
  # 이 파일을 aidev-pilot 폴더에 복사

실행 순서:
  uv run aidev_step1.py list       # 1) 데이터셋 파일 목록 (다운로드 없음)
  uv run aidev_step1.py inspect    # 2) 테이블 받아서 컬럼 구조와 앞 3행만 보기
  uv run aidev_step1.py rate       # 3) 월별·에이전트별 테스트 포함률 계산

주의: pr_commit_details는 용량이 크다(수 GB). 디스크 여유를 확인하고 받을 것.
"""
import re
import sys
from pathlib import Path

import duckdb
import pyarrow.parquet as pq
from huggingface_hub import list_repo_files, snapshot_download

# AIDev v5 고정본 (메인 hao-li/AIDev의 v5 태그와 동일). 재현성을 위해 고정본을 쓴다.
REPO = "hao-li/AIDev-7.6M"
DATA = Path("data")
TABLES = ["pull_request", "repository", "pr_commit_details"]   # AIDev-pop 테이블


def files_of(table: str) -> list[str]:
    """테이블 이름에 해당하는 parquet 파일들 (한 파일이든 여러 조각이든)."""
    pat = re.compile(rf"(^|/){table}(\.parquet|[-_/].*\.parquet)$")
    return [f for f in list_repo_files(REPO, repo_type="dataset")
            if pat.search(f) and not f.split("/")[-1].startswith("all_")]


def download(table: str) -> str:
    files = files_of(table)
    if not files:
        sys.exit(f"[{table}] 파일을 못 찾음. list 결과를 보고 files_of()를 고칠 것.")
    snapshot_download(REPO, repo_type="dataset", local_dir=DATA, allow_patterns=files)
    return str(DATA / "**" / f"*{table}*.parquet") if len(files) > 1 else str(DATA / files[0])


# ---- Haque et al. 3장의 테스트 파일 판별 규칙 ----
NAME = re.compile(r"(?:^|[\\/])(?:tests?|testing|cypress)(?:[\\/]|$)", re.I)
TOKEN = re.compile(r"(?:^|[\\/_.-])(?:test|spec)(?:[\\/_.-]|$)", re.I)
SUFFIX = re.compile(r"(?:Test|Spec)(?:$|\.)")          # 대소문자 구분
NON_CODE = (".csv", ".doc", ".json", ".md", ".mk", ".rtf", ".txt", ".yaml", ".yml")


def is_test_file(path) -> bool:
    if not isinstance(path, str) or path.lower().endswith(NON_CODE):
        return False
    return bool(NAME.search(path) or TOKEN.search(path) or SUFFIX.search(path))


def cmd_list():
    for f in sorted(list_repo_files(REPO, repo_type="dataset")):
        print(f)


def cmd_inspect():
    for t in TABLES:
        glob = download(t)
        first = sorted(DATA.glob(f"**/*{t}*.parquet"))[0]
        pf = pq.ParquetFile(first)
        rows = duckdb.sql(f"SELECT count(*) FROM '{glob}'").fetchall()[0][0]
        print(f"\n=== {t}: {rows:,} rows ===")
        print(pf.schema_arrow)
        head = pf.read_row_group(0).slice(0, 3).to_pandas()   # 앞 3행만
        if "patch" in head:
            head["patch"] = head["patch"].str.slice(0, 80)
        print(head.T.to_string(max_colwidth=60))


def cmd_rate():
    pr_glob, det_glob = download("pull_request"), download("pr_commit_details")
    con = duckdb.connect()
    # WSL 기본 메모리(윈도우의 약 절반)를 고려해 4GB로 제한, 넘치면 디스크에 임시 저장
    con.sql("SET memory_limit = '4GB'")
    con.sql("SET temp_directory = 'duckdb_tmp'")

    # 테스트 파일을 '추가 또는 수정'한 PR (merge 커밋 제외) — Haque 3장 기준.
    # is_test_file()과 같은 규칙을 DuckDB 내장 정규식으로 처리 (훨씬 빠름)
    non_code = ", ".join(f"'{e}'" for e in NON_CODE)
    con.sql(f"""
      CREATE TABLE test_pr AS
      SELECT DISTINCT pr_id FROM read_parquet('{det_glob}')   -- 필요한 컬럼만 자동으로 읽음 (patch는 안 읽음)
      WHERE status IN ('added', 'modified')
        AND NOT lower(coalesce(message, '')) LIKE 'merge%'
        AND filename IS NOT NULL
        AND NOT list_contains([{non_code}], regexp_extract(lower(filename), '(\\.[^./]+)$', 1))
        AND (regexp_matches(filename, '{NAME.pattern}', 'i')
             OR regexp_matches(filename, '{TOKEN.pattern}', 'i')
             OR regexp_matches(filename, '{SUFFIX.pattern}'))
    """)
    df = con.sql(f"""
      SELECT p.agent, substr(p.created_at, 1, 7) AS month,   -- created_at은 문자열 'YYYY-MM-DD...'
             p.id IN (SELECT pr_id FROM test_pr) AS has_test
      FROM '{pr_glob}' p
    """).df()

    table = (df.groupby(["agent", "month"])["has_test"]
               .agg(PR="size", T="mean")
               .assign(T=lambda d: (d["T"] * 100).round(0)))
    print(table.unstack("month").to_string())
    print("\n전체 테스트 포함률(%)\n",
          df.groupby("month")["has_test"].mean().mul(100).round(0).to_string())

    Path("out").mkdir(exist_ok=True)
    df.to_csv("out/pr_has_test.csv", index=False)

    # 보기용 표 (엑셀에서 한글이 안 깨지게 utf-8-sig): 행 = 월, 열 = 에이전트 + 전체
    g = df.groupby(["month", "agent"])["has_test"]
    total = df.groupby("month")["has_test"]
    rate = g.mean().mul(100).round(0).unstack("agent")
    rate["전체"] = total.mean().mul(100).round(0)
    count = g.size().unstack("agent").astype("Int64")
    count["전체"] = total.size()
    rate.to_csv("out/test_inclusion_rate_by_month.csv", encoding="utf-8-sig")
    count.to_csv("out/pr_count_by_month.csv", encoding="utf-8-sig")
    print("\n저장: out/pr_has_test.csv (PR별), out/test_inclusion_rate_by_month.csv (포함률 %), "
          "out/pr_count_by_month.csv (PR 수)")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    {"list": cmd_list, "inspect": cmd_inspect, "rate": cmd_rate}[cmd]()
