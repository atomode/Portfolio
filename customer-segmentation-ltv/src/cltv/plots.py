"""Static matplotlib charts for the README and notebook.

Colours follow a validated categorical palette (fixed order: blue, orange,
aqua, yellow), so each segment keeps one colour in every chart. Scatter plots
show one segment per panel instead of four overlapping hues.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]
INK = "#191919"
INK_2 = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
MUTED = "#cfcfcf"
DIVERGING = LinearSegmentedColormap.from_list("bluegrayred", ["#1757ac", "#efefef", "#c62f30"])

plt.rcParams.update({
    "figure.dpi": 110, "savefig.dpi": 160, "savefig.bbox": "tight",
    "font.size": 10, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.titlelocation": "left", "axes.titlecolor": INK,
    "axes.edgecolor": AXIS, "axes.labelcolor": INK_2, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.8,
    "xtick.color": INK_2, "ytick.color": INK_2, "text.color": INK,
    "axes.spines.top": False, "axes.spines.right": False,
    "legend.frameon": False,
})


def _save(fig, out: Path | None):
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out)
    return fig


def segment_colors(names) -> dict[str, str]:
    return {n: SERIES[i % len(SERIES)] for i, n in enumerate(names)}


def k_selection(sweep: pd.DataFrame, chosen_k: int, out=None):
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.2))
    for ax, col, title in [
        (axes[0], "inertia", "Within-cluster inertia (elbow)"),
        (axes[1], "silhouette", "Silhouette score (higher = better separated)"),
    ]:
        ax.plot(sweep["k"], sweep[col], color=SERIES[0], lw=2, marker="o", ms=6)
        row = sweep[sweep["k"] == chosen_k].iloc[0]
        ax.scatter([chosen_k], [row[col]], s=90, color=SERIES[1], zorder=3,
                   edgecolor="white", linewidth=2)
        ax.annotate(f"k={chosen_k} (chosen)", (chosen_k, row[col]), xytext=(8, 8),
                    textcoords="offset points", color=INK_2, fontsize=9)
        ax.set_title(title)
        ax.set_xlabel("number of clusters k")
    fig.tight_layout()
    return _save(fig, out)


def segment_heatmap(prof: pd.DataFrame, df: pd.DataFrame, cols: list[str], labels: dict[str, str], out=None):
    """Rows = features, columns = segments; text = segment mean.

    Colour = (segment mean - customer-base mean) / customer-level std, so a
    feature that barely differs between segments stays grey.
    """
    means = prof[cols]
    z = (means - df[cols].mean()) / df[cols].std(ddof=0).replace(0, 1)
    fig, ax = plt.subplots(figsize=(8.5, 0.42 * len(cols) + 1.4))
    ax.imshow(z.T.values, cmap=DIVERGING, vmin=-1.2, vmax=1.2, aspect="auto")
    ax.set_xticks(range(len(prof.index)), [n.replace(" ", "\n", 1) for n in prof.index])
    ax.set_yticks(range(len(cols)), [labels.get(c, c) for c in cols])
    ax.tick_params(length=0)
    ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    for i, c in enumerate(cols):
        for j, seg in enumerate(prof.index):
            v = means.loc[seg, c]
            txt = _fmt(c, v)
            ax.text(j, i, txt, ha="center", va="center", fontsize=8.5,
                    color="white" if abs(z.loc[seg, c]) > 0.8 else INK)
    ax.set_title("Segment profiles\ncell = segment mean; red = above, blue = below the customer average", linespacing=1.4)
    fig.tight_layout()
    return _save(fig, out)


def _fmt(col: str, v: float) -> str:
    if col in {"Income"}:
        return f"${v / 1000:.0f}k"
    if col in {"TotalSpend", "AvgBasket"}:
        return f"${v:,.0f}"
    if col.endswith("Share") or col in {"Response", "LivesWithPartner"}:
        return f"{v:.0%}"
    return f"{v:.1f}"


def segment_value(prof: pd.DataFrame, out=None):
    """Customer share vs revenue share per segment (same % scale, one axis)."""
    fig, ax = plt.subplots(figsize=(8, 3.4))
    y = np.arange(len(prof))
    h = 0.36
    ax.barh(y - h / 2 - 0.01, prof["CustomerShare"], height=h, color=MUTED, label="share of customers")
    ax.barh(y + h / 2 + 0.01, prof["RevenueShare"], height=h, color=SERIES[0], label="share of 2-yr revenue")
    for yi, (c, r) in enumerate(zip(prof["CustomerShare"], prof["RevenueShare"])):
        ax.text(c + 0.006, yi - h / 2, f"{c:.0%}", va="center", fontsize=8.5, color=INK_2)
        ax.text(r + 0.006, yi + h / 2, f"{r:.0%}", va="center", fontsize=8.5, color=INK)
    ax.set_yticks(y, prof.index)
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.set_xlim(0, max(prof["RevenueShare"].max(), prof["CustomerShare"].max()) * 1.15)
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower right")
    ax.set_title("Share of customers vs share of revenue, by segment")
    fig.tight_layout()
    return _save(fig, out)


def segment_scatter(df: pd.DataFrame, segment: pd.Series, order: list[str], out=None):
    """Income vs 2-yr spend, small multiples: each panel highlights one segment."""
    colors = segment_colors(order)
    fig, axes = plt.subplots(1, len(order), figsize=(3.0 * len(order), 3.2), sharex=True, sharey=True)
    for ax, name in zip(np.atleast_1d(axes), order):
        mask = segment == name
        ax.scatter(df.loc[~mask, "Income"] / 1000, df.loc[~mask, "TotalSpend"], s=8, color=MUTED, linewidth=0)
        ax.scatter(df.loc[mask, "Income"] / 1000, df.loc[mask, "TotalSpend"], s=10, color=colors[name],
                   linewidth=0, alpha=0.85)
        ax.set_title(f"{name}\n(n={mask.sum():,})", fontsize=9.5)
        ax.set_xlabel("income ($k)")
    np.atleast_1d(axes)[0].set_ylabel("2-year spend ($)")
    fig.suptitle("Income vs 2-year spend, one segment highlighted per panel", x=0.01, ha="left",
                 fontweight="bold", fontsize=11)
    fig.tight_layout()
    return _save(fig, out)


def pred_vs_actual(y_true, y_pred, r2: float, mae: float, out=None):
    fig, ax = plt.subplots(figsize=(4.6, 4.2))
    lim = max(np.max(y_true), np.max(y_pred)) * 1.03
    ax.plot([0, lim], [0, lim], color=AXIS, lw=1.5, ls="--")
    ax.text(lim * 0.70, lim * 0.62, "perfect\nprediction", color=INK_2, fontsize=8.5)
    ax.scatter(y_true, y_pred, s=12, color=SERIES[0], alpha=0.6, linewidth=0)
    ax.set_xlim(0, lim); ax.set_ylim(0, lim)
    ax.set_xlabel("actual 2-year spend ($)")
    ax.set_ylabel("predicted ($)")
    ax.set_title(f"Hold-out set: R² {r2:.2f}, MAE ${mae:,.0f}")
    fig.tight_layout()
    return _save(fig, out)


def gains(curve: pd.DataFrame, out=None):
    fig, ax = plt.subplots(figsize=(5.4, 4.0))
    ax.plot(curve["customer_frac"], curve["oracle"], color=INK_2, lw=1.5, ls=":", label="perfect ranking")
    ax.plot(curve["customer_frac"], curve["model"], color=SERIES[0], lw=2, label="random forest")
    ax.plot(curve["customer_frac"], curve["random"], color=AXIS, lw=1.5, ls="--", label="random order")
    i20 = (curve["customer_frac"] - 0.2).abs().idxmin()
    m20, o20 = curve.loc[i20, "model"], curve.loc[i20, "oracle"]
    ax.axvline(0.2, color=GRID, lw=1)
    ax.scatter([0.2], [m20], s=60, color=SERIES[0], edgecolor="white", linewidth=2, zorder=3)
    ax.annotate(f"top 20% by prediction\nholds {m20:.0%} of value\n(perfect ranking: {o20:.0%})",
                (0.2, m20), xytext=(14, -48), textcoords="offset points", fontsize=8.5, color=INK)
    ax.legend(loc="lower right", fontsize=8.5)
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    ax.set_xlim(0, 1); ax.set_ylim(0, 1.02)
    ax.set_xlabel("customers, ranked by predicted value")
    ax.set_ylabel("share of actual 2-year value captured")
    ax.set_title("Cumulative gains, hold-out set")
    fig.tight_layout()
    return _save(fig, out)


def importance_bars(imp: pd.Series, labels: dict[str, str], out=None):
    imp = imp.sort_values()
    fig, ax = plt.subplots(figsize=(6, 0.32 * len(imp) + 1.0))
    ax.barh([labels.get(i, i) for i in imp.index], imp.values, color=SERIES[0], height=0.6)
    for y, v in enumerate(imp.values):
        ax.text(v + imp.max() * 0.01, y, f"{v:.2f}", va="center", fontsize=8.5, color=INK_2)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("drop in hold-out R² when the feature is shuffled")
    ax.set_title("What drives predicted value (permutation importance)")
    fig.tight_layout()
    return _save(fig, out)
