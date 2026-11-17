"""
AIDev 5단계: 오라클 강도(규칙 v2) x 실제 diff coverage (SageSELab 재현 패키지)

입력: SageSELab/Agentic-Pull-Request-Test-Coverage 의 python-pr-analysis/ 폴더
  git clone --depth=1 https://github.com/SageSELab/Agentic-Pull-Request-Test-Coverage data/sage
실행: uv run src/aidev_pilot/aidev_step5_coverage.py data/sage/python-pr-analysis
출력: out/coverage/test_files_oracle.csv, out/coverage/pr_stage_coverage.csv

대상: 코드와 테스트를 함께 바꾼 Python 에이전트 PR (code_plus_test, 1,134개 중 커버리지 측정 966개)
PR 단위 근거 단계: PR의 테스트 파일 중 하나라도 강함 → 2, 테스트는 있으나 모두 약함 → 1
diff_coverage_after  = PR이 추가한 코드 줄 중 PR 머지 시점 테스트가 실행한 비율
diff_coverage_before = PR의 테스트 변경을 되돌리고 잰 같은 값 → delta = PR 테스트가 기여한 커버리지
"""
import re, sys, os
from pathlib import Path
import pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
import aidev_step2 as s2

SAGE = Path(sys.argv[1])
cov = pd.read_csv(SAGE / "code_plus_test_pr_diff_coverage.csv")

def files_of(diff):
    for chunk in re.split(r'(?m)^diff --git ', diff)[1:]:
        m = re.match(r'a/(\S+) b/(\S+)', chunk)
        if not m: continue
        path = m.group(2)
        status = "added" if re.search(r'(?m)^new file mode', chunk) else ("removed" if re.search(r'(?m)^deleted file mode', chunk) else "modified")
        i = chunk.find("\n@@")
        yield path, status, chunk[i+1:] if i >= 0 else ""

def is_test(p):
    return os.path.splitext(p)[1].lower() in s2.CODE_EXT and re.search(s2.TEST_RE, p.lower())

rows = []
for pid in cov["id"]:
    f = SAGE / "py-pr-patches" / f"{pid}.diff"
    if not f.exists(): continue
    for path, status, patch in files_of(f.read_text(errors="replace")):
        if not is_test(path) or status == "removed": continue
        o = s2.classify_v2(patch)
        drop = s2.is_generated(patch) or s2.no_test_structure_v2(patch, status, o) or o == "NA"
        rows.append(dict(id=pid, path=path, status=status, oracle_v2=o, drop=drop))
t = pd.DataFrame(rows)
OUT = Path("out/coverage"); OUT.mkdir(parents=True, exist_ok=True)
t.to_csv(OUT / "test_files_oracle.csv", index=False, encoding="utf-8-sig")
k = t[~t["drop"]]
pr = k.groupby("id").agg(n_test=("path", "size"),
                         any_strong=("oracle_v2", lambda s: s.str.startswith("S").any()),
                         any_new=("status", lambda s: (s == "added").any())).reset_index()
d = cov.merge(pr, on="id", how="left")
d["stage"] = d["any_strong"].map({True: "2 강함", False: "1 약함"}).fillna("테스트 파일 없음/제외")
d["delta"] = d["diff_coverage_after"] - d["diff_coverage_before"]
urls = pd.read_csv(SAGE / "python_pull_requests.csv", usecols=["id", "html_url"])
d = d.merge(urls, on="id", how="left")
d["repo"] = d["html_url"].str.extract(r"github.com/([^/]+/[^/]+)/")
d.to_csv(OUT / "pr_stage_coverage.csv", index=False, encoding="utf-8-sig")
x = d.dropna(subset=["diff_coverage_after", "delta"])
print("PR", len(cov), "커버리지 있음", len(x), "패치 있음", t["id"].nunique())
g = x.groupby("stage").agg(n=("id", "size"),
    after_mean=("diff_coverage_after", "mean"), after_median=("diff_coverage_after", "median"),
    delta_mean=("delta", "mean"),
    zero_after=("diff_coverage_after", lambda s: round(100 * (s == 0).mean(), 1)),
    improved=("delta", lambda s: round(100 * (s > 0).mean(), 1))).round(1)
