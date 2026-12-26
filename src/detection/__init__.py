"""Member 2 – Reliability Engineer: Incident Detection & Reliability Platform."""

from src.detection.business_impact import (
    build_business_impact_dataframe,
    calculate_business_impact,
)
from src.detection.incident_detector import (
    DEFAULT_PATHS,
    DEFAULT_WATERMARK_DATE,
    detect_data_quality_breach,
    detect_duplicate_batch,
    detect_late_arriving_data,
    detect_partial_load,
    detect_payment_reconciliation,
    detect_schema_drift,
    load_inputs,
    run_all_detections,
)
from src.detection.reconciliation import reconcile_orders_and_payments
from src.detection.severity_engine import (
    SEVERITY_LEVELS,
    SEVERITY_RULES,
    assign_severity,
)


def __getattr__(name: str):
    if name in {"generate_reports", "get_member3_payload", "load_incident_results"}:
        from src.detection import metrics_generator

        return getattr(metrics_generator, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "DEFAULT_PATHS",
    "DEFAULT_WATERMARK_DATE",
    "SEVERITY_LEVELS",
    "SEVERITY_RULES",
    "assign_severity",
    "build_business_impact_dataframe",
    "calculate_business_impact",
    "detect_data_quality_breach",
    "detect_duplicate_batch",
    "detect_late_arriving_data",
    "detect_partial_load",
    "detect_payment_reconciliation",
    "detect_schema_drift",
    "generate_reports",
    "get_member3_payload",
    "load_incident_results",
    "load_inputs",
    "reconcile_orders_and_payments",
    "run_all_detections",
]
