**English** | [한국어](README.ko.md)

# aidev-pilot

**Does the test evidence in AI coding-agent pull requests actually prevent bugs?**

A personal research project on pull requests (PRs) written by autonomous coding agents (Claude Code, OpenAI Codex, Devin, GitHub Copilot, Cursor), based on the public [AIDev](https://huggingface.co/datasets/hao-li/AIDev-7.6M) dataset.

---

## Why

Coding agents now open PRs that include their own tests. A PR that "comes with tests" looks safer to review and merge. But having tests is not the same as having *evidence* that the change is correct:

- a test may contain no real check (it only runs the code),
- it may check something unrelated to the change,
- it may mock away the very code that was changed,
- or its expected values may be copied from the implementation, so it can never fail.

This project looks at whether the tests in agent PRs actually verify the changes they come with, and whether stronger test evidence goes along with fewer bugs after merge.

## Research question

> Do agent PRs with stronger test evidence introduce fewer bugs after merge?

"Test evidence" is graded in levels, from what can be read off the diff to what requires running the tests:

| Level | Meaning | How it is measured |
|---|---|---|
| 0 | The PR changes no test files | File-path rules on the PR diff |
| 1 | Tests are present, but their checks are weak (no assertion, existence-only, mock-call-only, snapshot-only) | Oracle classifier on the test diff |
| 2 | Tests contain strong checks (value comparison, error checks, containment, type checks) | Oracle classifier on the test diff |
| 3 | The tests actually exercise and verify the changed code | Diff coverage (executed?) and mutation analysis (would it fail on a bug?) |

Levels 0–2 can be measured statically on the whole dataset. Level 3 requires building and running each project. Post-merge defects are to be identified with SZZ (tracing bug-fixing commits back to the commits that introduced the bug).

## Approach

The work proceeds in steps. Each step reproduces or extends a published measurement and records what changed and why.

1. **Replicate test inclusion rates** (Haque et al., MSR 2026). Level 0 vs. 1–2 across agents and months.
2. **Replicate oracle-strength classification** (All Smoke, Banik et al., 2026). The authors' classifier is ported verbatim and verified to reproduce their labels (100% match on 86,156 patches), then applied to the latest AIDev snapshot.
3. **Correct the measurement where it breaks.**
   - Filters for files under `tests/` that are not tests (generated transpiler outputs, fixtures, helpers).
   - Classifier v2: the same categories (W1–W5 weak, S1–S3 strong) with assertion patterns extended to more languages and frameworks (jest-dom/Playwright, RSpec, NUnit/xUnit/FluentAssertions, AssertJ, PHPUnit, Rust, Go testify, RuleTester-style declarative tests, ...) and a false-positive fix.
4. **Validate the classifier by manual review.** Two stratified samples of 70 files each: one used to build v2, one held out to evaluate it.
5. **Link level 2 to level 3.** Apply classifier v2 to agent PRs for which diff coverage has already been measured (SageSELab replication package, Dipongkor et al., 2026), and inspect cases where strong-looking tests do not exercise the changed code.

## Findings so far

All numbers are preliminary. See `notes/` for details and limitations.

- **Measurement matters.** On the same data, correcting non-test files and missing assertion patterns moved the share of newly added agent test files with strong checks from 56.8% (original rules) to 82.3% (classifier v2), and narrowed the gap between agents from 37–69% to 75–84%.
- **Classifier v2 on a held-out sample (70 files):** 81% overall agreement with manual labels; "strong" labels are reliable (25/25), "weak" labels are still inflated (14/25 correct). Reported strong rates are therefore lower bounds.
- **Assertion strength vs. diff coverage** (Python agent PRs, 30 repositories): PRs whose tests contain strong checks raise the coverage of their own changed lines more often than PRs with only weak checks (62.5% vs. 26.5%; consistent within 14 of 17 repositories). Yet in 27% of strong PRs, the PR's tests add no coverage of the changed lines. Manual inspection of 10 such PRs found genuine gaps (changed code mocked away, only one of two fixed locations tested, only configuration flags asserted) alongside measurement failures.
- **Implication:** assertion form (levels 1–2) is a useful but incomplete signal. Some tests look strong but do not verify the change, and this is not visible from the test code alone. This motivates level 3 measurement and the link to post-merge defects.

## Repository layout

```
src/aidev_pilot/
  aidev_step1.py           # Test inclusion rate (Haque et al. replication)
  aidev_step2.py           # Oracle classification: verify / build / rq1 (All Smoke replication, filters, classifier v2)
  aidev_step3.py           # Monthly trends per agent
  aidev_plot.py            # Figure: share of strong new test files per month
  aidev_step4.py           # Manual validation: sample / score
  aidev_step5_coverage.py  # Classifier v2 x diff coverage (SageSELab data)
  dump_full.py             # Helper: dump full diffs for manual review
out/
  haque/      # Step 1 results
  v0/         # Original All Smoke rules
  v1/         # + non-test file filters
  v2/         # + classifier v2
  review/     # Manual check used to build v2 (70 files)
  review2/    # Held-out validation of v2 (70 files)
  coverage/   # Classifier v2 x diff coverage (see out/coverage/README.md)
notes/        # Dated research logs: what was done, results, limitations
data/         # Raw data (not committed)
```

Raw data and large intermediate files (`data/`, `*.parquet`) are not committed.

## Data

| Source | Use |
|---|---|
| [AIDev](https://huggingface.co/datasets/hao-li/AIDev-7.6M) (`hao-li/AIDev-7.6M`, frozen v5 snapshot) | Agent PRs and per-file patches; AIDev-pop subset (repositories with 100+ stars), PRs created 2024-12 to 2026-03 |
| All Smoke replication package ([doi:10.6084/m9.figshare.32032107](https://doi.org/10.6084/m9.figshare.32032107)) | Authors' classified patches, used to verify the ported classifier |
| [SageSELab/Agentic-Pull-Request-Test-Coverage](https://github.com/SageSELab/Agentic-Pull-Request-Test-Coverage) ([doi:10.5281/zenodo.21419686](https://doi.org/10.5281/zenodo.21419686)) | Diff coverage of Python agent PRs |

## Running

Requires [uv](https://docs.astral.sh/uv/). Step 2 `build` streams about 12 GB of patches through DuckDB; 24 GB of RAM is recommended.

```bash
uv sync

# Step 1: test inclusion rate
uv run src/aidev_pilot/aidev_step1.py inspect
uv run src/aidev_pilot/aidev_step1.py rate

# Step 2: oracle classification
uv run src/aidev_pilot/aidev_step2.py verify data/allsmoke/cumulative_classified.parquet
uv run src/aidev_pilot/aidev_step2.py build
uv run src/aidev_pilot/aidev_step2.py rq1 data/allsmoke/cumulative_classified.parquet

# Step 3: trends and figure
uv run src/aidev_pilot/aidev_step3.py --v2
uv run src/aidev_pilot/aidev_plot.py

# Step 4: manual validation
uv run src/aidev_pilot/aidev_step4.py sample
uv run src/aidev_pilot/aidev_step4.py score

# Step 5: classifier v2 x diff coverage
git clone --depth=1 https://github.com/SageSELab/Agentic-Pull-Request-Test-Coverage data/sage
uv run src/aidev_pilot/aidev_step5_coverage.py data/sage/python-pr-analysis
```

## Limitations

- The oracle classifier reads diff text only. It cannot tell whether a test runs, whether it reaches the changed code, or whether its expected values are correct.
- For modified test files only the added lines are classified, so assertions that already existed are not seen. Agent comparisons therefore use newly added test files.
- Manual validation samples are small (70 files each); reviews were done by an LLM first pass followed by researcher review.
- The coverage analysis relies on third-party measurements covering 31 Python repositories, dominated by a few repositories and by Codex/Devin PRs. Coverage shows execution, not verification.
- Results describe associations, not causes.

## References

- Haque et al. *An Empirical Study of Tests in Agentic Pull Requests.* MSR 2026 Mining Challenge. [arXiv:2601.03556](https://arxiv.org/abs/2601.03556)
- Banik, Chowdhury, Shamim. *All Smoke, No Alarm: Oracle Signals in Agent-Authored Test Code.* 2026. [arXiv:2606.18168](https://arxiv.org/abs/2606.18168)
- Dipongkor, Baral, Lam, Moran. *Test Coverage Analysis of Agentic Pull Requests.* 2026. [arXiv:2607.18057](https://arxiv.org/abs/2607.18057)
- Li et al. AIDev dataset of agent-authored pull requests. [hao-li/AIDev](https://huggingface.co/datasets/hao-li/AIDev)
