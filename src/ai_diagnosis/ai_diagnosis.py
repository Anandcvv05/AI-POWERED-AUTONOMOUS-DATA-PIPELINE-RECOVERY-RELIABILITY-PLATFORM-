"""Main orchestrator, Member 4 interface, and report generator for Member 3.

Consumes Member 2's deterministic incident detection JSON (never recreates Member 1
datasets or Member 2 detection logic) and writes:
- reports/ai_diagnosis_report.json
- reports/recovery_recommendations.json

Usage:
    python -m src.ai_diagnosis.ai_diagnosis
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

if __package__ in (None, ""):
    sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from src.ai_diagnosis.fallback_engine import generate_fallback_diagnosis
from src.ai_diagnosis.recovery_recommender import (
    EXECUTION_MODE,
    generate_recovery_plan,
    load_allowed_recovery_operations,
)
from src.ai_diagnosis.response_validator import CONTRACT_VERSION, validate_ai_response
from src.ai_diagnosis.root_cause_analyzer import (
    LLMCallable,
    analyze_root_cause,
    check_ai_service_availability,
)
from src.detection.metrics_generator import get_member3_payload, load_incident_results


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def analyze_incident(
    incident_data: Dict[str, Any],
    llm_callable: Optional[LLMCallable] = None,
    extra_context: Optional[Dict[str, Any]] = None,
    force_fallback: bool = False,
) -> Dict[str, Any]:
    """Public Member 4 interface: analyze one incident and return a validated dict."""
    return analyze_root_cause(
        incident_data=incident_data,
        llm_callable=llm_callable,
        extra_context=extra_context,
        force_fallback=force_fallback,
    )


def analyze_all_incidents(
    json_path: str = "reports/incident_results.json",
    only_triggered: bool = False,
    llm_callable: Optional[LLMCallable] = None,
    force_fallback: bool = False,
    config_path: str = "config/pipeline_config.json",
) -> Dict[str, Any]:
    """Consume Member 2's JSON output and build diagnosis + recovery report payloads."""
    source_results = load_incident_results(json_path)
    payload = get_member3_payload(json_path=json_path, only_triggered=only_triggered)
    incidents: List[Dict[str, Any]] = payload.get("incidents", [])
    allowed_ops = payload.get("allowed_recovery_operations") or load_allowed_recovery_operations(
        config_path=config_path
    )

    availability = (
        {
            "available": False,
            "mode": "FALLBACK",
            "provider": "deterministic_fallback",
            "model": None,
            "configured_env_var": None,
            "reason": "Fallback mode explicitly requested by caller.",
        }
        if force_fallback
        else (
            {
                "available": True,
                "mode": "AI",
                "provider": "custom_callable",
                "model": getattr(llm_callable, "__name__", "custom_callable"),
                "configured_env_var": None,
                "reason": "Caller supplied llm_callable.",
            }
            if llm_callable is not None
            else check_ai_service_availability()
        )
    )

    diagnoses: List[Dict[str, Any]] = []
    recovery_plans: List[Dict[str, Any]] = []
    for inc in incidents:
        extra_ctx: Dict[str, Any] = {"allowed_recovery_operations": allowed_ops}
        diag_result = analyze_incident(
            incident_data=inc,
            llm_callable=llm_callable,
            extra_context=extra_ctx,
            force_fallback=force_fallback,
        )
        plan_result = generate_recovery_plan(
            incident_data=inc,
            allowed_operations=allowed_ops,
        )
        diagnoses.append(diag_result)
        recovery_plans.append(plan_result)

    ai_count = sum(1 for d in diagnoses if d["mode"] == "AI")
    fallback_count = sum(1 for d in diagnoses if d["mode"] == "FALLBACK")
    valid_contract_count = sum(
        1
        for d in diagnoses
        if (
            d["validation"]["is_valid"]
            if d["mode"] == "AI"
            else d.get("fallback_validation", d["validation"])["is_valid"]
        )
    )

    generated_at = _now_iso()
    mode_label = (
        "AI"
        if ai_count == len(diagnoses) and diagnoses
        else ("MIXED" if ai_count > 0 else "FALLBACK")
    )

    diagnosis_report: Dict[str, Any] = {
        "schema_version": "1.0",
        "contract_version": CONTRACT_VERSION,
        "generated_by": "Member 3 - AI Engineer",
        "consumer": "Member 4 - Dashboard & Recovery Simulation",
        "source_report": json_path,
        "source_schema_version": source_results.get("schema_version", "1.0"),
        "source_generated_by": source_results.get("generated_by", "Member 2 - Reliability Engineer"),
        "source_generated_at": source_results.get("generated_at"),
        "generated_at": generated_at,
        "execution_mode": mode_label,
        "ai_service_status": availability,
        "allowed_recovery_operations": allowed_ops,
        "summary": {
            "total_incidents_analyzed": len(diagnoses),
            "triggered_incident_count": sum(1 for d in diagnoses if d["triggered"]),
            "not_triggered_incident_count": sum(1 for d in diagnoses if not d["triggered"]),
            "ai_mode_count": ai_count,
            "fallback_mode_count": fallback_count,
            "validated_contract_count": valid_contract_count,
            "business_impact_note": (
                "Numeric business impact metrics remain exclusively in Member 2's "
                "business_impact_report.csv and incident_results.json. "
                "INC-01 (estimated unloaded order exposure) and INC-03 (exact unpaid order sum) "
                "should not be assumed strictly disjoint without run-level order ID mapping."
            ),
        },
        "diagnoses": diagnoses,
    }

    recovery_report: Dict[str, Any] = {
        "schema_version": "1.0",
        "generated_by": "Member 3 - AI Engineer",
        "consumer": "Member 4 - Dashboard & Recovery Simulation",
        "source_report": json_path,
        "source_generated_at": source_results.get("generated_at"),
        "generated_at": generated_at,
        "execution_mode": EXECUTION_MODE,
        "executed": False,
        "allowed_recovery_operations": allowed_ops,
        "summary": {
            "total_plans_generated": len(recovery_plans),
            "triggered_plans": sum(1 for p in recovery_plans if p["triggered"]),
            "total_actions": sum(p["action_count"] for p in recovery_plans),
            "actions_requiring_human_approval": sum(
                p["approval_required_count"] for p in recovery_plans
            ),
            "plans_requiring_human_approval": sum(
                1 for p in recovery_plans if p["requires_human_approval"]
            ),
        },
        "recovery_plans": recovery_plans,
    }

    return {
        "diagnosis_report": diagnosis_report,
        "recovery_report": recovery_report,
    }


