"""Main application entrypoint & 4-member integration orchestrator.

Run as Streamlit dashboard:
    streamlit run app.py

Run as CLI integration utility:
    python app.py --status
    python app.py --run-pipeline
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

from audit_log import DEFAULT_AUDIT_LOG_PATH, append_audit_event, load_audit_log
from recovery_simulator import DEFAULT_CONFIG_PATH, DEFAULT_RAW_DIR, DEFAULT_STAGING_DIR
from src.ai_diagnosis.ai_diagnosis import generate_diagnosis_reports
from src.detection.metrics_generator import generate_reports, load_incident_results

REPO_ROOT = Path(__file__).resolve().parent
DEFAULT_REPORTS_DIR = REPO_ROOT / "reports"


def _load_json_if_exists(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _load_csv_if_exists(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path)


def check_integration_status(
    *,
    raw_dir: Path = DEFAULT_RAW_DIR,
    staging_dir: Path = DEFAULT_STAGING_DIR,
    reports_dir: Path = DEFAULT_REPORTS_DIR,
    config_path: Path = DEFAULT_CONFIG_PATH,
    audit_log_path: Path = DEFAULT_AUDIT_LOG_PATH,
) -> dict[str, dict[str, Any]]:
    """Inspect readiness of all four members' artifacts and modules."""
    raw_csvs = list(raw_dir.glob("*.csv")) if raw_dir.exists() else []
    staging_csvs = list(staging_dir.glob("*.csv")) if staging_dir.exists() else []
    cfg_ok = config_path.exists() and (REPO_ROOT / "config" / "schema_contract.json").exists()

    m2_json = reports_dir / "incident_results.json"
    m2_impact = reports_dir / "business_impact_report.csv"
    m2_recon = reports_dir / "reconciliation_report.csv"
    m2_ready = m2_json.exists() and m2_impact.exists() and m2_recon.exists()

    m3_diag = reports_dir / "ai_diagnosis_report.json"
    m3_plan = reports_dir / "recovery_recommendations.json"
    m3_ready = m3_diag.exists() and m3_plan.exists()

    m4_ready = all(
        (REPO_ROOT / name).exists()
        for name in ["app.py", "dashboard.py", "recovery_simulator.py", "verification.py", "audit_log.py"]
    )
    audit_events = len(load_audit_log(audit_log_path).get("events", []))

    return {
        "Member 1 (Data & Ingestion)": {
            "ready": len(raw_csvs) >= 7 and len(staging_csvs) >= 3 and cfg_ok,
            "details": f"{len(raw_csvs)} raw CSV(s), {len(staging_csvs)} staging CSV(s), configs={'OK' if cfg_ok else 'MISSING'}",
        },
        "Member 2 (Detection & Impact)": {
            "ready": m2_ready,
            "details": "incident_results.json, business_impact_report.csv, reconciliation_report.csv"
            if m2_ready
            else "Missing Member 2 report artifact(s)",
        },
        "Member 3 (AI Diagnosis & Plans)": {
            "ready": m3_ready,
            "details": "ai_diagnosis_report.json, recovery_recommendations.json"
            if m3_ready
            else "Missing Member 3 report artifact(s)",
        },
        "Member 4 (UI, Recovery & Audit)": {
            "ready": m4_ready,
            "details": f"Dashboard & recovery modules ready ({audit_events} audit event(s) recorded)",
        },
    }


