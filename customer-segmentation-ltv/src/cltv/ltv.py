"""Random-forest customer value (LTV) model.

Target: TotalSpend, the customer's spend over the two years the dataset covers.
The dataset has no later period to observe, so this is a *two-year customer
value*, the standard historical-LTV proxy, not a forecast of future spend.

Two feature sets, so the README can be honest about what drives the score:

* ``profile``: what you know about a customer without looking at their basket
  (demographics, tenure, site visits, recency). Usable for new or prospective
  customers. This is the headline model.
* ``behavioural``: profile + purchase counts by channel and campaign responses.
  Higher accuracy, but purchase counts come from the same two-year window as the
  spend they predict, so it only applies to scoring existing customers.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import KFold, cross_validate, train_test_split

TARGET = "TotalSpend"
RANDOM_STATE = 42

PROFILE_FEATURES = [
    "Income", "Age", "Kidhome", "Teenhome", "EducationLevel", "LivesWithPartner",
    "TenureDays", "NumWebVisitsMonth", "Recency", "Complain",
]
BEHAVIOURAL_FEATURES = PROFILE_FEATURES + [
    "NumWebPurchases", "NumCatalogPurchases", "NumStorePurchases",
    "NumDealsPurchases", "CampaignsAccepted", "Response",
]
FEATURE_SETS = {"profile": PROFILE_FEATURES, "behavioural": BEHAVIOURAL_FEATURES}


def make_rf() -> RandomForestRegressor:
    return RandomForestRegressor(
        n_estimators=500, min_samples_leaf=3, random_state=RANDOM_STATE, n_jobs=-1
    )


def candidate_models() -> dict:
    return {
        "mean_baseline": DummyRegressor(strategy="mean"),
        "linear_regression": LinearRegression(),
        "random_forest": make_rf(),
    }


def top_share_captured(y_true: np.ndarray, y_pred: np.ndarray, frac: float = 0.2) -> float:
    """Share of total actual value held by the top `frac` customers ranked by prediction."""
    n = max(1, int(round(len(y_true) * frac)))
    idx = np.argsort(-y_pred)[:n]
    return float(np.asarray(y_true)[idx].sum() / np.asarray(y_true).sum())


def split(df: pd.DataFrame):
    return train_test_split(df, test_size=0.2, random_state=RANDOM_STATE)


def evaluate(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Hold-out test metrics + 5-fold CV on the training split for every model x feature set.

    Returns the metrics table and the fitted RF + test predictions for each feature set.
    """
    train, test = split(df)
    cv = KFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
    rows, fitted = [], {}

    for fs_name, feats in FEATURE_SETS.items():
        for m_name, model in candidate_models().items():
            cvr = cross_validate(model, train[feats], train[TARGET], cv=cv,
                                 scoring=("r2", "neg_mean_absolute_error"))
            model.fit(train[feats], train[TARGET])
            pred = model.predict(test[feats])
            rows.append({
                "feature_set": fs_name,
                "model": m_name,
                "cv_r2_mean": cvr["test_r2"].mean(),
                "cv_r2_std": cvr["test_r2"].std(),
                "cv_mae_mean": -cvr["test_neg_mean_absolute_error"].mean(),
                "test_r2": r2_score(test[TARGET], pred),
                "test_mae": mean_absolute_error(test[TARGET], pred),
                "test_top20_value_share": top_share_captured(test[TARGET].values, pred),
            })
            if m_name == "random_forest":
                fitted[fs_name] = {"model": model, "pred": pred, "features": feats}

    y = test[TARGET].values
    oracle = top_share_captured(y, y)
    metrics = pd.DataFrame(rows)
    metrics["test_top20_oracle_share"] = oracle
    fitted["test"] = test
    return metrics, fitted


def importance(model, test: pd.DataFrame, feats: list[str]) -> pd.Series:
    """Permutation importance on the hold-out set (drop in R^2 when a feature is shuffled)."""
    r = permutation_importance(model, test[feats], test[TARGET], n_repeats=10,
                               random_state=RANDOM_STATE, n_jobs=-1)
    return pd.Series(r.importances_mean, index=feats).sort_values(ascending=False)


def gains_curve(y_true: np.ndarray, y_pred: np.ndarray) -> pd.DataFrame:
    """Cumulative share of value captured when customers are contacted in predicted order."""
    y_true = np.asarray(y_true, dtype=float)
    order_model = np.argsort(-y_pred)
    order_oracle = np.argsort(-y_true)
    total = y_true.sum()
    frac = np.arange(1, len(y_true) + 1) / len(y_true)
    return pd.DataFrame({
        "customer_frac": np.r_[0, frac],
        "model": np.r_[0, np.cumsum(y_true[order_model]) / total],
        "oracle": np.r_[0, np.cumsum(y_true[order_oracle]) / total],
        "random": np.r_[0, frac],
    })
