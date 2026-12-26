"""Report generator & Member 3 JSON handover interface for Member 2.

Generates:
- reports/incident_report.csv
- reports/reconciliation_report.csv
- reports/business_impact_report.csv
- reports/incident_results.json

Usage:
    python -m src.detection.metrics_generator
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, Optional

import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from src.detection.business_impact import build_business_impact_dataframe
from src.detection.incident_detector import run_all_detections


def _json_safe(obj: Any) -> Any:
    """Convert numpy/pandas scalars and containers into strict JSON-native types."""
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [_json_safe(v) for v in obj]
    if hasattr(obj, "item"):
        try:
            return obj.item()
        except Exception:
            return str(obj)
    if pd.isna(obj) if not isinstance(obj, (list, dict, str, bytes)) else False:
        return None
    return obj


def build_incident_report_dataframe(incidents: list[Dict[str, Any]]) -> pd.DataFrame:
    """Flatten incident results into a clean CSV-friendly summary table."""
    rows = []
    for inc in incidents:
        rows.append(
            {
                "incident_id": inc["incident_id"],
                "incident_name": inc["incident_name"],
                "status": inc["status"],
                "triggered": inc["triggered"],
                "severity": inc["severity"],
                "severity_rule_matched": inc["severity_rule_matched"],
                "severity_reason": inc["severity_reason"],
                "triggered_rule": inc["triggered_rule"],
                "affected_records": inc["affected_records"],
                "business_impact": inc["business_impact"],
                "recommended_next_checks": " | ".join(inc["recommended_next_checks"]),
                "evidence_json": json.dumps(_json_safe(inc["evidence"])),
                "detected_at": inc["detected_at"],
            }
        )
    return pd.DataFrame(rows)


def generate_reports(
    base_dir: str = ".",
    reports_dir: str = "reports",
    paths_override: Optional[Dict[str, str]] = None,
    watermark_date: Optional[str] = None,
    amount_tolerance: float = 0.01,
) -> Dict[str, str]:
    """Execute all detections and write CSV & JSON reports under `reports_dir`."""
    out_dir = reports_dir if os.path.isabs(reports_dir) else os.path.join(base_dir, reports_dir)
    os.makedirs(out_dir, exist_ok=True)

    results = run_all_detections(
        base_dir=base_dir,
        paths_override=paths_override,
        watermark_date=watermark_date,
        amount_tolerance=amount_tolerance,
    )

    incidents = results["incidents"]
    recon_df = results.pop("reconciliation_dataframe")
    impact_df = build_business_impact_dataframe(
        incidents=incidents,
        overall_impact=results["business_impact_summary"],
    )
    incident_df = build_incident_report_dataframe(incidents)

    incident_csv_path = os.path.join(out_dir, "incident_report.csv")
    recon_csv_path = os.path.join(out_dir, "reconciliation_report.csv")
    impact_csv_path = os.path.join(out_dir, "business_impact_report.csv")
    json_path = os.path.join(out_dir, "incident_results.json")

    incident_df.to_csv(incident_csv_path, index=False)
    recon_df.to_csv(recon_csv_path, index=False)
    impact_df.to_csv(impact_csv_path, index=False)

    payload = _json_safe(results)
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)

    return {
        "incident_report_csv": incident_csv_path,
        "reconciliation_report_csv": recon_csv_path,
        "business_impact_report_csv": impact_csv_path,
        "incident_results_json": json_path,
    }


def load_incident_results(
    json_path: str = "reports/incident_results.json",
) -> Dict[str, Any]:
    """Clean read interface for Member 3 (AI Diagnosis) to consume detection output."""
    if not os.path.exists(json_path):
        raise FileNotFoundError(
            f"Incident results JSON not found at '{json_path}'. "
            "Run `python -m src.detection.metrics_generator` first."
        )
    with open(json_path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def get_member3_payload(
    base_dir: str = ".",
    json_path: Optional[str] = None,
    only_triggered: bool = False,
) -> Dict[str, Any]:
    """Return a clean JSON-compatible handover dict for Member 3's AI diagnosis module."""
    target_path = json_path or os.path.join(base_dir, "reports", "incident_results.json")
    data = load_incident_results(target_path)
    incidents = data.get("incidents", [])
    if only_triggered:
        incidents = [inc for inc in incidents if inc.get("triggered", False)]
    return {
        "schema_version": data.get("schema_version", "1.0"),
        "generated_by": data.get("generated_by", "Member 2 - Reliability Engineer"),
        "generated_at": data.get("generated_at"),
        "allowed_recovery_operations": data.get("allowed_recovery_operations", []),
        "summary": data.get("summary", {}),
        "incidents": incidents,
        "business_impact_summary": data.get("business_impact_summary", {}),
    }


if __name__ == "__main__":
    output_paths = generate_reports()
    print("Member 2 Reliability Engine completed. Generated reports:")
    for label, path in output_paths.items():
        print(f"  - {label}: {path}")
    summary = load_incident_results(output_paths["incident_results_json"])["summary"]
    print(f"Triggered incidents: {summary['triggered_incident_ids']}")
    print(f"Severity counts: {summary['severity_counts']}")
