"""Exploratory data analysis: summary tables + figures written to reports/.

Run:  python -m churn.eda
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

from churn import style
from churn.data import ROOT, TARGET, load
from churn.features import add_features

REPORTS = ROOT / "reports"
FIGURES = REPORTS / "figures"


def churn_rate_by(df: pd.DataFrame, col: str) -> pd.DataFrame:
    g = df.groupby(col, observed=True)[TARGET].agg(customers="size", churn_rate="mean")
    return g.sort_values("churn_rate", ascending=False)


def _bar_rates(ax, table: pd.DataFrame, title: str, overall: float, order=None) -> None:
    t = table.loc[order] if order is not None else table
    ax.barh(t.index.astype(str), t["churn_rate"], color=style.ORANGE, height=0.6)
    ax.axvline(overall, color=style.TEXT_2, linestyle="--", linewidth=1)
    for y, (rate, n) in enumerate(zip(t["churn_rate"], t["customers"])):
        ax.text(rate + 0.01, y, f"{rate:.0%}  (n={n:,})", va="center", fontsize=8.5, color=style.TEXT)
    ax.set_xlim(0, max(0.75, t["churn_rate"].max() + 0.2))
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.invert_yaxis()
    ax.set_title(title)
    ax.grid(axis="y", visible=False)


def run(out_dir: Path = FIGURES) -> dict:
    style.apply()
    out_dir.mkdir(parents=True, exist_ok=True)
    df = add_features(load())
    overall = df[TARGET].mean()

    summary = {
        "rows": int(len(df)),
        "churn_rate": round(float(overall), 4),
        "blank_total_charges_fixed": 11,
        "by_contract": churn_rate_by(df, "Contract")["churn_rate"].round(3).to_dict(),
        "by_tenure_band": churn_rate_by(df, "tenure_band")["churn_rate"].round(3).to_dict(),
        "by_payment": churn_rate_by(df, "PaymentMethod")["churn_rate"].round(3).to_dict(),
        "by_internet": churn_rate_by(df, "InternetService")["churn_rate"].round(3).to_dict(),
        "by_n_protective_services": churn_rate_by(df, "n_protective_services")["churn_rate"]
        .sort_index()
        .round(3)
        .to_dict(),
        "fiber_no_support": churn_rate_by(df, "fiber_no_support")["churn_rate"].round(3).to_dict(),
        "new_and_month_to_month": churn_rate_by(df, "new_and_month_to_month")["churn_rate"]
        .round(3)
        .to_dict(),
    }

    # 1. Churn rate by the strongest categorical drivers (one figure, four panels).
    fig, axes = plt.subplots(2, 2, figsize=(11, 6.5))
    _bar_rates(axes[0, 0], churn_rate_by(df, "Contract"), "Contract type", overall)
    _bar_rates(
        axes[0, 1],
        churn_rate_by(df, "tenure_band"),
        "Tenure band",
        overall,
        order=["0-6m", "7-12m", "13-24m", "25-48m", "49m+"],
    )
    _bar_rates(axes[1, 0], churn_rate_by(df, "PaymentMethod"), "Payment method", overall)
    _bar_rates(axes[1, 1], churn_rate_by(df, "InternetService"), "Internet service", overall)
    fig.suptitle(
        f"Churn rate by customer attribute (dashed line = overall {overall:.1%}, n={len(df):,})",
        x=0.01,
        ha="left",
        fontweight="bold",
    )
    fig.tight_layout()
    fig.savefig(out_dir / "eda_churn_by_segment.png")
    plt.close(fig)

    # 2. Tenure and monthly charges distributions, split by outcome.
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.6))
    for ax, col, bins, label in [
        (axes[0], "tenure", range(0, 75, 3), "Tenure (months)"),
        (axes[1], "MonthlyCharges", 30, "Monthly charges ($)"),
    ]:
        for val, color, name in [(0, style.BLUE, "Stayed"), (1, style.ORANGE, "Churned")]:
            ax.hist(
                df.loc[df[TARGET] == val, col],
                bins=bins,
                density=True,
                histtype="step",
                linewidth=2,
                color=color,
                label=name,
            )
        ax.set_xlabel(label)
        ax.set_ylabel("Share of group (density)")
        ax.legend()
    axes[0].set_title("Churners are concentrated in the first months of tenure")
    axes[1].set_title("Churners skew toward higher monthly bills")
    fig.tight_layout()
    fig.savefig(out_dir / "eda_distributions.png")
    plt.close(fig)

    # 3. Engineered features: how churn moves with protective add-ons.
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.4))
    t = churn_rate_by(df, "n_protective_services").sort_index()
    axes[0].bar(t.index.astype(str), t["churn_rate"], color=style.ORANGE, width=0.6)
    for x, (r, n) in enumerate(zip(t["churn_rate"], t["customers"])):
        axes[0].text(x, r + 0.01, f"{r:.0%}\nn={n:,}", ha="center", fontsize=8.5)
    axes[0].set_ylim(0, 0.6)
    axes[0].set_xlabel("Protective add-ons held (security, backup, device, tech support)")
    axes[0].set_title("Engineered: churn falls as protective add-ons rise")
    axes[0].yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    axes[0].grid(axis="x", visible=False)

    seg = pd.Series(
        {
            "All customers": overall,
            "Fiber, no tech support": df.loc[df.fiber_no_support == 1, TARGET].mean(),
            "Tenure <= 12m on month-to-month": df.loc[df.new_and_month_to_month == 1, TARGET].mean(),
        }
    )
    counts = [len(df), int(df.fiber_no_support.sum()), int(df.new_and_month_to_month.sum())]
    axes[1].barh(seg.index, seg.values, color=[style.GRAY, style.ORANGE, style.ORANGE], height=0.55)
    for y, (r, n) in enumerate(zip(seg.values, counts)):
        axes[1].text(r + 0.01, y, f"{r:.0%}  (n={n:,})", va="center", fontsize=8.5)
    axes[1].set_xlim(0, 0.75)
    axes[1].invert_yaxis()
    axes[1].xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    axes[1].set_title("Engineered interaction flags isolate high-risk groups")
    axes[1].grid(axis="y", visible=False)
    fig.tight_layout()
    fig.savefig(out_dir / "eda_engineered_features.png")
    plt.close(fig)

    (REPORTS / "eda_summary.json").write_text(json.dumps(summary, indent=2, default=str))
    return summary


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, default=str))
