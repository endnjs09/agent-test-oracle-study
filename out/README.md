# out/ 결과 버전

| 폴더 | 규칙 | 날짜 |
|---|---|---|
| v0 | 저자(All Smoke) 규칙 그대로 | 2026-11-08 |
| v1 | v0 + 보정 필터 (자동 생성 파일, 테스트 구조 없는 새 파일 제외) | 2026-11-08 |
| v2 | v1 + 규칙 v2 (언어·프레임워크별 확인 형태 보강, require. 오탐 수정, 삭제만 있는 패치 제외) | 2026-11-09 |

- 최상위의 allsmoke_rq1_compare.csv 는 v0~v2 행이 모두 들어 있는 최신본
- cumulative_classified_v5.parquet 에는 oracle(저자 규칙)과 oracle_v2(규칙 v2) 열이 함께 있음