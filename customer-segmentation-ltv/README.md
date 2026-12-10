# Customer Segmentation & Lifetime Value Prediction

**Python · pandas · scikit-learn (k-means, random forest) · matplotlib**

Which customers are worth the most, what do they look like, and can we predict a customer's value from their profile before looking at their basket? This project segments 2,212 retail customers with k-means and predicts each customer's two-year value with a random forest, using a public dataset with real demographics and purchase history.

## Results at a glance

| | |
|---|---|
| Customers analysed | 2,212 (of 2,240; 28 dropped, each reason logged) |
| Segments | 4, k-means on 9 demographic + behavioural features |
| Segment stability | bootstrap ARI 0.96 (min 0.92): the same segments come back on 80% resamples |
| Value concentration | **Affluent loyalists: 27% of customers, 55% of revenue** |
| LTV model, hold-out R² | **0.83** (5-fold CV 0.80 ± 0.03) |
| LTV model, hold-out MAE | **$165**, 69% lower than predicting the average ($532) and 32% lower than linear regression ($242) |
| Ranking quality | top 20% of customers by predicted value hold **49%** of actual value (a perfect ranking holds 53%) |

Every number here matches `reports/metrics.json` and `reports/ltv_model_comparison.csv`, which the pipeline regenerates.

## Segments

![Segment profiles](reports/figures/02_segment_profiles.png)

![Customer share vs revenue share](reports/figures/03_segment_value.png)

| Segment | Customers | Revenue | Who they are | What to do |
|---|---|---|---|---|
| **Affluent loyalists** | 27% | 55% | ~$75k income, few kids, $67 avg basket, 30% of purchases by catalog, only 7% on deals, highest campaign response | Retain and upsell premium lines. Discounts are wasted here. |
| **Established families** | 27% | 36% | ~$59k income, ~1 child, most web-oriented (39% of purchases online) | Growth segment: frequent buyers with mid-size baskets. Web cross-sell. |
| **Deal-seeking large families** | 19% | 5% | ~2 children, 46% of purchases on deals, $17 basket | Promotions and bundles, not premium offers. |
| **Young budget shoppers** | 27% | 4% | youngest (avg 37), ~$29k income, visit the site often but buy little | Low-cost digital channels only. |

![Income vs spend by segment](reports/figures/04_segment_scatter.png)

**Why k = 4.** Silhouette is highest at k = 2 (0.31), but two clusters just split high spenders from everyone else, which a spend threshold already does. Four clusters separate *why* low spenders are low (large families buying on deals vs young low-income shoppers), which is what a marketing team can act on. The trade-off is a silhouette of 0.19: the segments overlap at the edges. Stability testing (above) shows they are still reproducible.

![k selection](reports/figures/01_k_selection.png)

## Customer value model

**Target:** each customer's total spend over the two years in the data.

**Headline model:** random forest on *profile* features only (income, age, children, education, household, tenure, site visits, recency, complaints). No spend or purchase counts go in, so the model can score a customer you know little about.

| Model (profile features) | CV R² | Test R² | Test MAE | Top-20% value captured |
|---|---|---|---|---|
| Mean baseline | 0.00 | 0.00 | $532 | 21% |
| Linear regression | 0.71 | 0.70 | $242 | 49% |
| **Random forest** | **0.80** | **0.83** | **$165** | **49%** |
| *Random forest + purchase counts* | 0.88 | 0.90 | $102 | 50% |

The last row adds purchase counts by channel and campaign responses. It is more accurate, but those counts come from the same two-year window as the spend being predicted, so it only applies to scoring existing customers and is not the headline.

![Predicted vs actual](reports/figures/05_ltv_pred_vs_actual.png) ![Cumulative gains](reports/figures/06_ltv_gains.png)

![Permutation importance](reports/figures/07_ltv_importance.png)

**What this shows, honestly**
- **Income does almost all of the work.** Shuffling it destroys the model; tenure and children add a little; the rest is near zero. On this data, customer value is mostly wallet size.
- **For ranking customers, linear regression is about as good.** Both capture ~49% of value in their top 20%. The forest's gain is in getting the dollar amount right (32% lower error), mainly for mid and high spenders where the income-spend curve bends.
- Dollar errors are largest in the high-value segments, where spend varies most (`test_mae_by_segment` in `metrics.json`).

## Limitations

- **This is two-year historical value, not forward-looking LTV.** The dataset is a single snapshot with no later period to check predictions against. Real LTV work needs transactions over time (e.g. BG/NBD + Gamma-Gamma, or a model trained on period 1 and scored on period 2).
- One retailer, one snapshot: segments and effect sizes will not transfer as-is.
- k-means assumes roughly round clusters; a Gaussian mixture would give soft memberships if that matters.
- A 443-customer hold-out set means about ±0.03 uncertainty on R².

## Project layout

```
customer-segmentation-ltv/
├── data/marketing_campaign.csv       public dataset (see data/README.md)
├── src/cltv/
│   ├── data.py           cleaning + feature engineering (every dropped row is logged)
│   ├── segmentation.py   k sweep, k-means, stability (ARI), segment profiles
│   ├── ltv.py            baselines vs random forest, CV, gains curve, permutation importance
│   ├── plots.py          charts
│   └── pipeline.py       end-to-end run → reports/
├── notebooks/customer_segmentation_ltv.ipynb   narrative walkthrough, executed
├── reports/              metrics.json, segment_profiles.csv, customer_segments.csv, figures/
└── tests/                7 tests: cleaning, segment naming, no leakage in profile features, RF beats baselines
```

## Run it

```bash
cd customer-segmentation-ltv
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m cltv.pipeline     # ~25 s, rewrites reports/
pytest -q                   # 7 tests
jupyter notebook notebooks/customer_segmentation_ltv.ipynb
```

Seeds are fixed (`random_state=42`), so reruns reproduce the numbers above.
