Member -1 : Cvv Anand

Member -2 : Lokeshwar

Member -3 : Jabi

Member -4 : Tanya


# AI-POWERED-AUTONOMOUS-DATA-PIPELINE-RECOVERY-RELIABILITY-PLATFORM-

## System Architecture Diagram

```mermaid
flowchart TB
    subgraph M1["Member 1 — Pipeline / Data Engineer (CVV Anand)"]
        A1["config/pipeline_config.json\nconfig/schema_contract.json"]
        A2["src/generate_data.py"]
        A3["data/raw/*.csv\n(Read-Only Source Layer)"]
        A4["src/ingestion.py & src/staging.py"]
        A5["data/staging/*.csv"]
        A2 --> A3 --> A4 --> A5
        A1 -.-> A4
    end

    subgraph M2["Member 2 — Reliability Engineer (Mukkamalla Lokeshwar Reddy)"]
        B1["src/detection/\nincident_detector.py\nreconciliation.py\nseverity_engine.py\nbusiness_impact.py"]
        B2["reports/incident_results.json\nreports/incident_report.csv\nreports/reconciliation_report.csv\nreports/business_impact_report.csv"]
        B1 --> B2
    end

    subgraph M3["Member 3 — AI Engineer (Vempalli Jabivulla)"]
        C1["src/ai_diagnosis/\nroot_cause_analyzer.py\nfallback_engine.py\nresponse_validator.py\nrecovery_recommender.py"]
        C2["reports/ai_diagnosis_report.json\n(AI / FALLBACK • A4 Validated)"]
        C3["reports/recovery_recommendations.json\n(RECOMMEND_ONLY • No Auto-Exec)"]
        C1 --> C2
        C1 --> C3
    end

    subgraph M4["Member 4 — Recovery / UI Engineer (Tanya Singh)"]
        D1["app.py\n4-Member Orchestrator"]
        D2["dashboard.py\n6-Tab Streamlit UI"]
        D3["Human Approval Gate\n(Required: Match ID + Operation)"]
        D4["recovery_simulator.py\nIsolated Sandbox: data/recovery_sim/\n(Replay • Dedup • Quarantine + Rollback)"]
        D5["verification.py\nSchema • Counts • Uniqueness • Integrity"]
        D6["audit_log.py\nreports/recovery_audit_log.json\n(Append-Only + CSV/JSON Export)"]
        D1 --> D2
        D2 --> D3 --> D4 --> D5 --> D6
        D3 -.->|Blocked / Rejected| D6
        D4 -.->|Rollback Snapshot| D6
    end

    A3 --> B1
    A5 --> B1
    A1 -.-> B1
    B2 --> C1
    B2 --> D1
    C2 --> D1
    C3 --> D1
    A1 -.-> D4
```

---

## Member 1 – Pipeline/Data Engineer

### Project Overview

This project is developed as part of the Day 06 Model Hackathon. The objective is to build an AI-powered data pipeline reliability platform that identifies pipeline failures, detects data inconsistencies, recommends safe recovery actions, and verifies recovered data.

My responsibility as Member 1 is to develop the foundation of the platform by generating synthetic datasets, creating pipeline execution metadata, defining schema contracts, and implementing data ingestion and staging logic.

## Responsibilities

- Generate synthetic order, payment, and inventory datasets.
- Create pipeline run metadata and task execution records.
- Prepare pipeline execution logs.
- Generate data-quality result files.
- Define expected data schemas using JSON.
- Configure pipeline thresholds and retry limits.
- Implement data ingestion using Python and Pandas.
- Store ingested data in a separate staging directory.
- Ensure original raw datasets remain unchanged.
- Provide input files to the Reliability Engineer for incident detection.

## Project Structure Of Member 1

```text
AI-Autonomous-Data-Pipeline/
├── data/
│   ├── raw/
│   │   ├── pipeline_runs.csv
│   │   ├── pipeline_tasks.csv
│   │   ├── pipeline_logs.csv
│   │   ├── orders_batch.csv
│   │   ├── payments_batch.csv
│   │   ├── inventory_snapshot.csv
│   │   └── data_quality_results.csv
│   └── staging/
├── config/
│   ├── pipeline_config.json
│   └── schema_contract.json
├── src/
│   ├── generate_data.py
│   ├── ingestion.py
│   └── staging.py
├── reports/
├── requirements.txt
└── README.md
```

## Dataset Details

The synthetic input datasets are designed to support pipeline reliability testing and incident investigation.

| Dataset              | Planned records | Description                           |
| -------------------- | --------------: | ------------------------------------- |
| Orders               |             500 | Customer order transactions           |
| Payments             |             350 | Payment transaction details           |
| Inventory            |              50 | Product inventory snapshots           |
| Pipeline runs        |               8 | Pipeline execution scenarios          |
| Pipeline tasks       |        Multiple | Individual task execution metrics     |
| Pipeline logs        |        Multiple | Execution messages and errors         |
| Data-quality results |        Multiple | Validation results and failure counts |

