"""
backend/scripts/train_ml_from_raw.py — Restore real ML artifacts from local raw datasets.

Uses ONLY genuine raw datasets already present in this repository:
  1. data/raw/furnace_cot/ethylene_furnace_30015_samples.xlsx -> FurnaceCOTPredictor
  2. data/raw/tep/d00..d20.dat & d00_te..d20_te.dat -> ProcessAnomalyDetector & ProcessFaultClassifier

TubeTemperaturePredictor is intentionally NOT trained on fabricated targets here;
it requires its documented physics-informed synthetic surrogate dataset.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)
from sklearn.preprocessing import StandardScaler

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_furnace_cot_model() -> Dict[str, object]:
    raw_xlsx = REPO_ROOT / "data" / "raw" / "furnace_cot" / "ethylene_furnace_30015_samples.xlsx"
    curated_csv = REPO_ROOT / "data" / "curated" / "furnace_cot" / "furnace_cot_canonical.csv"
    curated_csv.parent.mkdir(parents=True, exist_ok=True)

    df = pd.read_excel(raw_xlsx)
    df.to_csv(curated_csv, index=False)
    ds_hash = sha256_file(curated_csv)

    target_col = "COT"
    feature_cols = [c for c in df.columns if c != target_col]

    n = len(df)
    n_train = int(n * 0.70)
    n_val = int(n * 0.15)
    X_train_raw = df.iloc[:n_train][feature_cols]
    y_train = df.iloc[:n_train][target_col].values
    X_val_raw = df.iloc[n_train : n_train + n_val][feature_cols]
    y_val = df.iloc[n_train : n_train + n_val][target_col].values
    X_test_raw = df.iloc[n_train + n_val :][feature_cols]
    y_test = df.iloc[n_train + n_val :][target_col].values

    scaler = StandardScaler()
    X_train = scaler.fit_transform(X_train_raw)
    X_val = scaler.transform(X_val_raw)
    X_test = scaler.transform(X_test_raw)

    model = xgb.XGBRegressor(
        n_estimators=400,
        learning_rate=0.05,
        max_depth=6,
        subsample=0.8,
        colsample_bytree=0.8,
        random_state=42,
        n_jobs=4,
    )
    model.fit(X_train, y_train, eval_set=[(X_val, y_val)], verbose=False)
    preds = model.predict(X_test)

    mae = float(mean_absolute_error(y_test, preds))
    rmse = float(np.sqrt(mean_squared_error(y_test, preds)))
    r2 = float(r2_score(y_test, preds))

    out_dir = REPO_ROOT / "artifacts" / "models" / "furnace_cot_predictor" / "v1.1.0"
    out_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = out_dir / "model.joblib"
    joblib.dump(
        {
            "model": model,
            "scaler": scaler,
            "feature_names": feature_cols,
            "target_name": target_col,
            "version": "v1.1.0",
            "dataset_sha256": f"sha256:{ds_hash}",
            "trained_at": datetime.now(timezone.utc).isoformat(),
        },
        artifact_path,
    )

    metrics = {
        "model": "furnace_cot_predictor",
        "version": "v1.1.0",
        "dataset": str(raw_xlsx.relative_to(REPO_ROOT)),
        "dataset_sha256": f"sha256:{ds_hash}",
        "samples_total": int(n),
        "train_samples": int(len(y_train)),
        "val_samples": int(len(y_val)),
        "test_samples": int(len(y_test)),
        "mae_celsius": round(mae, 4),
        "rmse_celsius": round(rmse, 4),
        "r2_score": round(r2, 4),
        "artifact_path": str(artifact_path.relative_to(REPO_ROOT)),
        "artifact_sha256": sha256_file(artifact_path),
    }
    eval_path = REPO_ROOT / "artifacts" / "evaluation" / "furnace_cot_predictor" / "v1.1.0" / "metrics.json"
    eval_path.parent.mkdir(parents=True, exist_ok=True)
    eval_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def _load_tep_matrix(path: Path) -> np.ndarray:
    mat = np.loadtxt(path)
    if mat.shape[0] == 52 and mat.shape[1] != 52:
        mat = mat.T
    return mat


def _window_features(mat: np.ndarray, window: int = 3) -> np.ndarray:
    raw = mat
    mean = np.zeros_like(mat)
    delta = np.zeros_like(mat)
    for i in range(len(mat)):
        lo = max(0, i - window + 1)
        mean[i] = mat[lo : i + 1].mean(axis=0)
        if i > 0:
            delta[i] = mat[i] - mat[i - 1]
    return np.hstack([raw, mean, delta])


def build_tep_models() -> Dict[str, Dict[str, object]]:
    raw_dir = REPO_ROOT / "data" / "raw" / "tep"
    curated_csv = REPO_ROOT / "data" / "curated" / "tep" / "tep_canonical.csv"
    curated_csv.parent.mkdir(parents=True, exist_ok=True)

    cols = [f"xmeas_{i}" for i in range(1, 42)] + [f"xmv_{j}" for j in range(1, 12)]

    train_mats: List[np.ndarray] = []
    train_y: List[np.ndarray] = []
    test_mats: List[np.ndarray] = []
    test_y: List[np.ndarray] = []
    rows_for_csv: List[pd.DataFrame] = []

    for fault_id in range(0, 21):
        tr_file = raw_dir / f"d{fault_id:02d}.dat"
        te_file = raw_dir / f"d{fault_id:02d}_te.dat"
        if not tr_file.exists() or not te_file.exists():
            continue
        m_tr = _load_tep_matrix(tr_file)
        m_te = _load_tep_matrix(te_file)

        # In Chiang/Russell/Braatz TEP test sets, fault begins at sample 160 (0-indexed)
        y_tr = np.full(len(m_tr), fault_id, dtype=int)
        y_te = np.full(len(m_te), fault_id, dtype=int)
        if fault_id > 0:
            y_te[:160] = 0

        train_mats.append(m_tr)
        train_y.append(y_tr)
        test_mats.append(m_te)
        test_y.append(y_te)

        df_tr = pd.DataFrame(m_tr, columns=cols)
        df_tr["fault_number"] = y_tr
        df_tr["split"] = "train"
        df_tr["sample_index"] = np.arange(len(m_tr))
        rows_for_csv.append(df_tr)

    df_all = pd.concat(rows_for_csv, ignore_index=True)
    df_all.to_csv(curated_csv, index=False)
    ds_hash = sha256_file(curated_csv)

    # ── Model 1: ProcessAnomalyDetector (PCA + IsolationForest on fault-free d00) ──
    X_normal_tr = train_mats[0]
    scaler_a = StandardScaler().fit(X_normal_tr)
    Z_normal_tr = scaler_a.transform(X_normal_tr)

    pca = PCA(n_components=0.90, random_state=42).fit(Z_normal_tr)
    iso = IsolationForest(n_estimators=200, contamination=0.02, random_state=42).fit(Z_normal_tr)

    X_te_all = np.vstack(test_mats)
    y_te_all = np.concatenate(test_y)
    y_te_bin = (y_te_all > 0).astype(int)
    Z_te = scaler_a.transform(X_te_all)

    T_te = pca.transform(Z_te)
    Z_hat = pca.inverse_transform(T_te)
    spe_q = np.sum((Z_te - Z_hat) ** 2, axis=1)
    iso_score = -iso.decision_function(Z_te)
    # Combined normalized score
    combined_score = (spe_q / (np.percentile(spe_q, 99) + 1e-9)) * 0.6 + (iso_score - iso_score.min()) / (iso_score.max() - iso_score.min() + 1e-9) * 0.4
    thresh = float(np.percentile(combined_score[y_te_bin == 0], 95))
    preds_bin = (combined_score >= thresh).astype(int)

    anom_dir = REPO_ROOT / "artifacts" / "models" / "process_anomaly_detector" / "v1.1.0"
    anom_dir.mkdir(parents=True, exist_ok=True)
    anom_path = anom_dir / "model.joblib"
    joblib.dump(
        {
            "scaler": scaler_a,
            "pca": pca,
            "isolation_forest": iso,
            "threshold": thresh,
            "feature_names": cols,
            "version": "v1.1.0",
            "dataset_sha256": f"sha256:{ds_hash}",
            "trained_at": datetime.now(timezone.utc).isoformat(),
        },
        anom_path,
    )
    anom_metrics = {
        "model": "process_anomaly_detector",
        "version": "v1.1.0",
        "dataset": "data/raw/tep/d00..d20 + d00_te..d20_te",
        "dataset_sha256": f"sha256:{ds_hash}",
        "train_normal_samples": int(len(X_normal_tr)),
        "test_samples": int(len(y_te_bin)),
        "roc_auc": round(float(roc_auc_score(y_te_bin, combined_score)), 4),
        "pr_auc": round(float(average_precision_score(y_te_bin, combined_score)), 4),
        "precision": round(float(precision_score(y_te_bin, preds_bin, zero_division=0)), 4),
        "recall": round(float(recall_score(y_te_bin, preds_bin, zero_division=0)), 4),
        "f1_score": round(float(f1_score(y_te_bin, preds_bin, zero_division=0)), 4),
        "pca_variance_explained": round(float(pca.explained_variance_ratio_.sum()), 4),
        "artifact_path": str(anom_path.relative_to(REPO_ROOT)),
        "artifact_sha256": sha256_file(anom_path),
    }
    ep_a = REPO_ROOT / "artifacts" / "evaluation" / "process_anomaly_detector" / "v1.1.0" / "metrics.json"
    ep_a.parent.mkdir(parents=True, exist_ok=True)
    ep_a.write_text(json.dumps(anom_metrics, indent=2), encoding="utf-8")

    # ── Model 2: ProcessFaultClassifier (XGBoost 21-class, 156 windowed features) ──
    Xf_tr = np.vstack([_window_features(m) for m in train_mats])
    yf_tr = np.concatenate(train_y)
    Xf_te = np.vstack([_window_features(m) for m in test_mats])
    yf_te = np.concatenate(test_y)

    scaler_f = StandardScaler().fit(Xf_tr)
    clf = xgb.XGBClassifier(
        n_estimators=100,
        max_depth=5,
        learning_rate=0.1,
        objective="multi:softprob",
        num_class=21,
        random_state=42,
        n_jobs=4,
    )
    clf.fit(scaler_f.transform(Xf_tr), yf_tr, verbose=False)
    yp = clf.predict(scaler_f.transform(Xf_te))

    fault_dir = REPO_ROOT / "artifacts" / "models" / "process_fault_classifier" / "v1.1.0"
    fault_dir.mkdir(parents=True, exist_ok=True)
    fault_path = fault_dir / "model.joblib"
    joblib.dump(
        {
            "model": clf,
            "scaler": scaler_f,
            "window_size": 3,
            "n_classes": 21,
            "base_features": cols,
            "version": "v1.1.0",
            "dataset_sha256": f"sha256:{ds_hash}",
            "trained_at": datetime.now(timezone.utc).isoformat(),
        },
        fault_path,
    )
    fault_metrics = {
        "model": "process_fault_classifier",
        "version": "v1.1.0",
        "dataset": "data/raw/tep/d00..d20 + d00_te..d20_te (1 run/class raw set)",
        "dataset_sha256": f"sha256:{ds_hash}",
        "train_samples": int(len(yf_tr)),
        "test_samples": int(len(yf_te)),
        "accuracy": round(float(accuracy_score(yf_te, yp)), 4),
        "macro_f1": round(float(f1_score(yf_te, yp, average="macro", zero_division=0)), 4),
        "weighted_f1": round(float(f1_score(yf_te, yp, average="weighted", zero_division=0)), 4),
        "artifact_path": str(fault_path.relative_to(REPO_ROOT)),
        "artifact_sha256": sha256_file(fault_path),
    }
    ep_f = REPO_ROOT / "artifacts" / "evaluation" / "process_fault_classifier" / "v1.1.0" / "metrics.json"
    ep_f.parent.mkdir(parents=True, exist_ok=True)
    ep_f.write_text(json.dumps(fault_metrics, indent=2), encoding="utf-8")

    return {"anomaly": anom_metrics, "fault": fault_metrics}


def main() -> int:
    print("=== Training FurnaceCOTPredictor from raw 30,015-sample Excel dataset ===")
    cot_m = build_furnace_cot_model()
    print(json.dumps(cot_m, indent=2))

    print("\n=== Training TEP AnomalyDetector & FaultClassifier from raw .dat files ===")
    tep_m = build_tep_models()
    print(json.dumps(tep_m, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
