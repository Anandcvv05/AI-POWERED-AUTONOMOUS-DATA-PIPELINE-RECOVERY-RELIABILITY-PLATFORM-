"""Recovery audit log manager for Member 4 (Integration & Dashboard).

Maintains an append-only JSON audit trail of all human approvals, rejections,
reversible recovery simulations, rollbacks, post-recovery verifications, and
integrated pipeline runs.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

REPO_ROOT = Path(__file__).resolve().parent
DEFAULT_AUDIT_LOG_PATH = REPO_ROOT / "reports" / "recovery_audit_log.json"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ensure_log_file(log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if not log_path.exists():
        payload = {
            "schema_version": "1.0",
            "generated_by": "Member 4 - Recovery/UI Engineer",
            "description": "Append-only audit trail for approvals, recovery simulations, rollbacks, and verifications.",
            "events": [],
        }
        log_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def load_audit_log(log_path: str | Path = DEFAULT_AUDIT_LOG_PATH) -> dict[str, Any]:
    """Load the full recovery audit log envelope."""
    path = Path(log_path)
    _ensure_log_file(path)
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if "events" not in data or not isinstance(data["events"], list):
        data["events"] = []
    return data


def append_audit_event(
    *,
    event_type: str,
    incident_id: str,
    operation: str | None = None,
    actor: str = "System",
    decision: str = "RECORDED",
    status: str = "SUCCESS",
    reason: str = "",
    details: dict[str, Any] | None = None,
    log_path: str | Path = DEFAULT_AUDIT_LOG_PATH,
) -> dict[str, Any]:
    """Append a structured event to the recovery audit log and return it."""
    path = Path(log_path)
    data = load_audit_log(path)

    next_num = len(data["events"]) + 1
    event: dict[str, Any] = {
        "event_id": f"AUD-{next_num:04d}-{uuid4().hex[:6]}",
        "timestamp": _utc_now_iso(),
        "event_type": str(event_type),
        "incident_id": str(incident_id),
        "operation": operation,
        "actor": str(actor).strip() or "Unknown",
        "decision": str(decision),
        "status": str(status),
        "reason": str(reason).strip(),
        "details": details or {},
    }
    data["events"].append(event)
    data["updated_at"] = event["timestamp"]
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return event


def filter_audit_log(
    *,
    incident_id: str | None = None,
    event_type: str | None = None,
    decision: str | None = None,
    log_path: str | Path = DEFAULT_AUDIT_LOG_PATH,
) -> list[dict[str, Any]]:
    """Return audit events matching the optional filter criteria."""
    events = load_audit_log(log_path)["events"]
    filtered: list[dict[str, Any]] = []
    for event in events:
        if incident_id and incident_id != "ALL" and event.get("incident_id") != incident_id:
            continue
        if event_type and event_type != "ALL" and event.get("event_type") != event_type:
            continue
        if decision and decision != "ALL" and event.get("decision") != decision:
            continue
        filtered.append(event)
    return filtered


def get_audit_summary(log_path: str | Path = DEFAULT_AUDIT_LOG_PATH) -> dict[str, int]:
    """Compute aggregate counts across all recorded audit events."""
    events = load_audit_log(log_path)["events"]
    return {
        "total_events": len(events),
        "approvals_granted": sum(1 for e in events if e.get("event_type") == "APPROVAL_GRANTED"),
        "approvals_rejected": sum(1 for e in events if e.get("event_type") == "APPROVAL_REJECTED"),
        "simulations_executed": sum(1 for e in events if e.get("event_type") == "RECOVERY_SIMULATED"),
        "simulations_rolled_back": sum(1 for e in events if e.get("event_type") == "RECOVERY_ROLLED_BACK"),
        "verifications_completed": sum(1 for e in events if e.get("event_type") == "VERIFICATION_COMPLETED"),
        "blocked_attempts": sum(1 for e in events if e.get("status") == "BLOCKED"),
    }


def export_audit_log_csv(
    output_path: str | Path,
    log_path: str | Path = DEFAULT_AUDIT_LOG_PATH,
) -> Path:
    """Export audit log events to a flat CSV file."""
    events = load_audit_log(log_path)["events"]
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "event_id",
        "timestamp",
        "event_type",
        "incident_id",
        "operation",
        "actor",
        "decision",
        "status",
        "reason",
        "details_json",
    ]
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for event in events:
            writer.writerow(
                {
                    "event_id": event.get("event_id", ""),
                    "timestamp": event.get("timestamp", ""),
                    "event_type": event.get("event_type", ""),
                    "incident_id": event.get("incident_id", ""),
                    "operation": event.get("operation") or "",
                    "actor": event.get("actor", ""),
                    "decision": event.get("decision", ""),
                    "status": event.get("status", ""),
                    "reason": event.get("reason", ""),
                    "details_json": json.dumps(event.get("details", {})),
                }
            )
    return out
