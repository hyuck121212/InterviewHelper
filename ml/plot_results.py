"""ml/results/*.json 으로 README 그림을 만든다."""

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.font_manager import FontProperties, fontManager

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from interview_server.emotion.labels import EMOTIONS, EMOTIONS_KO  # noqa: E402

RES, OUT = ROOT / "ml/results", ROOT / "docs/images"
for w in ("regular", "bold"):
    fontManager.addfont(str(ROOT / f"app/src/main/res/font/notosanskr_{w}.ttf"))
FONT = FontProperties(fname=str(ROOT / "app/src/main/res/font/notosanskr_regular.ttf")).get_name()
INK, MUTED, GRID, BASE = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
plt.rcParams.update({"font.family": FONT, "text.color": INK, "axes.edgecolor": BASE, "xtick.color": MUTED, "ytick.color": INK})


def comparison() -> None:
    rows = [
        ("원본 CNN-LSTM", "original_actor_split.json"),
        ("개선 CNN-LSTM", "cnn_lstm_cv.json"),
        ("WavLM + 분류기", "wavlm_cv.json"),
    ]
    data = [(n, json.loads((RES / f).read_text(encoding="utf-8"))) for n, f in rows]
    common = {f["fold"] for f in data[0][1]["folds"]}  # 원본 모델은 일부 fold만 평가했으므로 같은 fold끼리 비교
    fig, ax = plt.subplots(figsize=(8, 2.9), dpi=160)
    for i, (_, d) in enumerate(data):
        folds = [f["accuracy"] * 100 for f in d["folds"] if f["fold"] in common]
        v = float(np.mean(folds))
        ax.barh(i, v, height=0.5, color="#257de0" if i == len(data) - 1 else "#9dc8f7")
        ax.scatter(folds, [i] * len(folds), s=14, color=INK, zorder=3, linewidths=0.8, edgecolors="white")
        ax.text(max(folds + [v]) + 1.5, i, f"{v:.1f}%", va="center", fontsize=12, color=INK)
    ax.axvline(12.5, color=MUTED, lw=1, ls=(0, (3, 3)))
    ax.text(13.2, -0.62, "무작위 12.5%", fontsize=8.5, color=MUTED, va="center")
    ax.set_yticks(range(len(data)), [n for n, _ in data], fontsize=11)
    ax.set_ylim(len(data) - 0.5, -0.85)
    ax.set_xlim(0, 100)
    ax.set_xticks(range(0, 101, 20), [f"{t}%" for t in range(0, 101, 20)], fontsize=9)
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    ax.spines[["top", "right", "bottom"]].set_visible(False)
    ax.set_title(f"처음 듣는 배우 {4 * len(common)}명의 8감정 분류 정확도 (점: fold별 결과)", loc="left", fontsize=12, pad=12)
    fig.tight_layout()
    fig.savefig(OUT / "model_comparison.png")


def confusion() -> None:
    d = json.loads((RES / "wavlm_cv.json").read_text(encoding="utf-8"))
    m = np.array(d["confusion_matrix"], float)
    m = m / m.sum(1, keepdims=True) * 100
    names = [EMOTIONS_KO[e] for e in EMOTIONS]
    cmap = LinearSegmentedColormap.from_list("blue", ["#ffffff", "#cce3fd", "#84b9f3", "#338ced", "#1757ac"])
    fig, ax = plt.subplots(figsize=(6.4, 5.8), dpi=160)
    ax.imshow(m, cmap=cmap, vmin=0, vmax=100)
    for i in range(8):
        for j in range(8):
            if m[i, j] >= 0.5:
                ax.text(j, i, f"{m[i, j]:.0f}", ha="center", va="center", fontsize=10, color="white" if m[i, j] > 55 else INK)
    ax.set_xticks(range(8), names, fontsize=10)
    ax.set_yticks(range(8), names, fontsize=10)
    ax.set_xticks(np.arange(-0.5, 8), minor=True)
    ax.set_yticks(np.arange(-0.5, 8), minor=True)
    ax.grid(which="minor", color="white", lw=2)
    ax.tick_params(which="both", length=0)
    ax.spines[:].set_visible(False)
    ax.set_xlabel("모델 예측", color=MUTED)
    ax.set_ylabel("실제 감정", color=MUTED)
    ax.set_title("WavLM 모델의 감정별 예측 비율 (행 기준 %)", loc="left", fontsize=12, pad=12)
    fig.tight_layout()
    fig.savefig(OUT / "confusion_matrix.png")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    comparison()
    confusion()
