"""Train, tune and evaluate churn classifiers optimised for recall.

Protocol (no information from the test set is used for any decision):
  1. Stratified split: 60% train / 20% validation / 20% test.
  2. Hyperparameters tuned by 5-fold CV on train, scored on PR-AUC.
  3. Decision threshold chosen on validation: the highest threshold that
     still catches >= TARGET_RECALL of churners (highest threshold = best
     precision for that recall).
  4. The model with the best validation precision at that recall is selected.
  5. The test set is scored once, with the frozen model + threshold.

Run:  python -m churn.train
"""
from __future__ import annotations

import json
import os
import time
import warnings
from dataclasses import dataclass, field
from pathlib import Path

import joblib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import loguniform, randint, uniform
from sklearn.base import clone
from sklearn.ensemble import RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import RandomizedSearchCV, StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from xgboost import XGBClassifier

from churn import style
from churn.data import ROOT, TARGET, load
from churn.features import BASE_CATEGORICAL, BASE_NUMERIC, add_features, make_preprocessor

# scikit-learn 1.10 deprecates LogisticRegression(C=...) in favour of alpha; C still
# works on every supported version, so silence the notice here and in joblib workers.
warnings.filterwarnings("ignore", category=FutureWarning)
os.environ.setdefault("PYTHONWARNINGS", "ignore::FutureWarning")

SEED = 42
TARGET_RECALL = 0.90
N_ITER = 40
REPORTS = ROOT / "reports"
FIGURES = REPORTS / "figures"
MODELS = ROOT / "models"
COLORS = {"Logistic regression": style.AQUA, "Random forest": style.BLUE, "XGBoost": style.ORANGE}


@dataclass
class Split:
    X_train: pd.DataFrame
    X_val: pd.DataFrame
    X_test: pd.DataFrame
    y_train: pd.Series
    y_val: pd.Series
    y_test: pd.Series


@dataclass
class Result:
    name: str
    model: Pipeline
    cv_pr_auc: float
    best_params: dict
    threshold: float = 0.5
    val: dict = field(default_factory=dict)
    test: dict = field(default_factory=dict)


def split(df: pd.DataFrame) -> Split:
    X, y = df.drop(columns=[TARGET]), df[TARGET]
    X_tmp, X_test, y_tmp, y_test = train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)
    X_train, X_val, y_train, y_val = train_test_split(
        X_tmp, y_tmp, test_size=0.25, stratify=y_tmp, random_state=SEED
    )
    return Split(X_train, X_val, X_test, y_train, y_val, y_test)


def candidates(pos_weight: float) -> dict[str, tuple[Pipeline, dict]]:
    return {
        "Logistic regression": (
            Pipeline(
                [
                    ("prep", make_preprocessor(scale=True)),
                    ("clf", LogisticRegression(max_iter=5000, class_weight="balanced")),
                ]
            ),
            {"clf__C": loguniform(1e-3, 1e2)},
        ),
        "Random forest": (
            Pipeline(
                [
                    ("prep", make_preprocessor()),
                    ("clf", RandomForestClassifier(n_estimators=400, n_jobs=-1, random_state=SEED)),
                ]
            ),
            {
                "clf__max_depth": [4, 6, 8, 10, 12, None],
                "clf__min_samples_leaf": randint(1, 40),
                "clf__max_features": ["sqrt", 0.3, 0.5],
                "clf__class_weight": ["balanced", "balanced_subsample", None],
            },
        ),
        "XGBoost": (
            Pipeline(
                [
                    ("prep", make_preprocessor()),
                    (
                        "clf",
                        XGBClassifier(
                            n_estimators=400,
                            eval_metric="logloss",
                            tree_method="hist",
                            n_jobs=-1,
                            random_state=SEED,
                        ),
                    ),
                ]
            ),
            {
                "clf__learning_rate": loguniform(0.01, 0.2),
                "clf__max_depth": randint(2, 7),
                "clf__min_child_weight": randint(1, 20),
                "clf__subsample": uniform(0.6, 0.4),
                "clf__colsample_bytree": uniform(0.5, 0.5),
                "clf__reg_lambda": loguniform(0.1, 20),
                "clf__n_estimators": randint(100, 600),
                "clf__scale_pos_weight": [1.0, np.sqrt(pos_weight), pos_weight],
            },
        ),
    }


def threshold_for_recall(y_true, scores, target: float = TARGET_RECALL) -> float:
    """Highest threshold whose recall is still >= target."""
    precision, recall, thresholds = precision_recall_curve(y_true, scores)
    ok = np.where(recall[:-1] >= target)[0]
    return float(thresholds[ok[-1]])


