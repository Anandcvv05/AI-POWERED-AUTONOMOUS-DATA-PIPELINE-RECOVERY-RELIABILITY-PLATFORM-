"""Deterministic severity classification engine for pipeline reliability incidents.

Severity levels:
- Critical
- High
- Medium
- Low

Every assignment returns the severity level, a deterministic human-readable
reason, the matched rule identifier, and the exact numeric evidence evaluated.
"""

from __future__ import annotations

from typing import Any, Dict

SEVERITY_LEVELS = ("Low", "Medium", "High", "Critical")

SEVERITY_RULES: Dict[str, Dict[str, str]] = {
    "INC-01": {
        "Critical": (
            "Missing load ratio >= 25%, OR (run status is FAILED and missing records >= 100), "
            "OR loaded_count == 0 while source_count > 0."
        ),
        "High": "Missing load ratio >= 10% OR missing records >= 50.",
        "Medium": "Missing load ratio >= 1% OR missing records > 0.",
        "Low": "No missing or incomplete load records (missing_records == 0).",
    },
    "INC-02": {
        "Critical": "Duplicate order ratio >= 10% OR duplicate order count >= 50.",
        "High": "Duplicate order ratio >= 2% OR duplicate order count >= 10.",
        "Medium": "Duplicate order count > 0.",
        "Low": "No duplicate order IDs or duplicate business keys detected.",
    },
    "INC-03": {
        "Critical": (
            "Missing payment ratio >= 20% OR |gross_amount_difference| >= 100000 "
            "OR duplicate_payment_count >= 10 OR amount_mismatch_count >= 10."
        ),
        "High": (
            "Missing payment ratio >= 5% OR |gross_amount_difference| >= 10000 "
            "OR duplicate_payment_count > 0 OR amount_mismatch_count > 0."
        ),
        "Medium": "Missing payment count > 0 OR orphan payment count > 0.",
        "Low": "No missing, duplicate, orphan, or mismatched payments.",
    },
    "INC-04": {
        "Critical": "Removed columns > 0 OR type-changed columns > 0 (breaking contract drift).",
        "High": "Renamed columns > 0 (potential breaking mapping change).",
        "Medium": "Added columns > 0 (non-breaking additive schema drift).",
        "Low": "No schema drift detected across monitored datasets.",
    },
    "INC-05": {
        "Critical": "Late record ratio >= 25% OR late record count >= 100.",
        "High": "Late record ratio >= 10% OR late record count >= 25.",
        "Medium": "Late record count > 0.",
        "Low": "No records older than the configured watermark.",
    },
    "INC-06": {
        "Critical": (
            "Overall failure rate >= 2x threshold (>= 10% with 5% threshold) "
            "OR any single rule failure rate >= 2x threshold "
            "OR missing foreign key ratio >= 5%."
        ),
        "High": (
            "Overall failure rate > configured threshold "
            "OR any individual rule failure rate > configured threshold."
        ),
        "Medium": "One or more failed DQ records or FAILED rules below the overall threshold.",
        "Low": "Zero data quality failures across raw checks and DQ result logs.",
    },
}


def _result(
    incident_id: str,
    severity: str,
    rule_matched: str,
    reason: str,
    evidence: Dict[str, Any],
) -> Dict[str, Any]:
    if severity not in SEVERITY_LEVELS:
        raise ValueError(f"Unsupported severity level: {severity}")
    return {
        "incident_id": incident_id,
        "severity": severity,
        "rule_matched": rule_matched,
        "reason": reason,
        "evidence": evidence,
        "documented_policy": SEVERITY_RULES.get(incident_id, {}),
    }


