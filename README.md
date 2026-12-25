# NOVA
### Industrial Operational Intelligence and Supervisory Decision Support

![NOVA System Banner](assets/banner.png)

## Overview

NOVA is an industrial supervisory intelligence system designed for continuous-process environments such as petrochemical refineries, chemical plants and industrial processing facilities.

It combines plant-state monitoring, machine learning, deterministic risk assessment, specialized AI agents and persistent industrial knowledge to help operators identify emerging risks before individual process deviations become larger operational incidents.

Rather than evaluating isolated alarms and sensor thresholds, NOVA considers broader operational context. It correlates process conditions, equipment health, alarms, maintenance activity and permit-related information to identify compound hazards and generate evidence-backed recommendations.

NOVA follows a human-in-the-loop operating model. It provides intelligence, explanations and decision support while keeping operational authority with qualified personnel.

## The Problem

Industrial facilities generate large volumes of operational data across sensors, control systems, equipment monitoring, maintenance records and safety workflows. These information sources are often disconnected.

Conventional monitoring systems primarily evaluate individual process variables against predefined thresholds. This creates several challenges:

- **Isolated monitoring:** Multiple moderate deviations may occur simultaneously without triggering an individual critical alarm.
- **Context blindness:** A sensor reading alone does not explain the operating mode, equipment condition or surrounding maintenance activity.
- **Alarm fatigue:** Large volumes of notifications make it difficult to distinguish important developments from routine events.
- **Disconnected knowledge:** Historical incidents, engineering procedures and lessons learned are not always available alongside current operating conditions.
- **Limited explainability:** Individual predictions may identify unusual behaviour without providing operators with a consolidated explanation of the underlying evidence.

The result is a gap between detecting an abnormal signal and understanding its potential operational significance.

## The Solution

NOVA addresses this gap through a unified industrial intelligence pipeline.

It processes plant telemetry and operational inputs, establishes a canonical view of plant conditions, executes specialized machine learning models and evaluates compound risk through deterministic rules.

When relevant conditions are detected, NOVA creates an operational case, assembles supporting evidence and coordinates specialized industrial agents to investigate the situation.

Its supervisory workflows monitor developing conditions, correlate multiple signals, manage alert escalation and support post-incident learning. Operators receive structured advisories through the web interface and voice-enabled copilot, with supporting evidence and traceable reasoning.

## Screenshots & Product Walkthrough

### Interactive 3D Plant Twin
Explore the industrial facility through an interactive 3D representation with equipment-level visualization and risk indicators.

![NOVA 3D Plant Twin](assets/screenshots/plant_twin.jpeg)

### Equipment Intelligence
Inspect individual assets, monitor sensor readings, view operating conditions and explore their corresponding 3D equipment models.

![NOVA Equipment Intelligence](assets/screenshots/equipment_intelligence.jpeg)

### Risk Detection
Immediately alerts the supervisor to abnormal plant conditions with supporting evidence and suggested actions.


![NOVA Risk Detection](assets/screenshots/risk_detection.jpeg)

### NOVA Copilot
Investigate operational abnormalities, retrieve supporting evidence, understand potential causes and review advisory actions through NOVA's conversational interface.

![NOVA Copilot](assets/screenshots/nova_copilot.jpeg)

**Detect the deviation, understand the context, evaluate the risk and support the human decision.**

## Core Features

### 1. Industrial Context and Telemetry Monitoring

- Centralized plant topology and equipment representation.
- Continuous telemetry processing through a bounded asynchronous EventBus.
- Canonical asset identification and operational state tracking.
- Data-quality and provenance classification.
- Real-time event propagation to connected frontend clients.
- Provider interfaces for telemetry, alarms, permits, maintenance and operational context.

### 2. Deterministic Compound-Risk Assessment

NOVA evaluates multiple operational dimensions rather than relying exclusively on individual sensor thresholds. Its risk engine considers process anomaly scores, equipment degradation, alarm severity, active work permits, simultaneous operations (SIMOPS), personnel exposure information and equipment criticality.

Risk classification is calculated through deterministic, auditable logic. Generative AI agents cannot independently assign or override the authoritative risk score.

### 3. Specialized Industrial Intelligence Agents

NOVA coordinates four domain-specific agents through a centralized orchestration layer.

| Agent | Responsibility |
|---|---|
| Anomaly Intelligence Agent | Interprets process anomalies and identifies unusual operating behaviour. |
| Fault Diagnosis Agent | Examines fault classifications and generates potential process fault explanations. |
| COT Monitor Agent | Evaluates furnace Coil Outlet Temperature predictions and thermal deviations. |
| Tube Integrity Agent | Examines tube-temperature estimates and potential thermal irregularities, subject to model limitations. |

Agents produce structured advisories containing findings, supporting evidence, confidence or model status, and relevant recommendations. They do not control industrial equipment or independently authorize operational actions.

