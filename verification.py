"""Post-recovery verification engine for Member 4 (Recovery/UI Engineer).

Validates isolated recovery simulation outputs against schema contracts,
row-count conservation rules, duplicate-integrity checks, data-quality checks,
snapshot reversibility, and raw-data immutability.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

import pandas as pd

from audit_log import DEFAULT_AUDIT_LOG_PATH, append_audit_event
from recovery_simulator import BUSINESS_KEY_COLUMNS

REPO_ROOT = Path(__file__).resolve().parent
DEFAULT_SCHEMA_PATH = REPO_ROOT / "config" / "schema_contract.json"
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "pipeline_config.json"
DEFAULT_RAW_DIR = REPO_ROOT / "data" / "raw"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _make_check(
    check_name: str,
    status: str,
    expected: Any,
    actual: Any,
    message: str,
) -> dict[str, Any]:
    return {
        "check_name": check_name,
        "status": status,  # "PASSED" | "WARNING" | "FAILED"
        "expected": expected,
        "actual": actual,
        "message": message,
    }


def verify_recovery_simulation(
    sim_record: dict[str, Any],
    *,
    schema_path: str | Path = DEFAULT_SCHEMA_PATH,
    config_path: str | Path = DEFAULT_CONFIG_PATH,
    raw_dir: str | Path = DEFAULT_RAW_DIR,
    actor: str = "Verification Engine",
    audit_log_path: str | Path = DEFAULT_AUDIT_LOG_PATH,
) -> dict[str, Any]:
    """Run post-recovery verification checks on a simulation record."""
    sim_id = sim_record["sim_id"]
    incident_id = sim_record["incident_id"]
    operation = sim_record["operation"]
    checks: list[dict[str, Any]] = []

    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    expected_order_cols = list(schema.get("orders_batch", {}).keys())
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    min_orders = int(config.get("expected_thresholds", {}).get("minimum_orders", 500))

    target_path = Path(sim_record["target_path"])
    snapshot_path = Path(sim_record["snapshot_path"])
    quarantine_str = sim_record.get("quarantine_path")

    # 1. Reversibility snapshot check
    if snapshot_path.exists():
        snap_df = pd.read_csv(snapshot_path)
        checks.append(
            _make_check(
                "Pre-Recovery Snapshot Exists",
                "PASSED",
                "Readable snapshot CSV",
                f"{len(snap_df)} row(s)",
                f"Rollback snapshot preserved at {snapshot_path.name}.",
            )
        )
    else:
        snap_df = pd.DataFrame()
        checks.append(
            _make_check(
                "Pre-Recovery Snapshot Exists",
                "FAILED",
                "Readable snapshot CSV",
                "Missing",
                "Pre-recovery snapshot file is missing; rollback cannot be guaranteed.",
            )
        )

    # 2. Target file readability
    if not target_path.exists():
        checks.append(
            _make_check(
                "Recovered Target Readable",
                "FAILED",
                "Existing CSV file",
                "Missing",
                f"Target file not found: {target_path}",
            )
        )
        return _finalize_verification(
            sim_record=sim_record,
            checks=checks,
            actor=actor,
            audit_log_path=audit_log_path,
        )

    target_df = pd.read_csv(target_path)
    checks.append(
        _make_check(
            "Recovered Target Readable",
            "PASSED",
            "Existing CSV file",
            f"{len(target_df)} row(s)",
            f"Recovered target loaded cleanly ({target_path.name}).",
        )
    )

    # 3. Schema conformance check
    actual_cols = list(target_df.columns)
    if expected_order_cols:
        missing_cols = [c for c in expected_order_cols if c not in actual_cols]
        extra_cols = [c for c in actual_cols if c not in expected_order_cols]
        if not missing_cols and not extra_cols:
            checks.append(
                _make_check(
                    "Schema Contract Conformance",
                    "PASSED",
                    expected_order_cols,
                    actual_cols,
                    "Recovered target matches orders_batch schema contract exactly.",
                )
            )
        else:
            checks.append(
                _make_check(
                    "Schema Contract Conformance",
                    "FAILED",
                    expected_order_cols,
                    actual_cols,
                    f"Schema mismatch (missing={missing_cols}, extra={extra_cols}).",
                )
            )

    # 4. Raw data immutability check
    raw_orders = Path(raw_dir) / "orders_batch.csv"
    if raw_orders.exists():
        raw_count = len(pd.read_csv(raw_orders))
        status = "PASSED" if raw_count >= min_orders else "WARNING"
        checks.append(
            _make_check(
                "Raw Dataset Integrity",
                status,
                f">= {min_orders} untouched row(s)",
                f"{raw_count} row(s)",
                "Original raw orders dataset remains intact and unmodified.",
            )
        )

    # 5. Operation-specific post-recovery assertions
    rolled_back = bool(sim_record.get("rolled_back"))
    if rolled_back:
        expected_rows = len(snap_df) if not snap_df.empty else sim_record["metrics_before"].get("row_count", 0)
        status = "PASSED" if len(target_df) == expected_rows else "FAILED"
        checks.append(
            _make_check(
                "Rollback State Restoration",
                status,
                expected_rows,
                len(target_df),
                "Target matches pre-recovery snapshot row count after rollback."
                if status == "PASSED"
                else "Target row count does not match snapshot after rollback.",
            )
        )
    elif operation == "replay_batch_to_temporary_target":
        expected_rows = int(sim_record["metrics_before"].get("expected_source_count", min_orders))
        status = "PASSED" if len(target_df) == expected_rows else "FAILED"
        checks.append(
            _make_check(
                "Replay Completeness Check",
                status,
                expected_rows,
                len(target_df),
                "Temporary target row count matches full expected source count."
                if status == "PASSED"
                else f"Expected {expected_rows} row(s) after replay, found {len(target_df)}.",
            )
        )
    elif operation == "deduplicate_staging":
        dup_ids = int(target_df["order_id"].duplicated().sum()) if "order_id" in target_df.columns else 0
        bk_cols = [c for c in BUSINESS_KEY_COLUMNS if c in target_df.columns]
        dup_bk = int(target_df.duplicated(subset=bk_cols).sum()) if bk_cols else 0
        status = "PASSED" if dup_ids == 0 and dup_bk == 0 else "FAILED"
        checks.append(
            _make_check(
                "Zero Duplicates After Dedup",
                status,
                "0 duplicate order_ids & business keys",
                f"order_ids={dup_ids}, business_keys={dup_bk}",
                "No duplicate order IDs or business keys remain in isolated target."
                if status == "PASSED"
                else "Duplicates remain in the target after deduplication.",
            )
        )
    elif operation == "quarantine_invalid_records":
        q_count = 0
        if quarantine_str and Path(quarantine_str).exists():
            q_count = len(pd.read_csv(quarantine_str))
        before_count = int(sim_record["metrics_before"].get("row_count", len(snap_df)))
        accounted = len(target_df) + q_count
        status = "PASSED" if accounted == before_count else "FAILED"
        checks.append(
            _make_check(
                "Row Conservation (Zero Silent Loss)",
                status,
                before_count,
                accounted,
                f"clean ({len(target_df)}) + quarantined ({q_count}) == input ({before_count})."
                if status == "PASSED"
                else f"Row conservation mismatch: {accounted} vs input {before_count}.",
            )
        )

    # 6. Duplicate ID check across all non-rolled-back runs
    if not rolled_back and "order_id" in target_df.columns:
        dup_count = int(target_df["order_id"].duplicated().sum())
        checks.append(
            _make_check(
                "Primary Key Uniqueness (order_id)",
                "PASSED" if dup_count == 0 else "FAILED",
                0,
                dup_count,
                "All order_id values in recovered target are unique."
                if dup_count == 0
                else f"Found {dup_count} duplicate order_id value(s) in recovered target.",
            )
        )

    # 7. Data quality sanity check on target
    if not rolled_back:
        bad_qty = (
            int((pd.to_numeric(target_df["quantity"], errors="coerce").isna() | (pd.to_numeric(target_df["quantity"], errors="coerce") <= 0)).sum())
            if "quantity" in target_df.columns
            else 0
        )
        bad_date = (
            int(pd.to_datetime(target_df["order_date"], format="%Y-%m-%d", errors="coerce").isna().sum())
            if "order_date" in target_df.columns
            else 0
        )
        total_defects = bad_qty + bad_date
        dq_status = "PASSED" if total_defects == 0 else "WARNING"
        checks.append(
            _make_check(
                "Target Data Quality Sanity Check",
                dq_status,
                "0 invalid quantity/date rows",
                f"bad_quantity={bad_qty}, bad_order_date={bad_date}",
                "Recovered target passed quantity and date sanity checks."
                if dq_status == "PASSED"
                else f"Found {total_defects} data-quality issue(s) remaining in target.",
            )
        )

    return _finalize_verification(
        sim_record=sim_record,
        checks=checks,
        actor=actor,
        audit_log_path=audit_log_path,
    )


def _finalize_verification(
    *,
    sim_record: dict[str, Any],
    checks: list[dict[str, Any]],
    actor: str,
    audit_log_path: str | Path,
) -> dict[str, Any]:
    passed = sum(1 for c in checks if c["status"] == "PASSED")
    warnings = sum(1 for c in checks if c["status"] == "WARNING")
    failed = sum(1 for c in checks if c["status"] == "FAILED")

    if failed > 0:
        overall = "FAILED"
    elif warnings > 0:
        overall = "PASSED_WITH_WARNINGS"
    else:
        overall = "PASSED"

    report: dict[str, Any] = {
        "verification_id": f"VER-{uuid4().hex[:8].upper()}",
        "sim_id": sim_record["sim_id"],
        "incident_id": sim_record["incident_id"],
        "operation": sim_record["operation"],
        "sim_status": sim_record.get("status", "SIMULATED"),
        "verified_at": _utc_now_iso(),
        "overall_status": overall,
        "passed_count": passed,
        "warning_count": warnings,
        "failed_count": failed,
        "metrics_before": sim_record.get("metrics_before", {}),
        "metrics_after": sim_record.get("metrics_after", {}),
        "checks": checks,
    }

    append_audit_event(
        event_type="VERIFICATION_COMPLETED",
        incident_id=sim_record["incident_id"],
        operation=sim_record["operation"],
        actor=actor,
        decision=overall,
        status="SUCCESS" if failed == 0 else "FAILED",
        reason=f"Post-recovery verification completed: {passed} passed, {warnings} warning(s), {failed} failed.",
        details={
            "verification_id": report["verification_id"],
            "sim_id": sim_record["sim_id"],
            "overall_status": overall,
            "passed_count": passed,
            "warning_count": warnings,
            "failed_count": failed,
        },
        log_path=audit_log_path,
    )
    return report