def metrics(y_true, scores, threshold: float) -> dict:
    pred = (scores >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, pred).ravel()
    return {
        "threshold": round(threshold, 4),
        "recall": round(recall_score(y_true, pred), 4),
        "precision": round(precision_score(y_true, pred), 4),
        "f1": round(f1_score(y_true, pred), 4),
        "flagged_share": round(float(pred.mean()), 4),
        "roc_auc": round(roc_auc_score(y_true, scores), 4),
        "pr_auc": round(average_precision_score(y_true, scores), 4),
        "tp": int(tp),
        "fp": int(fp),
        "fn": int(fn),
        "tn": int(tn),
    }


def bootstrap_ci(y_true, scores, threshold, n=2000, seed=SEED) -> dict:
    rng = np.random.default_rng(seed)
    y_true, scores = np.asarray(y_true), np.asarray(scores)
    rec, prec = [], []
    for _ in range(n):
        idx = rng.integers(0, len(y_true), len(y_true))
        pred = scores[idx] >= threshold
        rec.append(recall_score(y_true[idx], pred))
        prec.append(precision_score(y_true[idx], pred, zero_division=0))
    q = lambda a: [round(float(np.percentile(a, 2.5)), 3), round(float(np.percentile(a, 97.5)), 3)]  # noqa: E731
    return {"recall_95ci": q(rec), "precision_95ci": q(prec)}


def feature_ablation(s: Split, xgb_params: dict) -> dict:
    """CV PR-AUC of the tuned XGBoost with and without the engineered features."""
    from sklearn.compose import ColumnTransformer
    from sklearn.preprocessing import OneHotEncoder

    cv = StratifiedKFold(5, shuffle=True, random_state=SEED)
    base_prep = ColumnTransformer(
        [
            ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), BASE_CATEGORICAL),
            ("num", "passthrough", BASE_NUMERIC),
        ]
    )
    clf = XGBClassifier(eval_metric="logloss", tree_method="hist", n_jobs=-1, random_state=SEED)
    clf.set_params(**{k.removeprefix("clf__"): v for k, v in xgb_params.items()})
    out = {}
    for label, prep in [("raw_columns_only", base_prep), ("with_engineered", make_preprocessor())]:
        pipe = Pipeline([("prep", prep), ("clf", clone(clf))])
        scores = cross_val_score(pipe, s.X_train, s.y_train, cv=cv, scoring="average_precision")
        out[label] = {"pr_auc_mean": round(scores.mean(), 4), "pr_auc_std": round(scores.std(), 4)}
    return out


def grouped_importance(model: Pipeline, X: pd.DataFrame, y: pd.Series) -> pd.Series:
    """Permutation importance on raw input columns (drop in PR-AUC when shuffled)."""
    r = permutation_importance(
        model, X, y, scoring="average_precision", n_repeats=10, random_state=SEED, n_jobs=-1
    )
    return pd.Series(r.importances_mean, index=X.columns).sort_values(ascending=False)


# ----------------------------------------------------------------------------- plots


def plot_pr_curves(results: list[Result], s: Split, best: Result, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(6.4, 4.6))
    for r in results:
        scores = r.model.predict_proba(s.X_test)[:, 1]
        p, rc, _ = precision_recall_curve(s.y_test, scores)
        ax.plot(rc, p, color=COLORS[r.name], label=f"{r.name} (PR-AUC {r.test['pr_auc']:.3f})")
    ax.axhline(s.y_test.mean(), color=style.GRAY, linestyle=":", linewidth=1)
    ax.text(0.02, s.y_test.mean() + 0.015, f"No-skill baseline ({s.y_test.mean():.0%} churn)",
            fontsize=8.5, color=style.TEXT_2)
    ax.axvline(TARGET_RECALL, color=style.TEXT_2, linestyle="--", linewidth=1)
    t = best.test
    ax.plot([t["recall"]], [t["precision"]], "o", markersize=9, color=COLORS[best.name],
            markeredgecolor="white", markeredgewidth=2, zorder=5)
    ax.annotate(
        f"Chosen operating point ({best.name})\nrecall {t['recall']:.1%}, precision {t['precision']:.1%}",
        (t["recall"], t["precision"]), xytext=(0.30, 0.42), fontsize=8.5,
        arrowprops={"arrowstyle": "-", "color": style.TEXT_2, "linewidth": 1},
    )
    ax.set_xlim(0, 1.01)
    ax.set_ylim(0, 1.01)
    ax.set_xlabel("Recall (share of churners caught)")
    ax.set_ylabel("Precision (share of flags that churn)")
    ax.set_title("Precision-recall on the held-out test set")
    ax.legend(loc="upper right", fontsize=8.5)
    fig.savefig(path)
    plt.close(fig)