### 4. Operational Episodes and Evidence Packages

NOVA correlates related observations into stateful operational episodes. Each episode follows a managed lifecycle from detection and investigation through escalation, mitigation, resolution and closure.

A canonical EvidencePackage consolidates operational context, sensor observations and provenance, ML outputs and model status, deterministic risk assessments, related alarms and permits, and relevant historical knowledge.

This gives operators a consistent evidence base for understanding and reviewing an incident.

### 5. Autonomous Supervisory Monitoring

- Compound-hazard correlation across multiple operational signals.
- Alert deduplication and severity escalation.
- Notification fatigue controls and cooldown policies.
- Alert acknowledgement and resolution workflows.
- Human approval for consequential actions.
- Post-incident debriefing and verified lesson capture.

Autonomous monitoring does not mean autonomous plant control. Consequential decisions remain subject to policy enforcement and human authorization.

### 6. Industrial Knowledge and Persistent Memory

NOVA integrates retrieval-augmented generation (RAG) with persistent industrial knowledge.

Its knowledge system uses Supabase PostgreSQL and pgvector to support semantic retrieval across engineering knowledge, historical incidents, near misses, verified lessons learned and industrial risk patterns.

Embeddings use `BAAI/bge-small-en-v1.5` with a 384-dimensional vector schema. Document ingestion preserves source and version metadata. Supervisory lessons require explicit verification and approval before being written back to persistent memory.

Retrieved information is distinguished from live operational facts, historical evidence, model inference and unknown information.

### 7. Voice-Enabled Industrial Copilot

The voice copilot uses operational context, active cases and retrieved industrial knowledge to respond to operator queries.

Implemented capabilities include streaming speech interaction, session isolation, interruption handling, per-session cancellation and barge-in, voice failure isolation and latency instrumentation. Gnani is the configured speech provider for speech-to-text and text-to-speech.

### 8. Prediction, Historical Replay and Counterfactual Simulation

NOVA supports process prediction, cross-asset correlation analysis, historical incident replay, baseline-versus-counterfactual comparison and sandboxed scenario inputs involving operating modes, permits and setpoints.

Counterfactual scenarios operate on isolated copies of plant state and do not modify live operational state. Predictions and correlations include assumptions and uncertainty information. Statistical correlation is not presented as proof of causation.

### 9. Interactive Operator Interface

The frontend provides an industrial operations workspace with plant overview and risk visibility, command center and equipment monitoring, an interactive 3D digital plant twin, alerts and operational cases, analytics and historical information, equipment inspection views, and a dedicated Talk to NOVA voice copilot.

The digital twin visualizes canonical plant topology, equipment and operational state.

## Unique Selling Proposition

NOVA connects isolated industrial signals into a unified, evidence-backed supervisory understanding of plant conditions.

Rather than presenting another collection of dashboards, predictions or conversational AI responses, NOVA combines:

1. **Contextual intelligence:** Understands process conditions alongside equipment and operational context.
2. **Compound-risk detection:** Identifies combinations of moderate deviations that may collectively represent significant hazards.
3. **Specialized industrial reasoning:** Uses domain-specific agents instead of relying on one general-purpose model for every task.
4. **Deterministic safety governance:** Keeps risk calculations, policy enforcement and authorization outside generative model control.
5. **Persistent operational learning:** Connects current investigations with engineering knowledge, historical incidents and verified lessons.

The result is a supervisory intelligence layer between raw plant information and human operational decisions.

## Architecture and System Design

NOVA follows a modular FastAPI monolith architecture. Its internal services have defined responsibilities while sharing canonical contracts, plant state and event-processing infrastructure.

### High-Level Architecture

```mermaid
flowchart TD
    A["Plant Telemetry and Operational Inputs"]
    A --> B["Provider and Ingestion Layer"]
    B --> C["Canonical Plant State and EventBus"]
    C --> D["Operational Context Engine"]
    C --> E["Machine Learning Runtime"]
    E --> D
    D --> F["Deterministic Risk Engine"]
    F --> G["Operational Episode Engine"]
    G --> H["EvidencePackage Builder"]
    H --> I["Industrial Agent Orchestrator"]
    I --> J["Anomaly Intelligence Agent"]
    I --> K["Fault Diagnosis Agent"]
    I --> L["COT Monitor Agent"]
    I --> M["Tube Integrity Agent"]
    J --> N["Policy Engine and SafetyGuard"]
    K --> N
    L --> N
    M --> N
    N --> O["Runtime Orchestrator"]
    O --> P["Human Approval and Audit"]
    O --> Q["REST API and WebSocket"]
    P --> Q
    Q --> R["Operator Dashboard and 3D Digital Twin"]
    Q --> S["Voice Copilot"]
    D <--> T["Supabase PostgreSQL and pgvector"]
    H <--> T
```

