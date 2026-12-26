"""Deterministic Python/Pandas business impact calculator.

All numeric values are calculated directly from input DataFrames and detection
results—no AI-generated estimates.
"""

from __future__ import annotations

from typing import Any, Dict, List, Set

import pandas as pd

from src.detection.reconciliation import compute_expected_order_amount

DASHBOARD_METRICS_BY_INCIDENT: Dict[str, List[str]] = {
    "INC-01": [
        "Daily Order Volume",
        "Gross Revenue",
        "Pipeline Load Completeness SLA",
    ],
    "INC-02": [
        "Unique Order Count",
        "Gross Revenue (Overstatement Risk)",
        "Average Order Value",
    ],
    "INC-03": [
        "Net Realized Revenue",
        "Payment Settlement Rate",
        "Accounts Receivable / Unreconciled Balance",
    ],
    "INC-04": [
        "Downstream ETL Reliability",
        "Schema Compliance Score",
        "BI Dashboard Availability",
    ],
    "INC-05": [
        "Daily SLA Freshness Rate",
        "Period-over-Period Order Trend",
        "Month-to-Date Revenue Cutoffs",
    ],
    "INC-06": [
        "Data Quality Score",
        "Order & Payment Integrity Rate",
        "Inventory Accuracy KPI",
    ],
}