print(g.to_string())
from scipy.stats import mannwhitneyu
a = x[x.stage == "2 강함"]; b = x[x.stage == "1 약함"]
for c in ["diff_coverage_after", "delta"]:
    print(c, mannwhitneyu(a[c], b[c]))
# 강한 assert인데 바뀐 줄을 하나도 안 지나간 PR
s0 = a[a["diff_coverage_after"] == 0]
print(f"\n강함인데 diff coverage 0%: {len(s0)}/{len(a)} = {100*len(s0)/len(a):.1f}%")
print(f"강함인데 PR 테스트가 커버리지를 못 올림(delta<=0): {(a.delta<=0).sum()}/{len(a)}")
print(x.groupby(["agent","stage"]).size().unstack(fill_value=0))

# ---- 저장소 치우침 보정: MontrealAI 한 곳이 측정 PR의 약 40%, "강함인데 0%"의 대부분
SKEW = "MontrealAI/AGI-Alpha-Agent-v0"
from scipy.stats import binomtest
y = x[x.stage != "테스트 파일 없음/제외"]
def summ(z, name):
    s_, w_ = z[z.stage == "2 강함"], z[z.stage == "1 약함"]
    f = lambda q: (f"n={len(q)}, 저장소 {q.repo.nunique()}, after 중앙 {q.diff_coverage_after.median():.1f}, "
                   f"0% {100*(q.diff_coverage_after==0).mean():.1f}%, delta>0 {100*(q.delta>0).mean():.1f}%, delta 평균 {q.delta.mean():.1f}")
    print(f"\n[{name}]\n  강함: {f(s_)}\n  약함: {f(w_)}")
    print("  after p=%.3f, delta p=%.3g" % (mannwhitneyu(s_.diff_coverage_after, w_.diff_coverage_after).pvalue,
                                          mannwhitneyu(s_.delta, w_.delta).pvalue))
summ(y[y.repo == SKEW], "MontrealAI만")
y2 = y[y.repo != SKEW]
summ(y2, "MontrealAI 제외")
# 저장소 안 비교: 강함·약함이 모두 있는 저장소에서 delta 평균 비교
both = y.groupby("repo").stage.nunique(); both = both[both == 2].index
w = y[y.repo.isin(both)].groupby(["repo", "stage"]).delta.mean().unstack()
gt, lt = int((w["2 강함"] > w["1 약함"]).sum()), int((w["2 강함"] < w["1 약함"]).sum())
print(f"\n저장소 안 비교 ({len(w)}곳): 강함 delta가 더 큼 {gt}, 더 작음 {lt}, 같음 {len(w)-gt-lt}, 부호검정 p={binomtest(gt, gt+lt).pvalue:.3f}")

# ---- 확인 대상: 강함인데 PR 테스트가 바뀐 코드를 더 덮지 못함 (이미 100%인 경우 제외)
ng = y2[(y2.stage == "2 강함") & (y2.delta <= 0) & (y2.diff_coverage_before < 100)]
ng.to_csv(OUT / "strong_nogain.csv", index=False, encoding="utf-8-sig")
print(f"\n강함인데 PR 테스트 기여 없음: {len(ng)}/{(y2.stage=='2 강함').sum()} "
      f"= {100*len(ng)/(y2.stage=='2 강함').sum():.1f}%  (그중 after<before {(ng.delta<0).sum()}개)")
ng.sample(10, random_state=2026)[["id", "agent", "repo", "title", "diff_coverage_before", "diff_coverage_after", "html_url"]] \
  .to_csv(OUT / "strong_nogain_pick10.csv", index=False, encoding="utf-8-sig")