def plot_threshold_sweep(best: Result, s: Split, path: Path) -> None:
    scores = best.model.predict_proba(s.X_val)[:, 1]
    ths = np.linspace(0.02, 0.9, 89)
    rec = [recall_score(s.y_val, scores >= t) for t in ths]
    prec = [precision_score(s.y_val, scores >= t, zero_division=0) for t in ths]
    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    ax.plot(ths, rec, color=style.BLUE)
    ax.plot(ths, prec, color=style.ORANGE)
    ax.text(ths[-1] + 0.01, rec[-1], "Recall", color=style.TEXT, va="center", fontsize=9)
    ax.text(ths[-1] + 0.01, prec[-1], "Precision", color=style.TEXT, va="center", fontsize=9)
    ax.axvline(best.threshold, color=style.TEXT_2, linestyle="--", linewidth=1)
    ax.axvline(0.5, color=style.GRAY, linestyle=":", linewidth=1)
    ax.text(best.threshold + 0.01, 0.05, f"chosen {best.threshold:.2f}", fontsize=8.5, color=style.TEXT_2)
    ax.text(0.51, 0.05, "default 0.50", fontsize=8.5, color=style.TEXT_2)
    ax.set_xlim(0, 1.0)
    ax.set_ylim(0, 1.02)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.set_xlabel("Decision threshold (predicted churn probability)")
    ax.set_title(f"{best.name}: threshold trade-off on the validation set")
    fig.savefig(path)
    plt.close(fig)


def plot_confusion(best: Result, path: Path) -> None:
    t = best.test
    cm = np.array([[t["tn"], t["fp"]], [t["fn"], t["tp"]]])
    fig, ax = plt.subplots(figsize=(4.6, 3.8))
    ax.imshow(cm, cmap="Blues")
    labels = [["True negative", "False positive"], ["Missed churner", "Caught churner"]]
    for i in range(2):
        for j in range(2):
            ax.text(j, i, f"{cm[i, j]:,}\n{labels[i][j]}", ha="center", va="center",
                    color="white" if cm[i, j] > cm.max() / 2 else style.TEXT, fontsize=10)
    ax.set_xticks([0, 1], ["Predicted stay", "Predicted churn"])
    ax.set_yticks([0, 1], ["Actually stayed", "Actually churned"])
    ax.grid(False)
    ax.set_title(f"Test set, threshold {best.threshold:.2f} (n={cm.sum():,})")
    fig.savefig(path)
    plt.close(fig)


def plot_importance(imp: pd.Series, name: str, path: Path, top: int = 12) -> None:
    s = imp.head(top)[::-1]
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    ax.barh(s.index, s.values, color=style.BLUE, height=0.6)
    ax.set_xlabel("Drop in validation PR-AUC when the column is shuffled")
    ax.set_title(f"{name}: permutation importance (top {top})")
    ax.grid(axis="y", visible=False)
    fig.savefig(path)
    plt.close(fig)


def capture_at_budget(y_true, scores, budgets=(0.1, 0.2, 0.3, 0.4)) -> dict:
    """Share of churners caught if you can only contact the top-k% riskiest customers."""
    y = np.asarray(y_true)[np.argsort(-np.asarray(scores))]
    out = {}
    for b in budgets:
        k = int(round(b * len(y)))
        out[f"top_{int(b * 100)}pct"] = {
            "recall": round(float(y[:k].sum() / y.sum()), 4),
            "precision": round(float(y[:k].mean()), 4),
        }
    return out


def plot_capture(results: list[Result], s: Split, rule: dict, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(6.4, 4.6))
    y = s.y_test.to_numpy()
    xs = np.arange(1, len(y) + 1) / len(y)
    for r in results:
        scores = r.model.predict_proba(s.X_test)[:, 1]
        ax.plot(xs, np.cumsum(y[np.argsort(-scores)]) / y.sum(), color=COLORS[r.name], label=r.name)
    ax.plot([0, 1], [0, 1], color=style.GRAY, linestyle=":", linewidth=1)
    ax.text(0.55, 0.47, "Random contact", fontsize=8.5, color=style.TEXT_2, rotation=33)
    ax.plot([rule["flagged_share"]], [rule["recall"]], "s", markersize=8, color=style.TEXT_2,
            markeredgecolor="white", markeredgewidth=2, zorder=5)
    ax.annotate("Rule: flag all month-to-month", (rule["flagged_share"], rule["recall"]),
                xytext=(0.58, 0.70), fontsize=8.5,
                arrowprops={"arrowstyle": "-", "color": style.TEXT_2, "linewidth": 1})
    ax.axvline(0.2, color=style.GRAY, linestyle="--", linewidth=1)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.01)
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.set_xlabel("Customers contacted, riskiest first")
    ax.set_ylabel("Churners caught")
    ax.set_title("Cumulative gains on the held-out test set")
    ax.legend(loc="lower right", fontsize=8.5)
    fig.savefig(path)
    plt.close(fig)


# ----------------------------------------------------------------------------- main


