[English](README.md) | **한국어**

# aidev-pilot 

**AI 코딩 에이전트 PR의 테스트 근거는 실제로 버그를 막는가?**

자율 코딩 에이전트(Claude Code, OpenAI Codex, Devin, GitHub Copilot, Cursor)가 작성한 PR을 대상으로 한 개인 연구 프로젝트. 공개 데이터셋 [AIDev](https://huggingface.co/datasets/hao-li/AIDev-7.6M)를 사용한다.

---

## 왜 하는가

코딩 에이전트는 이제 테스트까지 포함해 PR을 올린다. "테스트가 딸린" PR은 리뷰하고 머지하기에 더 안전해 보인다. 하지만 테스트가 **있다**는 것과, 변경이 맞다는 **근거**가 있다는 것은 다르다.

- 테스트가 아무것도 확인하지 않을 수 있다 (코드를 실행만 함)
- 변경과 관계없는 것을 확인할 수 있다
- 바로 그 바뀐 코드를 mock으로 바꿔버릴 수 있다
- 기대값을 구현에서 그대로 복사해서, 절대 실패할 수 없을 수 있다

이 프로젝트는 에이전트 PR의 테스트가 함께 올라온 변경을 실제로 검증하는지, 그리고 테스트 근거가 강할수록 머지 후 버그가 적은지를 본다.

## 핵심 질문

> 테스트 근거가 강한 에이전트 PR일수록 머지 후 버그를 덜 만드는가?

"테스트 근거"는 단계로 나눈다. diff만 읽어서 알 수 있는 것부터 테스트를 돌려야 알 수 있는 것까지.

| 단계 | 뜻 | 측정 방법 |
|---|---|---|
| 0 | PR이 테스트 파일을 바꾸지 않음 | PR diff의 파일 경로 규칙 |
| 1 | 테스트는 있지만 확인이 약함 (assertion 없음, 존재만 확인, mock 호출만 확인, 스냅샷만) | 테스트 diff에 오라클 분류기 적용 |
| 2 | 테스트에 강한 확인이 있음 (값 비교, 에러 확인, 포함 여부, 타입 확인) | 테스트 diff에 오라클 분류기 적용 |
| 3 | 테스트가 바뀐 코드를 실제로 실행하고 검증함 | diff 커버리지(실행됐나)와 뮤테이션 분석(버그가 있으면 실패하나) |

0~2단계는 데이터셋 전체에 정적으로 측정할 수 있다. 3단계는 프로젝트마다 빌드하고 실행해야 한다. 머지 후 결함은 SZZ로 찾는다 (버그를 고친 커밋에서 거꾸로 추적해 그 버그를 만든 커밋을 찾는 방법).

## 방법

단계별로 진행한다. 각 단계는 발표된 측정을 재현하거나 확장하고, 무엇이 왜 바뀌었는지 기록한다.

1. **테스트 포함률 재현** (Haque et al., MSR 2026). 에이전트별·월별 0단계 대 1~2단계.
2. **오라클 강도 분류 재현** (All Smoke, Banik et al., 2026). 저자 분류기를 그대로 옮겨 저자 라벨을 재현하는지 확인한 뒤(패치 86,156개에서 100% 일치), 최신 AIDev 스냅샷에 적용.
3. **측정이 깨지는 곳 보정**
   - `tests/` 아래에 있지만 테스트가 아닌 파일(트랜스파일러가 만든 결과물, 픽스처, 헬퍼)을 거르는 필터
   - 분류 규칙 v2: 범주(W1~W5 약함, S1~S3 강함)는 그대로 두고, assertion 패턴을 더 많은 언어·프레임워크로 확장(jest-dom/Playwright, RSpec, NUnit/xUnit/FluentAssertions, AssertJ, PHPUnit, Rust, Go testify, RuleTester형 선언적 테스트 등)하고 오탐 하나를 수정
4. **수동 검토로 분류기 검증.** 층화 표본 70개씩 두 번: 하나는 v2를 만들 때 사용, 다른 하나는 따로 떼어 둔 평가용
5. **2단계와 3단계 연결.** diff 커버리지가 이미 측정된 에이전트 PR(SageSELab 재현 패키지, Dipongkor et al., 2026)에 규칙 v2를 적용하고, 강해 보이는 테스트가 바뀐 코드를 실행하지 않는 사례를 직접 확인

## 지금까지의 결과

모두 예비 결과다. 자세한 내용과 한계는 `notes/` 참고.

- **측정 방법이 결과를 바꾼다.** 같은 데이터에서 테스트가 아닌 파일과 누락된 assertion 패턴을 보정하자, 에이전트가 새로 추가한 테스트 파일 중 강한 확인이 있는 비율이 56.8%(원래 규칙)에서 82.3%(규칙 v2)로 바뀌었고, 에이전트 간 차이는 37~69%에서 75~84%로 좁아졌다.
- **규칙 v2를 따로 떼어 둔 표본(70개)으로 평가**: 수동 판정과 전체 81% 일치. "강함" 판정은 믿을 만하고(25/25), "약함" 판정은 여전히 부풀려져 있다(14/25 일치). 따라서 보고된 강함 비율은 하한으로 봐야 한다.
- **assertion 강도 대 diff 커버리지** (Python 에이전트 PR, 저장소 30곳): 강한 확인이 있는 PR의 테스트는 약한 확인만 있는 PR보다 바뀐 줄의 커버리지를 더 자주 올렸다(62.5% 대 26.5%, 저장소 17곳 중 14곳에서 같은 방향). 하지만 강한 PR의 27%는 PR의 테스트가 바뀐 줄의 커버리지를 전혀 올리지 못했다. 그중 10개를 직접 보니, 측정 실패와 함께 진짜 공백(바뀐 코드를 mock으로 우회, 두 곳을 고치고 한 곳만 테스트, 설정값만 확인)이 섞여 있었다.
- **의미**: assertion 형태(1~2단계)는 유용하지만 불완전한 신호다. 강해 보이지만 변경을 검증하지 않는 테스트가 있고, 이는 테스트 코드만 봐서는 드러나지 않는다. 그래서 3단계 측정과 머지 후 결함과의 연결이 필요하다.

## 저장소 구조

```
src/aidev_pilot/
  aidev_step1.py           # 테스트 포함률 (Haque et al. 재현)
  aidev_step2.py           # 오라클 분류: verify / build / rq1 (All Smoke 재현, 필터, 규칙 v2)
  aidev_step3.py           # 에이전트별 월별 추이
  aidev_plot.py            # 그림: 새 테스트 파일 중 강함 비율, 월별
  aidev_step4.py           # 수동 검증: sample / score
  aidev_step5_coverage.py  # 규칙 v2 × diff 커버리지 (SageSELab 데이터)
  dump_full.py             # 보조: 수동 검토용 전체 diff 출력
out/
  haque/      # 1단계 결과
  v0/         # All Smoke 원래 규칙
  v1/         # + 테스트가 아닌 파일 필터
  v2/         # + 규칙 v2
  review/     # v2를 만들 때 쓴 수동 확인 (70개)
  review2/    # v2 평가용 수동 검증 (70개)
  coverage/   # 규칙 v2 × diff 커버리지 (out/coverage/README.md 참고)
notes/        # 날짜별 연구 기록: 한 일, 결과, 한계
data/         # 원본 데이터 (커밋하지 않음)
```

원본 데이터와 큰 중간 파일(`data/`, `*.parquet`)은 커밋하지 않는다.

## 데이터

| 출처 | 용도 |
|---|---|
| [AIDev](https://huggingface.co/datasets/hao-li/AIDev-7.6M) (`hao-li/AIDev-7.6M`, v5 고정본) | 에이전트 PR과 파일별 패치. AIDev-pop(스타 100개 이상 저장소), PR 생성 2024-12 ~ 2026-03 |
| All Smoke 재현 패키지 ([doi:10.6084/m9.figshare.32032107](https://doi.org/10.6084/m9.figshare.32032107)) | 저자가 분류한 패치. 옮긴 분류기 검증에 사용 |
| [SageSELab/Agentic-Pull-Request-Test-Coverage](https://github.com/SageSELab/Agentic-Pull-Request-Test-Coverage) ([doi:10.5281/zenodo.21419686](https://doi.org/10.5281/zenodo.21419686)) | Python 에이전트 PR의 diff 커버리지 |

## 실행

[uv](https://docs.astral.sh/uv/) 필요. 2단계 `build`는 약 12GB의 패치를 DuckDB로 흘려 처리하므로 RAM 24GB를 권장.

```bash
uv sync

# 1단계: 테스트 포함률
uv run src/aidev_pilot/aidev_step1.py inspect
uv run src/aidev_pilot/aidev_step1.py rate

# 2단계: 오라클 분류
uv run src/aidev_pilot/aidev_step2.py verify data/allsmoke/cumulative_classified.parquet
uv run src/aidev_pilot/aidev_step2.py build
uv run src/aidev_pilot/aidev_step2.py rq1 data/allsmoke/cumulative_classified.parquet

# 3단계: 추이와 그림
uv run src/aidev_pilot/aidev_step3.py --v2
uv run src/aidev_pilot/aidev_plot.py

# 4단계: 수동 검증
uv run src/aidev_pilot/aidev_step4.py sample
uv run src/aidev_pilot/aidev_step4.py score

# 5단계: 규칙 v2 × diff 커버리지
git clone --depth=1 https://github.com/SageSELab/Agentic-Pull-Request-Test-Coverage data/sage
uv run src/aidev_pilot/aidev_step5_coverage.py data/sage/python-pr-analysis
```

## 한계

- 오라클 분류기는 diff 텍스트만 읽는다. 테스트가 실행되는지, 바뀐 코드에 닿는지, 기대값이 맞는지는 알 수 없다.
- 수정된 테스트 파일은 추가된 줄만 분류하므로 원래 있던 assertion은 보지 못한다. 그래서 에이전트 비교는 새로 추가된 테스트 파일 기준으로 한다.
- 수동 검증 표본이 작다(각 70개). 검토는 LLM 1차 판정 후 연구자가 검토하는 방식으로 했다.
- 커버리지 분석은 제3자가 측정한 값을 쓰며, Python 저장소 31곳만 포함하고 소수 저장소와 Codex·Devin PR에 치우쳐 있다. 커버리지는 실행을 보여줄 뿐 검증을 보여주지 않는다.
- 결과는 관련성이지 인과가 아니다.

## 참고문헌

- Haque et al. *An Empirical Study of Tests in Agentic Pull Requests.* MSR 2026 Mining Challenge. [arXiv:2601.03556](https://arxiv.org/abs/2601.03556)
- Banik, Chowdhury, Shamim. *All Smoke, No Alarm: Oracle Signals in Agent-Authored Test Code.* 2026. [arXiv:2606.18168](https://arxiv.org/abs/2606.18168)
- Dipongkor, Baral, Lam, Moran. *Test Coverage Analysis of Agentic Pull Requests.* 2026. [arXiv:2607.18057](https://arxiv.org/abs/2607.18057)
- Li et al. AIDev dataset of agent-authored pull requests. [hao-li/AIDev](https://huggingface.co/datasets/hao-li/AIDev)