def load_platform_state(
    *,
    reports_dir: Path = DEFAULT_REPORTS_DIR,
    audit_log_path: Path = DEFAULT_AUDIT_LOG_PATH,
) -> dict[str, Any]:
    """Load unified platform state across Members 1–4."""
    incident_results = _load_json_if_exists(reports_dir / "incident_results.json")
    ai_diagnosis_report = _load_json_if_exists(reports_dir / "ai_diagnosis_report.json")
    recovery_report = _load_json_if_exists(reports_dir / "recovery_recommendations.json")
    business_impact_df = _load_csv_if_exists(reports_dir / "business_impact_report.csv")
    reconciliation_df = _load_csv_if_exists(reports_dir / "reconciliation_report.csv")

    return {
        "incident_results": incident_results,
        "ai_diagnosis_report": ai_diagnosis_report,
        "recovery_report": recovery_report,
        "business_impact_df": business_impact_df,
        "reconciliation_df": reconciliation_df,
        "audit_log_path": audit_log_path,
        "integration_status": check_integration_status(
            reports_dir=reports_dir,
            audit_log_path=audit_log_path,
        ),
    }


def run_integrated_pipeline(
    *,
    base_dir: str | Path = REPO_ROOT,
    reports_dir: str | Path = DEFAULT_REPORTS_DIR,
    audit_log_path: str | Path = DEFAULT_AUDIT_LOG_PATH,
    force_fallback: bool = False,
) -> dict[str, Any]:
    """Execute Member 2 detection and Member 3 AI diagnosis over Member 1 data."""
    base_path = Path(base_dir)
    rep_path = Path(reports_dir)

    m2_paths = generate_reports(base_dir=str(base_path), reports_dir=str(rep_path))
    m3_paths = generate_diagnosis_reports(
        json_path=m2_paths["incident_results_json"],
        reports_dir=str(rep_path),
        force_fallback=force_fallback,
        config_path=str(base_path / "config" / "pipeline_config.json"),
    )

    incident_data = load_incident_results(m2_paths["incident_results_json"])
    diag_data = _load_json_if_exists(Path(m3_paths["ai_diagnosis_report_json"])) or {}
    triggered = int(incident_data.get("summary", {}).get("triggered_incident_count", 0))
    ai_mode = diag_data.get("execution_mode", "FALLBACK")

    append_audit_event(
        event_type="PIPELINE_RUN",
        incident_id="ALL-PIPELINE",
        operation="integrated_detection_and_diagnosis",
        actor="Member 4 Orchestrator",
        decision="COMPLETED",
        status="SUCCESS",
        reason="Refreshed Member 2 detection and Member 3 diagnosis reports without modifying raw data.",
        details={
            "triggered_incidents": triggered,
            "ai_mode": ai_mode,
            "member2_reports": m2_paths,
            "member3_reports": m3_paths,
        },
        log_path=audit_log_path,
    )

    return {
        "triggered_incidents": triggered,
        "ai_mode": ai_mode,
        "member2_reports": m2_paths,
        "member3_reports": m3_paths,
    }


def _main_cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Autonomous Data Pipeline Recovery & Reliability Platform (Member 4 Integration)"
    )
    parser.add_argument("--status", action="store_true", help="Show 4-member integration status")
    parser.add_argument("--run-pipeline", action="store_true", help="Run Member 2 -> Member 3 pipeline refresh")
    parser.add_argument("--fallback", action="store_true", help="Force deterministic fallback mode for Member 3")
    args = parser.parse_args(argv)

    if args.run_pipeline:
        result = run_integrated_pipeline(force_fallback=args.fallback)
        print(json.dumps(result, indent=2))
        return 0

    if args.status:
        status = check_integration_status()
        print(json.dumps(status, indent=2))
        return 0

    # Default when launched via `streamlit run app.py`
    from dashboard import render_dashboard

    state = load_platform_state()
    render_dashboard(state, run_pipeline_fn=run_integrated_pipeline)
    return 0


if __name__ == "__main__":
    # When executed by `streamlit run app.py`, Streamlit runs the script directly
    # without our CLI flags, so detect active runtime cleanly.
    if len(sys.argv) > 1 and sys.argv[1] in {"--status", "--run-pipeline", "--fallback", "-h", "--help"}:
        raise SystemExit(_main_cli())

    from dashboard import render_dashboard

    platform_state = load_platform_state()
    render_dashboard(platform_state, run_pipeline_fn=run_integrated_pipeline)
