"""Ordered, non-executing recovery recommendation engine for Member 3.

Produces safe, human-approval-gated recovery action plans for INC-01 through INC-06.
This module NEVER executes any recovery operation. Member 4 handles simulation,
approval workflows, and dashboard presentation.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from src.ai_diagnosis.fallback_engine import determine_dq_disposition

EXECUTION_MODE = "RECOMMEND_ONLY_NO_AUTO_EXECUTION"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_allowed_recovery_operations(
    config_path: str = "config/pipeline_config.json",
) -> List[str]:
    """Read allowed_recovery_operations from Member 1's pipeline configuration."""
    if not os.path.exists(config_path):
        return []
    try:
        with open(config_path, "r", encoding="utf-8") as fh:
            cfg = json.load(fh)
        ops = cfg.get("allowed_recovery_operations", [])
        return [str(op) for op in ops] if isinstance(ops, list) else []
    except Exception:
        return []


def _make_action(
    order: int,
    action_id: str,
    action_name: str,
    action_type: str,
    purpose: str,
    preconditions: List[str],
    expected_result: str,
    risk: str,
    rollback_or_containment: str,
    requires_human_approval: bool,
    allowed_operation_ref: Optional[str],
    allowed_operations: List[str],
) -> Dict[str, Any]:
    effective_ref = allowed_operation_ref
    effective_risk = risk
    if allowed_operation_ref and allowed_operations and allowed_operation_ref not in allowed_operations:
        effective_ref = None
        effective_risk = (
            f"{risk} Note: '{allowed_operation_ref}' is not currently listed in "
            "allowed_recovery_operations in config/pipeline_config.json."
        )
    return {
        "order": order,
        "action_id": action_id,
        "action_name": action_name,
        "action_type": action_type,
        "purpose": purpose,
        "preconditions": preconditions,
        "expected_result": expected_result,
        "risk": effective_risk,
        "rollback_or_containment": rollback_or_containment,
        "requires_human_approval": bool(requires_human_approval),
        "allowed_operation_ref": effective_ref,
    }


def _inc01_actions(ev: Dict[str, Any], triggered: bool, allowed: List[str]) -> List[Dict[str, Any]]:
    if not triggered:
        return [
            _make_action(
                1,
                "REC-INC01-01",
                "Log complete pipeline load verification",
                "READ_ONLY_CHECK",
                "Record verified completeness across inspected pipeline runs.",
                ["Member 2 incident detection output is available."],
                "Audit log confirms zero missing records for the evaluated runs.",
                "Low — read-only verification.",
                "No rollback required; no state is modified.",
                False,
                None,
                allowed,
            ),
            _make_action(
                2,
                "REC-INC01-02",
                "Review load timeout and checkpoint monitoring",
                "GOVERNANCE_CHANGE",
                "Ensure early alerting and checkpoint visibility remain active before future batches.",
                ["Pipeline task metrics and log thresholds are accessible."],
                "Approved monitoring policy catches partial loads promptly.",
                "Low — configuration review only.",
                "Retain existing pipeline configuration if changes are not approved.",
                True,
                None,
                allowed,
            ),
        ]

    runs = ev.get("incomplete_runs") if isinstance(ev.get("incomplete_runs"), list) else []
    run_ids = [str(r.get("run_id")) for r in runs if isinstance(r, dict) and r.get("run_id")]
    run_label = ", ".join(run_ids) if run_ids else "affected pipeline run(s)"

    return [
        _make_action(
            1,
            "REC-INC01-01",
            "Validate staging records and load-stage logs",
            "READ_ONLY_CHECK",
            f"Confirm staging completeness and inspect failed task/error logs for {run_label} before any restart.",
            [
                "Raw input files remain untouched.",
                "Staging files and pipeline_tasks.csv / pipeline_logs.csv are readable.",
            ],
            "Verified staging row count and confirmed failure point/error code prior to replay.",
            "Low — read-only inspection only.",
            "No rollback required; halt downstream recovery if staging records are corrupted or missing.",
            False,
            None,
            allowed,
        ),
        _make_action(
            2,
            "REC-INC01-02",
            "Verify target commit checkpoint and high-watermark",
            "READ_ONLY_CHECK",
            "Determine exactly which records were committed versus unloaded before preparing a replay slice.",
            [
                "Staging validation (REC-INC01-01) is complete.",
                "Target table commit metadata or load logs are accessible.",
            ],
            "Clear boundary between committed records and unloaded records to prevent duplication.",
            "Low — read-only metadata verification.",
            "Abort replay planning if commit state is ambiguous; escalate to data engineering owner.",
            False,
            None,
            allowed,
        ),
        _make_action(
            3,
            "REC-INC01-03",
            "Replay unloaded batch to temporary target",
            "DATA_RECOVERY",
            "Recover missing records into an isolated temporary target table without altering production or raw data.",
            [
                "REC-INC01-01 and REC-INC01-02 completed.",
                "Human approval granted for temporary replay.",
                "replay_batch_to_temporary_target is enabled in pipeline_config.json.",
            ],
            "Unloaded slice populated in a temporary target ready for reconciliation.",
            "Medium — replaying without an accurate checkpoint could duplicate already-loaded records or overload the target.",
            "Drop or isolate the temporary target table; raw and production curated tables remain unaffected.",
            True,
            "replay_batch_to_temporary_target",
            allowed,
        ),
        _make_action(
            4,
            "REC-INC01-04",
            "Reconcile counts and approve downstream promotion",
            "PIPELINE_CONTROL",
            "Verify recovered counts match source_count and check ID overlap with INC-03 before releasing to dashboards.",
            [
                "Temporary target replay (REC-INC01-03) succeeded.",
                "Member 2 detection/reconciliation checks re-executed on temporary target.",
            ],
            "Verified full completeness and stakeholder-approved promotion plan.",
            "High — promoting unverified data propagates gaps or duplicates to downstream KPIs.",
            "Block promotion and retain current curated snapshot until discrepancies are resolved.",
            True,
            None,
            allowed,
        ),
    ]


