# AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform

**Day 06 Model Hackathon • Consolidated Project Report (Team A)**

| Field | Details |
| --- | --- |
| **Team Name** | Team A |
| **Submission Date** | 26 December 2026 |
| **GitHub Repository** | https://github.com/Anandcvv05/AI-POWERED-AUTONOMOUS-DATA-PIPELINE-RECOVERY-RELIABILITY-PLATFORM- |
| **Word Report** | [Team_A_AI_Data_Pipeline_Reliability_Platform_Report.docx](Team_A_AI_Data_Pipeline_Reliability_Platform_Report.docx) |
| **Automated Test Status** | **49 / 49 Unit & Integration Tests Passing** (Members 2, 3 & 4) |

## Team A — Project Members & Roles

| Role | Member Name | HCL ID | University Roll No. | Primary Deliverables |
| --- | --- | --- | --- | --- |
| **Member 1** — Pipeline / Data Engineer | CVV Anand | `HCLTFP2297504` | `23BTRCL176` | Synthetic datasets, schema contract, pipeline config, ingestion & staging |
| **Member 2** — Reliability Engineer | Mukkamalla Lokeshwar Reddy | `HCLTFP2283087` | `23BTRCL217` | `INC-01` to `INC-06` detection, reconciliation, severity & business impact |
| **Member 3** — AI Engineer | Vempalli Jabivulla | `HCLTFP2316135` | `23BTRCL237` | AI/Fallback diagnosis, A4 validation, recommend-only recovery plans |
| **Member 4** — Recovery / UI Engineer | Tanya Singh | `HCLTFP2268483` | `23BTRCL087` | Streamlit dashboard, approval gate, reversible simulations, verification & audit |

---

## 1. Executive Summary

Modern analytics and operational data pipelines regularly experience silent failures such as partial loads, duplicate retries, payment reconciliation gaps, schema drift, late-arriving records, and data-quality threshold breaches. Left unchecked, these defects propagate unreliable KPIs to downstream dashboards and stakeholders.

Team A built the **AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform** — a modular, safe-by-design system spanning synthetic data ingestion, deterministic incident detection, evidence-grounded AI/Fallback root-cause diagnosis, human-in-the-loop approval gates, isolated reversible recovery simulations, automated post-recovery verification, and append-only audit logging. Every stage preserves raw source immutability and enforces zero automatic production mutation.

| Metric | Value |
| --- | --- |
| **Incidents Evaluated** | 6 (`INC-01` to `INC-06`) |
| **Triggered Incidents** | 4 (2 Critical • 1 High • 1 Medium • 2 Low) |
| **Reversible Simulations** | 3 (Approval-gated & 100% rollback-safe) |
| **Automated Tests** | **49 / 49 PASSED** (1.46 seconds) |

---

## 2. End-to-End Architecture & Integration Flow

The platform is cleanly decoupled into four sequential layers connected by documented JSON and CSV handover contracts. Each layer consumes only validated outputs from upstream layers without duplicating detection logic or mutating raw input datasets.

| Layer / Owner | Key Modules | Inputs | Outputs / Handover Contract |
| --- | --- | --- | --- |
| **Member 1** — Data & Ingestion | `src/generate_data.py`, `src/ingestion.py`, `src/staging.py` | `config/pipeline_config.json`, `config/schema_contract.json` | 7 raw CSVs (`data/raw/`), 3 staging CSVs (`data/staging/`), `handover to Member 2.md` |
| **Member 2** — Reliability Engine | `src/detection/` (`incident_detector.py`, `reconciliation.py`, `severity_engine.py`, `business_impact.py`, `metrics_generator.py`) | Raw CSVs, pipeline configs & schema contract | `reports/incident_results.json`, `reports/incident_report.csv`, `reports/reconciliation_report.csv`, `reports/business_impact_report.csv`, `MEMBER3_HANDOVER.md` |
| **Member 3** — AI Diagnosis Engine | `src/ai_diagnosis/` (`ai_diagnosis.py`, `root_cause_analyzer.py`, `recovery_recommender.py`, `response_validator.py`, `fallback_engine.py`) | `reports/incident_results.json`, optional env-configured AI API key | `reports/ai_diagnosis_report.json`, `reports/recovery_recommendations.json`, `MEMBER4_HANDOVER.md` |
| **Member 4** — Recovery & Dashboard | `app.py`, `dashboard.py`, `recovery_simulator.py`, `verification.py`, `audit_log.py` | Member 1 configs/data, Member 2 reports & Member 3 diagnosis/plans | 6-tab Streamlit dashboard, isolated simulations (`data/recovery_sim/`), verification reports, `reports/recovery_audit_log.json` |

