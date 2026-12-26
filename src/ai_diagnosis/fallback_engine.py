"""Deterministic fallback diagnosis engine for Member 3.

Provides evidence-grounded, rule-based root-cause explanations for INC-01 through INC-06
when no AI service is available or when an AI response fails A4 contract validation.

Guarantees:
- Never invents numerical metrics; reads strictly from Member 2 incident evidence.
- Handles both TRIGGERED and NOT_TRIGGERED states as well as missing/partial evidence.
- Clearly separates confirmed factual evidence from possible cause hypotheses.
- Always produces a dictionary conforming to the A4 structured output contract.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


def _get_evidence(incident_data: Dict[str, Any]) -> Dict[str, Any]:
    ev = incident_data.get("evidence")
    return ev if isinstance(ev, dict) else {}


def _is_triggered(incident_data: Dict[str, Any]) -> bool:
    if "triggered" in incident_data:
        return bool(incident_data["triggered"])
    return str(incident_data.get("status", "")).upper() == "TRIGGERED"


def determine_dq_disposition(
    evidence: Dict[str, Any],
    severity: Optional[str] = None,
) -> str:
    """Return 'ACCEPT', 'QUARANTINE', or 'STOP' strictly from configured DQ evidence."""
    if not evidence:
        return "QUARANTINE"

    total_failed = evidence.get("total_failed_records")
    failed_rules = evidence.get("failed_rule_count")
    threshold_breached = evidence.get("threshold_breached")
    threshold_pct = evidence.get("configured_threshold_pct")
    missing_fk_ratio = evidence.get("missing_fk_ratio_pct")

    if total_failed == 0 and (failed_rules is None or failed_rules == 0):
        return "ACCEPT"

    fk_breached = (
        isinstance(missing_fk_ratio, (int, float))
        and isinstance(threshold_pct, (int, float))
        and missing_fk_ratio >= threshold_pct
    )
    if (
        threshold_breached is True
        or fk_breached
        or str(severity or "").lower() in {"critical", "high"}
    ):
        return "STOP"

    if (total_failed is not None and total_failed > 0) or (
        failed_rules is not None and failed_rules > 0
    ):
        return "QUARANTINE"

    return "QUARANTINE"


def _missing_evidence_diagnosis(
    incident_id: str,
    incident_name: str,
    fallback_reason: str,
) -> Tuple[Dict[str, Any], List[str], List[str]]:
    confirmed = [
        f"Incident '{incident_id}' ({incident_name}) was submitted without detailed deterministic evidence."
    ]
    causes = [
        "Root cause cannot be determined reliably until Member 2's structured evidence object is supplied."
    ]
    diagnosis = {
        "incident_id": incident_id,
        "summary": (
            f"Confirmed evidence unavailable for {incident_id} ({incident_name}): "
            "the input payload is missing structured evidence metrics. "
            "Generated in deterministic fallback mode."
        ),
        "evidence_refs": [],
        "likely_cause": (
            "Possible cause cannot be inferred without confirmed logs, counts, or contract outputs. "
            "Re-run Member 2's incident detection engine to populate evidence before diagnosing."
        ),
        "recommended_actions": [
            "Regenerate reports/incident_results.json using Member 2's detection engine before remediation.",
            "Do not execute any recovery operation until deterministic evidence is attached and reviewed.",
        ],
        "risks": [
            "Acting on incomplete incident payloads risks unnecessary pipeline pauses or unverified data mutations.",
        ],
        "confidence": "Low",
    }
    return diagnosis, confirmed, causes


def _diagnose_inc01(
    incident_data: Dict[str, Any],
    ev: Dict[str, Any],
    fallback_reason: str,
) -> Tuple[Dict[str, Any], List[str], List[str]]:
    triggered = _is_triggered(incident_data)
    refs: List[str] = []
    confirmed: List[str] = []
    causes: List[str] = []

    src = ev.get("source_count")
    loaded = ev.get("loaded_count")
    missing = ev.get("missing_records")
    ratio = ev.get("missing_ratio_pct")
    incomplete_runs = ev.get("incomplete_runs") if isinstance(ev.get("incomplete_runs"), list) else []

    if src is not None:
        refs.append(f"incident_results.json:INC-01.evidence.source_count={src}")
    if loaded is not None:
        refs.append(f"incident_results.json:INC-01.evidence.loaded_count={loaded}")
    if missing is not None:
        refs.append(f"incident_results.json:INC-01.evidence.missing_records={missing}")
    if ratio is not None:
        refs.append(f"incident_results.json:INC-01.evidence.missing_ratio_pct={ratio}")

    if not triggered:
        confirmed.append(
            f"Partial load check is NOT_TRIGGERED (source_count={src}, loaded_count={loaded}, missing_records={missing})."
        )
        causes.append("No partial load condition detected; no failure hypothesis applies.")
        summary = (
            f"Confirmed evidence shows INC-01 is NOT_TRIGGERED. "
            f"Pipeline runs reported source_count={src}, loaded_count={loaded}, and missing_records={missing}."
        )
        likely_cause = "No failure detected in the inspected runs; all tracked records loaded without loss."
        actions = [
            "Record the clean completeness check in monitoring history.",
            "Continue monitoring task durations and load-stage error logs for future timeout risk.",
        ]
        risks = [
            "Future unmonitored load timeouts could still cause partial commits if checkpoint checks are absent.",
        ]
        confidence = "High" if (src is not None and loaded is not None) else "Medium"
        return (
            {
                "incident_id": "INC-01",
                "summary": summary,
                "evidence_refs": refs,
                "likely_cause": likely_cause,
                "recommended_actions": actions,
                "risks": risks,
                "confidence": confidence,
            },
            confirmed,
            causes,
        )

    run_details: List[str] = []
    task_details: List[str] = []
    has_timeout_log = False
    has_task_evidence = False
    for run in incomplete_runs:
        if not isinstance(run, dict):
            continue
        rid = run.get("run_id", "unknown_run")
        r_src = run.get("source_count")
        r_proc = run.get("processed_count")
        r_rej = run.get("rejected_count")
        r_load = run.get("loaded_count")
        r_miss = run.get("missing_records")
        r_status = run.get("status")
        refs.append(f"data/raw/pipeline_runs.csv:{rid}")
        run_details.append(
            f"{rid} (status={r_status}, source={r_src}, processed={r_proc}, rejected={r_rej}, "
            f"loaded={r_load}, missing={r_miss})"
        )
        confirmed.append(
            f"Run {rid} finished with status={r_status}: source_count={r_src}, "
            f"processed_count={r_proc}, rejected_count={r_rej}, loaded_count={r_load}."
        )

        failed_tasks = run.get("failed_tasks") if isinstance(run.get("failed_tasks"), list) else []
        for task in failed_tasks:
            if not isinstance(task, dict):
                continue
            has_task_evidence = True
            tid = task.get("task_id", "unknown_task")
            tname = task.get("task_name", "")
            tstat = task.get("task_status", "")
            tread = task.get("rows_read")
            twritten = task.get("rows_written")
            tdur = task.get("duration_seconds")
            refs.append(f"data/raw/pipeline_tasks.csv:{tid}")
            task_details.append(
                f"{tid} ({tname}, status={tstat}, rows_read={tread}, rows_written={twritten}, duration={tdur}s)"
            )
            confirmed.append(
                f"Task {tid} ({tname}) ended {tstat} after {tdur}s (rows_read={tread}, rows_written={twritten})."
            )

        error_logs = run.get("error_logs") if isinstance(run.get("error_logs"), list) else []
        for lg in error_logs:
            if not isinstance(lg, dict):
                continue
            code = lg.get("error_code") or "NO_CODE"
            stage = lg.get("stage", "")
            msg = lg.get("message", "")
            ts = lg.get("timestamp", "")
            refs.append(f"data/raw/pipeline_logs.csv:{code}@{stage}")
            confirmed.append(f"Log [{ts}] stage={stage} code={code}: {msg}.")
            if "timeout" in str(msg).lower() or "timeout" in str(stage).lower():
                has_timeout_log = True

    if not run_details and src is not None and loaded is not None:
        confirmed.append(
            f"Aggregate load counts show source_count={src}, loaded_count={loaded}, "
            f"missing_records={missing}, missing_ratio_pct={ratio}%."
        )

    if has_timeout_log:
        causes.append(
            "Possible cause (consistent with timeout error log): Load-stage write timeout interrupted "
            "the batch mid-commit before all processed records were written."
        )
        causes.append(
            "Secondary possible causes (unconfirmed): target database lock contention, resource/network "
            "throttling, or overly aggressive load timeout configuration."
        )
        confidence = "High" if has_task_evidence else "Medium"
    elif incomplete_runs:
        causes.append(
            "Possible causes (unconfirmed due to missing timeout log): partial transaction failure, "
            "worker crash, network drop, or unlogged rejection during load."
        )
        confidence = "Medium"
    else:
        causes.append(
            "Possible cause cannot be narrowed without per-run task and error log records."
        )
        confidence = "Low"

    summary_parts = ["Confirmed evidence shows INC-01 (Partial Pipeline Load) is TRIGGERED."]
    if run_details:
        summary_parts.append("Incomplete run(s): " + "; ".join(run_details) + ".")
    elif missing is not None:
        summary_parts.append(
            f"Aggregate metrics show source_count={src}, loaded_count={loaded}, "
            f"missing_records={missing} ({ratio}%)."
        )
    if task_details:
        summary_parts.append("Failed task(s): " + "; ".join(task_details) + ".")
    if has_timeout_log and confirmed:
        summary_parts.append(confirmed[-1])
    summary = " ".join(p for p in summary_parts if p).strip()

    likely_cause = (
        f"Confirmed evidence stops at the load stage discrepancy (missing_records={missing}). "
        + " ".join(causes)
    )

    actions = [
        "Validate staging records against the failed run counts and inspect Load-stage error logs before restarting.",
        "Verify the target table commit checkpoint/high-watermark to identify already-committed records.",
        "After human approval, use replay_batch_to_temporary_target to load only the unloaded slice into an isolated temporary target.",
        "Reconcile temporary target counts against source_count before approving promotion to curated tables.",
    ]
    risks = [
        "Replaying without verifying the commit checkpoint may duplicate already-loaded records.",
        "Downstream order volume, gross revenue, and completeness SLA metrics remain understated while unloaded records are missing.",
        "Do not assume INC-01 missing-order exposure is strictly disjoint from INC-03 missing-payment exposure without ID-level mapping.",
    ]

    return (
        {
            "incident_id": "INC-01",
            "summary": summary,
            "evidence_refs": list(dict.fromkeys(refs)),
            "likely_cause": likely_cause,
            "recommended_actions": actions,
            "risks": risks,
            "confidence": confidence,
        },
        confirmed,
        causes,
    )


def _diagnose_inc02(
    incident_data: Dict[str, Any],
    ev: Dict[str, Any],
    fallback_reason: str,
) -> Tuple[Dict[str, Any], List[str], List[str]]:
    triggered = _is_triggered(incident_data)
    refs: List[str] = []
    confirmed: List[str] = []
    causes: List[str] = []

    total_rows = ev.get("total_order_rows")
    unique_ids = ev.get("unique_order_id_count")
    dup_id_cnt = ev.get("duplicate_order_id_count")
    dup_bk_cnt = ev.get("duplicate_business_key_count")
    dup_ratio = ev.get("duplicate_ratio_pct")
    bk_cols = ev.get("business_key_columns") if isinstance(ev.get("business_key_columns"), list) else []
    sample_ids = ev.get("sample_duplicate_order_ids") if isinstance(ev.get("sample_duplicate_order_ids"), list) else []
    retry_mentions = ev.get("retry_or_duplicate_log_mentions")

    for key in (
        "total_order_rows",
        "unique_order_id_count",
        "duplicate_order_id_count",
        "duplicate_business_key_count",
        "duplicate_ratio_pct",
        "retry_or_duplicate_log_mentions",
    ):
        if key in ev and ev[key] is not None:
            refs.append(f"incident_results.json:INC-02.evidence.{key}={ev[key]}")
    for oid in sample_ids:
        refs.append(f"data/raw/orders_batch.csv:{oid}")

    if not triggered:
        confirmed.append(
            f"Duplicate check is NOT_TRIGGERED: total_order_rows={total_rows}, "
            f"unique_order_id_count={unique_ids}, duplicate_order_id_count={dup_id_cnt}, "
            f"duplicate_business_key_count={dup_bk_cnt}, retry_or_duplicate_log_mentions={retry_mentions}."
        )
        causes.append("No duplicate records observed in the current batch; no active retry-duplication cause confirmed.")
        summary = (
            f"Confirmed evidence shows INC-02 (Duplicate Batch) is NOT_TRIGGERED. "
            f"Across total_order_rows={total_rows} (unique_order_id_count={unique_ids}), "
            f"duplicate_order_id_count={dup_id_cnt}, duplicate_business_key_count={dup_bk_cnt}, "
            f"and retry_or_duplicate_log_mentions={retry_mentions}."
        )
        likely_cause = (
            "No duplicate-batch incident is active in the inspected orders batch. "
            "Future retry risk remains possible if ingestion lacks idempotency keys and unique constraints."
        )
        actions = [
            "Maintain unique primary-key enforcement on order_id and track the documented composite business key.",
            "Confirm ingestion writes are idempotent before enabling automated batch retries.",
        ]
        risks = [
            "If future retries re-ingest batches without idempotent upsert logic, order counts and revenue could be double-counted.",
        ]
        confidence = "High" if (dup_id_cnt is not None and dup_bk_cnt is not None) else "Medium"
        return (
            {
                "incident_id": "INC-02",
                "summary": summary,
                "evidence_refs": list(dict.fromkeys(refs)),
                "likely_cause": likely_cause,
                "recommended_actions": actions,
                "risks": risks,
                "confidence": confidence,
            },
            confirmed,
            causes,
        )

    confirmed.append(
        f"Duplicates detected: duplicate_order_id_count={dup_id_cnt}, "
        f"duplicate_business_key_count={dup_bk_cnt}, duplicate_ratio_pct={dup_ratio}%."
    )
    if sample_ids:
        confirmed.append(f"Sample duplicate order IDs: {', '.join(str(x) for x in sample_ids)}.")
    if retry_mentions is not None:
        confirmed.append(f"Pipeline logs contain retry_or_duplicate_log_mentions={retry_mentions}.")

    if retry_mentions and retry_mentions > 0:
        causes.append(
            "Possible cause (aligned with retry/duplicate log mentions): non-idempotent batch retry "
            "replayed previously ingested records without deduplication or upsert semantics."
        )
        confidence = "High"
    else:
        causes.append(
            "Possible causes (unconfirmed — no retry log mentions confirmed): upstream duplicate emission, "
            "non-idempotent replay/backfill, or missing primary-key/business-key uniqueness check."
        )
        confidence = "Medium"

    bk_text = ", ".join(str(c) for c in bk_cols) if bk_cols else "documented business key"
    summary = (
        f"Confirmed evidence shows INC-02 (Duplicate Batch) is TRIGGERED. "
        f"Out of total_order_rows={total_rows}, duplicate_order_id_count={dup_id_cnt} and "
        f"duplicate_business_key_count={dup_bk_cnt} ({dup_ratio}%)."
        + (f" Sample IDs: {', '.join(str(x) for x in sample_ids)}." if sample_ids else "")
    )
    likely_cause = " ".join(causes)
    actions = [
        f"Audit retry history and isolate duplicate rows by order_id and business key ({bk_text}).",
        "After human approval, run deduplicate_staging on staged orders before promoting to curated tables.",
        "Implement idempotent processing (dedup/upsert key enforcement and unique constraints) prior to retrying failed batches.",
    ]
    risks = [
        "Promoting duplicate records overstates order volume, gross revenue, and may trigger downstream duplicate fulfillment or billing.",
        "Deduplicating with an incomplete business key could inadvertently drop distinct legitimate orders.",
    ]
    return (
        {
            "incident_id": "INC-02",
            "summary": summary,
            "evidence_refs": list(dict.fromkeys(refs)),
            "likely_cause": likely_cause,
            "recommended_actions": actions,
            "risks": risks,
            "confidence": confidence,
        },
        confirmed,
        causes,
    )


def _diagnose_inc03(
    incident_data: Dict[str, Any],
    ev: Dict[str, Any],
    fallback_reason: str,
) -> Tuple[Dict[str, Any], List[str], List[str]]:
    triggered = _is_triggered(incident_data)
    refs: List[str] = ["reports/reconciliation_report.csv"] if triggered else []
    confirmed: List[str] = []
    causes: List[str] = []

    keys_to_ref = (
        "total_unique_orders",
        "total_payment_rows",
        "matched_order_count",
        "missing_payment_count",
        "missing_payment_ratio_pct",
        "orphan_payment_count",
        "duplicate_payment_id_count",
        "duplicate_order_payment_count",
        "duplicate_payment_count",
        "amount_mismatch_count",
        "gross_amount_difference",
        "missing_payment_amount",
        "orphan_payment_amount",
        "duplicate_payment_amount",
        "matched_amount_difference",
        "total_expected_order_amount",
        "total_recorded_payment_amount",
        "total_successful_payment_amount",
        "total_failed_payment_amount",
        "total_pending_payment_amount",
        "expected_vs_successful_difference",
        "affected_product_count",
    )
    for k in keys_to_ref:
        if k in ev and ev[k] is not None:
            refs.append(f"incident_results.json:INC-03.evidence.{k}={ev[k]}")

    sample_missing = ev.get("sample_missing_order_ids") if isinstance(ev.get("sample_missing_order_ids"), list) else []
    sample_orphan = ev.get("sample_orphan_payment_ids") if isinstance(ev.get("sample_orphan_payment_ids"), list) else []
    sample_dup = ev.get("sample_duplicate_payment_ids") if isinstance(ev.get("sample_duplicate_payment_ids"), list) else []
    sample_mismatch = ev.get("sample_mismatch_order_ids") if isinstance(ev.get("sample_mismatch_order_ids"), list) else []

    for oid in sample_missing:
        refs.append(f"reports/reconciliation_report.csv:missing_order:{oid}")
    for pid in sample_orphan:
        refs.append(f"reports/reconciliation_report.csv:orphan_payment:{pid}")
    for pid in sample_dup:
        refs.append(f"reports/reconciliation_report.csv:duplicate_payment:{pid}")
    for oid in sample_mismatch:
        refs.append(f"reports/reconciliation_report.csv:mismatch_order:{oid}")

    missing_cnt = ev.get("missing_payment_count")
    missing_pct = ev.get("missing_payment_ratio_pct")
    orphan_cnt = ev.get("orphan_payment_count")
    dup_cnt = ev.get("duplicate_payment_count")
    dup_pid_cnt = ev.get("duplicate_payment_id_count")
    dup_ord_cnt = ev.get("duplicate_order_payment_count")
    mismatch_cnt = ev.get("amount_mismatch_count")
    gross_diff = ev.get("gross_amount_difference")
    matched_diff = ev.get("matched_amount_difference")
    status_bd = ev.get("payment_status_breakdown") if isinstance(ev.get("payment_status_breakdown"), dict) else {}

    if not triggered:
        confirmed.append(
            f"Reconciliation is NOT_TRIGGERED: missing_payment_count={missing_cnt}, "
            f"orphan_payment_count={orphan_cnt}, duplicate_payment_count={dup_cnt}, "
            f"amount_mismatch_count={mismatch_cnt}."
        )
        causes.append("No reconciliation discrepancy detected within configured tolerance.")
        return (
            {
                "incident_id": "INC-03",
                "summary": (
                    f"Confirmed evidence shows INC-03 (Payment Reconciliation) is NOT_TRIGGERED. "
                    f"missing_payment_count={missing_cnt}, duplicate_payment_count={dup_cnt}, "
                    f"orphan_payment_count={orphan_cnt}, amount_mismatch_count={mismatch_cnt}."
                ),
                "evidence_refs": list(dict.fromkeys(refs)),
                "likely_cause": "Orders and payments reconcile within tolerance with no active discrepancy hypothesis.",
                "recommended_actions": [
                    "Retain automated reconciliation checks and monitor settlement status trends.",
                ],
                "risks": [
                    "Delayed upstream payment captures in future batches could introduce transient mismatches.",
                ],
                "confidence": "High" if missing_cnt is not None else "Medium",
            },
            confirmed,
            causes,
        )

    confirmed.append(
        f"Reconciliation discrepancies: missing_payment_count={missing_cnt} ({missing_pct}%), "
        f"orphan_payment_count={orphan_cnt}, duplicate_payment_count={dup_cnt} "
        f"(duplicate_payment_id_count={dup_pid_cnt}, duplicate_order_payment_count={dup_ord_cnt}), "
        f"amount_mismatch_count={mismatch_cnt}."
    )
    if gross_diff is not None:
        confirmed.append(
            f"Financial totals: expected_order_amount={ev.get('total_expected_order_amount')}, "
            f"recorded_payment_amount={ev.get('total_recorded_payment_amount')}, "
            f"gross_amount_difference={gross_diff}."
        )
    if status_bd:
        bd_parts = [
            f"{st}: count={vals.get('count')}, amount={vals.get('amount')}"
            for st, vals in sorted(status_bd.items())
            if isinstance(vals, dict)
        ]
        if bd_parts:
            confirmed.append("Payment status breakdown (separate from missing refs): " + "; ".join(bd_parts) + ".")
    if sample_missing:
        confirmed.append(f"Sample orders missing payment references: {', '.join(str(x) for x in sample_missing)}.")
    if sample_dup:
        confirmed.append(f"Sample duplicate payment IDs: {', '.join(str(x) for x in sample_dup)}.")
    if sample_mismatch:
        confirmed.append(f"Sample amount-mismatch order IDs: {', '.join(str(x) for x in sample_mismatch)}.")
    if sample_orphan:
        confirmed.append(f"Sample orphan payment IDs: {', '.join(str(x) for x in sample_orphan)}.")

    if isinstance(missing_cnt, int) and missing_cnt > 0:
        causes.append(
            "Possible causes for missing payment references (unconfirmed): delayed payment-gateway "
            "capture, dropped payment batch load, or cutoff mismatch between orders and payments extracts."
        )
    if isinstance(dup_cnt, int) and dup_cnt > 0:
        causes.append(
            "Possible causes for duplicate payments (unconfirmed): retried payment webhooks/batches "
            "without idempotent payment_id enforcement or multiple payment attempts per order."
        )
    if isinstance(mismatch_cnt, int) and mismatch_cnt > 0:
        causes.append(
            f"Possible causes for amount mismatches (matched_amount_difference={matched_diff}, unconfirmed): "
            "discount/tax calculation drift, partial capture, or rounding/currency conversion differences."
        )
    if isinstance(orphan_cnt, int) and orphan_cnt > 0:
        causes.append(
            "Possible causes for orphan payments (unconfirmed): orders missing from the orders batch "
            "(possibly related to partial load) or invalid order_id references."
        )
    if not causes:
        causes.append("Possible cause requires row-level inspection of reports/reconciliation_report.csv.")

    confidence = "High" if (missing_cnt is not None and gross_diff is not None) else "Medium"

    summary = (
        f"Confirmed evidence shows INC-03 (Payment Reconciliation) is TRIGGERED. "
        f"missing_payment_count={missing_cnt} ({missing_pct}%), orphan_payment_count={orphan_cnt}, "
        f"duplicate_payment_count={dup_cnt}, amount_mismatch_count={mismatch_cnt}, "
        f"gross_amount_difference={gross_diff}."
        + (f" Sample missing order IDs: {', '.join(str(x) for x in sample_missing)}." if sample_missing else "")
    )
    likely_cause = " ".join(causes)
    actions = [
        "Investigate missing payment references, duplicate payments, orphan payments, and amount mismatches separately using reports/reconciliation_report.csv.",
        "Separate FAILED and PENDING recorded payment statuses from orders that have no payment record at all.",
        "Cross-check upstream payment gateway capture logs before requesting any approved replay to a temporary target.",
        "Route any duplicate payment, orphan payment, or amount-mismatch exceptions to a human-reviewed quarantine queue rather than mutating financial amounts.",
    ]
    risks = [
        "Net realized revenue, payment settlement rate, and unreconciled balance KPIs are unreliable until discrepancies are resolved.",
        "Treating INC-03 missing payment exposure and INC-01 unloaded order exposure as strictly disjoint without ID-level confirmation could double-count or misstate total exposure.",
        "Automated adjustment of financial records without finance approval risks ledger inaccuracies.",
    ]
    return (
        {
            "incident_id": "INC-03",
            "summary": summary,
            "evidence_refs": list(dict.fromkeys(refs)),
            "likely_cause": likely_cause,
            "recommended_actions": actions,
            "risks": risks,
            "confidence": confidence,
        },
        confirmed,
        causes,
    )


def _diagnose_inc04(
    incident_data: Dict[str, Any],
    ev: Dict[str, Any],
    fallback_reason: str,
) -> Tuple[Dict[str, Any], List[str], List[str]]:
    triggered = _is_triggered(incident_data)
    refs: List[str] = ["config/schema_contract.json"]
    confirmed: List[str] = []
    causes: List[str] = []

    added = ev.get("added_count")
    removed = ev.get("removed_count")
    renamed = ev.get("renamed_count")
    type_changed = ev.get("type_changed_count")
    total_changes = ev.get("total_schema_changes")
    details = ev.get("dataset_details") if isinstance(ev.get("dataset_details"), dict) else {}

    for key in ("added_count", "removed_count", "renamed_count", "type_changed_count", "total_schema_changes"):
        if key in ev and ev[key] is not None:
            refs.append(f"incident_results.json:INC-04.evidence.{key}={ev[key]}")

    for ds_name, ds_info in sorted(details.items()):
        if not isinstance(ds_info, dict):
            continue
        if ds_info.get("has_drift"):
            refs.append(f"config/schema_contract.json:{ds_name}")
            if ds_info.get("added_columns"):
                confirmed.append(f"{ds_name}: added columns {ds_info['added_columns']}.")
            if ds_info.get("removed_columns"):
                confirmed.append(f"{ds_name}: removed columns {ds_info['removed_columns']}.")
            if ds_info.get("possible_renames"):
                renames_desc = [
                    f"{r.get('old_name')} -> {r.get('new_name')}"
                    for r in ds_info["possible_renames"]
                    if isinstance(r, dict)
                ]
                confirmed.append(f"{ds_name}: possible renames {renames_desc}.")
            if ds_info.get("type_changes"):
                tc_desc = [
                    f"{t.get('column')} (expected={t.get('expected_type')}, actual={t.get('actual_type')})"
                    for t in ds_info["type_changes"]
                    if isinstance(t, dict)
                ]
                confirmed.append(f"{ds_name}: type changes {tc_desc}.")

    if not triggered:
        datasets_checked = ev.get("datasets_checked", [])
        confirmed.append(
            f"Schema validation is NOT_TRIGGERED across datasets {datasets_checked}: "
            f"total_schema_changes={total_changes}."
        )
        causes.append("All monitored datasets conform to config/schema_contract.json; no drift hypothesis applies.")
        return (
            {
                "incident_id": "INC-04",
                "summary": (
                    f"Confirmed evidence shows INC-04 (Schema Drift) is NOT_TRIGGERED. "
                    f"Checked datasets {datasets_checked} with added_count={added}, removed_count={removed}, "
                    f"renamed_count={renamed}, type_changed_count={type_changed}."
                ),
                "evidence_refs": list(dict.fromkeys(refs)),
                "likely_cause": "No schema drift detected against config/schema_contract.json.",
                "recommended_actions": [
                    "Maintain pre-ingestion schema contract validation and require upstream change notices before modifying columns or types.",
                ],
                "risks": [
                    "Unannounced producer schema changes in future batches could still break downstream staging or BI queries.",
                ],
                "confidence": "High" if total_changes is not None else "Medium",
            },
            confirmed,
            causes,
        )

    is_breaking = bool(
        (isinstance(removed, int) and removed > 0)
        or (isinstance(type_changed, int) and type_changed > 0)
        or (isinstance(renamed, int) and renamed > 0)
    )
    if is_breaking:
        causes.append(
            "Possible causes (unconfirmed): uncoordinated upstream producer deployment, "
            "column rename/deprecation, or serialization/format change causing incompatible types."
        )
    else:
        causes.append(
            "Possible cause (unconfirmed): backward-compatible additive field introduced by upstream producer "
            "prior to contract registration."
        )

    summary = (
        f"Confirmed evidence shows INC-04 (Schema Drift) is TRIGGERED with "
        f"total_schema_changes={total_changes} (added_count={added}, removed_count={removed}, "
        f"renamed_count={renamed}, type_changed_count={type_changed})."
    )
    likely_cause = " ".join(causes)
    actions = [
        "Confirm upstream producer schema change logs before modifying config/schema_contract.json.",
        "After human approval, quarantine records exhibiting breaking column removals or type changes.",
        "Implement backward-compatible schema handling (explicit column mapping/versioned contract) and validate downstream SQL queries.",
    ]
    risks = [
        "Breaking removals, renames, or type changes can halt downstream ETL tasks, corrupt KPIs, or silently cast invalid values to nulls.",
        "Blindly updating schema_contract.json without consumer validation hides upstream regressions.",
    ]
    confidence = "High" if details else "Medium"
    return (
        {
            "incident_id": "INC-04",
            "summary": summary,
            "evidence_refs": list(dict.fromkeys(refs)),
            "likely_cause": likely_cause,
            "recommended_actions": actions,
            "risks": risks,
            "confidence": confidence,
        },
        confirmed,
        causes,
    )


def _diagnose_inc05(
    incident_data: Dict[str, Any],
    ev: Dict[str, Any],
    fallback_reason: str,
) -> Tuple[Dict[str, Any], List[str], List[str]]:
    triggered = _is_triggered(incident_data)
    refs: List[str] = []
    confirmed: List[str] = []
    causes: List[str] = []

    wm = ev.get("watermark_date")
    wm_src = ev.get("watermark_source")
    late_cnt = ev.get("late_record_count")
    late_ratio = ev.get("late_ratio_pct")
    checked = ev.get("total_checked_records")
    breakdown = ev.get("dataset_breakdown") if isinstance(ev.get("dataset_breakdown"), dict) else {}
    sample_ids = ev.get("sample_late_order_ids") if isinstance(ev.get("sample_late_order_ids"), list) else []

    for key in ("watermark_date", "total_checked_records", "late_record_count", "late_ratio_pct"):
        if key in ev and ev[key] is not None:
            refs.append(f"incident_results.json:INC-05.evidence.{key}={ev[key]}")
    if wm_src:
        refs.append("config/pipeline_config.json:watermark_date")

    late_ranges: List[str] = []
    for ds_name, info in sorted(breakdown.items()):
        if not isinstance(info, dict):
            continue
        ds_late = info.get("late_records")
        ds_col = info.get("date_column")
        if ds_late and ds_late > 0:
            earliest = info.get("earliest_late_date")
            latest = info.get("latest_late_date")
            refs.append(f"data/raw/{ds_name}.csv:{ds_col}")
            late_ranges.append(
                f"{ds_name}.{ds_col}: {ds_late} late record(s) between {earliest} and {latest}"
            )
            confirmed.append(
                f"{ds_name} ({ds_col}) has late_records={ds_late} spanning {earliest} to {latest} "
                f"(before watermark {wm})."
            )
    for oid in sample_ids:
        refs.append(f"data/raw/orders_batch.csv:{oid}")

    if not triggered:
        confirmed.append(f"Late-data check is NOT_TRIGGERED against watermark {wm} (late_record_count={late_cnt}).")
        causes.append("No records arrived earlier than the configured watermark.")
        return (
            {
                "incident_id": "INC-05",
                "summary": (
                    f"Confirmed evidence shows INC-05 (Late-Arriving Data) is NOT_TRIGGERED "
                    f"against watermark {wm} (late_record_count={late_cnt}, total_checked_records={checked})."
                ),
                "evidence_refs": list(dict.fromkeys(refs)),
                "likely_cause": "All checked records meet or follow the configured watermark cutoff.",
                "recommended_actions": [
                    "Document watermark_date explicitly in config/pipeline_config.json if a default cutoff is currently used.",
                ],
                "risks": [
                    "Implicit default watermarks may trigger unexpected late-data flags when reporting periods roll over.",
                ],
                "confidence": "High" if wm is not None else "Medium",
            },
            confirmed,
            causes,
        )

    if wm_src and "default" in str(wm_src).lower():
        causes.append(
            "Possible cause (unconfirmed): watermark_date is not explicitly configured in pipeline_config.json, "
            "so a default cutoff was applied — confirm whether these records are truly late or expected prior-period data."
        )
    causes.append(
        "Possible causes (unconfirmed): delayed upstream batch extraction, retry/offline queue lag, "
        "or cross-period timezone misalignment."
    )

    summary = (
        f"Confirmed evidence shows INC-05 (Late-Arriving Data) is TRIGGERED. "
        f"late_record_count={late_cnt} ({late_ratio}%) out of total_checked_records={checked} "
        f"fall before watermark {wm} (source: {wm_src})."
        + (" Breakdown: " + "; ".join(late_ranges) + "." if late_ranges else "")
    )
    likely_cause = " ".join(causes)
    actions = [
        "Confirm whether the late records belong to an open or closed reporting period and verify the intended watermark policy.",
        "After human approval, execute a controlled incremental backfill scoped strictly to the affected date partitions using a temporary target.",
        "Re-aggregate affected period metrics with idempotent merge/deduplication protection and document explicit watermark_date in config/pipeline_config.json.",
    ]
    risks = [
        "Backfilling prior closed reporting periods without stakeholder approval can alter published period-over-period trends and month-to-date cutoffs.",
        "Uncontrolled backfills without partition scoping or deduplication risk overwriting valid data or duplicating records.",
    ]
    confidence = "High" if (wm is not None and breakdown) else "Medium"
    return (
        {
            "incident_id": "INC-05",
            "summary": summary,
            "evidence_refs": list(dict.fromkeys(refs)),
            "likely_cause": likely_cause,
            "recommended_actions": actions,
            "risks": risks,
            "confidence": confidence,
        },
        confirmed,
        causes,
    )


def _diagnose_inc06(
    incident_data: Dict[str, Any],
    ev: Dict[str, Any],
    fallback_reason: str,
) -> Tuple[Dict[str, Any], List[str], List[str]]:
    triggered = _is_triggered(incident_data)
    severity = str(incident_data.get("severity", ""))
    disposition = determine_dq_disposition(ev, severity=severity)
    refs: List[str] = []
    confirmed: List[str] = []
    causes: List[str] = []

    cfg_thresh = ev.get("configured_threshold_pct")
    breached = ev.get("threshold_breached")
    overall_pct = ev.get("overall_failure_pct")
    max_rule_pct = ev.get("max_rule_failure_pct")
    raw_failed = ev.get("raw_failed_total")
    raw_checked = ev.get("raw_checked_total")
    rep_failed = ev.get("reported_failed_total")
    rep_checked = ev.get("reported_checked_total")
    total_failed = ev.get("total_failed_records")
    missing_fk = ev.get("missing_fk_total")
    failed_rules_cnt = ev.get("failed_rule_count")

    for key in (
        "configured_threshold_pct",
        "threshold_breached",
        "overall_failure_pct",
        "max_rule_failure_pct",
        "raw_checked_total",
        "raw_failed_total",
        "reported_checked_total",
        "reported_failed_total",
        "total_failed_records",
        "missing_fk_total",
        "failed_rule_count",
    ):
        if key in ev and ev[key] is not None:
            refs.append(f"incident_results.json:INC-06.evidence.{key}={ev[key]}")

    raw_checks = ev.get("raw_checks") if isinstance(ev.get("raw_checks"), list) else []
    rep_checks = ev.get("reported_dq_results") if isinstance(ev.get("reported_dq_results"), list) else []

    failed_raw_desc: List[str] = []
    for chk in raw_checks:
        if isinstance(chk, dict) and (chk.get("failed_count", 0) > 0 or str(chk.get("status", "")).upper() == "FAILED"):
            failed_raw_desc.append(
                f"{chk.get('dataset')}.{chk.get('rule_name')} "
                f"(failed={chk.get('failed_count')}/{chk.get('checked_count')}, {chk.get('failure_pct')}%)"
            )
            refs.append(f"raw_dataset_scan:{chk.get('dataset')}:{chk.get('rule_name')}")

    failed_rep_desc: List[str] = []
    for chk in rep_checks:
        if isinstance(chk, dict) and (chk.get("failed_count", 0) > 0 or str(chk.get("status", "")).upper() == "FAILED"):
            failed_rep_desc.append(
                f"{chk.get('run_id')}:{chk.get('rule_name')} "
                f"(failed={chk.get('failed_count')}/{chk.get('checked_count')}, {chk.get('failure_pct')}%)"
            )
            refs.append(f"data/raw/data_quality_results.csv:{chk.get('run_id')}:{chk.get('rule_name')}")

    if not triggered:
        confirmed.append(
            f"Data quality validation is NOT_TRIGGERED: raw_failed_total={raw_failed}, "
            f"reported_failed_total={rep_failed}, total_failed_records={total_failed}."
        )
        causes.append("All inspected data quality rules passed; threshold disposition is ACCEPT.")
        return (
            {
                "incident_id": "INC-06",
                "summary": (
                    f"Confirmed evidence shows INC-06 (Data Quality Breach) is NOT_TRIGGERED. "
                    f"raw_failed_total={raw_failed}, reported_failed_total={rep_failed}, "
                    f"configured_threshold_pct={cfg_thresh}%. Disposition: ACCEPT."
                ),
                "evidence_refs": list(dict.fromkeys(refs)),
                "likely_cause": "All checked data quality rules passed with zero failures.",
                "recommended_actions": [
                    "ACCEPT batch under current configured quality threshold and continue monitoring.",
                ],
                "risks": [
                    "New upstream validation bugs could still arise in subsequent batches.",
                ],
                "confidence": "High" if (raw_failed is not None or rep_failed is not None) else "Medium",
            },
            confirmed,
            causes,
        )

    confirmed.append(
        f"DQ failure totals: total_failed_records={total_failed} across failed_rule_count={failed_rules_cnt} "
        f"(raw_failed_total={raw_failed}/{raw_checked}, reported_failed_total={rep_failed}/{rep_checked}, "
        f"missing_fk_total={missing_fk})."
    )
    confirmed.append(
        f"Threshold comparison: overall_failure_pct={overall_pct}%, max_rule_failure_pct={max_rule_pct}%, "
        f"configured_threshold_pct={cfg_thresh}%, threshold_breached={breached} -> disposition={disposition}."
    )
    if failed_raw_desc:
        confirmed.append("Raw dataset scan failures: " + "; ".join(failed_raw_desc) + ".")
    if failed_rep_desc:
        confirmed.append("Logged DQ report failures: " + "; ".join(failed_rep_desc) + ".")

    has_source_discrepancy = (
        isinstance(rep_failed, int)
        and isinstance(raw_failed, int)
        and rep_failed > 0
        and raw_failed == 0
    )
    if has_source_discrepancy:
        causes.append(
            "Possible cause (unconfirmed): data_quality_results.csv reports historical or synthetic rule "
            "failures that are not reproduced in the current raw CSV scan — either upstream files were "
            "regenerated/cleaned after the DQ log was written, or the log reflects an earlier batch snapshot."
        )
        confidence = "Medium"
    else:
        causes.append(
            "Possible causes (unconfirmed): upstream input validation gaps allowing invalid dates, "
            "negative/non-positive quantities, invalid amounts, or broken foreign keys into staging."
        )
        confidence = "High" if (failed_raw_desc or failed_rep_desc) else "Medium"

    summary = (
        f"Confirmed evidence shows INC-06 (Data Quality Breach) is TRIGGERED with "
        f"total_failed_records={total_failed} across failed_rule_count={failed_rules_cnt} "
        f"(raw_failed_total={raw_failed}, reported_failed_total={rep_failed}, "
        f"overall_failure_pct={overall_pct}%, max_rule_failure_pct={max_rule_pct}%, "
        f"configured_threshold_pct={cfg_thresh}%, threshold_breached={breached}). "
        f"Threshold-based disposition: {disposition}."
    )
    likely_cause = " ".join(causes)

    if disposition == "STOP":
        actions = [
            "STOP downstream promotion of the failing batch until root causes of the threshold breach are remediated.",
            "Investigate all failing rules (invalid dates, missing/unmatched foreign keys, negative quantities, invalid amounts) and reconcile logged DQ results with raw source data.",
            "After human approval, run quarantine_invalid_records to isolate defective rows without mutating raw source files.",
            "Re-run DQ validation after remediation and confirm rates are within configured_threshold_pct before requesting restart approval.",
        ]
    else:
        actions = [
            "Cross-check reported FAILED rules in data_quality_results.csv against raw source rows to confirm whether failures reflect the current batch or an earlier snapshot.",
            "QUARANTINE invalid records using quarantine_invalid_records (after human approval) while monitoring clean records because overall failure remains within configured_threshold_pct.",
            "Escalate immediately to STOP if re-verification shows any rule exceeding configured_threshold_pct.",
        ]

    risks = [
        "Propagating invalid dates, negative quantities, invalid amounts, or broken foreign keys degrades Data Quality Score, integrity rates, and inventory accuracy KPIs.",
        "Suppressing logged DQ discrepancies without verifying batch lineage can mask upstream regressions.",
    ]
    return (
        {
            "incident_id": "INC-06",
            "summary": summary,
            "evidence_refs": list(dict.fromkeys(refs)),
            "likely_cause": likely_cause,
            "recommended_actions": actions,
            "risks": risks,
            "confidence": confidence,
        },
        confirmed,
        causes,
    )


_FALLBACK_HANDLERS = {
    "INC-01": _diagnose_inc01,
    "INC-02": _diagnose_inc02,
    "INC-03": _diagnose_inc03,
    "INC-04": _diagnose_inc04,
    "INC-05": _diagnose_inc05,
    "INC-06": _diagnose_inc06,
}


def build_fallback_bundle(
    incident_data: Dict[str, Any],
    fallback_reason: str = "AI service unavailable",
    extra_context: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[str], List[str]]:
    """Build (a4_diagnosis_dict, confirmed_evidence_list, possible_causes_list)."""
    del extra_context  # Reserved for future grounded enrichment without altering core metrics.
    if not isinstance(incident_data, dict):
        return _missing_evidence_diagnosis("UNKNOWN", "Unknown Incident", fallback_reason)

    incident_id = str(incident_data.get("incident_id", "UNKNOWN")).strip() or "UNKNOWN"
    incident_name = str(incident_data.get("incident_name", incident_id)).strip() or incident_id
    evidence = _get_evidence(incident_data)

    if not evidence:
        return _missing_evidence_diagnosis(incident_id, incident_name, fallback_reason)

    handler = _FALLBACK_HANDLERS.get(incident_id)
    if handler is None:
        confirmed = [
            f"Incident '{incident_id}' ({incident_name}) received with keys: {sorted(evidence.keys())}."
        ]
        causes = [
            "No incident-specific deterministic rule registered for this incident_id; manual triage required."
        ]
        return (
            {
                "incident_id": incident_id,
                "summary": (
                    f"Confirmed evidence exists for unsupported incident {incident_id} ({incident_name}), "
                    "but no specialized diagnostic template is defined. Generated in deterministic fallback mode."
                ),
                "evidence_refs": [f"incident_results.json:{incident_id}.evidence.{k}" for k in sorted(evidence.keys())],
                "likely_cause": "Possible cause requires manual review because this incident_id has no predefined rule handler.",
                "recommended_actions": [
                    "Inspect the raw evidence fields manually and route to the data engineering owner for triage.",
                ],
                "risks": [
                    "Unclassified incident types may carry unassessed operational impact.",
                ],
                "confidence": "Low",
            },
            confirmed,
            causes,
        )

    return handler(incident_data, evidence, fallback_reason)


def extract_evidence_separation(
    incident_data: Dict[str, Any],
    extra_context: Optional[Dict[str, Any]] = None,
) -> Tuple[List[str], List[str]]:
    """Return deterministic (confirmed_evidence, possible_causes) lists for audit clarity."""
    _, confirmed, causes = build_fallback_bundle(
        incident_data,
        fallback_reason="deterministic evidence extraction",
        extra_context=extra_context,
    )
    return confirmed, causes


def generate_fallback_diagnosis(
    incident_data: Dict[str, Any],
    fallback_reason: str = "AI service unavailable",
    extra_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Generate a strict A4-contract-compliant deterministic fallback diagnosis dict."""
    diagnosis, _, _ = build_fallback_bundle(
        incident_data,
        fallback_reason=fallback_reason,
        extra_context=extra_context,
    )
    return diagnosis