def _inc02_actions(ev: Dict[str, Any], triggered: bool, allowed: List[str]) -> List[Dict[str, Any]]:
    bk_cols = ev.get("business_key_columns") if isinstance(ev.get("business_key_columns"), list) else []
    bk_label = ", ".join(str(c) for c in bk_cols) if bk_cols else "documented business key"

    if not triggered:
        return [
            _make_action(
                1,
                "REC-INC02-01",
                "Record clean duplicate-batch verification",
                "READ_ONLY_CHECK",
                "Log confirmation that zero duplicate order IDs or business keys were detected.",
                ["Member 2 INC-02 detection completed."],
                "Audit record confirms the current orders batch passed duplicate detection.",
                "Low — read-only logging.",
                "No rollback required.",
                False,
                None,
                allowed,
            ),
            _make_action(
                2,
                "REC-INC02-02",
                "Review idempotency key enforcement for retries",
                "GOVERNANCE_CHANGE",
                f"Confirm retry jobs enforce unique order_id and composite business key ({bk_label}) checks.",
                ["Ingestion pipeline specifications are reviewed."],
                "Approved preventive idempotency standard protecting against future retry duplicates.",
                "Low — policy and design review.",
                "Keep current retry configuration paused for manual review if gaps are found.",
                True,
                None,
                allowed,
            ),
        ]

    return [
        _make_action(
            1,
            "REC-INC02-01",
            "Audit retry logs and isolate duplicate rows",
            "READ_ONLY_CHECK",
            f"Identify duplicate order_id rows and composite business key ({bk_label}) collisions alongside retry logs.",
            ["Member 2 INC-02 evidence and orders staging dataset are accessible."],
            "Complete list of duplicate keys and confirmation of whether a retry triggered ingestion.",
            "Low — read-only inspection.",
            "No rollback required; hold downstream promotion while auditing.",
            False,
            None,
            allowed,
        ),
        _make_action(
            2,
            "REC-INC02-02",
            "Deduplicate staging using documented business key",
            "DATA_RECOVERY",
            f"Produce a deduplicated staging copy keyed on order_id and ({bk_label}) without modifying raw files.",
            [
                "REC-INC02-01 completed and tie-breaker rule approved.",
                "Human approval granted for deduplicate_staging.",
            ],
            "Deduplicated staging batch preserving one authoritative record per business key.",
            "Medium — choosing an incorrect tie-breaker or incomplete business key may discard distinct valid orders.",
            "Restore staging from unchanged raw input CSVs and quarantine removed duplicate rows for audit.",
            True,
            "deduplicate_staging",
            allowed,
        ),
        _make_action(
            3,
            "REC-INC02-03",
            "Enable idempotent upsert and retry guardrails",
            "GOVERNANCE_CHANGE",
            "Require unique primary-key/idempotency-key enforcement before allowing future automated retries.",
            ["Root cause of duplicate emission is documented."],
            "Retry executions become idempotent and cannot double-count orders or revenue.",
            "Medium — overly strict keys could reject legitimate repeat purchases if incorrectly scoped.",
            "Revert schema/constraint deployment in staging and disable automatic retries until key design is approved.",
            True,
            None,
            allowed,
        ),
        _make_action(
            4,
            "REC-INC02-04",
            "Re-verify duplicate count and order metrics",
            "READ_ONLY_CHECK",
            "Re-run Member 2 duplicate detection and verify order/revenue totals on deduplicated staging.",
            ["REC-INC02-02 completed."],
            "Zero duplicate order IDs and verified metric alignment before release approval.",
            "Low — read-only verification.",
            "Block downstream promotion if duplicates persist.",
            False,
            None,
            allowed,
        ),
    ]