---

## 3. Team Roles & Individual Contributions

### 3.1 Member 1 — CVV Anand (Pipeline / Data Engineer)
- **Synthetic Datasets:** Generated 500 orders, 350 payments, 50 inventory snapshots, 8 pipeline run scenarios (`RUN001`–`RUN008`), task execution metrics, logs, and data-quality results.
- **Contracts & Governance:** Authored `config/schema_contract.json` and `config/pipeline_config.json` defining expected counts, DQ thresholds (`5%`), retry limits (`3`), and the `allowed_recovery_operations` allow-list.
- **Ingestion & Staging:** Built non-destructive ingestion and staging pipelines copying validated inputs into `data/staging/` while keeping `data/raw/` completely immutable.
- **Handover & Docs:** Prepared `README.md` (Member 1 section), `handover to Member 2.md`, and `Member_1_CVV_ANAND_Pipeline_Data_Engineer_Report.pdf`.

### 3.2 Member 2 — Mukkamalla Lokeshwar Reddy (Reliability Engineer)
- **Deterministic Detection:** Implemented rule-based detection across `INC-01` through `INC-06` with transparent rules and traceable evidence JSON payloads.
- **Financial Reconciliation:** Built order-vs-payment reconciliation separating missing references, orphan payments, duplicates, amount mismatches, and `FAILED`/`PENDING` statuses.
- **Severity & Impact:** Implemented deterministic severity scoring (`Critical` / `High` / `Medium` / `Low`) and authoritative business impact reporting without invented AI estimates.
- **Quality Assurance:** Added 20 automated tests (`tests/test_detection.py`), authored `MEMBER3_HANDOVER.md`, and merged via PR #1 (`member2-reliability-engine`).

### 3.3 Member 3 — Vempalli Jabivulla (AI Engineer)
- **Evidence-Grounded Diagnosis:** Built optional environment-configured LLM integration (OpenAI, Gemini, Anthropic, or OpenAI-compatible) with zero hardcoded credentials.
- **Strict A4 Validation:** Implemented `response_validator.py` to enforce the 7-field A4 JSON contract and reject malformed outputs or invented/ungrounded numeric values.
- **Automatic Fallback:** Built `fallback_engine.py` so the platform operates reliably in labeled `FALLBACK` mode whenever no AI key is configured or an AI response fails validation.
- **Safe Recovery Plans:** Generated 6 ordered, recommend-only recovery plans (19 actions; 11 approval-gated) with `execution_mode = "RECOMMEND_ONLY_NO_AUTO_EXECUTION"` and `executed = false`.
- **Quality Assurance:** Added 22 automated tests (`tests/test_ai_diagnosis.py`), authored `MEMBER4_HANDOVER.md`, and merged via PR #2 (`member3-ai-engine`).

### 3.4 Member 4 — Tanya Singh (Recovery / UI Engineer)
- **Unified Streamlit Dashboard:** Built a 6-tab operational UI (*Overview & Impact*, *Diagnosis & Plans*, *Recovery Simulator*, *Verification*, *Audit History*, *Integration*) displaying severity, business impact, overlap cautions, and AI diagnoses.
- **Human-in-the-Loop Gate:** Enforced explicit matching human approval with approver name and rationale before executing any recovery simulation; blocked attempts raise `PermissionError` and are logged as `BLOCKED`.
- **Three Reversible Simulations:** Implemented `replay_batch_to_temporary_target`, `deduplicate_staging`, and `quarantine_invalid_records` inside an isolated sandbox (`data/recovery_sim/`) with full pre-recovery snapshots and one-click rollback.
- **Verification & Audit Trail:** Built automated post-recovery verification (`verification.py`) and an append-only JSON audit logger (`audit_log.py`) with filtering and CSV/JSON downloads.
- **Integration & QA:** Connected all four members in `app.py` (`--status` / `--run-pipeline`), updated `README.md` and `requirements.txt`, and added 7 automated tests (`tests/test_recovery_and_integration.py`).