## Pipeline Run Scenarios

| Run ID | Scenario                      | Status  |
| ------ | ----------------------------- | ------- |
| RUN001 | Partial pipeline load         | Failed  |
| RUN002 | Duplicate batch retry         | Success |
| RUN003 | Payment reconciliation        | Success |
| RUN004 | Inventory processing          | Success |
| RUN005 | Schema drift                  | Failed  |
| RUN006 | Late-arriving data            | Warning |
| RUN007 | Data-quality threshold breach | Warning |
| RUN008 | Recovery processing           | Success |

These scenarios are represented using synthetic metadata and must be supported by corresponding task records, logs, and source-data evidence for incident detection.

## Data Ingestion Workflow

```text
Synthetic Data Generation
          |
          v
      Raw CSV Files
          |
          v
    Schema Validation
          |
          v
     Data Ingestion
          |
          v
      Staging Layer
          |
          v
  Incident Detection Engine
```

The ingestion layer reads input files using Python and Pandas. The staging layer stores separate copies of the input datasets without modifying the original raw files.

## Schema Contract

The schema contract defines the expected columns and data types for input datasets.

It supports the identification of:

- Missing columns.
- Unexpected columns.
- Incorrect data types.
- Invalid date formats.
- Schema changes.

The contract is maintained in `config/schema_contract.json`.

## Pipeline Configuration

The pipeline configuration is maintained in `config/pipeline_config.json`.

It contains:

- Source file paths.
- Staging directory path.
- Minimum expected record counts.
- Data-quality failure thresholds.
- Retry limits.
- Allowed recovery operations.

## Technologies Used

- Python
- Pandas
- NumPy
- Faker
- CSV
- JSON
- Git and GitHub
- Visual Studio Code

## Installation and Setup

### 1. Clone the repository

```bash
git clone <repository-url>
cd AI-Autonomous-Data-Pipeline
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Generate synthetic datasets

```bash
python src/generate_data.py
```

### 4. Execute data ingestion

```bash
python src/ingestion.py
```

### 5. Execute staging

```bash
python src/staging.py
```

## Contribution to Incident Detection

| Incident                     | Member 1 Contribution                       |
| ---------------------------- | ------------------------------------------- |
| INC-01 – Partial Load        | Pipeline run metadata and loading metrics   |
| INC-02 – Duplicate Batch     | Order identifiers and retry metadata        |
| INC-03 – Payment Mismatch    | Order and payment transaction datasets      |
| INC-04 – Schema Drift        | Expected schema contract                    |
| INC-05 – Late-Arriving Data  | Event date and timestamp fields             |
| INC-06 – Data-Quality Breach | Quality results and configurable thresholds |

## Safety Measures

- Only synthetic data is used.
- Raw input files remain unchanged.
- Staging data is stored separately.
- No production databases are connected.
- Recovery operations are restricted through configuration.
- API keys and credentials must not be committed to GitHub.

## Handover to Member 2 – Reliability Engineer

The following files and modules are prepared for integration with the incident detection engine:

- Pipeline run metadata.
- Task execution records.
- Pipeline execution logs.
- Order, payment, and inventory datasets.
- Data-quality results.
- Schema contracts.
- Pipeline configuration.
- Data ingestion and staging modules.

Member 2 can use these inputs to calculate pipeline metrics, detect incidents, assign severity levels, and perform reconciliation checks.

## Expected Outcome

The Member 1 implementation provides a reproducible synthetic data environment and a structured ingestion foundation for the AI-powered autonomous data pipeline reliability platform.

## Author

Member 1 – Pipeline/Data Engineer

---

## Member 3 – AI Engineer (Root Cause Analysis & Recovery Recommendation Engine)

### Overview

Consumes Member 2's deterministic incident detection output (`reports/incident_results.json`) without modifying Member 1's datasets or recreating Member 2's detection engine. Produces evidence-grounded root-cause explanations, strict A4 contract validation, safe non-executing recovery recommendations, and full AI/fallback resilience.

### Module Structure

```text
src/ai_diagnosis/
├── __init__.py
├── ai_diagnosis.py          # Orchestrator, Member 4 interface, CLI report generator
├── root_cause_analyzer.py   # Env-configured AI provider check & invocation with fallback
├── recovery_recommender.py  # Ordered, approval-gated, non-executing recovery plans
├── response_validator.py    # A4 structured JSON contract & numeric grounding validator
├── prompt_templates.py      # Incident-specific prompts & A4 schema constants
└── fallback_engine.py       # Deterministic rule-based diagnosis engine

reports/
├── ai_diagnosis_report.json
└── recovery_recommendations.json

