"""Reversible recovery simulation engine for Member 4 (Recovery/UI Engineer).

Implements three isolated, reversible recovery simulations gated strictly by
human approval and restricted to ``allowed_recovery_operations`` defined in
``config/pipeline_config.json``:

1. ``replay_batch_to_temporary_target`` — Replays unloaded/missing records into
   an isolated temporary target table without altering raw or curated data.
2. ``deduplicate_staging`` — Removes duplicate order_id and composite business
   key rows in an isolated staging copy, preserving a full pre-recovery snapshot.
3. ``quarantine_invalid_records`` — Isolates invalid rows into a quarantine CSV
   and writes clean records to a separate target CSV while keeping zero silent loss.

Original files under ``data/raw/`` and ``data/staging/`` are never modified.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

import pandas as pd

from audit_log import DEFAULT_AUDIT_LOG_PATH, append_audit_event

REPO_ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "pipeline_config.json"
DEFAULT_SIM_ROOT = REPO_ROOT / "data" / "recovery_sim"
DEFAULT_RAW_DIR = REPO_ROOT / "data" / "raw"
DEFAULT_STAGING_DIR = REPO_ROOT / "data" / "staging"

BUSINESS_KEY_COLUMNS = [
    "customer_id",
    "product_id",
    "order_date",
    "quantity",
    "unit_price",
    "discount",
]

OPERATION_LABELS = {
    "replay_batch_to_temporary_target": "Replay Batch to Temporary Target",
    "deduplicate_staging": "Deduplicate Staging Records",
    "quarantine_invalid_records": "Quarantine Invalid Records",
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_pipeline_config(config_path: str | Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """Load pipeline configuration containing allowed recovery operations."""
    with Path(config_path).open("r", encoding="utf-8") as fh:
        return json.load(fh)


def get_allowed_operations(config_path: str | Path = DEFAULT_CONFIG_PATH) -> list[str]:
    """Return allowed recovery operation names from pipeline config."""
    config = load_pipeline_config(config_path)
    return list(config.get("allowed_recovery_operations", []))


def _ensure_sim_dirs(sim_root: Path) -> dict[str, Path]:
    dirs = {
        "root": sim_root,
        "snapshots": sim_root / "snapshots",
        "targets": sim_root / "targets",
        "quarantine": sim_root / "quarantine",
        "runs": sim_root / "runs",
    }
    for path in dirs.values():
        path.mkdir(parents=True, exist_ok=True)
    return dirs


def create_approval_request(
    *,
    incident_id: str,
    operation: str,
    requested_by: str = "Incident Dashboard",
    action_id: str | None = None,
    notes: str = "",
    config_path: str | Path = DEFAULT_CONFIG_PATH,
) -> dict[str, Any]:
    """Create a pending human-approval request for a recovery operation."""
    allowed = get_allowed_operations(config_path)
    if operation not in allowed:
        raise ValueError(
            f"Operation '{operation}' is not permitted. Allowed operations: {allowed}"
        )
    return {
        "request_id": f"APR-{uuid4().hex[:8].upper()}",
        "incident_id": str(incident_id),
        "operation": operation,
        "action_id": action_id,
        "requested_by": str(requested_by).strip() or "System",
        "requested_at": _utc_now_iso(),
        "status": "PENDING",
        "approved": False,
        "approver": None,
        "decided_at": None,
        "reason": str(notes).strip(),
    }


def record_approval_decision(
    request: dict[str, Any],
    *,
    approver: str,
    approved: bool,
    reason: str = "",
    audit_log_path: str | Path = DEFAULT_AUDIT_LOG_PATH,
) -> dict[str, Any]:
    """Record a human approve/reject decision and log it to the audit trail."""
    approver_clean = str(approver).strip()
    if not approver_clean:
        raise ValueError("Approver name is required before recording a human decision.")

    updated = dict(request)
    updated["approver"] = approver_clean
    updated["approved"] = bool(approved)
    updated["status"] = "APPROVED" if approved else "REJECTED"
    updated["decided_at"] = _utc_now_iso()
    updated["reason"] = str(reason).strip()

    append_audit_event(
        event_type="APPROVAL_GRANTED" if approved else "APPROVAL_REJECTED",
        incident_id=updated["incident_id"],
        operation=updated["operation"],
        actor=approver_clean,
        decision=updated["status"],
        status="SUCCESS",
        reason=updated["reason"],
        details={
            "request_id": updated["request_id"],
            "action_id": updated.get("action_id"),
        },
        log_path=audit_log_path,
    )
    return updated


def _validate_approval(
    *,
    incident_id: str,
    operation: str,
    approval: dict[str, Any] | None,
    config_path: Path,
    audit_log_path: Path,
) -> None:
    allowed = get_allowed_operations(config_path)
    if operation not in allowed:
        append_audit_event(
            event_type="RECOVERY_BLOCKED",
            incident_id=incident_id,
            operation=operation,
            actor="Recovery Simulator",
            decision="BLOCKED",
            status="BLOCKED",
            reason=f"Operation '{operation}' is not in allowed_recovery_operations.",
            log_path=audit_log_path,
        )
        raise PermissionError(
            f"Operation '{operation}' is not in allowed_recovery_operations: {allowed}"
        )

    if (
        not approval
        or not approval.get("approved")
        or approval.get("status") != "APPROVED"
        or approval.get("operation") != operation
        or approval.get("incident_id") != incident_id
        or not str(approval.get("approver") or "").strip()
    ):
        append_audit_event(
            event_type="RECOVERY_BLOCKED",
            incident_id=incident_id,
            operation=operation,
            actor="Recovery Simulator",
            decision="BLOCKED",
            status="BLOCKED",
            reason="Recovery execution requires explicit human approval matching incident and operation.",
            log_path=audit_log_path,
        )
        raise PermissionError(
            "Human approval is required before executing recovery simulation."
        )


def _load_orders_source(staging_dir: Path, raw_dir: Path) -> tuple[pd.DataFrame, Path]:
    staging_orders = staging_dir / "orders_staging.csv"
    raw_orders = raw_dir / "orders_batch.csv"
    source_path = staging_orders if staging_orders.exists() else raw_orders
    if not source_path.exists():
        raise FileNotFoundError(f"Orders dataset not found at {staging_orders} or {raw_orders}")
    return pd.read_csv(source_path), source_path


def _find_invalid_order_mask(df: pd.DataFrame) -> tuple[pd.Series, list[str]]:
    reasons = [""] * len(df)
    invalid = pd.Series(False, index=df.index)

    if "order_id" in df.columns:
        bad_id = df["order_id"].isna() | (df["order_id"].astype(str).str.strip() == "")
        invalid = invalid | bad_id
        for idx in df.index[bad_id]:
            pos = df.index.get_loc(idx)
            reasons[pos] = _append_reason(reasons[pos], "missing_order_id")

    if "quantity" in df.columns:
        qty = pd.to_numeric(df["quantity"], errors="coerce")
        bad_qty = qty.isna() | (qty <= 0)
        invalid = invalid | bad_qty
        for idx in df.index[bad_qty]:
            pos = df.index.get_loc(idx)
            reasons[pos] = _append_reason(reasons[pos], "invalid_or_non_positive_quantity")

    if "unit_price" in df.columns:
        price = pd.to_numeric(df["unit_price"], errors="coerce")
        bad_price = price.isna() | (price < 0)
        invalid = invalid | bad_price
        for idx in df.index[bad_price]:
            pos = df.index.get_loc(idx)
            reasons[pos] = _append_reason(reasons[pos], "invalid_or_negative_unit_price")

    if "order_date" in df.columns:
        parsed = pd.to_datetime(df["order_date"], format="%Y-%m-%d", errors="coerce")
        bad_date = parsed.isna()
        invalid = invalid | bad_date
        for idx in df.index[bad_date]:
            pos = df.index.get_loc(idx)
            reasons[pos] = _append_reason(reasons[pos], "invalid_order_date")

    return invalid, reasons


def _append_reason(existing: str, new_reason: str) -> str:
    return f"{existing}; {new_reason}" if existing else new_reason


def _duplicate_stats(df: pd.DataFrame) -> dict[str, int]:
    dup_id = int(df["order_id"].duplicated(keep="first").sum()) if "order_id" in df.columns else 0
    bk_cols = [c for c in BUSINESS_KEY_COLUMNS if c in df.columns]
    dup_bk = int(df.duplicated(subset=bk_cols, keep="first").sum()) if bk_cols else 0
    return {"duplicate_order_ids": dup_id, "duplicate_business_keys": dup_bk}


def execute_recovery_simulation(
    *,
    incident_id: str,
    operation: str,
    approval: dict[str, Any] | None,
    loaded_count_override: int | None = None,
    input_df: pd.DataFrame | None = None,
    inject_demo_issues: bool = False,
    sim_root: str | Path = DEFAULT_SIM_ROOT,
    raw_dir: str | Path = DEFAULT_RAW_DIR,
    staging_dir: str | Path = DEFAULT_STAGING_DIR,
    config_path: str | Path = DEFAULT_CONFIG_PATH,
    audit_log_path: str | Path = DEFAULT_AUDIT_LOG_PATH,
) -> dict[str, Any]:
    """Execute an approved, isolated, reversible recovery simulation.

    Parameters
    ----------
    incident_id:
        Incident identifier (e.g., ``INC-01`` .. ``INC-06``).
    operation:
        One of ``allowed_recovery_operations`` from ``pipeline_config.json``.
    approval:
        Approved decision dict returned by :func:`record_approval_decision`.
    loaded_count_override:
        For ``replay_batch_to_temporary_target``, overrides the baseline partial
        target row count (defaults to ``320`` to mirror ``RUN001``).
    input_df:
        Optional DataFrame to simulate on instead of reading staging CSV.
    inject_demo_issues:
        Optional flag to clone sample rows with synthetic duplicates/defects into
        the **isolated simulation input copy** only (never touching raw/staging).
    """
    sim_root_path = Path(sim_root)
    raw_path = Path(raw_dir)
    staging_path = Path(staging_dir)
    cfg_path = Path(config_path)
    log_path = Path(audit_log_path)

    _validate_approval(
        incident_id=incident_id,
        operation=operation,
        approval=approval,
        config_path=cfg_path,
        audit_log_path=log_path,
    )

    dirs = _ensure_sim_dirs(sim_root_path)
    sim_id = f"SIM-{incident_id.replace('-', '')}-{uuid4().hex[:6].upper()}"
    created_at = _utc_now_iso()

    if input_df is not None:
        source_df = input_df.copy()
        source_label = "in_memory_dataframe"
    else:
        source_df, src_file = _load_orders_source(staging_path, raw_path)
        source_label = str(src_file)

    snapshot_file = dirs["snapshots"] / f"{sim_id}_snapshot_before.csv"
    target_file = dirs["targets"] / f"{sim_id}_target_after.csv"
    quarantine_file: Path | None = None
    metadata_file = dirs["runs"] / f"{sim_id}.json"

    demo_notes: list[str] = []

    if operation == "replay_batch_to_temporary_target":
        total_source = len(source_df)
        baseline_loaded = (
            int(loaded_count_override)
            if loaded_count_override is not None
            else min(320, total_source)
        )
        baseline_loaded = max(0, min(baseline_loaded, total_source))

        # Pre-recovery snapshot is the partial target (e.g., 320 rows from RUN001)
        before_df = source_df.iloc[:baseline_loaded].copy()
        replay_slice_df = source_df.iloc[baseline_loaded:].copy()
        after_df = pd.concat([before_df, replay_slice_df], ignore_index=True)

        before_df.to_csv(snapshot_file, index=False)
        after_df.to_csv(target_file, index=False)

        before_dups = _duplicate_stats(before_df)
        after_dups = _duplicate_stats(after_df)

        metrics_before = {
            "row_count": len(before_df),
            "expected_source_count": total_source,
            "missing_rows": total_source - len(before_df),
            **before_dups,
        }
        metrics_after = {
            "row_count": len(after_df),
            "expected_source_count": total_source,
            "missing_rows": total_source - len(after_df),
            "replayed_rows": len(replay_slice_df),
            **after_dups,
        }
        summary = (
            f"Replayed {len(replay_slice_df)} unloaded order record(s) from baseline "
            f"{len(before_df)} to isolated temporary target ({len(after_df)} total rows)."
        )

    elif operation == "deduplicate_staging":
        before_df = source_df.copy()
        if inject_demo_issues and _duplicate_stats(before_df)["duplicate_order_ids"] == 0 and len(before_df) >= 3:
            sample_dups = before_df.iloc[:3].copy()
            before_df = pd.concat([before_df, sample_dups], ignore_index=True)
            demo_notes.append(
                "Injected 3 synthetic duplicate rows into isolated simulation copy only (raw/staging untouched)."
            )

        before_df.to_csv(snapshot_file, index=False)

        dedup_df = before_df.drop_duplicates(subset=["order_id"], keep="first") if "order_id" in before_df.columns else before_df.copy()
        bk_cols = [c for c in BUSINESS_KEY_COLUMNS if c in dedup_df.columns]
        if bk_cols:
            dedup_df = dedup_df.drop_duplicates(subset=bk_cols, keep="first")
        after_df = dedup_df.reset_index(drop=True)
        after_df.to_csv(target_file, index=False)

        removed_count = len(before_df) - len(after_df)
        metrics_before = {
            "row_count": len(before_df),
            **_duplicate_stats(before_df),
        }
        metrics_after = {
            "row_count": len(after_df),
            "removed_duplicate_rows": removed_count,
            **_duplicate_stats(after_df),
        }
        summary = (
            f"Deduplicated isolated staging copy: {len(before_df)} -> {len(after_df)} row(s) "
            f"({removed_count} duplicate(s) removed)."
        )

    elif operation == "quarantine_invalid_records":
        before_df = source_df.copy()
        invalid_mask, reasons = _find_invalid_order_mask(before_df)
        if inject_demo_issues and int(invalid_mask.sum()) == 0 and len(before_df) >= 3:
            synthetic_rows = before_df.iloc[:3].copy().reset_index(drop=True)
            if "quantity" in synthetic_rows.columns:
                synthetic_rows.loc[0, "quantity"] = -5
            if "order_date" in synthetic_rows.columns:
                synthetic_rows.loc[1, "order_date"] = "not-a-date"
            if "order_id" in synthetic_rows.columns:
                synthetic_rows.loc[2, "order_id"] = ""
            before_df = pd.concat([before_df, synthetic_rows], ignore_index=True)
            invalid_mask, reasons = _find_invalid_order_mask(before_df)
            demo_notes.append(
                "Injected 3 synthetic invalid rows into isolated simulation copy only (raw/staging untouched)."
            )

        before_df.to_csv(snapshot_file, index=False)
        quarantine_file = dirs["quarantine"] / f"{sim_id}_quarantined.csv"

        reason_series = pd.Series(reasons, index=before_df.index, name="quarantine_reason")
        quarantined_df = before_df.loc[invalid_mask].copy()
        quarantined_df["quarantine_reason"] = reason_series.loc[invalid_mask]
        clean_df = before_df.loc[~invalid_mask].copy().reset_index(drop=True)

        quarantined_df.to_csv(quarantine_file, index=False)
        clean_df.to_csv(target_file, index=False)

        metrics_before = {
            "row_count": len(before_df),
            "invalid_rows": int(invalid_mask.sum()),
        }
        metrics_after = {
            "row_count": len(clean_df),
            "clean_rows": len(clean_df),
            "quarantined_rows": len(quarantined_df),
            "accounted_total": len(clean_df) + len(quarantined_df),
        }
        summary = (
            f"Quarantined {len(quarantined_df)} invalid row(s) and wrote {len(clean_df)} "
            f"clean row(s) to isolated target (zero silent loss)."
        )
    else:
        raise ValueError(f"Unsupported recovery operation: {operation}")

    record: dict[str, Any] = {
        "sim_id": sim_id,
        "incident_id": incident_id,
        "operation": operation,
        "operation_label": OPERATION_LABELS.get(operation, operation),
        "status": "SIMULATED",
        "reversible": True,
        "rolled_back": False,
        "rolled_back_at": None,
        "created_at": created_at,
        "source": source_label,
        "raw_data_modified": False,
        "approval": {
            "request_id": approval.get("request_id"),
            "approver": approval.get("approver"),
            "decided_at": approval.get("decided_at"),
            "reason": approval.get("reason", ""),
        },
        "snapshot_path": str(snapshot_file),
        "target_path": str(target_file),
        "quarantine_path": str(quarantine_file) if quarantine_file else None,
        "metrics_before": metrics_before,
        "metrics_after": metrics_after,
        "synthetic_demo_injected": bool(demo_notes),
        "notes": demo_notes,
        "summary": summary,
    }

    metadata_file.write_text(json.dumps(record, indent=2), encoding="utf-8")

    append_audit_event(
        event_type="RECOVERY_SIMULATED",
        incident_id=incident_id,
        operation=operation,
        actor=str(approval.get("approver")),
        decision="SIMULATED",
        status="SUCCESS",
        reason=str(approval.get("reason", "")),
        details={
            "sim_id": sim_id,
            "metrics_before": metrics_before,
            "metrics_after": metrics_after,
            "snapshot_path": str(snapshot_file),
            "target_path": str(target_file),
            "quarantine_path": str(quarantine_file) if quarantine_file else None,
            "synthetic_demo_injected": bool(demo_notes),
        },
        log_path=log_path,
    )
    return record


def rollback_simulation(
    sim_id: str,
    *,
    actor: str = "Operator",
    reason: str = "Manual rollback requested",
    sim_root: str | Path = DEFAULT_SIM_ROOT,
    audit_log_path: str | Path = DEFAULT_AUDIT_LOG_PATH,
) -> dict[str, Any]:
    """Revert a recovery simulation by restoring its pre-recovery snapshot."""
    sim_root_path = Path(sim_root)
    metadata_file = sim_root_path / "runs" / f"{sim_id}.json"
    if not metadata_file.exists():
        raise FileNotFoundError(f"Simulation record not found: {metadata_file}")

    record = json.loads(metadata_file.read_text(encoding="utf-8"))
    if record.get("rolled_back"):
        return record

    snapshot_path = Path(record["snapshot_path"])
    target_path = Path(record["target_path"])
    if not snapshot_path.exists():
        raise FileNotFoundError(f"Pre-recovery snapshot missing: {snapshot_path}")

    # Restore target file to exact pre-recovery snapshot contents
    shutil.copy2(snapshot_path, target_path)

    quarantine_str = record.get("quarantine_path")
    if quarantine_str:
        q_path = Path(quarantine_str)
        if q_path.exists():
            q_path.unlink()

    restored_df = pd.read_csv(target_path)
    record["rolled_back"] = True
    record["rolled_back_at"] = _utc_now_iso()
    record["rolled_back_by"] = str(actor).strip() or "Operator"
    record["rollback_reason"] = str(reason).strip()
    record["status"] = "ROLLED_BACK"
    record["restored_row_count"] = len(restored_df)

    metadata_file.write_text(json.dumps(record, indent=2), encoding="utf-8")

    append_audit_event(
        event_type="RECOVERY_ROLLED_BACK",
        incident_id=record["incident_id"],
        operation=record["operation"],
        actor=record["rolled_back_by"],
        decision="ROLLED_BACK",
        status="SUCCESS",
        reason=record["rollback_reason"],
        details={
            "sim_id": sim_id,
            "restored_row_count": len(restored_df),
            "snapshot_path": str(snapshot_path),
            "target_path": str(target_path),
        },
        log_path=audit_log_path,
    )
    return record


def load_simulation(
    sim_id: str,
    sim_root: str | Path = DEFAULT_SIM_ROOT,
) -> dict[str, Any]:
    """Load a single simulation record by ID."""
    metadata_file = Path(sim_root) / "runs" / f"{sim_id}.json"
    if not metadata_file.exists():
        raise FileNotFoundError(f"Simulation record not found: {metadata_file}")
    return json.loads(metadata_file.read_text(encoding="utf-8"))


def list_simulations(sim_root: str | Path = DEFAULT_SIM_ROOT) -> list[dict[str, Any]]:
    """List all recovery simulations sorted newest-first."""
    runs_dir = Path(sim_root) / "runs"
    if not runs_dir.exists():
        return []
    records: list[dict[str, Any]] = []
    for path in runs_dir.glob("SIM-*.json"):
        try:
            records.append(json.loads(path.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            continue
    records.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return records