---

## 4. Synthetic Dataset & Pipeline Run Scenarios

| Run ID | Scenario | Status | Key Incident Coverage |
| --- | --- | --- | --- |
| `RUN001` | Partial pipeline load | Failed | `INC-01` (500 source, 320 loaded, 180 missing; Task `T003` timeout `ERR001`) |
| `RUN002` | Duplicate batch retry | Success | `INC-02` evaluation (primary key & business key check) |
| `RUN003` | Payment reconciliation | Success | `INC-03` (500 orders vs 350 payments; 150 missing refs) |
| `RUN004` | Inventory processing | Success | Cross-dataset inventory FK integrity check |
| `RUN005` | Schema drift | Failed | `INC-04` schema contract validation scenario |
| `RUN006` | Late-arriving data | Warning | `INC-05` (89 orders dated before `2026-12-01` watermark) |
| `RUN007` | Data-quality threshold breach | Warning | `INC-06` (16 logged DQ failures across 3 rules) |
| `RUN008` | Recovery processing | Success | Baseline recovery workflow verification scenario |

---

## 5. Incident Detection, Severity & Business Impact Results

Running Member 2's deterministic detection engine over the raw datasets produced **4 triggered incidents** and **2 clean (non-triggered) evaluations**:

| ID | Incident | Status | Severity | Affected | Business Impact / Exposure |
| --- | --- | --- | --- | ---: | --- |
| `INC-01` | Partial Pipeline Load | TRIGGERED | Critical | 180 | `$2,403,073.80` estimated unloaded order revenue exposure (`36.0%`) |
| `INC-02` | Duplicate Batch | NOT TRIGGERED | Low | 0 | 0 duplicate order IDs or business keys detected |
| `INC-03` | Payment Reconciliation | TRIGGERED | Critical | 150 | `$2,051,171.43` exact unpaid order sum across 48 products (`ORD0351`–`ORD0500`) |
| `INC-04` | Schema Drift | NOT TRIGGERED | Low | 0 | All datasets conform to `config/schema_contract.json` |
| `INC-05` | Late-Arriving Data | TRIGGERED | High | 89 | `17.8%` of orders dated prior to watermark `2026-12-01` (41 products) |
| `INC-06` | Data Quality Breach | TRIGGERED | Medium | 16 | 3 logged `FAILED` rules (`0.73%` overall vs `5.0%` threshold) |

> **Business Impact Overlap Caution:** Per Member 2 and Member 3 handover notes, `INC-01` unloaded order revenue exposure (`$2,403,073.80`, estimated via average order value) and `INC-03` unpaid order total (`$2,051,171.43`, exact sum for `ORD0351`–`ORD0500`) must **not** be interpreted as guaranteed disjoint losses without run-level unloaded order ID mapping. Both metrics are surfaced transparently with this warning in the dashboard.

---

## 6. AI / Fallback Diagnosis & Recommend-Only Recovery Plans

Member 3 analyzes every incident from `reports/incident_results.json` using the strict 7-field A4 JSON contract (`incident_id`, `summary`, `evidence_refs`, `likely_cause`, `recommended_actions`, `risks`, `confidence`). When no AI API key is provided in environment variables, the system automatically switches to deterministic rule-based `FALLBACK` mode and explicitly labels the output.

- **Execution Safety:** Every plan sets `execution_mode = "RECOMMEND_ONLY_NO_AUTO_EXECUTION"` and `executed = false`.
- **Plan Coverage:** 6 recovery plans generated covering 19 ordered actions, of which 11 mutating actions require explicit human approval.
- **Evidence vs. Hypothesis:** Confirmed evidence bullets are visually separated from unconfirmed possible causes on the dashboard to prevent over-claiming root causes.
- **Grounding Guardrail:** `response_validator.py` verifies that numeric values cited by an LLM match Member 2's authoritative JSON outputs.

---

## 7. Human-Approved Recovery, Verification & Audit Trail