def _classify_inc01(metrics: Dict[str, Any]) -> Dict[str, Any]:
    missing_records = int(metrics.get("missing_records", 0))
    missing_ratio_pct = float(metrics.get("missing_ratio_pct", 0.0))
    source_count = int(metrics.get("source_count", 0))
    loaded_count = int(metrics.get("loaded_count", 0))
    has_failed_status = bool(metrics.get("has_failed_status", False))

    ev = {
        "missing_records": missing_records,
        "missing_ratio_pct": round(missing_ratio_pct, 2),
        "source_count": source_count,
        "loaded_count": loaded_count,
        "has_failed_status": has_failed_status,
    }

    if source_count > 0 and loaded_count == 0:
        return _result(
            "INC-01",
            "Critical",
            "INC-01_CRITICAL_ZERO_LOAD",
            f"Zero records loaded out of {source_count} source records (100.0% missing).",
            ev,
        )
    if missing_ratio_pct >= 25.0 or (has_failed_status and missing_records >= 100):
        return _result(
            "INC-01",
            "Critical",
            "INC-01_CRITICAL_MISSING_THRESHOLD",
            (
                f"{missing_records} missing records ({missing_ratio_pct:.2f}% of {source_count}) "
                f"with failed_status={has_failed_status} exceeds Critical threshold "
                "(>=25% missing or FAILED run with >=100 missing)."
            ),
            ev,
        )
    if missing_ratio_pct >= 10.0 or missing_records >= 50:
        return _result(
            "INC-01",
            "High",
            "INC-01_HIGH_MISSING_THRESHOLD",
            (
                f"{missing_records} missing records ({missing_ratio_pct:.2f}%) "
                "exceeds High threshold (>=10% or >=50 records)."
            ),
            ev,
        )
    if missing_ratio_pct >= 1.0 or missing_records > 0:
        return _result(
            "INC-01",
            "Medium",
            "INC-01_MEDIUM_PARTIAL_LOAD",
            f"{missing_records} missing records ({missing_ratio_pct:.2f}%) detected.",
            ev,
        )
    return _result(
        "INC-01",
        "Low",
        "INC-01_LOW_COMPLETE_LOAD",
        "All source records were processed and loaded without loss.",
        ev,
    )


def _classify_inc02(metrics: Dict[str, Any]) -> Dict[str, Any]:
    dup_count = int(metrics.get("duplicate_order_id_count", 0))
    dup_key_count = int(metrics.get("duplicate_business_key_count", 0))
    dup_ratio_pct = float(metrics.get("duplicate_ratio_pct", 0.0))
    effective_dup = max(dup_count, dup_key_count)

    ev = {
        "duplicate_order_id_count": dup_count,
        "duplicate_business_key_count": dup_key_count,
        "duplicate_ratio_pct": round(dup_ratio_pct, 2),
    }

    if dup_ratio_pct >= 10.0 or effective_dup >= 50:
        return _result(
            "INC-02",
            "Critical",
            "INC-02_CRITICAL_DUPLICATES",
            (
                f"{effective_dup} duplicate records ({dup_ratio_pct:.2f}%) "
                "exceeds Critical threshold (>=10% or >=50 duplicates)."
            ),
            ev,
        )
    if dup_ratio_pct >= 2.0 or effective_dup >= 10:
        return _result(
            "INC-02",
            "High",
            "INC-02_HIGH_DUPLICATES",
            (
                f"{effective_dup} duplicate records ({dup_ratio_pct:.2f}%) "
                "exceeds High threshold (>=2% or >=10 duplicates)."
            ),
            ev,
        )
    if effective_dup > 0:
        return _result(
            "INC-02",
            "Medium",
            "INC-02_MEDIUM_DUPLICATES",
            f"{effective_dup} duplicate order records ({dup_ratio_pct:.2f}%) detected.",
            ev,
        )
    return _result(
        "INC-02",
        "Low",
        "INC-02_LOW_NO_DUPLICATES",
        "No duplicate order IDs or duplicate business keys detected.",
        ev,
    )