tests/
└── test_ai_diagnosis.py
```

### Configuration (Optional AI Mode)

No API keys are hardcoded or committed. Without environment variables set, the engine automatically runs in labeled `FALLBACK` mode using deterministic, evidence-grounded rules.

Supported environment variables:

- `OPENAI_API_KEY` (optional `OPENAI_MODEL` / `AI_MODEL`, `OPENAI_BASE_URL` / `AI_BASE_URL`)
- `GEMINI_API_KEY` or `GOOGLE_API_KEY` (optional `GEMINI_MODEL` / `AI_MODEL`)
- `ANTHROPIC_API_KEY` (optional `ANTHROPIC_MODEL` / `AI_MODEL`)
- `AI_PROVIDER` (`openai`, `openai_compatible`, `gemini`, `anthropic`)
- `AI_MODE=fallback` (forces deterministic fallback mode)
- `AI_TIMEOUT_SECONDS` (default: `15`)

### Run Member 3 Engine

```bash
python -m src.ai_diagnosis.ai_diagnosis
```

### Run Automated Tests

```bash
python -m unittest discover -s tests -v
```

### Member 4 Integration Interface

See [MEMBER4_HANDOVER.md](MEMBER4_HANDOVER.md) for full schemas and usage examples:

- `analyze_incident(incident_data)`
- `generate_recovery_plan(incident_data)`
- `validate_ai_response(response)`
- `generate_fallback_diagnosis(incident_data)`

All recovery actions are strictly **recommend-only** (`"execution_mode": "RECOMMEND_ONLY_NO_AUTO_EXECUTION"`, `"executed": false`). Member 4 handles simulation, approval workflows, and dashboard integration.

---

## Member 4 – Recovery/UI Engineer (Integration & Dashboard)

### Overview

Integrates all four members' modules into a unified, human-in-the-loop incident management and recovery platform powered by Streamlit. Displays deterministic incident severity, business impact, and Member 3's validated AI/Fallback root-cause diagnoses, enforces explicit human approval before any recovery simulation, runs three isolated reversible simulations, verifies post-recovery integrity, and maintains an append-only recovery audit log.

### Files Delivered

```text
├── app.py                              # Main Streamlit entrypoint & 4-member integration orchestrator
├── dashboard.py                        # Multi-tab Streamlit incident, approval & recovery dashboard
├── recovery_simulator.py               # Approval-gated, reversible recovery simulations (isolated sandbox)
├── verification.py                     # Post-recovery verification engine (schema, counts, uniqueness, rollback)
├── audit_log.py                        # Append-only recovery audit history manager & CSV/JSON export
├── reports/
│   └── recovery_audit_log.json         # Persistent audit trail (created automatically on first run)
└── tests/
    └── test_recovery_and_integration.py
```

### Responsibilities Implemented

- **Incident Dashboard (`dashboard.py`)**: Six interactive tabs — *Overview & Impact*, *Diagnosis & Plans*, *Recovery Simulator*, *Verification*, *Audit History*, and *Integration*.
- **Severity & Business Impact Display**: KPI cards, severity distribution chart, affected-records chart, and Member 2's authoritative business impact table (with explicit overlap caution between `INC-01` and `INC-03`).
- **Human-in-the-Loop Approval Gate (`recovery_simulator.py`)**: Every recovery simulation requires a matching explicit approval record with approver name and rationale. Unapproved, rejected, or mismatched requests raise `PermissionError` and are logged as `BLOCKED` in the audit trail.
- **Three Reversible Recovery Simulations** (restricted to `config/pipeline_config.json` `allowed_recovery_operations`):
  1. `replay_batch_to_temporary_target` — Replays unloaded orders (e.g., 320 → 500 for `RUN001`) into an isolated temporary target CSV.
  2. `deduplicate_staging` — Removes duplicate `order_id` and composite business-key rows inside an isolated staging copy.
  3. `quarantine_invalid_records` — Separates invalid rows into a quarantine CSV while keeping clean rows in a target CSV with zero silent data loss.
  - Every simulation stores a full pre-recovery snapshot in `data/recovery_sim/snapshots/` and supports one-click **Rollback** restoration. Raw (`data/raw/`) and staging (`data/staging/`) files are never modified.
- **Post-Recovery Verification (`verification.py`)**: Checks snapshot existence, target readability, schema contract conformance, raw dataset integrity, operation-specific completeness/conservation/dedup rules, primary-key uniqueness, data-quality sanity, and rollback state restoration.
- **Recovery Audit History (`audit_log.py`)**: Records approvals, rejections, simulations, rollbacks, verifications, blocked attempts, and pipeline refreshes with filtering and CSV/JSON download.
- **Full 4-Member Integration (`app.py`)**: Checks live readiness across Members 1–4 and provides one-click refresh executing Member 2 detection → Member 3 diagnosis.

### Run Member 4 Dashboard & CLI

#### 1. Install dependencies

```bash
pip install -r requirements.txt
```

#### 2. Launch the Streamlit Dashboard

```bash
streamlit run app.py
```

#### 3. Check 4-Member Integration Status (CLI)

```bash
python app.py --status
```

#### 4. Re-run Integrated Pipeline (Members 2 → 3)

```bash
python app.py --run-pipeline
```

### Run All Automated Tests (Members 2, 3 & 4)

```bash
python -m unittest discover -s tests -v
```

### Author

Member 4 – Recovery/UI Engineer (Tanya)
