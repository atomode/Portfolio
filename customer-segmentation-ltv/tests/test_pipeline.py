import numpy as np
import pandas as pd
import pytest

from cltv import data, ltv, segmentation


@pytest.fixture(scope="module")
def df():
    return data.clean(data.load_raw())[0]


def test_cleaning_drops_only_documented_rows():
    clean, log = data.clean(data.load_raw())
    assert log["raw_rows"] == 2240
    assert log["clean_rows"] == len(clean) == 2212
    assert clean["Income"].notna().all()
    assert clean["Age"].between(18, 80).all()
    assert (clean["TotalSpend"] == clean[data.SPEND_COLS].sum(axis=1)).all()


def test_ratios_are_bounded(df):
    for c in ["WebShare", "CatalogShare", "DealShare", "WineShare"]:
        assert df[c].between(0, 1).all(), c


def test_segments_named_by_spend_rank_and_cover_everyone(df):
    _, seg = segmentation.fit(df)
    assert seg.notna().all()
    prof = segmentation.profile(df, seg)
    assert list(prof.index) == segmentation.SEGMENT_NAMES_BY_SPEND_RANK
    assert prof["TotalSpend"].is_monotonic_decreasing
    assert prof["CustomerShare"].sum() == pytest.approx(1.0)
    assert prof["RevenueShare"].sum() == pytest.approx(1.0)


def test_segment_model_reproduces_labels(df):
    model, seg = segmentation.fit(df)
    assert (model.predict(df) == seg).all()


def test_top_share_captured():
    y = np.array([10, 0, 0, 0, 0, 0, 0, 0, 0, 0], dtype=float)
    assert ltv.top_share_captured(y, y, frac=0.1) == 1.0
    assert ltv.top_share_captured(y, -y, frac=0.1) == 0.0


def test_profile_features_exclude_spend_and_purchase_counts():
    leaky = set(data.SPEND_COLS) | set(data.PURCHASE_COLS) | {
        "TotalSpend", "TotalPurchases", "AvgBasket", "NumDealsPurchases"}
    assert not leaky & set(ltv.PROFILE_FEATURES)


def test_rf_beats_baselines_on_holdout(df):
    metrics, _ = ltv.evaluate(df)
    p = metrics[metrics.feature_set == "profile"].set_index("model")
    assert p.loc["random_forest", "test_mae"] < p.loc["linear_regression", "test_mae"]
    assert p.loc["random_forest", "test_mae"] < 0.5 * p.loc["mean_baseline", "test_mae"]
    assert p.loc["random_forest", "test_r2"] > 0.75