def _classify_inc03(metrics: Dict[str, Any]) -> Dict[str, Any]:
    missing_refs = int(metrics.get("missing_payment_count", 0))
    missing_ratio_pct = float(metrics.get("missing_payment_ratio_pct", 0.0))
    orphan_count = int(metrics.get("orphan_payment_count", 0))
    dup_pay_count = int(metrics.get("duplicate_payment_count", 0))
    mismatch_count = int(metrics.get("amount_mismatch_count", 0))
    gross_diff = float(metrics.get("gross_amount_difference", 0.0))

    ev = {
        "missing_payment_count": missing_refs,
        "missing_payment_ratio_pct": round(missing_ratio_pct, 2),
        "orphan_payment_count": orphan_count,
        "duplicate_payment_count": dup_pay_count,
        "amount_mismatch_count": mismatch_count,
        "gross_amount_difference": round(gross_diff, 2),
    }

    if (
        missing_ratio_pct >= 20.0
        or abs(gross_diff) >= 100000.0
        or dup_pay_count >= 10
        or mismatch_count >= 10
    ):
        return _result(
            "INC-03",
            "Critical",
            "INC-03_CRITICAL_RECONCILIATION",
            (
                f"Reconciliation gap: {missing_refs} missing payment refs ({missing_ratio_pct:.2f}%), "
                f"{dup_pay_count} duplicate payments, {mismatch_count} amount mismatches, "
                f"gross difference={gross_diff:.2f} exceeds Critical threshold."
            ),
            ev,
        )
    if (
        missing_ratio_pct >= 5.0
        or abs(gross_diff) >= 10000.0
        or dup_pay_count > 0
        or mismatch_count > 0
    ):
        return _result(
            "INC-03",
            "High",
            "INC-03_HIGH_RECONCILIATION",
            (
                f"Reconciliation gap: {missing_refs} missing payment refs ({missing_ratio_pct:.2f}%), "
                f"{dup_pay_count} duplicate payments, {mismatch_count} amount mismatches, "
                f"gross difference={gross_diff:.2f} exceeds High threshold."
            ),
            ev,
        )
    if missing_refs > 0 or orphan_count > 0:
        return _result(
            "INC-03",
            "Medium",
            "INC-03_MEDIUM_RECONCILIATION",
            (
                f"{missing_refs} missing payment refs and {orphan_count} orphan payments "
                "detected below High threshold."
            ),
            ev,
        )
    return _result(
        "INC-03",
        "Low",
        "INC-03_LOW_RECONCILED",
        "Orders and payments reconcile completely with zero mismatches or missing references.",
        ev,
    )


def _classify_inc04(metrics: Dict[str, Any]) -> Dict[str, Any]:
    added = int(metrics.get("added_count", 0))
    removed = int(metrics.get("removed_count", 0))
    renamed = int(metrics.get("renamed_count", 0))
    type_changed = int(metrics.get("type_changed_count", 0))

    ev = {
        "added_count": added,
        "removed_count": removed,
        "renamed_count": renamed,
        "type_changed_count": type_changed,
    }

    if removed > 0 or type_changed > 0:
        return _result(
            "INC-04",
            "Critical",
            "INC-04_CRITICAL_BREAKING_SCHEMA_DRIFT",
            (
                f"Breaking schema drift detected: {removed} removed column(s), "
                f"{type_changed} type-changed column(s), {renamed} possible rename(s), "
                f"{added} added column(s)."
            ),
            ev,
        )
    if renamed > 0:
        return _result(
            "INC-04",
            "High",
            "INC-04_HIGH_RENAMED_COLUMNS",
            f"Potential column rename drift detected: {renamed} possible rename(s).",
            ev,
        )
    if added > 0:
        return _result(
            "INC-04",
            "Medium",
            "INC-04_MEDIUM_ADDITIVE_DRIFT",
            f"Additive schema drift detected: {added} unexpected added column(s).",
            ev,
        )
    return _result(
        "INC-04",
        "Low",
        "INC-04_LOW_SCHEMA_VALID",
        "All monitored datasets conform to config/schema_contract.json.",
        ev,
    )


