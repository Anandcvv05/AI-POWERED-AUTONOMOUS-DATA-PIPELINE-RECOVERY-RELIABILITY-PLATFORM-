"""Prompt templates and A4 contract constants for Member 3 AI Diagnosis Engine."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

SUPPORTED_INCIDENT_IDS = (
    "INC-01",
    "INC-02",
    "INC-03",
    "INC-04",
    "INC-05",
    "INC-06",
)

VALID_CONFIDENCE_LEVELS = ("High", "Medium", "Low")

REQUIRED_DIAGNOSIS_FIELDS = (
    "incident_id",
    "summary",
    "evidence_refs",
    "likely_cause",
    "recommended_actions",
    "risks",
    "confidence",
)

SYSTEM_PROMPT = """You are the AI Root Cause Analysis engine for an autonomous data pipeline reliability platform.

Strict safety and grounding rules:
1. Return ONLY a single valid JSON object. Do not include markdown fences or commentary outside the JSON.
2. Required exact top-level keys:
   - "incident_id": string (exact incident ID from the input payload)
   - "summary": string (confirmed factual evidence only; clearly label NOT_TRIGGERED incidents)
   - "evidence_refs": list of non-empty strings referencing exact fields, IDs, logs, or report paths from the input
   - "likely_cause": string (evidence-based hypothesis explicitly separated from confirmed facts; use cautious phrasing such as "possible cause" or "likely hypothesis")
   - "recommended_actions": list of non-empty strings describing safe, non-destructive, human-approval-gated steps aligned with allowed_recovery_operations
   - "risks": list of non-empty strings describing operational, financial, or data-integrity risks
   - "confidence": EXACTLY one of "High", "Medium", or "Low"
3. NEVER invent, estimate, extrapolate, or alter any numerical metric. Every number in your output must come verbatim from the supplied deterministic evidence.
4. Clearly distinguish confirmed evidence from possible causes. Do not claim an unverified hypothesis as confirmed fact.
5. NEVER instruct automatic execution of destructive or production-modifying recovery actions. Recommendations are reviewed by a human operator before execution (Member 4).
6. If evidence fields are missing or conflicting, explicitly state the gap and lower confidence accordingly (typically "Low" or "Medium").
"""

INCIDENT_GUIDANCE: Dict[str, str] = {
    "INC-01": (
        "INC-01 (Partial Pipeline Load): Compare source_count, processed_count, rejected_count, "
        "and loaded_count across incomplete_runs. Cite failed_tasks (task_id, task_name, rows_read, "
        "rows_written, duration_seconds) and error_logs (error_code, stage, message). Explain why "
        "source records may not have finished loading (e.g., task timeout, interrupted commit, or "
        "target contention) as a hypothesis distinct from confirmed counts. Recommend validating "
        "staging records and target commit checkpoints before replay to a temporary target."
    ),
    "INC-02": (
        "INC-02 (Duplicate Batch After Retry): Report duplicate_order_id_count, "
        "duplicate_business_key_count, business_key_columns, sample_duplicate_order_ids, and "
        "retry_or_duplicate_log_mentions. If triggered, explain retry/non-idempotent ingestion "
        "as possible causes and recommend deduplication using the documented business key plus "
        "idempotent processing. If not triggered, clearly state zero confirmed duplicates and "
        "recommend maintaining preventive idempotency checks."
    ),
    "INC-03": (
        "INC-03 (Payment Reconciliation Mismatch): Break down missing_payment_count, "
        "orphan_payment_count, duplicate_payment_id_count, duplicate_order_payment_count, "
        "amount_mismatch_count, gross_amount_difference, missing_payment_amount, "
        "matched_amount_difference, and payment_status_breakdown (FAILED/PENDING/SUCCESS). "
        "Reference sample IDs and reports/reconciliation_report.csv. Note that FAILED and PENDING "
        "payments are distinct from missing payment references, and warn not to assume overlap "
        "with INC-01 unloaded records is disjoint without ID-level proof."
    ),
    "INC-04": (
        "INC-04 (Schema Drift): Summarize added_count, removed_count, renamed_count, and "
        "type_changed_count plus per-dataset added_columns, removed_columns, possible_renames, "
        "and type_changes from dataset_details. Distinguish additive non-breaking drift from "
        "breaking removals/type changes/renames. Recommend compatible schema handling, contract "
        "review, and downstream SQL validation. If not triggered, confirm contract alignment."
    ),
    "INC-05": (
        "INC-05 (Late-Arriving Data): Cite watermark_date, watermark_source, late_record_count, "
        "late_ratio_pct, and per-dataset earliest_late_date/latest_late_date and sample IDs. "
        "Explain possible causes such as delayed upstream extraction, offline sync lag, or "
        "timezone/cutoff misalignment. Recommend controlled incremental backfill scoped to "
        "affected date partitions and formalizing watermark policy."
    ),
    "INC-06": (
        "INC-06 (Data Quality Threshold Breach): Explicitly distinguish raw_checks from "
        "reported_dq_results (data_quality_results.csv), highlighting invalid dates, missing or "
        "unmatched foreign keys, negative/non-positive quantities, and invalid amounts. Cite "
        "configured_threshold_pct, threshold_breached, overall_failure_pct, and "
        "max_rule_failure_pct. Recommend ACCEPT (zero failures), QUARANTINE (failures within "
        "configured threshold), or STOP (threshold breached / critical FK failure) based strictly "
        "on the configured threshold."
    ),
}

OUTPUT_CONTRACT_EXAMPLE: Dict[str, Any] = {
    "incident_id": "INC-01",
    "summary": "Confirmed deterministic facts grounded strictly in input evidence.",
    "evidence_refs": ["incident_results.json:INC-01.evidence"],
    "likely_cause": "Confirmed evidence indicates ...; possible cause hypothesis (unconfirmed): ...",
    "recommended_actions": [
        "Validate staging records and target commit checkpoints before requesting replay approval."
    ],
    "risks": ["Replaying without checkpoint verification could introduce duplicate records."],
    "confidence": "High",
}


def build_diagnosis_prompt(
    incident_data: Dict[str, Any],
    extra_context: Optional[Dict[str, Any]] = None,
) -> str:
    """Build a structured user prompt containing only verified Member 2 incident data."""
    incident_id = str(incident_data.get("incident_id", "UNKNOWN"))
    guidance = INCIDENT_GUIDANCE.get(
        incident_id,
        "Analyze the incident strictly using the provided evidence without inventing any metrics.",
    )

    payload: Dict[str, Any] = {"incident": incident_data}
    if extra_context:
        payload["additional_context"] = extra_context

    return (
        f"Analyze pipeline reliability incident {incident_id}.\n\n"
        f"Diagnostic guidance:\n{guidance}\n\n"
        "Input deterministic evidence (JSON):\n"
        f"{json.dumps(payload, indent=2, default=str)}\n\n"
        "Required JSON response format (example structure only; do not copy example text):\n"
        f"{json.dumps(OUTPUT_CONTRACT_EXAMPLE, indent=2)}\n\n"
        "Return ONLY the raw JSON object."
    )


def build_messages(
    incident_data: Dict[str, Any],
    extra_context: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, str]]:
    """Return role-structured chat messages for LLM providers."""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_diagnosis_prompt(incident_data, extra_context)},
    ]