| Allowed Recovery Operation | Target Use Case | Isolation & Reversibility | Post-Recovery Check |
| --- | --- | --- | --- |
| `replay_batch_to_temporary_target` | `INC-01` / `INC-03` / `INC-05` missing or late slices | Writes baseline snapshot (e.g., 320 rows) + replays unloaded rows (180) into isolated temp target (500 rows). Rollback restores 320. | Expected source row count restored; zero duplicates; schema matches contract. |
| `deduplicate_staging` | `INC-02` duplicate order IDs or business keys | Snapshots input copy before dedup; removes duplicate `order_id` & business-key rows inside isolated target. Rollback restores original. | 0 duplicate `order_id`s and 0 duplicate business keys remain; PK uniqueness verified. |
| `quarantine_invalid_records` | `INC-06` invalid dates, quantities, or missing IDs | Separates invalid rows with reason tags into quarantine CSV and clean rows into target CSV. Rollback restores input & removes quarantine. | Row conservation: `clean + quarantined == input` (zero silent data loss). |

Every approval decision, rejection, blocked attempt, simulation execution, rollback, verification run, and pipeline refresh is recorded in `reports/recovery_audit_log.json` with a unique event ID, UTC timestamp, incident ID, operation, actor, decision, status, rationale, and structured details. Users can filter events and export the audit log as CSV or JSON directly from the dashboard.

---

## 8. Dashboard Walkthrough & Output Screenshots

### Figure 1: Executive Overview & Business Impact Dashboard
![Executive Overview & Business Impact Dashboard](reports/screenshots/01_overview_and_impact.png)
*Displays live 4-member status in the sidebar, AI diagnosis mode (`FALLBACK`), KPI summary cards (6 evaluated, 4 triggered, 2 Critical, 2 High/Medium), the `INC-01`/`INC-03` overlap caution banner, severity and affected-records charts, incident summary table, and Member 2's authoritative business impact breakdown.*

### Figure 2: Incident Investigation & AI/Fallback Root-Cause Diagnosis (`INC-01`)
![Incident Investigation & AI/Fallback Root-Cause Diagnosis](reports/screenshots/02_diagnosis_and_plans.png)
*Shows Member 3's validated A4 diagnosis for `INC-01` (Partial Pipeline Load, Critical, TRIGGERED, 180 affected records, High confidence), separating confirmed evidence from unconfirmed possible causes, along with risks, guardrails, and the ordered non-executing recovery plan (`REC-INC01-01` to `04`).*

### Figure 3: Human-Approved Reversible Recovery Simulator (Gate Open & Execution)
![Human-Approved Reversible Recovery Simulator](reports/screenshots/03_recovery_simulator_gate.png)
*Illustrates the mandatory human-in-the-loop approval gate approved by Tanya (Member 4) prior to running simulation `SIM-INC01-21C8CF` in the isolated sandbox (`data/recovery_sim/`), reducing 503 rows to 500 rows with 3 duplicate records removed while keeping raw and staging files untouched.*

### Figure 4: Simulation Before/After Metrics & Rollback Controls
![Simulation Before/After Metrics & Rollback Controls](reports/screenshots/04_simulation_before_after_rollback.png)
*Expanded simulation history panel showing structured Before Recovery vs. After Recovery metrics (`row_count`: 503 → 500, `duplicate_order_ids`: 3 → 0, `duplicate_business_keys`: 3 → 0) together with Run Verification and one-click Rollback controls.*

### Figure 5: Post-Recovery Verification Report (`PASSED`: 7/7 Checks)
![Post-Recovery Verification Report](reports/screenshots/05_post_recovery_verification.png)
*Automated post-recovery verification (`VER-3793F1C0`) confirming snapshot existence, target readability, schema contract conformance, raw dataset integrity (500 untouched rows), zero duplicates after dedup, primary key uniqueness, and data-quality sanity checks.*

### Figure 6: Append-Only Recovery Audit History & Export Controls
![Append-Only Recovery Audit History](reports/screenshots/06_audit_history.png)
*Tracks the complete chain of governance events (`AUD-0001` pipeline run → `AUD-0002` approval granted → `AUD-0003` recovery simulated → `AUD-0004` verification passed) with filters by incident, event type, and decision, plus CSV and JSON download buttons.*