def _inc03_actions(ev: Dict[str, Any], triggered: bool, allowed: List[str]) -> List[Dict[str, Any]]:
    del ev
    if not triggered:
        return [
            _make_action(
                1,
                "REC-INC03-01",
                "Record clean payment reconciliation check",
                "READ_ONLY_CHECK",
                "Confirm orders and payments reconcile within configured tolerance.",
                ["Member 2 INC-03 reconciliation output is available."],
                "Audit record confirms zero missing, orphan, duplicate, or mismatched payments.",
                "Low — read-only verification.",
                "No rollback required.",
                False,
                None,
                allowed,
            ),
        ]

    return [
        _make_action(
            1,
            "REC-INC03-01",
            "Investigate reconciliation discrepancies by type",
            "READ_ONLY_CHECK",
            "Separate missing payment references, orphan payments, duplicate payments, and amount mismatches using reports/reconciliation_report.csv, keeping FAILED and PENDING statuses distinct.",
            ["reports/reconciliation_report.csv and payment status breakdown are available."],
            "Categorized exception register ready for upstream payment and finance investigation.",
            "Low — read-only investigation.",
            "No rollback required; freeze any automatic financial adjustments.",
            False,
            None,
            allowed,
        ),
        _make_action(
            2,
            "REC-INC03-02",
            "Check payment gateway logs and INC-01 overlap",
            "READ_ONLY_CHECK",
            "Confirm whether missing payment references stem from delayed captures, dropped feeds, or overlap with INC-01 unloaded records.",
            [
                "REC-INC03-01 completed.",
                "Upstream payment capture logs and INC-01 run metadata are accessible.",
            ],
            "Root-cause confirmation distinguishing delayed settlement from missing ingestion, preventing double-counted exposure.",
            "Low — read-only cross-system verification.",
            "No rollback required; escalate to finance and payments team if upstream logs are unavailable.",
            False,
            None,
            allowed,
        ),
        _make_action(
            3,
            "REC-INC03-03",
            "Quarantine payment reconciliation exceptions",
            "DATA_RECOVERY",
            "Isolate duplicate payments, orphan payments, or amount-mismatched rows (when present) into a review queue rather than altering amounts silently.",
            [
                "Exception rows identified in REC-INC03-01.",
                "Human approval granted for quarantine_invalid_records.",
            ],
            "Exception records separated for finance sign-off while preserving raw financial records intact.",
            "Medium — quarantining valid delayed payments could temporarily reduce reported settlement rate.",
            "Release records from quarantine back to staging after finance review confirms validity.",
            True,
            "quarantine_invalid_records",
            allowed,
        ),
        _make_action(
            4,
            "REC-INC03-04",
            "Replay confirmed missing payments to temporary target",
            "DATA_RECOVERY",
            "Once upstream confirms missing captures exist, replay the payment slice into a temporary target and re-run reconciliation.",
            [
                "Upstream confirms missing payment records are available for extraction.",
                "Finance and data owner approve replay_batch_to_temporary_target.",
            ],
            "Updated reconciliation report showing resolved missing references without introducing duplicates.",
            "High — replaying unverified payment feeds risks double-recording payments or skewing settlement balances.",
            "Discard temporary target and keep prior curated snapshot; escalate unresolved gaps to finance.",
            True,
            "replay_batch_to_temporary_target",
            allowed,
        ),
    ]


