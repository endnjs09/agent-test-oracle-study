"""
표본의 diff 전체를 텍스트 파일로 뽑는다 (review.html은 120줄에서 잘리므로).

실행: uv run dump_full.py B01 B03 B05 B20
출력: out/review/full_diffs.txt
"""
import sys
from pathlib import Path

import duckdb
import pandas as pd

ids = sys.argv[1:] or ["B01", "B03", "B05", "B20"]
labels = pd.read_csv("out/review/labels.csv", encoding="utf-8-sig", dtype=str)
keys = labels[labels["id"].isin(ids)][["id", "html_url", "filename"]]

# html_url 끝의 PR 번호만으로는 pr_id를 알 수 없으므로, 파일 이름 + PR 링크로 pr_id를 찾는다
prs = [str(f) for f in sorted(Path("data").glob("**/pull_request*.parquet")) if not f.name.startswith("all_")]
con = duckdb.connect()
con.register("k", keys)
rows = con.sql(f"""
  WITH p AS (SELECT id AS pr_id, html_url FROM read_parquet({prs}))
  SELECT k.id, string_agg(t.patch, chr(10) ORDER BY t.src, t.rn) AS patch
  FROM k JOIN p USING (html_url)
         JOIN 'out/test_patches.parquet' t ON t.pr_id = p.pr_id AND t.filename = k.filename
  GROUP BY k.id ORDER BY k.id
""").fetchall()

out = Path("out/review/full_diffs.txt")
out.write_text("\n\n".join(f"===== {i}\n{p}" for i, p in rows), encoding="utf-8")
print(f"{len(rows)}개 저장: {out}")
