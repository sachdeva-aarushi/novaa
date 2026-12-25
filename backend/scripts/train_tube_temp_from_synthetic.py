"""
backend/scripts/train_tube_temp_from_synthetic.py — Train TubeTemperaturePredictor
from data/raw/tube_temperature/nova_synthetic_tmt_training.csv.

HONESTY & PROVENANCE:
  - Model status: SYNTHETIC_DATA_TRAINED (NOT industrially validated)
  - Target: tube_metal_temperature_c (synthetic physics-based training data)
  - Never represent synthetic predictions as measured plant TMT.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.preprocessing import StandardScaler

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
RAW_CSV = REPO_ROOT / "data" / "raw" / "tube_temperature" / "nova_synthetic_tmt_training.csv"
CURATED_CSV = REPO_ROOT / "data" / "curated" / "tube_temperature" / "tube_temperature_canonical.csv"
OUT_DIR = REPO_ROOT / "artifacts" / "models" / "tube_temperature_predictor" / "v1.1.0"
EVAL_DIR = REPO_ROOT / "artifacts" / "evaluation" / "tube_temperature_predictor" / "v1.1.0"

FEATURE_COLS = [
    "tube_position",
    "feed_flow_tph",
    "steam_to_hydrocarbon_ratio",
    "fuel_gas_flow_kg_s",
    "bridgewall_temperature_c",
    "coil_outlet_temperature_c",
    "furnace_draft_kpa",
    "process_pressure_mpa",
    "estimated_coke_thickness_mm",
    "heat_flux_kw_m2",
]
TARGET_COL = "tube_metal_temperature_c"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    df = pd.read_csv(RAW_CSV)
    missing = [c for c in FEATURE_COLS + [TARGET_COL] if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")
    null_count = int(df[FEATURE_COLS + [TARGET_COL]].isna().sum().sum())
    if null_count > 0:
        raise ValueError(f"Dataset contains {null_count} null values in feature/target columns")

    origins = sorted(df["data_origin"].dropna().unique().tolist()) if "data_origin" in df.columns else ["SYNTHETIC"]

    # Sort chronologically if timestamp present
    if "timestamp" in df.columns:
        df = df.sort_values("timestamp").reset_index(drop=True)

    CURATED_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(CURATED_CSV, index=False)
    ds_hash = sha256_file(CURATED_CSV)

    n = len(df)
    n_train = int(n * 0.70)
    n_val = int(n * 0.15)
    X_train_raw = df.iloc[:n_train][FEATURE_COLS]
    y_train = df.iloc[:n_train][TARGET_COL].values
    X_val_raw = df.iloc[n_train : n_train + n_val][FEATURE_COLS]
    y_val = df.iloc[n_train : n_train + n_val][TARGET_COL].values
    X_test_raw = df.iloc[n_train + n_val :][FEATURE_COLS]
    y_test = df.iloc[n_train + n_val :][TARGET_COL].values
    cot_test = df.iloc[n_train + n_val :]["coil_outlet_temperature_c"].values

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
    abs_err = np.abs(y_test - preds)
    phys_violations = int(np.sum(preds <= cot_test))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    artifact_path = OUT_DIR / "model.joblib"
    joblib.dump(
        {
            "model": model,
            "scaler": scaler,
            "feature_names": FEATURE_COLS,
            "target_name": TARGET_COL,
            "version": "v1.1.0",
            "validation_label": "SYNTHETIC_DATA_TRAINED",
            "industrially_validated": False,
            "data_origin": origins,
            "dataset_sha256": f"sha256:{ds_hash}",
            "trained_at": datetime.now(timezone.utc).isoformat(),
        },
        artifact_path,
    )

    metrics = {
        "model": "tube_temperature_predictor",
        "version": "v1.1.0",
        "validation_label": "SYNTHETIC_DATA_TRAINED",
        "industrially_validated": False,
        "data_origin": origins,
        "dataset": str(RAW_CSV.relative_to(REPO_ROOT)),
        "dataset_sha256": f"sha256:{ds_hash}",
        "samples_total": int(n),
        "train_samples": int(len(y_train)),
        "val_samples": int(len(y_val)),
        "test_samples": int(len(y_test)),
        "mae_celsius": round(mae, 4),
        "rmse_celsius": round(rmse, 4),
        "r2_score": round(r2, 4),
        "p95_abs_error_celsius": round(float(np.percentile(abs_err, 95)), 4),
        "physical_constraint_violations_tmt_le_cot": phys_violations,
        "tmt_range_c": [round(float(df[TARGET_COL].min()), 2), round(float(df[TARGET_COL].max()), 2)],
        "artifact_path": str(artifact_path.relative_to(REPO_ROOT)),
        "artifact_sha256": sha256_file(artifact_path),
    }
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    (EVAL_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
