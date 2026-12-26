"""Member 3 – AI Engineer: Root Cause Analysis & Recovery Recommendation Engine.

Clean public handover interface for Member 4:
- analyze_incident(incident_data)
- generate_recovery_plan(incident_data)
- validate_ai_response(response)
- generate_fallback_diagnosis(incident_data)
"""

from src.ai_diagnosis.fallback_engine import (
    determine_dq_disposition,
    extract_evidence_separation,
    generate_fallback_diagnosis,
)
from src.ai_diagnosis.recovery_recommender import (
    EXECUTION_MODE,
    generate_recovery_plan,
    load_allowed_recovery_operations,
)
from src.ai_diagnosis.response_validator import (
    CONTRACT_VERSION,
    extract_json_object,
    find_ungrounded_numbers,
    validate_ai_response,
)
from src.ai_diagnosis.root_cause_analyzer import check_ai_service_availability


def __getattr__(name: str):
    if name in {"analyze_all_incidents", "analyze_incident", "generate_diagnosis_reports"}:
        from src.ai_diagnosis import ai_diagnosis

        return getattr(ai_diagnosis, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "CONTRACT_VERSION",
    "EXECUTION_MODE",
    "analyze_all_incidents",
    "analyze_incident",
    "check_ai_service_availability",
    "determine_dq_disposition",
    "extract_evidence_separation",
    "extract_json_object",
    "find_ungrounded_numbers",
    "generate_diagnosis_reports",
    "generate_fallback_diagnosis",
    "generate_recovery_plan",
    "load_allowed_recovery_operations",
    "validate_ai_response",
]
