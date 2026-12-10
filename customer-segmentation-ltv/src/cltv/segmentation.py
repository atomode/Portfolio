"""K-means customer segmentation on purchasing behaviour + demographics."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score
from sklearn.preprocessing import StandardScaler

# Demographics + purchasing behaviour. TotalSpend is log-scaled before
# standardising so a handful of very large spenders don't dominate distances.
SEGMENT_FEATURES = [
    # demographics
    "Income", "Age", "Children",
    # purchasing behaviour
    "TotalSpend", "TotalPurchases", "Recency", "WebShare", "DealShare", "NumWebVisitsMonth",
]

# Segment names are assigned by rank of mean TotalSpend (highest first), so they
# stay attached to the right cluster whatever integer label k-means emits.
SEGMENT_NAMES_BY_SPEND_RANK = [
    "Affluent loyalists",
    "Established families",
    "Deal-seeking large families",
    "Young budget shoppers",
]

N_SEGMENTS = 4
RANDOM_STATE = 42


def feature_matrix(df: pd.DataFrame) -> pd.DataFrame:
    X = df[SEGMENT_FEATURES].copy()
    X["TotalSpend"] = np.log1p(X["TotalSpend"])
    return X


@dataclass
class SegmentModel:
    scaler: StandardScaler
    kmeans: KMeans
    label_to_name: dict[int, str]

    def predict(self, df: pd.DataFrame) -> pd.Series:
        Xs = self.scaler.transform(feature_matrix(df))
        return pd.Series(self.kmeans.predict(Xs), index=df.index).map(self.label_to_name)


def k_sweep(df: pd.DataFrame, ks=range(2, 9)) -> pd.DataFrame:
    """Inertia (elbow) and silhouette for each candidate k."""
    Xs = StandardScaler().fit_transform(feature_matrix(df))
    rows = []
    for k in ks:
        km = KMeans(n_clusters=k, n_init=20, random_state=RANDOM_STATE).fit(Xs)
        rows.append({"k": k, "inertia": km.inertia_, "silhouette": silhouette_score(Xs, km.labels_)})
    return pd.DataFrame(rows)


def fit(df: pd.DataFrame, k: int = N_SEGMENTS) -> tuple[SegmentModel, pd.Series]:
    scaler = StandardScaler().fit(feature_matrix(df))
    Xs = scaler.transform(feature_matrix(df))
    km = KMeans(n_clusters=k, n_init=20, random_state=RANDOM_STATE).fit(Xs)

    labels = pd.Series(km.labels_, index=df.index)
    spend_rank = df.groupby(labels)["TotalSpend"].mean().sort_values(ascending=False).index
    names = SEGMENT_NAMES_BY_SPEND_RANK if k == len(SEGMENT_NAMES_BY_SPEND_RANK) else [
        f"Segment {i + 1}" for i in range(k)
    ]
    label_to_name = {int(lbl): names[i] for i, lbl in enumerate(spend_rank)}
    model = SegmentModel(scaler, km, label_to_name)
    return model, labels.map(label_to_name)


def stability(df: pd.DataFrame, k: int = N_SEGMENTS, n_runs: int = 20) -> dict:
    """How reproducible are the clusters?

    * seed ARI: agreement between runs with different random initialisations.
    * bootstrap ARI: fit on an 80% subsample, assign everyone, compare to the
      full-data solution.
    """
    Xs = StandardScaler().fit_transform(feature_matrix(df))
    ref = KMeans(n_clusters=k, n_init=20, random_state=RANDOM_STATE).fit(Xs).labels_
    rng = np.random.default_rng(RANDOM_STATE)

    seed_ari, boot_ari = [], []
    for i in range(n_runs):
        alt = KMeans(n_clusters=k, n_init=1, random_state=1000 + i).fit(Xs).labels_
        seed_ari.append(adjusted_rand_score(ref, alt))

        idx = rng.choice(len(Xs), size=int(0.8 * len(Xs)), replace=False)
        km = KMeans(n_clusters=k, n_init=10, random_state=i).fit(Xs[idx])
        boot_ari.append(adjusted_rand_score(ref, km.predict(Xs)))

    return {
        "seed_ari_mean": float(np.mean(seed_ari)),
        "bootstrap_ari_mean": float(np.mean(boot_ari)),
        "bootstrap_ari_min": float(np.min(boot_ari)),
    }


PROFILE_COLS = [
    "Income", "Age", "Children", "EducationLevel", "LivesWithPartner",
    "TotalSpend", "TotalPurchases", "AvgBasket", "Recency",
    "WebShare", "CatalogShare", "DealShare", "WineShare", "NumWebVisitsMonth",
    "CampaignsAccepted", "Response",
]


def profile(df: pd.DataFrame, segment: pd.Series) -> pd.DataFrame:
    """One row per segment: size, revenue share, and feature means."""
    g = df.assign(Segment=segment).groupby("Segment")
    out = g[PROFILE_COLS].mean()
    out.insert(0, "Customers", g.size())
    out.insert(1, "CustomerShare", out["Customers"] / len(df))
    out.insert(2, "RevenueShare", g["TotalSpend"].sum() / df["TotalSpend"].sum())
    order = [n for n in SEGMENT_NAMES_BY_SPEND_RANK if n in out.index] or list(out.index)
    return out.loc[order]