def generate_diagnosis_reports(
    json_path: str = "reports/incident_results.json",
    reports_dir: str = "reports",
    only_triggered: bool = False,
    llm_callable: Optional[LLMCallable] = None,
    force_fallback: bool = False,
    config_path: str = "config/pipeline_config.json",
) -> Dict[str, str]:
    """Generate reports/ai_diagnosis_report.json and reports/recovery_recommendations.json."""
    os.makedirs(reports_dir, exist_ok=True)
    bundle = analyze_all_incidents(
        json_path=json_path,
        only_triggered=only_triggered,
        llm_callable=llm_callable,
        force_fallback=force_fallback,
        config_path=config_path,
    )

    diagnosis_path = os.path.join(reports_dir, "ai_diagnosis_report.json")
    recovery_path = os.path.join(reports_dir, "recovery_recommendations.json")

    with open(diagnosis_path, "w", encoding="utf-8") as fh:
        json.dump(bundle["diagnosis_report"], fh, indent=2, ensure_ascii=False)
    with open(recovery_path, "w", encoding="utf-8") as fh:
        json.dump(bundle["recovery_report"], fh, indent=2, ensure_ascii=False)

    return {
        "ai_diagnosis_report_json": diagnosis_path,
        "recovery_recommendations_json": recovery_path,
    }


__all__ = [
    "analyze_all_incidents",
    "analyze_incident",
    "generate_diagnosis_reports",
    "generate_fallback_diagnosis",
    "generate_recovery_plan",
    "validate_ai_response",
]


if __name__ == "__main__":
    out = generate_diagnosis_reports()
    print("Member 3 AI Diagnosis Engine completed. Generated reports:")
    for label, path in out.items():
        print(f"  - {label}: {path}")
    with open(out["ai_diagnosis_report_json"], "r", encoding="utf-8") as fh:
        diag_summary = json.load(fh)
    print(f"Execution mode: {diag_summary['execution_mode']}")
    print(f"AI service status: {diag_summary['ai_service_status']['reason']}")
    print(
        f"Validated A4 contracts: {diag_summary['summary']['validated_contract_count']}/"
        f"{diag_summary['summary']['total_incidents_analyzed']}"
    )
    with open(out["recovery_recommendations_json"], "r", encoding="utf-8") as fh:
        rec_summary = json.load(fh)
    print(
        f"Recovery plans: {rec_summary['summary']['total_plans_generated']} "
        f"({rec_summary['summary']['total_actions']} actions, "
        f"{rec_summary['summary']['actions_requiring_human_approval']} require human approval)"
    )
