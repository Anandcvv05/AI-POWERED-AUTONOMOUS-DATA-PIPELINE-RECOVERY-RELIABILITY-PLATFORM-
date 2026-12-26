"""Deterministic Python/Pandas order-to-payment reconciliation engine (INC-03)."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

import pandas as pd

RECONCILIATION_COLUMNS = [
    "order_id",
    "payment_id",
    "discrepancy_type",
    "expected_amount",
    "actual_payment_amount",
    "amount_difference",
    "payment_status",
    "product_id",
    "notes",
]


def compute_expected_order_amount(orders_df: pd.DataFrame) -> pd.Series:
    """Calculate expected order net amount: quantity * unit_price * (1 - discount/100)."""
    qty = pd.to_numeric(orders_df["quantity"], errors="coerce").fillna(0.0)
    price = pd.to_numeric(orders_df["unit_price"], errors="coerce").fillna(0.0)
    discount = pd.to_numeric(orders_df["discount"], errors="coerce").fillna(0.0)
    return (qty * price * (1.0 - discount / 100.0)).round(2)


def reconcile_orders_and_payments(
    orders_df: pd.DataFrame,
    payments_df: pd.DataFrame,
    amount_tolerance: float = 0.01,
) -> Tuple[Dict[str, Any], pd.DataFrame]:
    """Reconcile orders against payments and return (summary_dict, details_dataframe).

    Identifies:
    - MISSING_PAYMENT_REFERENCE: orders with no corresponding payment record.
    - ORPHAN_PAYMENT: payments whose order_id does not exist in orders.
    - DUPLICATE_PAYMENT_ID: repeated payment_id rows.
    - DUPLICATE_ORDER_PAYMENT: multiple payment rows referencing the same order_id.
    - AMOUNT_MISMATCH: matched payment amount differing from expected order amount
      by more than `amount_tolerance`.
    """
    required_order_cols = {"order_id", "quantity", "unit_price", "discount"}
    required_payment_cols = {"payment_id", "order_id", "amount"}
    missing_o = required_order_cols - set(orders_df.columns)
    missing_p = required_payment_cols - set(payments_df.columns)
    if missing_o:
        raise ValueError(f"orders_df missing required columns: {sorted(missing_o)}")
    if missing_p:
        raise ValueError(f"payments_df missing required columns: {sorted(missing_p)}")

    orders = orders_df.copy()
    payments = payments_df.copy()

    orders["expected_amount"] = compute_expected_order_amount(orders)
    payments["amount_num"] = pd.to_numeric(payments["amount"], errors="coerce")
    has_status = "payment_status" in payments.columns
    has_product = "product_id" in orders.columns

    # Deduplicate orders view for lookup (aggregate if duplicates exist)
    order_lookup = (
        orders.groupby("order_id", dropna=False)
        .agg(
            expected_amount=("expected_amount", "first"),
            product_id=("product_id", "first") if has_product else ("order_id", "first"),
            order_row_count=("order_id", "size"),
        )
        .reset_index()
    )
    if not has_product:
        order_lookup["product_id"] = ""

    discrepancy_rows: List[Dict[str, Any]] = []

    # 1. Duplicate payment_id rows (keep='first' marks extra occurrences)
    dup_pay_id_mask = payments["payment_id"].notna() & payments["payment_id"].duplicated(
        keep="first"
    )
    dup_pay_id_df = payments[dup_pay_id_mask]
    for _, row in dup_pay_id_df.iterrows():
        amt = float(row["amount_num"]) if pd.notna(row["amount_num"]) else 0.0
        discrepancy_rows.append(
            {
                "order_id": str(row["order_id"]) if pd.notna(row["order_id"]) else "",
                "payment_id": str(row["payment_id"]),
                "discrepancy_type": "DUPLICATE_PAYMENT_ID",
                "expected_amount": 0.0,
                "actual_payment_amount": round(amt, 2),
                "amount_difference": round(-amt, 2),
                "payment_status": str(row["payment_status"]) if has_status and pd.notna(row["payment_status"]) else "",
                "product_id": "",
                "notes": f"Duplicate payment_id '{row['payment_id']}' detected.",
            }
        )

    # 2. Duplicate order_id references in payments (multiple payments for one order)
    dup_order_pay_mask = (
        payments["order_id"].notna()
        & payments["order_id"].duplicated(keep="first")
        & ~dup_pay_id_mask
    )
    dup_order_pay_df = payments[dup_order_pay_mask]
    order_expected_map = order_lookup.set_index("order_id")["expected_amount"].to_dict()
    order_product_map = order_lookup.set_index("order_id")["product_id"].to_dict()
    for _, row in dup_order_pay_df.iterrows():
        oid = row["order_id"]
        amt = float(row["amount_num"]) if pd.notna(row["amount_num"]) else 0.0
        exp_amt = float(order_expected_map.get(oid, 0.0))
        discrepancy_rows.append(
            {
                "order_id": str(oid),
                "payment_id": str(row["payment_id"]) if pd.notna(row["payment_id"]) else "",
                "discrepancy_type": "DUPLICATE_ORDER_PAYMENT",
                "expected_amount": round(exp_amt, 2),
                "actual_payment_amount": round(amt, 2),
                "amount_difference": round(-amt, 2),
                "payment_status": str(row["payment_status"]) if has_status and pd.notna(row["payment_status"]) else "",
                "product_id": str(order_product_map.get(oid, "")),
                "notes": f"Multiple payment records reference order_id '{oid}'.",
            }
        )

    # 3. Missing payment references (orders with no payment row)
    payment_order_ids = set(payments["order_id"].dropna().tolist())
    missing_orders_df = order_lookup[~order_lookup["order_id"].isin(payment_order_ids)]
    for _, row in missing_orders_df.iterrows():
        exp_amt = float(row["expected_amount"]) if pd.notna(row["expected_amount"]) else 0.0
        discrepancy_rows.append(
            {
                "order_id": str(row["order_id"]) if pd.notna(row["order_id"]) else "",
                "payment_id": "",
                "discrepancy_type": "MISSING_PAYMENT_REFERENCE",
                "expected_amount": round(exp_amt, 2),
                "actual_payment_amount": 0.0,
                "amount_difference": round(exp_amt, 2),
                "payment_status": "MISSING",
                "product_id": str(row["product_id"]) if pd.notna(row["product_id"]) else "",
                "notes": f"No payment record found for order '{row['order_id']}'.",
            }
        )

    # 4. Orphan payments (payments referencing non-existent order_id)
    valid_order_ids = set(order_lookup["order_id"].dropna().tolist())
    orphan_payments_df = payments[
        payments["order_id"].isna() | ~payments["order_id"].isin(valid_order_ids)
    ]
    for _, row in orphan_payments_df.iterrows():
        amt = float(row["amount_num"]) if pd.notna(row["amount_num"]) else 0.0
        discrepancy_rows.append(
            {
                "order_id": str(row["order_id"]) if pd.notna(row["order_id"]) else "",
                "payment_id": str(row["payment_id"]) if pd.notna(row["payment_id"]) else "",
                "discrepancy_type": "ORPHAN_PAYMENT",
                "expected_amount": 0.0,
                "actual_payment_amount": round(amt, 2),
                "amount_difference": round(-amt, 2),
                "payment_status": str(row["payment_status"]) if has_status and pd.notna(row["payment_status"]) else "",
                "product_id": "",
                "notes": f"Payment '{row['payment_id']}' references unknown order_id '{row['order_id']}'.",
            }
        )

    # 5. Amount mismatches on matched order/payment records (comparing first payment per order)
    unique_payments = payments.drop_duplicates(subset=["order_id"], keep="first")
    matched = order_lookup.merge(
        unique_payments,
        on="order_id",
        how="inner",
        suffixes=("_ord", "_pay"),
    )
    matched["amount_diff"] = (
        matched["expected_amount"] - matched["amount_num"].fillna(0.0)
    ).round(2)
    mismatches_df = matched[matched["amount_diff"].abs() > amount_tolerance]
    for _, row in mismatches_df.iterrows():
        exp_amt = float(row["expected_amount"]) if pd.notna(row["expected_amount"]) else 0.0
        act_amt = float(row["amount_num"]) if pd.notna(row["amount_num"]) else 0.0
        diff = float(row["amount_diff"])
        discrepancy_rows.append(
            {
                "order_id": str(row["order_id"]),
                "payment_id": str(row["payment_id"]) if pd.notna(row["payment_id"]) else "",
                "discrepancy_type": "AMOUNT_MISMATCH",
                "expected_amount": round(exp_amt, 2),
                "actual_payment_amount": round(act_amt, 2),
                "amount_difference": round(diff, 2),
                "payment_status": str(row["payment_status"]) if has_status and pd.notna(row["payment_status"]) else "",
                "product_id": str(row["product_id"]) if pd.notna(row["product_id"]) else "",
                "notes": (
                    f"Order expected {exp_amt:.2f} but payment recorded {act_amt:.2f} "
                    f"(diff={diff:.2f})."
                ),
            }
        )

    details_df = pd.DataFrame(discrepancy_rows, columns=RECONCILIATION_COLUMNS)

    # Aggregate financial summary
    total_expected = float(order_lookup["expected_amount"].sum())
    total_recorded_payments = float(payments["amount_num"].fillna(0.0).sum())
    gross_diff = round(total_expected - total_recorded_payments, 2)
    missing_payment_amount = round(float(missing_orders_df["expected_amount"].sum()), 2)
    orphan_payment_amount = round(float(orphan_payments_df["amount_num"].fillna(0.0).sum()), 2)
    dup_payment_amount = round(
        float(dup_pay_id_df["amount_num"].fillna(0.0).sum())
        + float(dup_order_pay_df["amount_num"].fillna(0.0).sum()),
        2,
    )
    matched_amount_diff = round(float(mismatches_df["amount_diff"].sum()), 2)

    status_breakdown: Dict[str, Dict[str, Any]] = {}
    successful_amount = 0.0
    failed_amount = 0.0
    pending_amount = 0.0
    if has_status:
        grouped = (
            payments.assign(
                status_norm=payments["payment_status"].fillna("UNKNOWN").astype(str).str.upper()
            )
            .groupby("status_norm")
            .agg(count=("payment_id", "size"), amount=("amount_num", "sum"))
        )
        for status_key, srow in grouped.iterrows():
            amt = round(float(srow["amount"]), 2)
            status_breakdown[str(status_key)] = {
                "count": int(srow["count"]),
                "amount": amt,
            }
        successful_amount = status_breakdown.get("SUCCESS", {}).get("amount", 0.0)
        failed_amount = status_breakdown.get("FAILED", {}).get("amount", 0.0)
        pending_amount = status_breakdown.get("PENDING", {}).get("amount", 0.0)

    total_orders = int(len(order_lookup))
    missing_count = int(len(missing_orders_df))
    dup_pay_id_count = int(len(dup_pay_id_df))
    dup_order_pay_count = int(len(dup_order_pay_df))
    duplicate_payment_count = dup_pay_id_count + dup_order_pay_count
    orphan_count = int(len(orphan_payments_df))
    mismatch_count = int(len(mismatches_df))

    missing_products = (
        sorted(set(missing_orders_df["product_id"].dropna().astype(str).tolist()))
        if has_product and not missing_orders_df.empty
        else []
    )
    mismatch_products = (
        sorted(set(mismatches_df["product_id"].dropna().astype(str).tolist()))
        if has_product and not mismatches_df.empty
        else []
    )
    affected_products = sorted(set(missing_products + mismatch_products))

    summary: Dict[str, Any] = {
        "total_unique_orders": total_orders,
        "total_payment_rows": int(len(payments)),
        "matched_order_count": int(len(matched)),
        "missing_payment_count": missing_count,
        "missing_payment_ratio_pct": round(
            (missing_count / total_orders * 100.0) if total_orders else 0.0, 2
        ),
        "orphan_payment_count": orphan_count,
        "duplicate_payment_id_count": dup_pay_id_count,
        "duplicate_order_payment_count": dup_order_pay_count,
        "duplicate_payment_count": duplicate_payment_count,
        "amount_mismatch_count": mismatch_count,
        "total_expected_order_amount": round(total_expected, 2),
        "total_recorded_payment_amount": round(total_recorded_payments, 2),
        "total_successful_payment_amount": round(successful_amount, 2),
        "total_failed_payment_amount": round(failed_amount, 2),
        "total_pending_payment_amount": round(pending_amount, 2),
        "gross_amount_difference": gross_diff,
        "expected_vs_successful_difference": round(total_expected - successful_amount, 2),
        "missing_payment_amount": missing_payment_amount,
        "orphan_payment_amount": orphan_payment_amount,
        "duplicate_payment_amount": dup_payment_amount,
        "matched_amount_difference": matched_amount_diff,
        "payment_status_breakdown": status_breakdown,
        "sample_missing_order_ids": sorted(
            missing_orders_df["order_id"].dropna().astype(str).tolist()
        )[:15],
        "sample_orphan_payment_ids": sorted(
            orphan_payments_df["payment_id"].dropna().astype(str).tolist()
        )[:15],
        "sample_duplicate_payment_ids": sorted(
            set(
                dup_pay_id_df["payment_id"].dropna().astype(str).tolist()
                + dup_order_pay_df["payment_id"].dropna().astype(str).tolist()
            )
        )[:15],
        "sample_mismatch_order_ids": sorted(
            mismatches_df["order_id"].dropna().astype(str).tolist()
        )[:15],
        "affected_products": affected_products,
        "affected_product_count": len(affected_products),
        "amount_tolerance": amount_tolerance,
        "total_discrepancy_rows": int(len(details_df)),
    }

    return summary, details_df
