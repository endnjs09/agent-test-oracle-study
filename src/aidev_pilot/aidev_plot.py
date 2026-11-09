"""
새로 추가된 테스트 파일의 강함 비율, 월별 추이 그래프

입력: out/cumulative_classified_v5.parquet  (aidev_step2.py build 결과)
설치: uv add matplotlib
실행: uv run aidev_plot.py
출력: out/fig_newfile_strong_trend.png

왼쪽 = 저자(All Smoke) 규칙 그대로
가운데 = 보정: 자동 생성 파일과 테스트 구조가 없는 새 파일을 뺀 결과
오른쪽 = 보정 + 규칙 v2: 언어·프레임워크별 확인 형태를 보강한 규칙으로 다시 분류
         (aidev_step2.py의 새 build 결과가 필요)
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

SRC = Path("out/cumulative_classified_v5.parquet")
FIG = Path("out/fig_newfile_strong_trend.png")
MIN_N = 100                      # 새 테스트 파일이 이보다 적은 달은 점을 찍지 않음

# 에이전트 → (표시 이름, 색). 색은 고정 순서의 검증된 범주형 팔레트(라이트 모드)
SERIES = {
    "Claude_Code":  ("Claude Code", "#2a78d6"),
    "OpenAI_Codex": ("OpenAI Codex", "#eb6834"),
    "Copilot":      ("Copilot", "#1baf7a"),
    "Cursor":       ("Cursor", "#eda100"),
    "Devin":        ("Devin", "#e87ba4"),
}
SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"


def monthly(d):
    g = d.groupby(["month", "agent"])["strong"]
    rate = (100 * g.mean()).unstack("agent")
    n = g.size().unstack("agent")
    return rate.where(n >= MIN_N)


def main():
    d = pd.read_parquet(SRC, columns=["agent", "created_at", "status", "oracle",
                                      "is_generated", "no_test_structure", "oracle_v2", "no_test_structure_v2"])
    d = d[(d["status"] == "added") & d["agent"].isin(SERIES)].copy()
    d["month"] = pd.PeriodIndex(d["created_at"].str.slice(0, 7), freq="M").to_timestamp()
    d["strong"] = ~d["oracle"].str.startswith("W")

    v2 = d[~d["is_generated"] & ~d["no_test_structure_v2"] & (d["oracle_v2"] != "NA")].copy()
    v2["strong"] = v2["oracle_v2"].str.startswith("S")
    panels = [("저자 규칙 그대로", monthly(d)),
              ("보정: 테스트 아닌 파일 제외", monthly(d[~d["is_generated"] & ~d["no_test_structure"]])),
              ("보정 + 규칙 v2", monthly(v2))]

    plt.rcParams.update({"font.family": ["NanumGothic", "Noto Sans CJK KR", "Malgun Gothic", "DejaVu Sans"],
                         "axes.unicode_minus": False})
    fig, axes = plt.subplots(1, 3, figsize=(17, 4.8), sharey=True, facecolor=SURFACE)
    for ax, (title, rate) in zip(axes, panels):
        ax.set_facecolor(SURFACE)
        ends = []
        for agent, (label, color) in SERIES.items():
            if agent not in rate:
                continue
            s = rate[agent].dropna()
            if s.empty:
                continue
            ax.plot(s.index, s.values, color=color, lw=2, marker="o", ms=4.5,
                    markeredgecolor=SURFACE, markeredgewidth=1, label=label, zorder=3)
            ends.append([s.iloc[-1], s.index[-1], f"{label} {s.iloc[-1]:.0f}%"])
        # 끝점에 이름과 값 직접 표시 (색만으로 구분하지 않도록). 겹치지 않게 최소 5%p 간격으로 벌림
        ends.sort(key=lambda e: e[0])
        ys = [e[0] for e in ends]
        for i in range(1, len(ys)):
            ys[i] = max(ys[i], ys[i - 1] + 5)
        for (y, x, text), y_label in zip(ends, ys):
            ax.annotate(text, (x, y), xytext=(x, y_label), textcoords="data", va="center",
                        fontsize=8.5, color=INK2, annotation_clip=False,
                        xycoords="data")
            ax.texts[-1].set_position((x + pd.Timedelta(days=9), y_label))
        ax.set_title(title, loc="left", fontsize=11, color=INK, pad=8)
        ax.set_ylim(0, 100)
        ax.grid(axis="y", color=GRID, lw=0.8, zorder=0)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(GRID)
        ax.tick_params(colors=INK2, labelsize=8.5, length=0)
        ax.xaxis.set_major_locator(matplotlib.dates.MonthLocator(interval=2))
        ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%y-%m"))
        ax.margins(x=0.02)
    axes[0].set_ylabel("새 테스트 파일 중 강함 비율 (%)", color=INK2, fontsize=9.5)
    axes[0].legend(loc="lower left", frameon=False, fontsize=8.5, ncol=5, labelcolor=INK2,
                   bbox_to_anchor=(0, -0.22))
    fig.suptitle("에이전트가 새로 추가한 테스트 파일 중 검증이 강한 비율 (월별)",
                 x=0.01, ha="left", fontsize=12.5, color=INK)
    fig.text(0.01, -0.06, f"새 테스트 파일이 {MIN_N}개 미만인 달은 생략. 분류: All Smoke (Banik et al., 2026) 규칙, 보정과 규칙 v2는 본 분석에서 추가. 데이터: AIDev v5.",
             fontsize=8, color=INK2)
    fig.tight_layout(rect=(0, 0, 0.93, 0.97))
    FIG.parent.mkdir(exist_ok=True)
    fig.savefig(FIG, dpi=200, bbox_inches="tight", facecolor=SURFACE)
    print(f"저장: {FIG}")


if __name__ == "__main__":
    main()