def _classify_inc05(metrics: Dict[str, Any]) -> Dict[str, Any]:
    late_count = int(metrics.get("late_record_count", 0))
    late_ratio_pct = float(metrics.get("late_ratio_pct", 0.0))
    watermark_date = metrics.get("watermark_date", "")

    ev = {
        "late_record_count": late_count,
        "late_ratio_pct": round(late_ratio_pct, 2),
        "watermark_date": watermark_date,
    }

    if late_ratio_pct >= 25.0 or late_count >= 100:
        return _result(
            "INC-05",
            "Critical",
            "INC-05_CRITICAL_LATE_DATA",
            (
                f"{late_count} late records ({late_ratio_pct:.2f}%) before watermark "
                f"{watermark_date} exceeds Critical threshold (>=25% or >=100 records)."
            ),
            ev,
        )
    if late_ratio_pct >= 10.0 or late_count >= 25:
        return _result(
            "INC-05",
            "High",
            "INC-05_HIGH_LATE_DATA",
            (
                f"{late_count} late records ({late_ratio_pct:.2f}%) before watermark "
                f"{watermark_date} exceeds High threshold (>=10% or >=25 records)."
            ),
            ev,
        )
    if late_count > 0:
        return _result(
            "INC-05",
            "Medium",
            "INC-05_MEDIUM_LATE_DATA",
            (
                f"{late_count} late records ({late_ratio_pct:.2f}%) arrived before "
                f"watermark {watermark_date}."
            ),
            ev,
        )
    return _result(
        "INC-05",
        "Low",
        "INC-05_LOW_ON_TIME",
        f"No records arrived before watermark {watermark_date}.",
        ev,
    )


def _classify_inc06(metrics: Dict[str, Any]) -> Dict[str, Any]:
    threshold_pct = float(metrics.get("threshold_pct", 5.0))
    overall_failure_pct = float(metrics.get("overall_failure_pct", 0.0))
    max_rule_failure_pct = float(metrics.get("max_rule_failure_pct", 0.0))
    total_failed_records = int(metrics.get("total_failed_records", 0))
    missing_fk_ratio_pct = float(metrics.get("missing_fk_ratio_pct", 0.0))
    failed_rule_count = int(metrics.get("failed_rule_count", 0))

    ev = {
        "threshold_pct": round(threshold_pct, 2),
        "overall_failure_pct": round(overall_failure_pct, 2),
        "max_rule_failure_pct": round(max_rule_failure_pct, 2),
        "total_failed_records": total_failed_records,
        "missing_fk_ratio_pct": round(missing_fk_ratio_pct, 2),
        "failed_rule_count": failed_rule_count,
    }

    if (
        overall_failure_pct >= threshold_pct * 2.0
        or max_rule_failure_pct >= threshold_pct * 2.0
        or missing_fk_ratio_pct >= 5.0
    ):
        return _result(
            "INC-06",
            "Critical",
            "INC-06_CRITICAL_DQ_BREACH",
            (
                f"DQ breach exceeds 2x threshold ({threshold_pct:.2f}%) or FK gap >=5%: "
                f"overall={overall_failure_pct:.2f}%, max_rule={max_rule_failure_pct:.2f}%, "
                f"missing_fk={missing_fk_ratio_pct:.2f}%."
            ),
            ev,
        )
    if overall_failure_pct > threshold_pct or max_rule_failure_pct > threshold_pct:
        return _result(
            "INC-06",
            "High",
            "INC-06_HIGH_DQ_BREACH",
            (
                f"DQ failure rate exceeds configured {threshold_pct:.2f}% threshold: "
                f"overall={overall_failure_pct:.2f}%, max_rule={max_rule_failure_pct:.2f}%."
            ),
            ev,
        )
    if total_failed_records > 0 or failed_rule_count > 0:
        return _result(
            "INC-06",
            "Medium",
            "INC-06_MEDIUM_DQ_WARNINGS",
            (
                f"{total_failed_records} failed record(s) across {failed_rule_count} failed DQ rule(s) "
                f"detected (overall={overall_failure_pct:.2f}% within {threshold_pct:.2f}% threshold)."
            ),
            ev,
        )
    return _result(
        "INC-06",
        "Low",
        "INC-06_LOW_DQ_CLEAN",
        "All data quality checks passed with zero failed records.",
        ev,
    )


_CLASSIFIERS = {
    "INC-01": _classify_inc01,
    "INC-02": _classify_inc02,
    "INC-03": _classify_inc03,
    "INC-04": _classify_inc04,
    "INC-05": _classify_inc05,
    "INC-06": _classify_inc06,
}


def assign_severity(incident_id: str, metrics: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministically assign severity level with reason and evidence."""
    if incident_id not in _CLASSIFIERS:
        raise ValueError(
            f"Unknown incident_id '{incident_id}'. Expected one of {sorted(_CLASSIFIERS)}."
        )
    return _CLASSIFIERS[incident_id](metrics)