def calculate_business_impact(
    orders_df: pd.DataFrame,
    payments_df: pd.DataFrame,
    inventory_df: pd.DataFrame,
    incidents: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Calculate exact consolidated business impact across all six incidents."""
    by_id = {inc["incident_id"]: inc for inc in incidents}

    # Order value basis (for deterministic revenue-at-risk calculation)
    orders_with_amt = orders_df.copy()
    has_amount_cols = {"quantity", "unit_price", "discount"}.issubset(orders_with_amt.columns)
    if has_amount_cols and not orders_with_amt.empty:
        orders_with_amt["expected_amount"] = compute_expected_order_amount(orders_with_amt)
        total_order_value = round(float(orders_with_amt["expected_amount"].sum()), 2)
        avg_order_value = round(float(orders_with_amt["expected_amount"].mean()), 2)
    else:
        total_order_value = 0.0
        avg_order_value = 0.0

    # INC-01: Missing order count & estimated revenue exposure from AOV
    inc01 = by_id.get("INC-01", {})
    inc01_ev = inc01.get("evidence", {})
    missing_order_count = int(inc01_ev.get("missing_order_records", inc01_ev.get("missing_records", 0)))
    missing_order_revenue_exposure = round(missing_order_count * avg_order_value, 2)

    # INC-02: Duplicate order count & value
    inc02 = by_id.get("INC-02", {})
    inc02_ev = inc02.get("evidence", {})
    duplicate_order_count = int(inc02_ev.get("duplicate_order_id_count", 0))
    duplicate_order_value = 0.0
    if duplicate_order_count > 0 and has_amount_cols and "order_id" in orders_with_amt.columns:
        dup_mask = orders_with_amt["order_id"].duplicated(keep="first")
        duplicate_order_value = round(float(orders_with_amt.loc[dup_mask, "expected_amount"].sum()), 2)

    # INC-03: Payment reconciliation differences
    inc03 = by_id.get("INC-03", {})
    inc03_ev = inc03.get("evidence", {})
    payment_amount_difference = round(float(inc03_ev.get("gross_amount_difference", 0.0)), 2)
    missing_payment_amount = round(float(inc03_ev.get("missing_payment_amount", 0.0)), 2)
    failed_payment_amount = round(float(inc03_ev.get("total_failed_payment_amount", 0.0)), 2)
    pending_payment_amount = round(float(inc03_ev.get("total_pending_payment_amount", 0.0)), 2)
    amount_mismatch_difference = round(float(inc03_ev.get("matched_amount_difference", 0.0)), 2)
    duplicate_payment_amount = round(float(inc03_ev.get("duplicate_payment_amount", 0.0)), 2)

    # INC-05: Delayed / late-arriving records
    inc05 = by_id.get("INC-05", {})
    inc05_ev = inc05.get("evidence", {})
    delayed_records = int(inc05_ev.get("late_record_count", 0))

    # INC-06: Failed data quality records
    inc06 = by_id.get("INC-06", {})
    inc06_ev = inc06.get("evidence", {})
    dq_failed_records = int(inc06_ev.get("total_failed_records", 0))

    # Affected products union (strictly deterministic from affected order rows)
    affected_products_set: Set[str] = set()
    for inc in incidents:
        prods = inc.get("evidence", {}).get("affected_products", [])
        if isinstance(prods, list):
            affected_products_set.update(str(p) for p in prods if p)

    # Also cross-check inventory table coverage
    inventory_products_set: Set[str] = (
        set(inventory_df["product_id"].dropna().astype(str).tolist())
        if "product_id" in inventory_df.columns
        else set()
    )
    affected_products_sorted = sorted(affected_products_set)
    affected_in_inventory = sorted(affected_products_set & inventory_products_set)

    # Dashboard metrics at risk (only from triggered incidents)
    metrics_at_risk_set: Set[str] = set()
    metrics_by_incident: Dict[str, List[str]] = {}
    for inc in incidents:
        iid = inc["incident_id"]
        if inc.get("triggered", False):
            m_list = DASHBOARD_METRICS_BY_INCIDENT.get(iid, [])
            metrics_by_incident[iid] = m_list
            metrics_at_risk_set.update(m_list)
        else:
            metrics_by_incident[iid] = []

    dashboard_metrics_at_risk = sorted(metrics_at_risk_set)

    return {
        "calculation_method": "deterministic_python_pandas",
        "total_orders_value": total_order_value,
        "average_order_value": avg_order_value,
        "missing_order_count": missing_order_count,
        "missing_order_revenue_exposure": missing_order_revenue_exposure,
        "duplicate_order_count": duplicate_order_count,
        "duplicate_order_value": duplicate_order_value,
        "payment_amount_difference": payment_amount_difference,
        "missing_payment_amount": missing_payment_amount,
        "failed_payment_amount": failed_payment_amount,
        "pending_payment_amount": pending_payment_amount,
        "amount_mismatch_difference": amount_mismatch_difference,
        "duplicate_payment_amount": duplicate_payment_amount,
        "affected_product_count": len(affected_products_sorted),
        "affected_products_in_inventory_count": len(affected_in_inventory),
        "affected_products": affected_products_sorted,
        "delayed_records": delayed_records,
        "dq_failed_records": dq_failed_records,
        "dashboard_metrics_at_risk": dashboard_metrics_at_risk,
        "dashboard_metrics_by_incident": metrics_by_incident,
        "total_payment_rows": int(len(payments_df)),
        "total_inventory_products": len(inventory_products_set),
    }


def build_business_impact_dataframe(
    incidents: List[Dict[str, Any]],
    overall_impact: Dict[str, Any],
) -> pd.DataFrame:
    """Build tabular per-incident + summary rows for reports/business_impact_report.csv."""
    rows: List[Dict[str, Any]] = []

    for inc in incidents:
        iid = inc["incident_id"]
        ev = inc.get("evidence", {})
        triggered = bool(inc.get("triggered", False))
        affected_prods = ev.get("affected_products", [])
        metrics_list = overall_impact["dashboard_metrics_by_incident"].get(iid, [])

        row_missing_orders = (
            overall_impact["missing_order_count"] if iid == "INC-01" else 0
        )
        row_dup_orders = (
            overall_impact["duplicate_order_count"] if iid == "INC-02" else 0
        )
        row_payment_diff = (
            overall_impact["payment_amount_difference"] if iid == "INC-03" else 0.0
        )
        row_delayed = (
            overall_impact["delayed_records"] if iid == "INC-05" else 0
        )
        row_dq_failed = (
            overall_impact["dq_failed_records"] if iid == "INC-06" else 0
        )

        rows.append(
            {
                "incident_id": iid,
                "incident_name": inc["incident_name"],
                "severity": inc["severity"],
                "triggered": triggered,
                "affected_records": int(inc.get("affected_records", 0)),
                "missing_order_count": row_missing_orders,
                "duplicate_order_count": row_dup_orders,
                "payment_amount_difference": round(float(row_payment_diff), 2),
                "revenue_exposure": round(
                    overall_impact["missing_order_revenue_exposure"]
                    if iid == "INC-01"
                    else (
                        overall_impact["duplicate_order_value"]
                        if iid == "INC-02"
                        else (
                            overall_impact["missing_payment_amount"]
                            if iid == "INC-03"
                            else 0.0
                        )
                    ),
                    2,
                ),
                "affected_product_count": len(affected_prods) if isinstance(affected_prods, list) else 0,
                "delayed_records": row_delayed,
                "dq_failed_records": row_dq_failed,
                "dashboard_metrics_at_risk": "; ".join(metrics_list) if metrics_list else "None",
            }
        )

    # Consolidated TOTAL row
    rows.append(
        {
            "incident_id": "TOTAL",
            "incident_name": "Consolidated Portfolio Impact",
            "severity": _highest_severity([inc["severity"] for inc in incidents if inc.get("triggered", False)]),
            "triggered": any(inc.get("triggered", False) for inc in incidents),
            "affected_records": sum(int(inc.get("affected_records", 0)) for inc in incidents),
            "missing_order_count": overall_impact["missing_order_count"],
            "duplicate_order_count": overall_impact["duplicate_order_count"],
            "payment_amount_difference": overall_impact["payment_amount_difference"],
            "revenue_exposure": round(
                overall_impact["missing_order_revenue_exposure"]
                + overall_impact["duplicate_order_value"]
                + overall_impact["missing_payment_amount"],
                2,
            ),
            "affected_product_count": overall_impact["affected_product_count"],
            "delayed_records": overall_impact["delayed_records"],
            "dq_failed_records": overall_impact["dq_failed_records"],
            "dashboard_metrics_at_risk": "; ".join(overall_impact["dashboard_metrics_at_risk"])
            if overall_impact["dashboard_metrics_at_risk"]
            else "None",
        }
    )

    return pd.DataFrame(rows)


def _highest_severity(levels: List[str]) -> str:
    rank = {"Low": 0, "Medium": 1, "High": 2, "Critical": 3}
    if not levels:
        return "Low"
    return max(levels, key=lambda x: rank.get(x, 0))
