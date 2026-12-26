# Member 2 → Member 3 Handover Guide

**From:** Member 2 – Reliability Engineer  
**To:** Member 3 – AI Diagnosis Engine  
**Branch:** `member2-reliability-engine`

## Generated Artifacts

| File | Description |
| --- | --- |
| `reports/incident_results.json` | Full structured JSON output (schema v1.0) for AI diagnosis |
| `reports/incident_report.csv` | Tabular summary of INC-01 through INC-06 with severity & evidence |
| `reports/reconciliation_report.csv` | Row-level order-vs-payment discrepancies (150 rows on current data) |
| `reports/business_impact_report.csv` | Deterministic Python/Pandas business impact per incident + `TOTAL` row |

## Python Interface for Member 3

```python
from src.detection.metrics_generator import load_incident_results, get_member3_payload

# Option 1: Load the full JSON file
results = load_incident_results("reports/incident_results.json")

# Option 2: Load only triggered incidents for diagnosis
payload = get_member3_payload(only_triggered=True)
for incident in payload["incidents"]:
    print(incident["incident_id"], incident["severity"], incident["affected_records"])
```

## Per-Incident JSON Schema

Every entry in `incidents` contains:

- `incident_id` (`INC-01` .. `INC-06`)
- `incident_name`
- `status` (`TRIGGERED` | `NOT_TRIGGERED`)
- `triggered` (`bool`)
- `severity` (`Critical` | `High` | `Medium` | `Low`)
- `severity_reason` (deterministic explanation)
- `severity_rule_matched` (rule ID)
- `triggered_rule`
- `evidence` (exact structured metrics and sample IDs)
- `affected_records` (`int`)
- `business_impact` (summary string)
- `recommended_next_checks` (`list[str]`)
- `dashboard_metrics_at_risk` (`list[str]`)
- `detected_at` (UTC ISO timestamp)

## Regenerate Reports

```bash
python -m src.detection.metrics_generator
```

## Current Run Summary (Member 1 Raw Data)

- **INC-01 Partial Pipeline Load:** `TRIGGERED` | **Critical** | 180 missing records (RUN001: 500 → 320, task `T003` timeout `ERR001`)
- **INC-02 Duplicate Batch:** `NOT_TRIGGERED` | **Low** | 0 duplicates
- **INC-03 Payment Reconciliation:** `TRIGGERED` | **Critical** | 150 missing payment refs (`ORD0351`–`ORD0500`), gross diff `2,051,171.43`
- **INC-04 Schema Drift:** `NOT_TRIGGERED` | **Low** | 0 schema changes vs `config/schema_contract.json`
- **INC-05 Late-Arriving Data:** `TRIGGERED` | **High** | 89 orders before default watermark `2026-12-01` (configurable in `config/pipeline_config.json`)
- **INC-06 Data Quality Breach:** `TRIGGERED` | **Medium** | 16 failed checks in `data_quality_results.csv` (within 5% overall threshold; 0 failures in raw CSV scans)

> **Note on `revenue_exposure` in `business_impact_report.csv`:** INC-01 uses average order value × 180 unloaded orders (`2,403,073.80`), while INC-03 uses exact expected order sum for unpaid orders `ORD0351`–`ORD0500` (`2,051,171.43`). Because run-level unloaded order IDs are not listed in `pipeline_runs.csv`, treat these two exposures carefully rather than assuming they are strictly disjoint.