### End-to-End Processing Flow

1. Plant telemetry and available operational inputs enter through provider interfaces.
2. The EventBus distributes typed events to subscribed services.
3. PlantStateService maintains the canonical operational state.
4. The ML runtime executes available model adapters and normalizes their outputs.
5. OperationalContextBuilder assembles context with data-quality and provenance information.
6. The deterministic risk engine evaluates compound operational conditions.
7. EpisodeEngine correlates relevant observations and manages operational cases.
8. EvidencePackage assembly consolidates the information required for investigation.
9. Specialized industrial agents generate domain-specific findings and recommendations.
10. PolicyEngine and SafetyGuard validate workflow transitions and enforce the advisory-only boundary.
11. RuntimeOrchestrator manages case progression, approvals and audit records.
12. The frontend receives updated operational information through REST and WebSocket interfaces.

### Architectural Principles

| Principle | Implementation |
|---|---|
| Single source of truth | Canonical plant topology, shared operational state and typed contracts. |
| Event-driven processing | Bounded asynchronous EventBus with event identifiers and trace propagation. |
| Deterministic risk authority | Risk calculations remain in the industrial risk engine. |
| Agent specialization | Domain-specific agents coordinated by one orchestrator. |
| Human governance | Policy-controlled workflows and explicit approval requirements. |
| Evidence traceability | Structured evidence packages and operational audit records. |
| Graceful degradation | Explicit unavailable and error states instead of fabricated outputs. |
| Simulation isolation | Counterfactual scenarios cannot mutate live plant state. |

## Technology Stack

| Layer | Technologies |
|---|---|
| Backend | Python, FastAPI, Uvicorn |
| API and Contracts | Pydantic, REST, WebSockets |
| Event Processing | Custom asynchronous EventBus |
| Machine Learning | scikit-learn, XGBoost, pandas, NumPy |
| Model Artifacts | Joblib, YAML |
| LLM Providers | Groq, NVIDIA |
| Knowledge and Memory | Supabase, PostgreSQL, pgvector |
| Embeddings | Sentence Transformers, BGE-small |
| Speech | Gnani STT/TTS integration |
| Frontend | React, TypeScript, Vite |
| State Management | Zustand |
| 3D Visualization | Three.js, React Three Fiber |
| Styling | Tailwind CSS |
| Testing | pytest, pytest-asyncio, frontend type-check and production build |

## Machine Learning Implementation

NOVA uses a standardized ML runtime to load model artifacts, execute inference and normalize results into a common evidence contract.

| Model | Approach | Dataset / Source | Reported Evaluation |
|---|---|---|---|
| Process Anomaly Detector | PCA and Isolation Forest | Tennessee Eastman Process benchmark | ROC-AUC: 0.8055, PR-AUC: 0.6758 |
| Process Fault Classifier | 21-class XGBoost | Tennessee Eastman Process benchmark | Accuracy: 80.28%, Macro F1: 0.8164 |
| Furnace COT Predictor | XGBoost regression | 30,015 furnace telemetry records | MAE: 1.6601°C, RMSE: 2.0679°C, R²: 0.9972 |
| Tube Temperature Soft Sensor | Tube-temperature prediction pipeline | Physics-informed synthetic target data | Artifact wrapper verified; physical calibration remains outstanding |

The TEP models use simulation-run-isolated evaluation splits to reduce temporal data leakage.

Model outputs are accompanied by their version, status, prediction, quality and provenance. Missing or unavailable model outputs are not silently replaced with fabricated numerical predictions.

## Repository Structure

```text
novaa/
├── backend/
│   ├── agents/industrial/
│   ├── api/
│   ├── bus/
│   ├── db/
│   ├── llm/
│   ├── memory/
│   ├── ml/
│   ├── models/
│   ├── policy_engine/
│   ├── services/
│   ├── simulator/
│   ├── voice/
│   ├── tests/
│   └── main.py
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── services/
│   │   ├── stores/
│   │   └── App.tsx
│   └── package.json
├── artifacts/
│   └── models/
├── data/
├── docs/
├── ml_training/
├── assets/
├── .env.example
├── requirements.txt
├── NOVA_MASTER_ARCHITECTURE.md
├── NOVA_DEVELOPMENT_RULES.md
├── NOVA_PHASE_TRACKER.md
└── README.md
```

## Implementation and Local Setup

### Prerequisites

- Python 3.10 or compatible project-supported version.
- Node.js and npm.
- Git.
- Supabase project with PostgreSQL and pgvector enabled.
- API credentials for the configured LLM and speech providers.

### 1. Clone the Repository

```bash
git clone https://github.com/sachdeva-aarushi/novaa.git
cd novaa
```

### 2. Set Up the Backend

```bash
python -m venv venv
```

Activate the environment:

**Windows**

