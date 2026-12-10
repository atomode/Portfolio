"""Load and clean the IBM Telco Customer Churn dataset."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = ROOT / "data" / "telco_customer_churn.csv"
SOURCE_URL = (
    "https://raw.githubusercontent.com/IBM/telco-customer-churn-on-icp4d/"
    "master/data/Telco-Customer-Churn.csv"
)
EXPECTED_SHA256 = "16320c9c1ec72448db59aa0a26a0b95401046bef5d02fd3aeb906448e3055e91"
TARGET = "Churn"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_raw(path: Path = DATA_PATH) -> pd.DataFrame:
    """Read the CSV exactly as published, after checking it is the expected file."""
    digest = sha256(path)
    if digest != EXPECTED_SHA256:
        raise ValueError(f"{path} has sha256 {digest}, expected {EXPECTED_SHA256}")
    return pd.read_csv(path)


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Fix types and the one known data-quality issue.

    TotalCharges is stored as text and is blank for 11 customers who all have
    tenure == 0 (they joined this month and have not been billed yet), so a
    blank means 0, not "unknown".
    """
    out = df.copy()
    total = pd.to_numeric(out["TotalCharges"].str.strip(), errors="coerce")
    blank = total.isna()
    assert (out.loc[blank, "tenure"] == 0).all(), "blank TotalCharges with tenure > 0"
    out["TotalCharges"] = total.fillna(0.0)
    out["SeniorCitizen"] = out["SeniorCitizen"].map({0: "No", 1: "Yes"})
    out[TARGET] = (out[TARGET] == "Yes").astype(int)
    return out.drop(columns=["customerID"])


def load() -> pd.DataFrame:
    return clean(load_raw())