def _inc04_actions(ev: Dict[str, Any], triggered: bool, allowed: List[str]) -> List[Dict[str, Any]]:
    del ev
    if not triggered:
        return [
            _make_action(
                1,
                "REC-INC04-01",
                "Log schema contract compliance verification",
                "READ_ONLY_CHECK",
                "Record that all monitored datasets conform to config/schema_contract.json.",
                ["Member 2 INC-04 detection output is available."],
                "Audit record confirms zero added, removed, renamed, or type-changed columns.",
                "Low — read-only logging.",
                "No rollback required.",
                False,
                None,
                allowed,
            ),
            _make_action(
                2,
                "REC-INC04-02",
                "Maintain schema change-control gate",
                "GOVERNANCE_CHANGE",
                "Keep pre-ingestion contract validation and producer change notification enforced.",
                ["Schema governance owners identified."],
                "Future producer changes undergo compatibility review before reaching staging.",
                "Low — governance verification.",
                "No rollback required.",
                True,
                None,
                allowed,
            ),
        ]

    return [
        _make_action(
            1,
            "REC-INC04-01",
            "Confirm upstream producer schema change logs",
            "READ_ONLY_CHECK",
            "Verify whether added, removed, renamed, or type-changed columns are intentional producer releases or regressions.",
            ["Member 2 dataset_details diff and producer release notes are available."],
            "Documented classification of each schema change as additive/compatible vs breaking.",
            "Low — read-only investigation.",
            "Pause downstream promotion while change intent is unconfirmed.",
            False,
            None,
            allowed,
        ),
        _make_action(
            2,
            "REC-INC04-02",
            "Quarantine incompatible schema records",
            "DATA_RECOVERY",
            "Isolate records with breaking column removals or incompatible data-type changes before downstream loading.",
            [
                "REC-INC04-01 identifies breaking schema changes.",
                "Human approval granted for quarantine_invalid_records.",
            ],
            "Breaking records contained in quarantine while raw inputs remain untouched.",
            "Medium — quarantining the batch delays downstream data freshness until compatibility is restored.",
            "Reprocess quarantined raw batch once compatible schema mapping is approved and deployed.",
            True,
            "quarantine_invalid_records",
            allowed,
        ),
        _make_action(
            3,
            "REC-INC04-03",
            "Approve compatible schema mapping or contract version",
            "GOVERNANCE_CHANGE",
            "Introduce backward-compatible column mapping/versioned schema_contract.json update after producer and consumer sign-off.",
            [
                "Downstream data and BI owners have reviewed the impact.",
                "Human approval granted for schema contract update.",
            ],
            "Versioned, backward-compatible schema contract preserving existing downstream field expectations.",
            "High — premature contract changes can mask upstream defects or break downstream SQL/BI consumers.",
            "Revert to prior schema_contract.json version and hold drifted batches in quarantine.",
            True,
            None,
            allowed,
        ),
        _make_action(
            4,
            "REC-INC04-04",
            "Validate downstream staging and BI SQL compatibility",
            "READ_ONLY_CHECK",
            "Re-run schema checks and dry-run staging, reconciliation, and BI queries against the proposed contract.",
            ["REC-INC04-03 draft mapping is ready in a non-production environment."],
            "Verified zero breaking SQL or type-cast errors prior to resuming loads.",
            "Low — read-only / non-production validation.",
            "Hold release if any downstream check fails.",
            False,
            None,
            allowed,
        ),
    ]