### Figure 7: All-4-Member Integration Status & Pipeline Refresh
![All-4-Member Integration Status](reports/screenshots/07_integration_status.png)
*Confirms all four members' modules and artifacts are ready (Member 1: 7 raw CSVs, 3 staging CSVs, configs OK; Member 2: incident/impact/reconciliation reports; Member 3: AI diagnosis & recovery plans; Member 4: dashboard, recovery engine, verification, and audit log) with one-click pipeline refresh.*

---

## 9. Automated Testing & Verification Summary

| Test Suite | Owner | Tests Run | Result | Key Scenarios Verified |
| --- | --- | ---: | --- | --- |
| `tests/test_detection.py` | Member 2 | 20 | PASSED | `INC-01`–`INC-06` detection on real & synthetic data, severity tiers, reconciliation edge cases, business impact integrity |
| `tests/test_ai_diagnosis.py` | Member 3 | 22 | PASSED | A4 JSON validation, ungrounded number rejection, fallback resilience, provider redaction, non-executing recovery plans |
| `tests/test_recovery_and_integration.py` | Member 4 | 7 | PASSED | Approval gate blocking (missing/rejected/mismatched), all 3 reversible simulations + rollback, verification, audit CSV export, 4-member refresh |
| **TOTAL** | **Team A** | **49** | **49 / 49 PASSED** | Full end-to-end suite completed in 1.46 seconds with zero errors or failures |

---

## 10. Setup, Execution & Technology Stack

**Technologies Used:** Python 3.11/3.12, Pandas, NumPy, Faker, Streamlit, JSON, CSV, `unittest`, Git & GitHub, and optional env-configured LLM APIs (OpenAI / Gemini / Anthropic).

```bash
# 1. Clone repository & install dependencies
git clone https://github.com/Anandcvv05/AI-POWERED-AUTONOMOUS-DATA-PIPELINE-RECOVERY-RELIABILITY-PLATFORM-.git
cd AI-POWERED-AUTONOMOUS-DATA-PIPELINE-RECOVERY-RELIABILITY-PLATFORM-
pip install -r requirements.txt

# 2. (Optional) Re-generate Member 1 data & staging
python src/generate_data.py && python src/ingestion.py && python src/staging.py

# 3. Check 4-member integration status or refresh Members 2 -> 3
python app.py --status
python app.py --run-pipeline

# 4. Run all automated tests (Members 2, 3 & 4)
python -m unittest discover -s tests -v

# 5. Launch the Streamlit Dashboard
streamlit run app.py
```

---

## 11. Safety Guardrails, Challenges & Resolutions

| Challenge / Risk | Resolution Implemented |
| --- | --- |
| Preventing accidental mutation of raw or production data | Read-only `data/raw/` layer; all simulations execute inside isolated `data/recovery_sim/` with pre-recovery snapshots and rollback. |
| AI hallucinations or missing LLM API credentials | Strict A4 numeric-grounding validator plus automatic deterministic `FALLBACK` mode with zero hardcoded credentials. |
| Unauthorized or mismatched recovery execution | Mandatory human-in-the-loop approval gate enforcing exact `incident_id` and `operation` match; blocked attempts logged as `BLOCKED`. |
| Overstating combined business impact across incidents | Explicit overlap caution banner warning that `INC-01` estimated exposure and `INC-03` exact unpaid totals are not guaranteed disjoint. |
| Local Python NumPy/Pandas version mismatch in Anaconda `base` | Verified and deployed the dashboard cleanly inside the `testingopenai` conda environment (NumPy 2.3.1, Pandas 2.3.1, Streamlit 1.69.0). |

---

## 12. Conclusion & Future Enhancements

Team A successfully delivered a complete, cohesive, and safe AI-powered data pipeline reliability platform combining all four roles without gaps or unverified claims. The platform transforms raw pipeline telemetry into actionable incident severity, quantified business impact, validated root-cause diagnoses, approval-gated reversible simulations, automated post-recovery verification, and a downloadable audit trail — backed by **49 passing automated tests** and a live Streamlit dashboard.

- **Live Orchestrator Integration:** Connect connectors for Apache Airflow, dbt, or cloud data warehouses (Snowflake/BigQuery) to monitor live runs.
- **Alerting & RBAC:** Add Slack/email incident alerts and role-based authentication for multi-team approval workflows.
- **Run-Level Lineage:** Capture exact unloaded order IDs during load failures to eliminate `INC-01`/`INC-03` exposure overlap uncertainty.
