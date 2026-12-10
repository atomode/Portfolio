"""Load and clean the marketing-campaign customer dataset.

Source: the public "Customer Personality Analysis" dataset (iFood data analyst
case), 2,240 customers of a food/grocery retailer. Spend columns (Mnt*) cover the
customer's last two years of purchases.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "marketing_campaign.csv"

SPEND_COLS = [
    "MntWines", "MntFruits", "MntMeatProducts",
    "MntFishProducts", "MntSweetProducts", "MntGoldProds",
]
PURCHASE_COLS = [
    "NumWebPurchases", "NumCatalogPurchases", "NumStorePurchases",
]
CAMPAIGN_COLS = [
    "AcceptedCmp1", "AcceptedCmp2", "AcceptedCmp3", "AcceptedCmp4", "AcceptedCmp5",
]


def load_raw(path: str | Path = DEFAULT_PATH) -> pd.DataFrame:
    return pd.read_csv(path, parse_dates=["Dt_Customer"])


def clean(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Return a cleaned, feature-enriched frame and a log of rows removed.

    Rules (each logged so the README can state exactly what was dropped):
      * missing Income                      -> drop (24 rows, ~1%)
      * birth year before 1940 (age > 74)   -> drop (implausible: 1893, 1899, 1900)
      * Income above 200k                   -> drop (one 666,666 placeholder value)
    """
    log: dict[str, int] = {"raw_rows": len(raw)}
    df = raw.copy()

    n = len(df); df = df[df["Income"].notna()]; log["dropped_missing_income"] = n - len(df)
    n = len(df); df = df[df["Year_Birth"] >= 1940]; log["dropped_implausible_age"] = n - len(df)
    n = len(df); df = df[df["Income"] <= 200_000]; log["dropped_income_outlier"] = n - len(df)
    log["clean_rows"] = len(df)

    # Constant columns carry no information.
    df = df.drop(columns=["Z_CostContact", "Z_Revenue"])

    # Snapshot date = day after the newest enrolment in the file.
    snapshot = df["Dt_Customer"].max() + pd.Timedelta(days=1)

    df["Age"] = snapshot.year - df["Year_Birth"]
    df["TenureDays"] = (snapshot - df["Dt_Customer"]).dt.days
    df["Children"] = df["Kidhome"] + df["Teenhome"]
    df["IsParent"] = (df["Children"] > 0).astype(int)
    df["LivesWithPartner"] = df["Marital_Status"].isin(["Married", "Together"]).astype(int)
    df["HouseholdSize"] = 1 + df["LivesWithPartner"] + df["Children"]
    df["EducationLevel"] = df["Education"].map(
        {"Basic": 0, "2n Cycle": 1, "Graduation": 2, "Master": 3, "PhD": 4}
    )

    df["TotalSpend"] = df[SPEND_COLS].sum(axis=1)
    df["TotalPurchases"] = df[PURCHASE_COLS].sum(axis=1)
    df["AvgBasket"] = _ratio(df["TotalSpend"], df["TotalPurchases"])
    df["WebShare"] = _ratio(df["NumWebPurchases"], df["TotalPurchases"])
    df["CatalogShare"] = _ratio(df["NumCatalogPurchases"], df["TotalPurchases"])
    # Deal purchases overlap the channel counts, so the ratio can exceed 1 for a few rows.
    df["DealShare"] = _ratio(df["NumDealsPurchases"], df["TotalPurchases"]).clip(upper=1)
    df["WineShare"] = _ratio(df["MntWines"], df["TotalSpend"])
    df["CampaignsAccepted"] = df[CAMPAIGN_COLS].sum(axis=1)

    return df.reset_index(drop=True), log


def _ratio(num: pd.Series, den: pd.Series) -> pd.Series:
    """num / den, with 0 where den is 0."""
    out = num.astype(float) / den.astype(float).where(den != 0)
    return out.fillna(0.0)