def _inc05_actions(ev: Dict[str, Any], triggered: bool, allowed: List[str]) -> List[Dict[str, Any]]:
    wm = ev.get("watermark_date", "configured watermark")
    if not triggered:
        return [
            _make_action(
                1,
                "REC-INC05-01",
                "Confirm on-time arrival relative to watermark",
                "READ_ONLY_CHECK",
                f"Record confirmation that zero records arrived prior to watermark {wm}.",
                ["Member 2 INC-05 detection output is available."],
                "Audit record confirms SLA freshness compliance for the evaluated batch.",
                "Low — read-only verification.",
                "No rollback required.",
                False,
                None,
                allowed,
            ),
            _make_action(
                2,
                "REC-INC05-02",
                "Explicitly document watermark policy in config",
                "GOVERNANCE_CHANGE",
                "Confirm watermark_date is explicitly set in config/pipeline_config.json rather than relying on a default cutoff.",
                ["Reporting period cutoff rules are confirmed by stakeholders."],
                "Explicit, auditable watermark configuration.",
                "Low — configuration governance review.",
                "Retain prior documented cutoff if stakeholder approval is pending.",
                True,
                None,
                allowed,
            ),
        ]

    return [
        _make_action(
            1,
            "REC-INC05-01",
            "Verify watermark policy and period-cutoff status",
            "READ_ONLY_CHECK",
            f"Confirm whether records dated before watermark {wm} belong to an open or closed reporting period and verify watermark_source.",
            ["Member 2 dataset_breakdown dates and reporting calendar are available."],
            "Clear decision on whether late records require restatement or open-period incremental backfill.",
            "Low — read-only policy verification.",
            "No rollback required; defer backfill if period cutoff status is unclear.",
            False,
            None,
            allowed,
        ),
        _make_action(
            2,
            "REC-INC05-02",
            "Run controlled incremental backfill to temporary target",
            "DATA_RECOVERY",
            "Backfill only the affected late-arrival date partitions into a temporary target with duplicate protection.",
            [
                "REC-INC05-01 completed and affected date window confirmed.",
                "Human approval granted for replay_batch_to_temporary_target.",
            ],
            "Isolated backfilled partitions ready for validation without disturbing unaffected periods.",
            "Medium — overly broad backfills or missing dedup keys risk duplicating records or altering historical metrics.",
            "Discard temporary target partitions; existing curated reporting tables remain unchanged.",
            True,
            "replay_batch_to_temporary_target",
            allowed,
        ),
        _make_action(
            3,
            "REC-INC05-03",
            "Re-aggregate affected metrics with stakeholder approval",
            "PIPELINE_CONTROL",
            "Refresh affected date-partition aggregates and obtain sign-off before updating published period KPIs.",
            [
                "REC-INC05-02 temporary backfill validated with zero duplicates.",
                "Finance/BI owner approves closed-period adjustment if applicable.",
            ],
            "Consistent period-over-period trends and SLA freshness metrics.",
            "High — updating closed reporting periods without sign-off breaks audit consistency.",
            "Retain previously published snapshot and log late-arriving adjustments as a supplemental delta.",
            True,
            None,
            allowed,
        ),
        _make_action(
            4,
            "REC-INC05-04",
            "Formalize watermark_date and late-arrival window",
            "GOVERNANCE_CHANGE",
            "Add explicit watermark_date and grace-window policy to config/pipeline_config.json.",
            ["Stakeholders agree on late-arrival handling SLA."],
            "Repeatable, explicit watermark evaluation on future pipeline runs.",
            "Low — configuration update pending review.",
            "Revert pipeline_config.json to previous version if unexpected cutoff alerts occur.",
            True,
            None,
            allowed,
        ),
    ]


