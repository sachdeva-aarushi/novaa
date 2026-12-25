# NOVA — ML Model Artifacts & Status Guide

**Authoritative registry:** `backend/ml/registry/registry.yaml`  
**Runtime contracts:** `backend/ml/runtime/contracts.py`  
**Agent status enum:** `ModelStatus` in `backend/agents/industrial/base.py` (`LOADED`, `MOCK`, `UNAVAILABLE`)

> **Honesty invariant:** All four `.joblib` model artifacts are now present and verified to load and execute inference. Three are trained on real raw datasets in `data/raw/`. **`tube_temperature_predictor` is explicitly labelled `SYNTHETIC_DATA_TRAINED` (NOT industrially validated, NOT measured plant TMT).**

## Registered Models (from `registry.yaml` & Restored Artifacts)

| Registry Key | Class / Version | Algorithm | Target & Dataset | Feature Schema | Artifact Path | Current Workspace Status | Measured Evaluation Metrics |
|---|---|---|---|---|---|---|---|
| `process_anomaly_detector` | `ProcessAnomalyDetector` `v1.1.0` | PCA + Isolation Forest | Unsupervised anomaly score (`data/raw/tep/d00..d20 + d00_te..d20_te`) | `tep_continuous_process_features_v1` (52 vars) | `artifacts/models/process_anomaly_detector/v1.1.0/model.joblib` | `TRAINED_ARTIFACT_PRESENT` | ROC-AUC `0.8362`, PR-AUC `0.9539`, F1 `0.6707`, Precision `0.9752`, Recall `0.5111`, PCA var `0.9023` |
| `process_fault_classifier` | `ProcessFaultClassifier` `v1.1.0` | XGBoost Multiclass (21 classes) | `fault_number` (`data/raw/tep/d00..d20 + d00_te..d20_te`, 1 run/class raw set) | `tep_156_window_features_v1` (52 vars, window=3) | `artifacts/models/process_fault_classifier/v1.1.0/model.joblib` | `TRAINED_ARTIFACT_PRESENT` | Accuracy `0.6415`, Macro F1 `0.7016`, Weighted F1 `0.6561` |
| `furnace_cot_predictor` | `FurnaceCOTPredictor` `v1.1.0` | XGBoost Regression | `COT` (`data/raw/furnace_cot/ethylene_furnace_30015_samples.xlsx`, SHA-256 matched) | `ethylene_cracking_16_features_v1` | `artifacts/models/furnace_cot_predictor/v1.1.0/model.joblib` | `TRAINED_ARTIFACT_PRESENT` | MAE `1.7161 °C`, RMSE `2.1371 °C`, R² `0.9970` |
| `tube_temperature_predictor` | `TubeTemperaturePredictor` `v1.1.0` | XGBoost Regression | `tube_metal_temperature_c` (`data/raw/tube_temperature/nova_synthetic_tmt_training.csv`, 10,000 rows, `SYNTHETIC_PHYSICS_INSPIRED_NOT_MEASURED`) | 10 process/coking features | `artifacts/models/tube_temperature_predictor/v1.1.0/model.joblib` | **`SYNTHETIC_DATA_TRAINED`** (NOT industrially validated) | MAE `5.3403 °C`, RMSE `6.5211 °C`, R² `0.4865`, P95 abs err `12.6007 °C`, `TMT <= COT` violations `0/1500` |

## Reproducible Training Commands

```powershell
python backend/scripts/train_ml_from_raw.py
python backend/scripts/train_tube_temp_from_synthetic.py
```

Evaluation metrics JSON files are written to `artifacts/evaluation/<model>/v1.1.0/metrics.json`.

## Lifecycle Pipeline

1. **Dataset Preparation:** Place curated CSVs at the exact paths recorded in `registry.yaml` (`data/curated/tep/`, `data/curated/furnace_cot/`, `data/curated/tube_temperature/`). Preserve simulation-run-isolated splits for TEP and chronological 70/15/15 splits for furnace datasets.
2. **Feature Engineering:** Use `backend/ml/features/extractor.py` to match the registered `feature_schema` and feature ordering.
3. **Training & Validation:** Train outside runtime startup, compute the registered evaluation metrics (`roc_auc`/`pr_auc` for anomaly, `macro_f1`/`top_3_accuracy` for fault, `mae_celsius`/`rmse_celsius`/`r2_score` for COT/TMT), and write metrics to `artifacts/evaluation/<model>/<version>/metrics.json`.
4. **Artifact Versioning:** Store serialized `.joblib` bundles at the versioned `artifact_path` declared in `registry.yaml` and update `dataset_hash`, `artifact_sha256`, and `trained_timestamp`.
5. **Model Loading:** Load lazily through `backend/ml/registry/registry.py` and the model wrappers (`backend/ml/anomaly/detector.py`, `backend/ml/fault/classifier.py`, `backend/ml/furnace/cot_predictor.py`, `backend/ml/furnace/tube_temp_predictor.py`). Missing files must transition cleanly to `MLEvidenceStatus.MODEL_NOT_AVAILABLE` / `ModelStatus.UNAVAILABLE`.
6. **Runtime Inference:** All outputs are normalized through `MLEvidence` (`backend/ml/runtime/contracts.py`), never substituting `0.0` for unavailable predictions.
7. **Safety Note:** `TubeTemperaturePredictor` is a physics-informed synthetic surrogate — **not** measured plant TMT and **not** a certified coking detector. All ML outputs are advisory only.
