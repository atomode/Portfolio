"""End-to-end run: clean -> segment -> LTV model -> metrics + charts.

    python -m cltv.pipeline            # writes reports/ (metrics.json, CSVs, figures)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from . import data, ltv, plots, segmentation

ROOT = Path(__file__).resolve().parents[2]

LABELS = {
    "Income": "Income", "Age": "Age", "Children": "Children at home",
    "EducationLevel": "Education (0=basic, 4=PhD)", "LivesWithPartner": "Lives with partner",
    "TotalSpend": "2-yr spend", "TotalPurchases": "Purchases (2 yrs)", "AvgBasket": "Avg basket",
    "Recency": "Days since last purchase", "WebShare": "Web share of purchases",
    "CatalogShare": "Catalog share of purchases", "DealShare": "Deal share of purchases",
    "WineShare": "Wine share of spend", "NumWebVisitsMonth": "Web visits / month",
    "CampaignsAccepted": "Campaigns accepted (of 5)", "Response": "Accepted last campaign",
    "Kidhome": "Young kids at home", "Teenhome": "Teens at home", "TenureDays": "Tenure (days)",
    "Complain": "Complained", "NumWebPurchases": "Web purchases", "NumCatalogPurchases": "Catalog purchases",
    "NumStorePurchases": "Store purchases", "NumDealsPurchases": "Deal purchases",
}
HEATMAP_COLS = [
    "Income", "Age", "Children", "TotalSpend", "TotalPurchases", "AvgBasket",
    "WebShare", "CatalogShare", "DealShare", "NumWebVisitsMonth", "CampaignsAccepted", "Recency",
]


def run(data_path: Path = data.DEFAULT_PATH, out_dir: Path = ROOT / "reports", make_plots: bool = True) -> dict:
    fig_dir = out_dir / "figures"
    out_dir.mkdir(parents=True, exist_ok=True)

    df, clean_log = data.clean(data.load_raw(data_path))

    # --- segmentation -------------------------------------------------------
    sweep = segmentation.k_sweep(df)
    _, seg = segmentation.fit(df)
    prof = segmentation.profile(df, seg)
    stab = segmentation.stability(df)
    prof.to_csv(out_dir / "segment_profiles.csv", float_format="%.4f")
    df.assign(Segment=seg)[["ID", "Segment", "TotalSpend"]].to_csv(out_dir / "customer_segments.csv", index=False)

    # --- LTV ----------------------------------------------------------------
    metrics, fitted = ltv.evaluate(df)
    metrics.to_csv(out_dir / "ltv_model_comparison.csv", index=False, float_format="%.4f")
    test = fitted["test"]
    head = fitted["profile"]
    imp = ltv.importance(head["model"], test, head["features"])
    curve = ltv.gains_curve(test[ltv.TARGET].values, head["pred"])

    def row(fs, m):
        return metrics[(metrics.feature_set == fs) & (metrics.model == m)].iloc[0]

    rf, lin, base = row("profile", "random_forest"), row("profile", "linear_regression"), row("profile", "mean_baseline")
    rf_b = row("behavioural", "random_forest")
    test_seg = seg.loc[test.index]
    seg_mae = (
        pd.DataFrame({"seg": test_seg.values, "err": (test[ltv.TARGET].values - head["pred"])})
        .assign(abs_err=lambda d: d.err.abs()).groupby("seg")["abs_err"].mean()
    )

    summary = {
        "data": clean_log,
        "segmentation": {
            "k": segmentation.N_SEGMENTS,
            "features": segmentation.SEGMENT_FEATURES,
            "silhouette_by_k": dict(zip(sweep.k.astype(int).astype(str), sweep.silhouette.round(4))),
            "stability": {k: round(v, 4) for k, v in stab.items()},
            "segments": {
                name: {
                    "customers": int(r.Customers),
                    "customer_share": round(r.CustomerShare, 4),
                    "revenue_share": round(r.RevenueShare, 4),
                    "mean_income": round(r.Income),
                    "mean_2yr_spend": round(r.TotalSpend),
                    "mean_children": round(r.Children, 2),
                    "deal_share": round(r.DealShare, 4),
                    "campaign_response_rate": round(r.Response, 4),
                }
                for name, r in prof.iterrows()
            },
        },
        "ltv": {
            "target": "TotalSpend (2-year customer spend, $)",
            "test_rows": int(len(test)),
            "headline_model": "random_forest on profile features",
            "profile_rf": {k: round(float(rf[k]), 4) for k in
                           ["cv_r2_mean", "cv_r2_std", "cv_mae_mean", "test_r2", "test_mae", "test_top20_value_share"]},
            "profile_linear_test_r2": round(float(lin.test_r2), 4),
            "profile_linear_test_mae": round(float(lin.test_mae), 2),
            "mean_baseline_test_mae": round(float(base.test_mae), 2),
            "mae_reduction_vs_baseline": round(1 - float(rf.test_mae) / float(base.test_mae), 4),
            "mae_reduction_vs_linear": round(1 - float(rf.test_mae) / float(lin.test_mae), 4),
            "top20_oracle_share": round(float(rf.test_top20_oracle_share), 4),
            "behavioural_rf_test_r2": round(float(rf_b.test_r2), 4),
            "behavioural_rf_test_mae": round(float(rf_b.test_mae), 2),
            "test_mae_by_segment": {k: round(float(v), 2) for k, v in seg_mae.items()},
            "permutation_importance": {k: round(float(v), 4) for k, v in imp.items()},
        },
    }
    (out_dir / "metrics.json").write_text(json.dumps(summary, indent=2))

    if make_plots:
        order = list(prof.index)
        plots.k_selection(sweep, segmentation.N_SEGMENTS, fig_dir / "01_k_selection.png")
        plots.segment_heatmap(prof, df, HEATMAP_COLS, LABELS, fig_dir / "02_segment_profiles.png")
        plots.segment_value(prof, fig_dir / "03_segment_value.png")
        plots.segment_scatter(df, seg, order, fig_dir / "04_segment_scatter.png")
        plots.pred_vs_actual(test[ltv.TARGET].values, head["pred"], rf.test_r2, rf.test_mae,
                             fig_dir / "05_ltv_pred_vs_actual.png")
        plots.gains(curve, fig_dir / "06_ltv_gains.png")
        plots.importance_bars(imp, LABELS, fig_dir / "07_ltv_importance.png")

    return summary


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=data.DEFAULT_PATH)
    p.add_argument("--out", type=Path, default=ROOT / "reports")
    p.add_argument("--no-plots", action="store_true")
    a = p.parse_args()
    s = run(a.data, a.out, not a.no_plots)
    l = s["ltv"]["profile_rf"]
    print(f"rows: {s['data']['clean_rows']}  segments: {s['segmentation']['k']}")
    for name, v in s["segmentation"]["segments"].items():
        print(f"  {name:<30} {v['customer_share']:>5.0%} of customers  {v['revenue_share']:>5.0%} of revenue")
    print(f"LTV RF (profile): test R2 {l['test_r2']:.3f}  MAE ${l['test_mae']:,.0f}  "
          f"top-20% captures {l['test_top20_value_share']:.0%} of value")
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