def _inc06_actions(
    ev: Dict[str, Any],
    triggered: bool,
    severity: Optional[str],
    allowed: List[str],
) -> tuple[str, List[Dict[str, Any]]]:
    disposition = determine_dq_disposition(ev, severity=severity)
    cfg_thresh = ev.get("configured_threshold_pct")
    thresh_label = f"{cfg_thresh}%" if cfg_thresh is not None else "configured threshold"

    if disposition == "ACCEPT" or not triggered:
        return disposition, [
            _make_action(
                1,
                "REC-INC06-01",
                "Accept batch under clean DQ verification",
                "READ_ONLY_CHECK",
                "Record zero failed data quality checks across raw scans and DQ result logs.",
                ["Member 2 INC-06 detection output is available."],
                "Batch approved on quality criteria for normal downstream progression.",
                "Low — read-only acceptance record.",
                "No rollback required.",
                False,
                None,
                allowed,
            ),
            _make_action(
                2,
                "REC-INC06-02",
                "Review DQ threshold configuration",
                "GOVERNANCE_CHANGE",
                f"Periodically verify that configured threshold ({thresh_label}) remains aligned with business tolerance.",
                ["Data quality SLA owners available for review."],
                "Confirmed threshold adequacy with no unapproved relaxation.",
                "Low — governance review only.",
                "Keep existing threshold unchanged unless formally approved.",
                True,
                None,
                allowed,
            ),
        ]

    if disposition == "STOP":
        return disposition, [
            _make_action(
                1,
                "REC-INC06-01",
                "Stop downstream promotion due to threshold breach",
                "PIPELINE_CONTROL",
                f"Halt promotion of the batch because data quality failure rate breached {thresh_label} or critical FK integrity rules.",
                [
                    "Member 2 INC-06 evidence confirms STOP disposition.",
                    "Human approval granted for pipeline hold/escalation (if automating gates).",
                ],
                "Defective batch prevented from contaminating curated tables and BI dashboards.",
                "Medium — holding the batch delays downstream data availability until remediation completes.",
                "Keep prior clean snapshot live and escalate to data owners for expedited upstream fix.",
                True,
                None,
                allowed,
            ),
            _make_action(
                2,
                "REC-INC06-02",
                "Isolate failing DQ rules and reconcile raw vs logged checks",
                "READ_ONLY_CHECK",
                "Pinpoint invalid dates, missing foreign keys, negative quantities, and invalid amounts in both raw scans and data_quality_results.csv.",
                ["data_quality_results.csv and raw datasets are readable."],
                "Verified root cause list mapping failing rules to upstream fields and batch lineage.",
                "Low — read-only investigation.",
                "No rollback required.",
                False,
                None,
                allowed,
            ),
            _make_action(
                3,
                "REC-INC06-03",
                "Quarantine invalid records in staging",
                "DATA_RECOVERY",
                "Route failing records to a quarantine table/path while leaving original raw input files untouched.",
                [
                    "REC-INC06-02 identified failing records.",
                    "Human approval granted for quarantine_invalid_records.",
                ],
                "Invalid rows isolated for remediation and audit traceability.",
                "Medium — over-broad quarantine rules may withhold valid orders or payments.",
                "Restore rows from raw inputs or release cleared records after rule/data verification.",
                True,
                "quarantine_invalid_records",
                allowed,
            ),
            _make_action(
                4,
                "REC-INC06-04",
                "Re-validate DQ rates before restart approval",
                "READ_ONLY_CHECK",
                f"Re-run Member 2 DQ checks and confirm failure rates fall within {thresh_label} before requesting resume approval.",
                ["Upstream fix or approved quarantine completed."],
                "Verified passing DQ report supporting safe restart sign-off.",
                "Low — read-only verification.",
                "Keep batch stopped if any threshold remains breached.",
                False,
                None,
                allowed,
            ),
        ]

    # QUARANTINE disposition (failures detected, overall/rule rates within configured threshold)
    return disposition, [
        _make_action(
            1,
            "REC-INC06-01",
            "Reconcile reported DQ log failures against raw CSV scans",
            "READ_ONLY_CHECK",
            "Explain any discrepancy between FAILED rules logged in data_quality_results.csv and current raw dataset scans.",
            ["Member 2 raw_checks and reported_dq_results are available."],
            "Confirmed lineage explaining whether failed rows exist in the current batch or an earlier snapshot.",
            "Low — read-only verification.",
            "No rollback required; escalate to STOP if current raw scan proves worse than logged.",
            False,
            None,
            allowed,
        ),
        _make_action(
            2,
            "REC-INC06-02",
            "Quarantine invalid records while keeping batch within threshold",
            "DATA_RECOVERY",
            f"Isolate invalid dates, negative quantities, invalid amounts, or broken foreign keys when present, because failures remain within {thresh_label}.",
            [
                "REC-INC06-01 completed.",
                "Human approval granted for quarantine_invalid_records.",
            ],
            "Flagged records isolated for remediation while clean verified records remain eligible for release.",
            "Medium — releasing clean records without resolving log-vs-raw lineage discrepancies risks masking upstream regressions.",
            "Hold the entire batch (escalate to STOP) and restore quarantine view from unchanged raw files if defect scope grows.",
            True,
            "quarantine_invalid_records",
            allowed,
        ),
        _make_action(
            3,
            "REC-INC06-03",
            "Monitor and escalate to STOP if threshold is breached",
            "PIPELINE_CONTROL",
            f"Enforce gate preventing promotion if re-verification pushes any rule above {thresh_label}.",
            ["Re-check metrics available prior to downstream publish."],
            "Safe threshold-governed accept/quarantine/stop enforcement.",
            "Low — preventive escalation gate.",
            "Default to holding promotion pending human review if metrics cannot be verified.",
            True,
            None,
            allowed,
        ),
    ]


