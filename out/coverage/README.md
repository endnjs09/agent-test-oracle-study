# out/coverage/ — 오라클 강도 × 실제 diff coverage

우리 규칙 v2로 판정한 "테스트가 강해 보이나"(근거 0~2단계)와, SageSELab이 테스트를 실제로 돌려 잰 "바뀐 코드를 실행했나"(3단계 근사)를 PR 단위로 나란히 놓은 결과.

- 스크립트: `src/aidev_pilot/aidev_step5_coverage.py`
- 커버리지 출처: SageSELab(Dipongkor et al.), *Test Coverage Analysis of Agentic Pull Requests* (arXiv:2607.18057, 2026) 재현 패키지
  `git clone --depth=1 https://github.com/SageSELab/Agentic-Pull-Request-Test-Coverage data/sage`
- 실행: `uv run src/aidev_pilot/aidev_step5_coverage.py data/sage/python-pr-analysis`
- 대상: 코드와 테스트를 함께 바꾼 Python 에이전트 PR 1,134개 (커버리지 측정된 것 960개), PR 생성 2024-12 ~ 2025-07

---

## 1. `test_files_oracle.csv` — 테스트 파일 하나당 한 줄

| 열 | 뜻 |
|---|---|
| `id` | PR id (AIDev `pull_request.id`와 같음) |
| `path` | 테스트 파일 경로 |
| `status` | `added` 새 파일 / `modified` 기존 파일 수정 |
| `oracle_v2` | 규칙 v2 판정. S1~S3 강함, W1~W5 약함, NA 추가된 줄 없음 |
| `drop` | `True`면 분석에서 제외 (자동 생성 파일, 테스트 구조 없는 새 파일, NA) |

예:
```
id,path,status,oracle_v2,drop
3240533897,tests/test_auto_client.py,modified,S3,False
```
→ PR 3240533897이 기존 테스트 파일을 수정했고, 추가된 줄에 강한 확인이 2종류 이상 있음(S3). 분석에 포함.

## 2. `pr_stage_coverage.csv` — PR 하나당 한 줄

| 열 | 뜻 |
|---|---|
| `agent`, `id`, `title` | 에이전트, PR id, 제목 |
| `reason`, `type`, `confidence` | SageSELab이 LLM으로 붙인 PR 종류(feat/fix 등)와 근거. 우리 분석에는 안 씀 |
| `diff_coverage_before` | PR의 **테스트 변경을 빼고** 돌렸을 때, PR이 추가한 코드 줄 중 실행된 비율(%) = 기존 테스트가 우연히 지나간 정도 |
| `diff_coverage_after` | PR의 **테스트까지 넣고** 돌렸을 때의 같은 비율(%) |
| `delta` | `after − before` = PR이 추가·수정한 테스트가 바뀐 코드를 더 덮은 정도(%p) |
| `n_test` | 분석에 쓴 테스트 파일 수 (`drop=False`인 것) |
| `any_strong` | 테스트 파일 중 하나라도 강함(S)인가 |
| `any_new` | 새로 만든 테스트 파일이 있나 |
| `stage` | 근거 단계: `2 강함` / `1 약함` / `테스트 파일 없음/제외` |

비어 있는 커버리지 값 = SageSELab이 빌드·실행에 실패해 측정하지 못한 PR.

예:
```
agent,id,...,diff_coverage_before,diff_coverage_after,n_test,any_strong,any_new,stage,delta
Claude_Code,3240533897,...,42.86,47.62,1.0,True,False,2 강함,4.76
Copilot,3124676438,...,0.0,100.0,1.0,True,True,2 강함,100.0
```
- 첫째 줄: 강한 assert가 있지만, PR의 테스트가 바뀐 코드를 4.76%p만 더 덮음. 최종적으로도 바뀐 코드의 절반 이상이 실행되지 않음 → **강해 보이지만 바뀐 코드는 거의 안 확인한** 사례
- 둘째 줄: 테스트를 빼면 0%, 넣으면 100% → PR의 테스트가 바뀐 코드를 **전부** 실행한 사례

끝의 `html_url`, `repo` 열은 SageSELab PR 목록에서 붙인 PR 링크와 저장소 이름.

## 2-1. 그 밖의 파일

| 파일 | 내용 |
|---|---|
| `strong_nogain.csv` | MontrealAI 제외, 강함인데 PR 테스트가 바뀐 코드를 더 덮지 못한 PR 137개 (이미 100%였던 경우 제외). 열은 `pr_stage_coverage.csv`와 같음 |
| `strong_nogain_pick10.csv` | 위 137개에서 seed 2026으로 무작위로 뽑은 10개 |
| `strong_nogain_pick10_review.csv` | 10개를 직접 열어본 판정: 진짜 미검증 / 측정 문제 / 판단 어려움 + 근거 메모 (LLM 판정, 연구자 검토) |

## 3. 읽는 순서

1. `stage`로 강함/약함을 나눈다 (정규식이 본 것)
2. `diff_coverage_after`, `delta`를 본다 (실제로 실행된 것)
3. 둘이 어긋나는 PR(강함인데 after·delta가 낮음)이 관심 대상

## 4. 주의

- **저장소 하나에 치우침**: `MontrealAI/AGI-Alpha-Agent-v0`가 측정된 PR의 약 40%(390개)를 차지하고, "강함인데 after 0%"인 PR 268개 중 251개가 이 저장소. 이 저장소를 빼면 강함 PR의 after 0%는 3.4%. 전체 집계는 반드시 저장소별로도 확인
- **에이전트 편중**: Codex·Devin이 대부분, Claude Code는 1개
- **커버리지 ≠ 확인**: 실행됐다는 뜻일 뿐, 틀리면 실패하는지는 모름 (뮤테이션 분석 필요)
- **측정 실패 가능성**: 프로젝트 전체 커버리지가 낮은 경우, API 키 등으로 테스트가 건너뛰어졌을 수 있음
- **before의 의미**: SageSELab 스크립트(`reverse-test-patch.py`)에서 추정한 것. 논문 본문으로 확인 필요
- **오라클 판정은 diff 기준**: 수정된 테스트 파일은 추가된 줄만 봄 (규칙 v2의 한계와 같음)
