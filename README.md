Member -1 : Cvv Anand

Member -2 : Lokeshwar

Member -3 : Jabi

Member -4 : Tanya


# AI-POWERED-AUTONOMOUS-DATA-PIPELINE-RECOVERY-RELIABILITY-PLATFORM-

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