def run(n_iter: int = N_ITER, out_reports: Path = REPORTS) -> dict:
    style.apply()
    figures = out_reports / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    MODELS.mkdir(exist_ok=True)

    df = add_features(load())
    s = split(df)
    pos_weight = float((s.y_train == 0).sum() / (s.y_train == 1).sum())
    cv = StratifiedKFold(5, shuffle=True, random_state=SEED)

    results: list[Result] = []
    for name, (pipe, grid) in candidates(pos_weight).items():
        t0 = time.time()
        search = RandomizedSearchCV(
            pipe, grid, n_iter=n_iter, scoring="average_precision", cv=cv,
            random_state=SEED, n_jobs=-1, refit=True,
        )
        search.fit(s.X_train, s.y_train)
        r = Result(
            name=name,
            model=search.best_estimator_,
            cv_pr_auc=round(float(search.best_score_), 4),
            best_params={k: (v.item() if isinstance(v, np.generic) else v)
                         for k, v in search.best_params_.items()},
        )
        val_scores = r.model.predict_proba(s.X_val)[:, 1]
        r.threshold = threshold_for_recall(s.y_val, val_scores)
        r.val = metrics(s.y_val, val_scores, r.threshold)
        results.append(r)
        print(f"{name:20s} cv PR-AUC {r.cv_pr_auc:.3f}  val precision@{r.val['recall']:.0%} recall "
              f"{r.val['precision']:.3f}  ({time.time() - t0:.0f}s)")

    # Select on validation only, then touch test.
    best = max(results, key=lambda r: r.val["precision"])
    for r in results:
        test_scores = r.model.predict_proba(s.X_test)[:, 1]
        r.test = metrics(s.y_test, test_scores, r.threshold)
        r.test["at_default_0_5"] = metrics(s.y_test, test_scores, 0.5)

    best_scores = best.model.predict_proba(s.X_test)[:, 1]
    ci = bootstrap_ci(s.y_test, best_scores, best.threshold)

    # Naive rule baseline: flag every month-to-month customer.
    rule = (s.X_test["Contract"] == "Month-to-month").astype(int)
    rule_baseline = {
        "rule": "flag every month-to-month customer",
        "recall": round(recall_score(s.y_test, rule), 4),
        "precision": round(precision_score(s.y_test, rule), 4),
        "flagged_share": round(float(rule.mean()), 4),
    }

    xgb = next(r for r in results if r.name == "XGBoost")
    ablation = feature_ablation(s, xgb.best_params)
    importance = grouped_importance(best.model, s.X_val, s.y_val)
    xgb_importance = grouped_importance(xgb.model, s.X_val, s.y_val)

    plot_pr_curves(results, s, best, figures / "model_pr_curves.png")
    plot_threshold_sweep(best, s, figures / "model_threshold_tradeoff.png")
    plot_confusion(best, figures / "model_confusion_matrix.png")
    plot_importance(importance, best.name, figures / "model_feature_importance.png")
    plot_importance(xgb_importance, "XGBoost", figures / "model_feature_importance_xgboost.png")
    plot_capture(results, s, rule_baseline, figures / "model_cumulative_gains.png")
    joblib.dump({"model": best.model, "threshold": best.threshold}, MODELS / "churn_model.joblib")

    report = {
        "dataset": "IBM Telco Customer Churn (7,043 customers, 26.5% churn)",
        "split": {"train": len(s.y_train), "validation": len(s.y_val), "test": len(s.y_test)},
        "target_recall": TARGET_RECALL,
        "selected_model": best.name,
        "selected_threshold": round(best.threshold, 4),
        "test_at_selected_threshold": best.test,
        "test_bootstrap": ci,
        "test_capture_at_budget": {
            r.name: capture_at_budget(s.y_test, r.model.predict_proba(s.X_test)[:, 1]) for r in results
        },
        "rule_baseline_test": rule_baseline,
        "feature_ablation_cv_pr_auc": ablation,
        "top_features_permutation": importance.head(10).round(4).to_dict(),
        "top_features_permutation_xgboost": xgb_importance.head(10).round(4).to_dict(),
        "models": {
            r.name: {
                "cv_pr_auc": r.cv_pr_auc,
                "best_params": r.best_params,
                "validation": r.val,
                "test": r.test,
            }
            for r in results
        },
    }
    (out_reports / "metrics.json").write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    rep = run()
    t = rep["test_at_selected_threshold"]
    print(f"\nSelected: {rep['selected_model']} @ threshold {rep['selected_threshold']}")
    print(f"Test recall {t['recall']:.1%}  precision {t['precision']:.1%}  "
          f"flagged {t['flagged_share']:.1%}  ROC-AUC {t['roc_auc']:.3f}")
    print(f"95% CI recall {rep['test_bootstrap']['recall_95ci']}  "
          f"precision {rep['test_bootstrap']['precision_95ci']}")