def generate_recovery_plan(
    incident_data: Dict[str, Any],
    allowed_operations: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Generate an ordered, non-executing recovery recommendation plan for Member 4.

    Guaranteed NEVER to execute any recovery action.
    """
    if not isinstance(incident_data, dict):
        incident_data = {}

    incident_id = str(incident_data.get("incident_id", "UNKNOWN")).strip() or "UNKNOWN"
    incident_name = str(incident_data.get("incident_name", incident_id)).strip() or incident_id
    triggered = (
        bool(incident_data["triggered"])
        if "triggered" in incident_data
        else str(incident_data.get("status", "")).upper() == "TRIGGERED"
    )
    status = "TRIGGERED" if triggered else "NOT_TRIGGERED"
    severity = str(incident_data.get("severity", "Low"))
    ev = incident_data.get("evidence") if isinstance(incident_data.get("evidence"), dict) else {}

    effective_allowed = (
        list(allowed_operations)
        if allowed_operations is not None
        else load_allowed_recovery_operations()
    )

    dq_disposition: Optional[str] = None
    if incident_id == "INC-01":
        actions = _inc01_actions(ev, triggered, effective_allowed)
    elif incident_id == "INC-02":
        actions = _inc02_actions(ev, triggered, effective_allowed)
    elif incident_id == "INC-03":
        actions = _inc03_actions(ev, triggered, effective_allowed)
    elif incident_id == "INC-04":
        actions = _inc04_actions(ev, triggered, effective_allowed)
    elif incident_id == "INC-05":
        actions = _inc05_actions(ev, triggered, effective_allowed)
    elif incident_id == "INC-06":
        dq_disposition, actions = _inc06_actions(ev, triggered, severity, effective_allowed)
    else:
        actions = [
            _make_action(
                1,
                f"REC-{incident_id}-01",
                "Perform manual incident triage",
                "READ_ONLY_CHECK",
                "Review raw evidence manually because no predefined recovery playbook exists for this incident_id.",
                ["Incident payload and logs are accessible."],
                "Human-reviewed diagnosis and recovery proposal.",
                "Medium — unclassified incidents may carry unknown downstream risk.",
                "Do not run automated recovery; escalate to data engineering owner.",
                True,
                None,
                effective_allowed,
            )
        ]

    return {
        "incident_id": incident_id,
        "incident_name": incident_name,
        "status": status,
        "triggered": triggered,
        "severity": severity,
        "execution_mode": EXECUTION_MODE,
        "executed": False,
        "requires_human_approval": any(a["requires_human_approval"] for a in actions),
        "dq_disposition": dq_disposition,
        "allowed_recovery_operations": effective_allowed,
        "action_count": len(actions),
        "approval_required_count": sum(1 for a in actions if a["requires_human_approval"]),
        "actions": actions,
        "generated_by": "Member 3 - Recovery Recommendation Engine (rule-based)",
        "generated_at": _now_iso(),
    }
