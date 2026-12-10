# Customer Churn Prediction

**Python · pandas · scikit-learn (logistic regression, random forest) · XGBoost · matplotlib**

Which telecom customers are about to cancel, and how many can we catch before they leave? This project explores what drives churn in 7,043 customers of the public IBM Telco dataset, engineers features from those findings, and tunes three classifiers so the final model **catches at least 90% of churners on data it has never seen**, with the precision cost of that choice stated up front.

## Results at a glance

| | |
|---|---|
| Customers | 7,043 (1,869 churned, 26.5%); 60/20/20 train/validation/test split |
| Models compared | logistic regression, random forest, XGBoost, each tuned with 40-draw randomized search and 5-fold CV |
| **Test recall** | **90.6%**: 339 of 374 churners in the held-out test set flagged (bootstrap 95% CI 87.5% to 93.4%) |
| Test precision at that recall | **44.1%** (95% CI 40.7% to 47.7%): 44 of every 100 flagged customers actually churn |
| Customers flagged | 54.5% of the test set |
| Ranking quality | ROC-AUC 0.85, PR-AUC 0.65 (no-skill PR-AUC is 0.27) |
| Retention on a budget | contacting only the riskiest **20%** of customers catches **49%** of churners, at 66% precision |

Every number here matches `reports/metrics.json`, which `python -m churn.train` regenerates. The decision threshold was chosen on the validation set; the test set was scored once.

## What drives churn

![Churn rate by segment](reports/figures/eda_churn_by_segment.png)

- **Contract** is the sharpest split: 43% of month-to-month customers churn, against 11% on one-year and 3% on two-year contracts.
- **The first six months** are the danger zone (53% churn), falling to under 10% after four years.
- **Electronic check** payers churn at 45%, roughly three times the rate of customers on automatic payment.
- **Fiber optic** customers churn at 42%, more than double DSL.

![Tenure and charges by outcome](reports/figures/eda_distributions.png)

## Feature engineering

Every engineered feature is computed from a customer's own row, so none of them can leak across the train/test split. One-hot encoding is fit inside the sklearn pipeline on training data only.

| Feature | Why |
|---|---|
| `tenure_band` | churn falls in steps with tenure, not linearly |
| `n_addon_services`, `n_protective_services` | how embedded the customer is in the product |
| `avg_monthly_spend` = TotalCharges / tenure | lifetime average bill |
| `charge_change` = MonthlyCharges − avg_monthly_spend | a bill that has risen recently |
| `is_month_to_month`, `is_auto_pay`, `is_electronic_check` | the strongest single splits, made explicit |
| `fiber_no_support` | fiber customers without tech support: 49% churn |
| `new_and_month_to_month` | first year on a month-to-month contract: 51% churn |

![Engineered features](reports/figures/eda_engineered_features.png)

## Modelling for recall

Missing a churner costs a customer; a false alarm costs a retention call or a discount. So the objective is recall first: **catch at least 90% of churners, then get the best precision possible at that recall.**

1. **Tune** each model by randomized search, 5-fold CV on the training set, scored on PR-AUC (threshold-independent and suited to imbalanced classes). Class weighting (`class_weight`, `scale_pos_weight`) is part of the search.
2. **Set the threshold** on the validation set: the highest threshold that still catches ≥ 90% of churners.
3. **Select** the model with the best validation precision at that recall.
4. **Test** once, with model and threshold frozen.

| Model | CV PR-AUC | Threshold | Test recall | Test precision | Test ROC-AUC | Test PR-AUC |
|---|---|---|---|---|---|---|
| **Logistic regression** (selected) | 0.668 | 0.33 | **90.6%** | **44.1%** | 0.846 | 0.652 |
| Random forest | 0.671 | 0.15 | 91.2% | 43.6% | 0.845 | 0.660 |
| XGBoost | 0.676 | 0.20 | 90.4% | 43.6% | 0.845 | 0.668 |

![Precision-recall curves](reports/figures/model_pr_curves.png)

**The default 0.5 threshold is the wrong one for this goal.** At 0.5, logistic regression catches 80% of churners, XGBoost 70% and the random forest only 46%. Moving the threshold down trades precision for recall, as the sweep shows:

![Threshold trade-off](reports/figures/model_threshold_tradeoff.png)

![Confusion matrix](reports/figures/model_confusion_matrix.png)

## Honest findings

**1. The three models are effectively tied.** All three reach the recall target on unseen data, and their precision at 90% recall differs by under one point (inside the bootstrap interval). Logistic regression edged ahead on the validation set, so the protocol selected it. On a small, mostly categorical dataset, a well-regularised linear model matches boosted trees and is easier to explain to a retention team.

**2. At 90% recall, the model barely beats a one-line rule.** Flagging every month-to-month customer catches 88.0% of churners at 42.6% precision, almost the same as the model. The model's real value is **ranking**: it orders customers by risk, which the rule cannot do.

![Cumulative gains](reports/figures/model_cumulative_gains.png)

| Riskiest customers contacted | Churners caught (logistic regression) | Precision |
|---|---|---|
| 10% | 28% | 75% |
| 20% | 49% | 66% |
| 30% | 66% | 58% |
| 40% | 79% | 52% |

If the retention budget is limited, work down the ranked list. If the goal is to reach nearly everyone at risk, the contract rule gets most of the way for free, and the model adds a few points of recall and precision on top.

**3. Feature engineering made the EDA explicit, not the model better.** Tuned XGBoost scored CV PR-AUC 0.676 with the engineered columns and 0.678 without them (± 0.015 across folds). Trees learn these interactions from the raw columns on their own. The engineered features still earn their place in the importance ranking and make the model easier to talk about.

![Feature importance: logistic regression](reports/figures/model_feature_importance.png)

![Feature importance: XGBoost](reports/figures/model_feature_importance_xgboost.png)

Importance is permutation importance on the validation set, grouped by input column: how much PR-AUC drops when that column is shuffled. Internet service type and tenure dominate the linear model; tenure and contract dominate XGBoost.

## Next steps for production

- Replace the fixed 90% recall target with a **cost-weighted threshold** (cost of a retention offer vs a customer's lifetime value).
- **Calibrate** probabilities so a score of 0.3 means a 30% chance of churning.
- **Monitor drift**: contract mix and pricing change over time, and the threshold should be re-checked when they do.

## Run it

```bash
cd churn-prediction
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

python -m churn.eda      # EDA tables + figures -> reports/
python -m churn.train    # tuning, threshold, test scoring -> reports/metrics.json, figures, models/ (~2 min)
pytest                   # 7 tests: data checks, split integrity, threshold logic
jupyter notebook notebooks/churn_prediction.ipynb
```

Tested with Python 3.13, scikit-learn 1.10, XGBoost 3.4. Seeds are fixed, so reruns reproduce the numbers above.

## Layout

```
data/                     IBM Telco CSV + provenance and checksum (data/README.md)
src/churn/data.py         load, checksum, clean
src/churn/features.py     engineered features + preprocessing pipeline
src/churn/eda.py          EDA tables and figures
src/churn/train.py        tuning, threshold selection, evaluation, figures
notebooks/                end-to-end walkthrough, executed
reports/                  metrics.json, eda_summary.json, figures/
tests/                    pytest suite
```

## Data

IBM *Telco Customer Churn* sample dataset (Apache-2.0), from [IBM/telco-customer-churn-on-icp4d](https://github.com/IBM/telco-customer-churn-on-icp4d). It describes a fictional telecom provider. See [data/README.md](data/README.md) for columns, checksum and cleaning.
