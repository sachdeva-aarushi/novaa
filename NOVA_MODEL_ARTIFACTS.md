# NOVA — ML Model Artifacts & Status Guide

**Authoritative registry:** `backend/ml/registry/registry.yaml`  
**Runtime contracts:** `backend/ml/runtime/contracts.py`  
**Agent status enum:** `ModelStatus` in `backend/agents/industrial/base.py` (`LOADED`, `MOCK`, `UNAVAILABLE`)

> **Honesty invariant:** None of the four `.joblib` model artifacts are present in this repository workspace. They are **not** fabricated. Runtime health checks (`/health/ready`), `MLAssessmentSummary`, and `AgentAdvisory.model_status` report missing artifacts explicitly as `UNAVAILABLE` (or `MOCK` only when an explicit mock provider is configured).

## Registered Models (from `registry.yaml`)

| Registry Key | Class / Version | Algorithm | Target & Dataset | Feature Schema | Expected Artifact Path | Current Workspace Status |
|---|---|---|---|---|---|---|
| `process_anomaly_detector` | `ProcessAnomalyDetector` `v1.1.0` | PCA + Isolation Forest | Unsupervised anomaly score (TEP Canonical Dataset) | `tep_continuous_process_features_v1` | `artifacts/models/process_anomaly_detector/v1.1.0/model.joblib` | `UNAVAILABLE` |
| `process_fault_classifier` | `ProcessFaultClassifier` `v1.1.0` | XGBoost Multiclass (21 classes) | `fault_class_id_0_to_20` (TEP Canonical Dataset, `data/curated/tep/tep_canonical.csv`) | `tep_156_window_features_v1` (52 vars, window=3) | `artifacts/models/process_fault_classifier/v1.1.0/model.joblib` | `UNAVAILABLE` |
| `furnace_cot_predictor` | `FurnaceCOTPredictor` `v1.1.0` | XGBoost Regression | `coil_outlet_temperature_celsius` (`data/curated/furnace_cot/furnace_cot_canonical.csv`) | `ethylene_cracking_16_features_v1` | `artifacts/models/furnace_cot_predictor/v1.1.0/model.joblib` | `UNAVAILABLE` |
| `tube_temperature_predictor` | `TubeTemperaturePredictor` `v1.1.0` | XGBoost Regression (Synthetic Surrogate) | `TMT` physics-informed synthetic (`data/curated/tube_temperature/tube_temperature_canonical.csv`) | `tube_skin_temperature_17_features_v1` | `artifacts/models/tube_temperature_predictor/v1.1.0/model.joblib` | `UNAVAILABLE` |

## Lifecycle Pipeline

1. **Dataset Preparation:** Place curated CSVs at the exact paths recorded in `registry.yaml` (`data/curated/tep/`, `data/curated/furnace_cot/`, `data/curated/tube_temperature/`). Preserve simulation-run-isolated splits for TEP and chronological 70/15/15 splits for furnace datasets.
2. **Feature Engineering:** Use `backend/ml/features/extractor.py` to match the registered `feature_schema` and feature ordering.
3. **Training & Validation:** Train outside runtime startup, compute the registered evaluation metrics (`roc_auc`/`pr_auc` for anomaly, `macro_f1`/`top_3_accuracy` for fault, `mae_celsius`/`rmse_celsius`/`r2_score` for COT/TMT), and write metrics to `artifacts/evaluation/<model>/<version>/metrics.json`.
4. **Artifact Versioning:** Store serialized `.joblib` bundles at the versioned `artifact_path` declared in `registry.yaml` and update `dataset_hash`, `artifact_sha256`, and `trained_timestamp`.
5. **Model Loading:** Load lazily through `backend/ml/registry/registry.py` and the model wrappers (`backend/ml/anomaly/detector.py`, `backend/ml/fault/classifier.py`, `backend/ml/furnace/cot_predictor.py`, `backend/ml/furnace/tube_temp_predictor.py`). Missing files must transition cleanly to `MLEvidenceStatus.MODEL_NOT_AVAILABLE` / `ModelStatus.UNAVAILABLE`.
6. **Runtime Inference:** All outputs are normalized through `MLEvidence` (`backend/ml/runtime/contracts.py`), never substituting `0.0` for unavailable predictions.
7. **Safety Note:** `TubeTemperaturePredictor` is a physics-informed synthetic surrogate — **not** measured plant TMT and **not** a certified coking detector. All ML outputs are advisory only.