```bash
venv\Scripts\activate
```

**Linux/macOS**

```bash
source venv/bin/activate
```

Install dependencies:

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Set Up the Frontend

```bash
cd frontend
npm install
cd ..
```

### 4. Configure Environment Variables

Create a local environment file:

**Windows**

```powershell
Copy-Item .env.example .env
```

**Linux/macOS**

```bash
cp .env.example .env
```

Configure the required values using `.env.example` as the reference. This includes the relevant Supabase connection settings, LLM provider credentials, speech provider credentials, application configuration and frontend origin.

Keep credentials in the backend environment. Never commit `.env` or expose provider keys in frontend code.

### 5. Start the Backend

From the repository root:

```bash
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

Backend: `http://localhost:8000`

API documentation: `http://localhost:8000/docs`

### 6. Start the Frontend

In a separate terminal:

```bash
cd frontend
npm run dev
```

Frontend: `http://localhost:5173`

## Verification and Implementation Status

The final Phase 10 verification recorded:

| Verification | Result |
|---|---|
| Backend regression suite | 107 passed, 3 warnings |
| Frontend TypeScript type-check | Passed |
| Frontend production build | Passed |
| ML model artifact loading | 4 of 4 wrappers loaded |
| Supabase PostgreSQL and pgvector | Verified available |
| Knowledge seed data | 69 documents verified |
| Groq integration | Verified |
| NVIDIA integration | Verified |
| Gnani TTS integration | Verified |
| Cold application import | Zero network calls |
| Source-tree secret scan | Zero detected hits |

These results describe the recorded verification environment and should not be interpreted as certification of a live industrial deployment.

## Data Provenance and Operational Limitations

NOVA distinguishes between observed information, model predictions, derived values, historical evidence and simulated inputs. This distinction is important when interpreting its outputs.

### Synthetic and Benchmark Data

**Tennessee Eastman Process models**

The anomaly detector and fault classifier use the Tennessee Eastman Process benchmark dataset. TEP is a simulated chemical-process benchmark, not a dataset collected from a live NOVA-connected industrial facility.

Its evaluation metrics demonstrate performance on the benchmark evaluation setup. They do not establish equivalent performance on every real industrial plant.

**Tube temperature model**

The tube-temperature training pipeline uses physics-informed synthetic target values generated from radial heat-transfer calculations.

These targets are not actual tube-metal temperature measurements collected from physical furnace thermocouples or infrared instruments.

The model must not be treated as a calibrated tube-integrity, coking or metallurgical-life assessment system without appropriate physical measurements, site-specific validation and calibration.

**Plant simulation and demonstration data**

NOVA includes simulated plant telemetry and scenario-based inputs for development, testing and demonstration.

These streams allow the operational pipeline, event processing, risk assessment and supervisory workflows to be exercised without a physical plant connection.

Simulated readings must not be interpreted as live measurements from an operating facility.

### Live Industrial Connectivity

The current implementation does not establish a verified direct connection to a live plant's SCADA, DCS, PLC, SIS, OPC-UA or field instrumentation network.

Provider interfaces establish integration boundaries for industrial data sources, but the availability of an interface does not mean that a physical enterprise connector has been deployed and commissioned.

Similarly:

- NOVA does not include verified live CCTV ingestion or camera-based visual monitoring.
- It does not perform verified live video analytics, visual personnel tracking or computer-vision-based hazard detection.
- Personnel exposure and occupancy information depend on the operational inputs supplied to the system; they are not automatically obtained from CCTV.
- Live permit, maintenance and personnel-system integrations require appropriate facility-specific connectors and data access.

### Safety and Decision Authority

NOVA is an advisory-only supervisory system.

It does not directly operate valves, pumps, motors, controllers or process setpoints. It does not replace PLC, DCS, SIS or emergency shutdown systems.

Risk calculations are deterministic, and consequential workflow actions remain subject to policy checks and human authorization.

NOVA is not a certified safety instrumented system and must not be used as a substitute for approved plant protection systems, operating procedures or qualified engineering judgement.

### Deployment and Validation

The final recorded verification includes backend tests, frontend build checks and selected live service integration checks.

Automated Playwright browser end-to-end execution and Docker Compose startup were not verified in the recorded environment.

Before deployment at an industrial facility, NOVA requires facility-specific data integration, security review, model validation, operational testing, safety assessment and appropriate engineering approval.

## Summary

NOVA brings together industrial telemetry, machine learning, deterministic compound-risk assessment, specialized intelligence agents, persistent knowledge retrieval and autonomous supervisory workflows in one human-governed platform.

Its purpose is not to replace operators or existing industrial control systems. It is to help them see beyond isolated signals, understand developing operational conditions and make better-informed decisions with evidence.

**NOVA turns disconnected industrial signals into contextual intelligence, helping people make safer and more informed operational decisions.**
