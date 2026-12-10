import numpy as np
import pandas as pd
import pytest

from churn.data import TARGET, load
from churn.features import CATEGORICAL, NUMERIC, add_features, make_preprocessor
from churn.train import split, threshold_for_recall


@pytest.fixture(scope="module")
def df():
    return add_features(load())


def test_dataset_shape_and_target(df):
    assert len(df) == 7043
    assert df[TARGET].sum() == 1869
    assert set(df[TARGET].unique()) == {0, 1}


def test_total_charges_blanks_are_new_customers(df):
    zero = df[df["TotalCharges"] == 0]
    assert len(zero) == 11
    assert (zero["tenure"] == 0).all()


def test_engineered_features_have_no_missing_values(df):
    assert not df[CATEGORICAL + NUMERIC].isna().any().any()


def test_avg_monthly_spend_uses_current_bill_for_new_customers(df):
    new = df[df["tenure"] == 0]
    assert np.allclose(new["avg_monthly_spend"], new["MonthlyCharges"])


def test_split_is_disjoint_stratified_and_deterministic(df):
    a, b = split(df), split(df)
    assert a.X_test.index.equals(b.X_test.index)
    idx = [set(a.X_train.index), set(a.X_val.index), set(a.X_test.index)]
    assert not (idx[0] & idx[1] or idx[0] & idx[2] or idx[1] & idx[2])
    assert sum(map(len, idx)) == len(df)
    for y in (a.y_train, a.y_val, a.y_test):
        assert abs(y.mean() - df[TARGET].mean()) < 0.01


def test_preprocessor_ignores_unseen_categories(df):
    s = split(df)
    prep = make_preprocessor().fit(s.X_train)
    odd = s.X_test.head(3).copy()
    odd["PaymentMethod"] = "Crypto"
    assert prep.transform(odd).shape[0] == 3


def test_threshold_for_recall_hits_target():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 2000)
    scores = y * 0.3 + rng.random(2000)
    t = threshold_for_recall(y, scores, 0.9)
    recall = ((scores >= t) & (y == 1)).sum() / y.sum()
    assert recall >= 0.9
    # Any higher threshold would drop below target.
    higher = scores[scores > t].min()
    assert ((scores >= higher) & (y == 1)).sum() / y.sum() < 0.9
