"""Feature engineering.

Every feature here is computed from a single customer's own row, so nothing
leaks between the train and test sets. Encoding (one-hot) is fit inside the
sklearn Pipeline on training data only.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ADD_ON_SERVICES = [
    "OnlineSecurity",
    "OnlineBackup",
    "DeviceProtection",
    "TechSupport",
    "StreamingTV",
    "StreamingMovies",
]
PROTECTIVE_SERVICES = ["OnlineSecurity", "OnlineBackup", "DeviceProtection", "TechSupport"]

BASE_CATEGORICAL = [
    "gender",
    "SeniorCitizen",
    "Partner",
    "Dependents",
    "PhoneService",
    "MultipleLines",
    "InternetService",
    *ADD_ON_SERVICES,
    "Contract",
    "PaperlessBilling",
    "PaymentMethod",
]
BASE_NUMERIC = ["tenure", "MonthlyCharges", "TotalCharges"]

ENGINEERED_CATEGORICAL = ["tenure_band"]
ENGINEERED_NUMERIC = [
    "n_addon_services",
    "n_protective_services",
    "avg_monthly_spend",
    "charge_change",
    "is_month_to_month",
    "is_auto_pay",
    "is_electronic_check",
    "fiber_no_support",
    "new_and_month_to_month",
]

CATEGORICAL = BASE_CATEGORICAL + ENGINEERED_CATEGORICAL
NUMERIC = BASE_NUMERIC + ENGINEERED_NUMERIC

TENURE_BINS = [-1, 6, 12, 24, 48, np.inf]
TENURE_LABELS = ["0-6m", "7-12m", "13-24m", "25-48m", "49m+"]


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["tenure_band"] = pd.cut(out["tenure"], TENURE_BINS, labels=TENURE_LABELS).astype(str)
    out["n_addon_services"] = (out[ADD_ON_SERVICES] == "Yes").sum(axis=1)
    out["n_protective_services"] = (out[PROTECTIVE_SERVICES] == "Yes").sum(axis=1)
    # Lifetime average bill. For tenure 0 there is no history: use the current bill.
    out["avg_monthly_spend"] = np.where(
        out["tenure"] > 0, out["TotalCharges"] / out["tenure"].clip(lower=1), out["MonthlyCharges"]
    )
    # Positive => today's bill is higher than the customer's historical average
    # (a price rise or an upsell), which plausibly pushes people to leave.
    out["charge_change"] = out["MonthlyCharges"] - out["avg_monthly_spend"]
    out["is_month_to_month"] = (out["Contract"] == "Month-to-month").astype(int)
    out["is_auto_pay"] = out["PaymentMethod"].str.contains("automatic").astype(int)
    out["is_electronic_check"] = (out["PaymentMethod"] == "Electronic check").astype(int)
    out["fiber_no_support"] = (
        (out["InternetService"] == "Fiber optic") & (out["TechSupport"] == "No")
    ).astype(int)
    out["new_and_month_to_month"] = (
        (out["tenure"] <= 12) & (out["Contract"] == "Month-to-month")
    ).astype(int)
    return out


def make_preprocessor(scale: bool = False) -> ColumnTransformer:
    """One-hot categoricals; optionally scale numerics (only the linear baseline needs it)."""
    numeric = StandardScaler() if scale else "passthrough"
    return ColumnTransformer(
        [
            ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORICAL),
            ("num", numeric, NUMERIC),
        ],
        verbose_feature_names_out=False,
    )
