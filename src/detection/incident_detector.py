"""Deterministic incident detection engine for Member 2 (Reliability Engineer).

Implements all six incidents using Member 1's actual raw datasets and configs:
- INC-01: Partial Pipeline Load
- INC-02: Duplicate Batch
- INC-03: Payment Reconciliation
- INC-04: Schema Drift
- INC-05: Late-Arriving Data
- INC-06: Data Quality Breach
"""

from __future__ import annotations

import difflib
import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

import pandas as pd

from src.detection.business_impact import (
    DASHBOARD_METRICS_BY_INCIDENT,
    calculate_business_impact,
)
from src.detection.reconciliation import reconcile_orders_and_payments
from src.detection.severity_engine import assign_severity

DEFAULT_PATHS: Dict[str, str] = {
    "pipeline_runs": "data/raw/pipeline_runs.csv",
    "pipeline_tasks": "data/raw/pipeline_tasks.csv",
    "pipeline_logs": "data/raw/pipeline_logs.csv",
    "orders": "data/raw/orders_batch.csv",
    "payments": "data/raw/payments_batch.csv",
    "inventory": "data/raw/inventory_snapshot.csv",
    "data_quality_results": "data/raw/data_quality_results.csv",
    "pipeline_config": "config/pipeline_config.json",
    "schema_contract": "config/schema_contract.json",
}

# Used only when config/pipeline_config.json does not define watermark_date.
# Matches the start of the run month (2026-12) in Member 1's pipeline_runs.csv.
DEFAULT_WATERMARK_DATE = "2026-12-01"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _require_file(path: str, label: str) -> str:
    if not os.path.exists(path):
        raise FileNotFoundError(f"Required {label} file not found: {path}")
    return path


def load_inputs(
    base_dir: str = ".",
    paths_override: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Load Member 1's datasets and configuration files without modifying them."""
    paths = dict(DEFAULT_PATHS)
    if paths_override:
        paths.update(paths_override)

    def resolve(rel_path: str) -> str:
        return rel_path if os.path.isabs(rel_path) else os.path.join(base_dir, rel_path)

    config_path = _require_file(resolve(paths["pipeline_config"]), "pipeline_config")
    schema_path = _require_file(resolve(paths["schema_contract"]), "schema_contract")

    with open(config_path, "r", encoding="utf-8") as fh:
        pipeline_config = json.load(fh)
    with open(schema_path, "r", encoding="utf-8") as fh:
        schema_contract = json.load(fh)

    # Prefer source paths defined in pipeline_config.json when not explicitly overridden
    source_paths = pipeline_config.get("source_paths", {})
    for key in ("orders", "payments", "inventory"):
        if (not paths_override or key not in paths_override) and key in source_paths:
            paths[key] = source_paths[key]

    return {
        "pipeline_runs": pd.read_csv(
            _require_file(resolve(paths["pipeline_runs"]), "pipeline_runs")
        ),
        "pipeline_tasks": pd.read_csv(
            _require_file(resolve(paths["pipeline_tasks"]), "pipeline_tasks")
        ),
        "pipeline_logs": pd.read_csv(
            _require_file(resolve(paths["pipeline_logs"]), "pipeline_logs")
        ),
        "orders": pd.read_csv(_require_file(resolve(paths["orders"]), "orders")),
        "payments": pd.read_csv(_require_file(resolve(paths["payments"]), "payments")),
        "inventory": pd.read_csv(_require_file(resolve(paths["inventory"]), "inventory")),
        "data_quality_results": pd.read_csv(
            _require_file(resolve(paths["data_quality_results"]), "data_quality_results")
        ),
        "pipeline_config": pipeline_config,
        "schema_contract": schema_contract,
        "resolved_paths": {k: resolve(v) for k, v in paths.items()},
    }


def _build_incident(
    incident_id: str,
    incident_name: str,
    triggered: bool,
    severity_result: Dict[str, Any],
    triggered_rule: str,
    evidence: Dict[str, Any],
    affected_records: int,
    business_impact: str,
    recommended_next_checks: List[str],
) -> Dict[str, Any]:
    return {
        "incident_id": incident_id,
        "incident_name": incident_name,
        "status": "TRIGGERED" if triggered else "NOT_TRIGGERED",
        "triggered": triggered,
        "severity": severity_result["severity"],
        "severity_reason": severity_result["reason"],
        "severity_rule_matched": severity_result["rule_matched"],
        "triggered_rule": triggered_rule,
        "evidence": evidence,
        "affected_records": int(affected_records),
        "business_impact": business_impact,
        "recommended_next_checks": recommended_next_checks,
        "dashboard_metrics_at_risk": (
            DASHBOARD_METRICS_BY_INCIDENT.get(incident_id, []) if triggered else []
        ),
        "detected_at": _now_iso(),
    }


# ---------------------------------------------------------------------------
# INC-01: Partial Pipeline Load
# ---------------------------------------------------------------------------
def detect_partial_load(
    pipeline_runs: pd.DataFrame,
    pipeline_tasks: Optional[pd.DataFrame] = None,
    pipeline_logs: Optional[pd.DataFrame] = None,
) -> Dict[str, Any]:
    """Compare source_count, processed_count, and loaded_count across pipeline runs."""
    required = {"run_id", "source_count", "processed_count", "loaded_count"}
    missing = required - set(pipeline_runs.columns)
    if missing:
        raise ValueError(f"pipeline_runs missing required columns: {sorted(missing)}")

    incomplete_runs: List[Dict[str, Any]] = []
    total_missing = 0
    total_missing_orders = 0
    affected_source_total = 0
    affected_loaded_total = 0
    has_failed_status = False

    for _, row in pipeline_runs.iterrows():
        source_cnt = int(pd.to_numeric(row["source_count"], errors="coerce") or 0)
        processed_cnt = int(pd.to_numeric(row["processed_count"], errors="coerce") or 0)
        loaded_cnt = int(pd.to_numeric(row["loaded_count"], errors="coerce") or 0)
        rejected_cnt = (
            int(pd.to_numeric(row["rejected_count"], errors="coerce") or 0)
            if "rejected_count" in pipeline_runs.columns
            else 0
        )
        run_status = str(row["status"]).upper() if "status" in pipeline_runs.columns else ""
        pipeline_name = (
            str(row["pipeline_name"]) if "pipeline_name" in pipeline_runs.columns else ""
        )

        unprocessed = max(source_cnt - processed_cnt, 0)
        unloaded = max(processed_cnt - loaded_cnt - rejected_cnt, 0)
        missing_cnt = max(source_cnt - loaded_cnt, 0)

        if missing_cnt > 0 or processed_cnt < source_cnt or loaded_cnt < processed_cnt:
            run_id = str(row["run_id"])
            missing_pct = round((missing_cnt / source_cnt * 100.0) if source_cnt else 0.0, 2)
            total_missing += missing_cnt
            affected_source_total += source_cnt
            affected_loaded_total += loaded_cnt
            if "order" in pipeline_name.lower() or run_id == "RUN001":
                total_missing_orders += missing_cnt
            if run_status == "FAILED":
                has_failed_status = True

            failed_tasks: List[Dict[str, Any]] = []
            if pipeline_tasks is not None and not pipeline_tasks.empty:
                t_rows = pipeline_tasks[pipeline_tasks["run_id"].astype(str) == run_id]
                for _, t in t_rows.iterrows():
                    r_read = int(pd.to_numeric(t.get("rows_read", 0), errors="coerce") or 0)
                    r_written = int(pd.to_numeric(t.get("rows_written", 0), errors="coerce") or 0)
                    t_status = str(t.get("task_status", "")).upper()
                    if t_status == "FAILED" or r_written < r_read:
                        failed_tasks.append(
                            {
                                "task_id": str(t.get("task_id", "")),
                                "task_name": str(t.get("task_name", "")),
                                "task_status": t_status,
                                "rows_read": r_read,
                                "rows_written": r_written,
                                "duration_seconds": int(
                                    pd.to_numeric(t.get("duration_seconds", 0), errors="coerce") or 0
                                ),
                            }
                        )

            error_logs: List[Dict[str, Any]] = []
            if pipeline_logs is not None and not pipeline_logs.empty:
                l_rows = pipeline_logs[
                    (pipeline_logs["run_id"].astype(str) == run_id)
                    & (pipeline_logs["severity"].astype(str).str.upper().isin(["ERROR", "CRITICAL", "WARN", "WARNING"]))
                ]
                for _, lg in l_rows.iterrows():
                    error_logs.append(
                        {
                            "timestamp": str(lg.get("timestamp", "")),
                            "stage": str(lg.get("stage", "")),
                            "severity": str(lg.get("severity", "")),
                            "error_code": "" if pd.isna(lg.get("error_code")) else str(lg.get("error_code")),
                            "message": str(lg.get("message", "")),
                        }
                    )

            incomplete_runs.append(
                {
                    "run_id": run_id,
                    "pipeline_name": pipeline_name,
                    "status": run_status,
                    "source_count": source_cnt,
                    "processed_count": processed_cnt,
                    "rejected_count": rejected_cnt,
                    "loaded_count": loaded_cnt,
                    "unprocessed_count": unprocessed,
                    "unloaded_count": unloaded,
                    "missing_records": missing_cnt,
                    "missing_ratio_pct": missing_pct,
                    "failed_tasks": failed_tasks,
                    "error_logs": error_logs,
                }
            )

    overall_source = (
        affected_source_total
        if affected_source_total > 0
        else int(pd.to_numeric(pipeline_runs["source_count"], errors="coerce").fillna(0).sum())
    )
    overall_loaded = (
        affected_loaded_total
        if affected_source_total > 0
        else int(pd.to_numeric(pipeline_runs["loaded_count"], errors="coerce").fillna(0).sum())
    )
    missing_ratio_pct = round(
        (total_missing / overall_source * 100.0) if overall_source else 0.0, 2
    )
    triggered = total_missing > 0 or len(incomplete_runs) > 0

    sev = assign_severity(
        "INC-01",
        {
            "missing_records": total_missing,
            "missing_ratio_pct": missing_ratio_pct,
            "source_count": overall_source,
            "loaded_count": overall_loaded,
            "has_failed_status": has_failed_status,
        },
    )

    evidence = {
        "runs_inspected": int(len(pipeline_runs)),
        "incomplete_run_count": len(incomplete_runs),
        "incomplete_runs": incomplete_runs,
        "source_count": overall_source,
        "loaded_count": overall_loaded,
        "missing_records": total_missing,
        "missing_order_records": total_missing_orders if total_missing_orders > 0 else (total_missing if triggered else 0),
        "missing_ratio_pct": missing_ratio_pct,
        "has_failed_status": has_failed_status,
    }

    impact_msg = (
        f"{total_missing} record(s) ({missing_ratio_pct:.2f}%) failed to load across "
        f"{len(incomplete_runs)} incomplete pipeline run(s), creating downstream reporting gaps."
        if triggered
        else "No missing records detected; all pipeline runs loaded completely."
    )

    return _build_incident(
        incident_id="INC-01",
        incident_name="Partial Pipeline Load",
        triggered=triggered,
        severity_result=sev,
        triggered_rule="source_count != loaded_count OR processed_count != loaded_count OR source_count != processed_count",
        evidence=evidence,
        affected_records=total_missing,
        business_impact=impact_msg,
        recommended_next_checks=[
            "Inspect failed Load task timeout logs and database connection health.",
            "Verify target table high-watermark/commit checkpoint before replay.",
            "Replay unloaded slice to a temporary target table (allowed recovery operation).",
        ],
    )


# ---------------------------------------------------------------------------
# INC-02: Duplicate Batch
# ---------------------------------------------------------------------------
def detect_duplicate_batch(
    orders_df: pd.DataFrame,
    pipeline_logs: Optional[pd.DataFrame] = None,
) -> Dict[str, Any]:
    """Detect duplicate order IDs and duplicate composite business keys."""
    if "order_id" not in orders_df.columns:
        raise ValueError("orders_df missing required column: 'order_id'")

    total_rows = int(len(orders_df))
    dup_id_mask = orders_df["order_id"].notna() & orders_df["order_id"].duplicated(keep="first")
    dup_order_ids = sorted(
        set(orders_df.loc[dup_id_mask, "order_id"].astype(str).tolist())
    )
    dup_id_count = int(dup_id_mask.sum())

    # Business key check (excluding order_id)
    business_key_cols = [
        c
        for c in ("customer_id", "product_id", "order_date", "quantity", "unit_price", "discount")
        if c in orders_df.columns
    ]
    dup_bk_count = 0
    sample_dup_keys: List[Dict[str, Any]] = []
    affected_products: Set[str] = set()
    if business_key_cols:
        dup_bk_mask = orders_df.duplicated(subset=business_key_cols, keep="first")
        dup_bk_count = int(dup_bk_mask.sum())
        if dup_bk_count > 0:
            for _, row in orders_df.loc[dup_bk_mask].head(10).iterrows():
                sample_dup_keys.append({c: str(row[c]) for c in business_key_cols})
            if "product_id" in orders_df.columns:
                affected_products.update(
                    orders_df.loc[dup_bk_mask, "product_id"].dropna().astype(str).tolist()
                )

    if dup_id_count > 0 and "product_id" in orders_df.columns:
        affected_products.update(
            orders_df.loc[dup_id_mask, "product_id"].dropna().astype(str).tolist()
        )

    effective_dup_count = max(dup_id_count, dup_bk_count)
    dup_ratio_pct = round(
        (effective_dup_count / total_rows * 100.0) if total_rows else 0.0, 2
    )
    triggered = effective_dup_count > 0

    retry_log_mentions = 0
    if pipeline_logs is not None and not pipeline_logs.empty and "message" in pipeline_logs.columns:
        retry_log_mentions = int(
            pipeline_logs["message"]
            .astype(str)
            .str.contains("retry|duplicate", case=False, regex=True)
            .sum()
        )

    sev = assign_severity(
        "INC-02",
        {
            "duplicate_order_id_count": dup_id_count,
            "duplicate_business_key_count": dup_bk_count,
            "duplicate_ratio_pct": dup_ratio_pct,
        },
    )

    evidence = {
        "total_order_rows": total_rows,
        "unique_order_id_count": int(orders_df["order_id"].nunique(dropna=True)),
        "duplicate_order_id_count": dup_id_count,
        "duplicate_business_key_count": dup_bk_count,
        "business_key_columns": business_key_cols,
        "duplicate_ratio_pct": dup_ratio_pct,
        "sample_duplicate_order_ids": dup_order_ids[:15],
        "sample_duplicate_business_keys": sample_dup_keys,
        "retry_or_duplicate_log_mentions": retry_log_mentions,
        "affected_products": sorted(affected_products),
    }

    impact_msg = (
        f"{effective_dup_count} duplicate record(s) ({dup_ratio_pct:.2f}%) risk double-counting "
        "order counts and revenue metrics."
        if triggered
        else "No duplicate order IDs or duplicate business keys detected in orders batch."
    )

    return _build_incident(
        incident_id="INC-02",
        incident_name="Duplicate Batch",
        triggered=triggered,
        severity_result=sev,
        triggered_rule="duplicate(order_id) > 0 OR duplicate(business_key) > 0",
        evidence=evidence,
        affected_records=effective_dup_count,
        business_impact=impact_msg,
        recommended_next_checks=[
            "Check batch retry history and ingestion idempotency keys.",
            "Run deduplicate_staging on orders_staging before promoting to curated tables.",
            "Confirm unique primary-key constraint enforcement on order_id.",
        ],
    )


# ---------------------------------------------------------------------------
# INC-03: Payment Reconciliation
# ---------------------------------------------------------------------------
def detect_payment_reconciliation(
    orders_df: pd.DataFrame,
    payments_df: pd.DataFrame,
    amount_tolerance: float = 0.01,
) -> Tuple[Dict[str, Any], pd.DataFrame]:
    """Detect missing payment refs, duplicate payments, orphan payments, and amount mismatches."""
    summary, details_df = reconcile_orders_and_payments(
        orders_df=orders_df,
        payments_df=payments_df,
        amount_tolerance=amount_tolerance,
    )

    triggered = (
        summary["missing_payment_count"] > 0
        or summary["orphan_payment_count"] > 0
        or summary["duplicate_payment_count"] > 0
        or summary["amount_mismatch_count"] > 0
    )

    sev = assign_severity(
        "INC-03",
        {
            "missing_payment_count": summary["missing_payment_count"],
            "missing_payment_ratio_pct": summary["missing_payment_ratio_pct"],
            "orphan_payment_count": summary["orphan_payment_count"],
            "duplicate_payment_count": summary["duplicate_payment_count"],
            "amount_mismatch_count": summary["amount_mismatch_count"],
            "gross_amount_difference": summary["gross_amount_difference"],
        },
    )

    affected_records = int(summary["total_discrepancy_rows"])
    impact_msg = (
        f"{summary['missing_payment_count']} orders missing payment references, "
        f"{summary['duplicate_payment_count']} duplicate payments, "
        f"{summary['amount_mismatch_count']} amount mismatches; "
        f"gross order-vs-payment difference is {summary['gross_amount_difference']:.2f}."
        if triggered
        else "Orders and payments reconcile within tolerance with zero discrepancies."
    )

    incident = _build_incident(
        incident_id="INC-03",
        incident_name="Payment Reconciliation",
        triggered=triggered,
        severity_result=sev,
        triggered_rule=(
            "missing_payment_count > 0 OR duplicate_payment_count > 0 "
            "OR orphan_payment_count > 0 OR amount_mismatch_count > 0"
        ),
        evidence=summary,
        affected_records=affected_records,
        business_impact=impact_msg,
        recommended_next_checks=[
            "Confirm whether missing payment references are delayed upstream captures or dropped loads.",
            "Investigate FAILED and PENDING payment records separately from missing payment refs.",
            "Review any duplicate payment_id or amount mismatch rows in reports/reconciliation_report.csv.",
        ],
    )
    return incident, details_df


# ---------------------------------------------------------------------------
# INC-04: Schema Drift
# ---------------------------------------------------------------------------
def _infer_series_type(series: pd.Series) -> str:
    """Infer contract-style logical type compatible with Pandas 2.x and 3.x."""
    non_null = series.dropna()
    if non_null.empty:
        return "empty"

    if pd.api.types.is_bool_dtype(series.dtype):
        return "boolean"
    if pd.api.types.is_integer_dtype(series.dtype):
        return "integer"
    if pd.api.types.is_float_dtype(series.dtype):
        return "float"
    if pd.api.types.is_datetime64_any_dtype(series.dtype):
        return "datetime"

    # String/object dtype: inspect sample values for date/datetime/numeric strings
    if pd.api.types.is_string_dtype(series.dtype) or pd.api.types.is_object_dtype(series.dtype):
        as_str = non_null.astype(str).str.strip()
        if as_str.empty:
            return "string"
        # Exact ISO date pattern check YYYY-MM-DD
        if as_str.str.match(r"^\d{4}-\d{2}-\d{2}$").all():
            parsed = pd.to_datetime(as_str, format="%Y-%m-%d", errors="coerce")
            if parsed.notna().all():
                return "date"
        # Datetime pattern check
        if as_str.str.match(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?").all():
            parsed = pd.to_datetime(as_str, errors="coerce")
            if parsed.notna().all():
                return "datetime"
        return "string"

    return str(series.dtype)


def _is_type_compatible(expected: str, actual: str, series: pd.Series) -> bool:
    exp = expected.lower()
    if actual == "empty":
        return True
    if exp == "string":
        return actual in {"string", "date", "datetime"}
    if exp == "integer":
        return actual == "integer"
    if exp == "float":
        return actual in {"float", "integer"}
    if exp == "date":
        if actual == "date":
            return True
        if actual == "string":
            parsed = pd.to_datetime(series.dropna().astype(str), errors="coerce")
            return bool(parsed.notna().all())
        return actual == "datetime"
    if exp == "datetime":
        if actual in {"datetime", "date"}:
            return True
        if actual == "string":
            parsed = pd.to_datetime(series.dropna().astype(str), errors="coerce")
            return bool(parsed.notna().all())
        return False
    return exp == actual


def _detect_possible_renames(
    removed_cols: List[str],
    added_cols: List[str],
    expected_schema: Dict[str, str],
    df: pd.DataFrame,
    similarity_threshold: float = 0.6,
) -> List[Dict[str, Any]]:
    """Deterministically detect likely renamed columns between removed and added sets."""
    renames: List[Dict[str, Any]] = []
    used_added: Set[str] = set()

    for old_col in removed_cols:
        best_match: Optional[str] = None
        best_score = 0.0
        old_norm = old_col.lower().replace("_", "")
        exp_type = expected_schema.get(old_col, "")

        for new_col in added_cols:
            if new_col in used_added:
                continue
            new_norm = new_col.lower().replace("_", "")
            score = difflib.SequenceMatcher(None, old_norm, new_norm).ratio()
            actual_type = _infer_series_type(df[new_col])
            type_match = _is_type_compatible(exp_type, actual_type, df[new_col])

            if score >= similarity_threshold and score > best_score:
                best_score = score
                best_match = new_col
            elif (
                best_match is None
                and len(removed_cols) == 1
                and len(added_cols) == 1
                and type_match
            ):
                best_score = round(score, 3)
                best_match = new_col

        if best_match is not None:
            used_added.add(best_match)
            reason = (
                f"Name similarity {best_score:.2f} >= {similarity_threshold}"
                if best_score >= similarity_threshold
                else "1-to-1 removed/added column pair with compatible data type"
            )
            renames.append(
                {
                    "old_name": old_col,
                    "new_name": best_match,
                    "expected_type": exp_type,
                    "actual_type": _infer_series_type(df[best_match]),
                    "similarity": round(best_score, 3),
                    "reason": reason,
                }
            )
    return renames


def detect_schema_drift(
    datasets: Dict[str, pd.DataFrame],
    schema_contract: Dict[str, Dict[str, str]],
) -> Dict[str, Any]:
    """Compare incoming dataset columns and data types against schema_contract.json."""
    per_dataset: Dict[str, Dict[str, Any]] = {}
    total_added = 0
    total_removed = 0
    total_renamed = 0
    total_type_changed = 0

    for contract_name, expected_schema in schema_contract.items():
        if contract_name not in datasets:
            continue
        df = datasets[contract_name]
        expected_cols = list(expected_schema.keys())
        actual_cols = list(df.columns)

        added = [c for c in actual_cols if c not in expected_schema]
        removed = [c for c in expected_cols if c not in actual_cols]
        renames = _detect_possible_renames(removed, added, expected_schema, df)

        type_changes: List[Dict[str, str]] = []
        for col, exp_type in expected_schema.items():
            if col not in df.columns:
                continue
            actual_type = _infer_series_type(df[col])
            if not _is_type_compatible(exp_type, actual_type, df[col]):
                type_changes.append(
                    {
                        "column": col,
                        "expected_type": exp_type,
                        "actual_type": actual_type,
                        "pandas_dtype": str(df[col].dtype),
                    }
                )

        total_added += len(added)
        total_removed += len(removed)
        total_renamed += len(renames)
        total_type_changed += len(type_changes)

        per_dataset[contract_name] = {
            "expected_columns": expected_cols,
            "actual_columns": actual_cols,
            "added_columns": added,
            "removed_columns": removed,
            "possible_renames": renames,
            "type_changes": type_changes,
            "has_drift": bool(added or removed or renames or type_changes),
        }

    total_changes = total_added + total_removed + total_renamed + total_type_changed
    triggered = total_changes > 0

    sev = assign_severity(
        "INC-04",
        {
            "added_count": total_added,
            "removed_count": total_removed,
            "renamed_count": total_renamed,
            "type_changed_count": total_type_changed,
        },
    )

    evidence = {
        "datasets_checked": sorted(per_dataset.keys()),
        "added_count": total_added,
        "removed_count": total_removed,
        "renamed_count": total_renamed,
        "type_changed_count": total_type_changed,
        "total_schema_changes": total_changes,
        "dataset_details": per_dataset,
    }

    impact_msg = (
        f"Schema drift detected: {total_added} added, {total_removed} removed, "
        f"{total_renamed} possible rename(s), {total_type_changed} type change(s)."
        if triggered
        else "All monitored datasets match schema_contract.json with zero drift."
    )

    return _build_incident(
        incident_id="INC-04",
        incident_name="Schema Drift",
        triggered=triggered,
        severity_result=sev,
        triggered_rule="added_columns > 0 OR removed_columns > 0 OR renamed_columns > 0 OR type_changed_columns > 0",
        evidence=evidence,
        affected_records=total_changes,
        business_impact=impact_msg,
        recommended_next_checks=[
            "Confirm upstream producer schema change logs before updating schema_contract.json.",
            "Quarantine records with breaking column removals or type changes.",
            "Validate downstream staging and BI SQL queries against modified field names.",
        ],
    )


# ---------------------------------------------------------------------------
# INC-05: Late-Arriving Data
# ---------------------------------------------------------------------------
def detect_late_arriving_data(
    orders_df: pd.DataFrame,
    payments_df: Optional[pd.DataFrame] = None,
    inventory_df: Optional[pd.DataFrame] = None,
    watermark_date: Optional[str] = None,
    watermark_source: str = "default_monthly_cutoff",
) -> Dict[str, Any]:
    """Compare event dates against the configured watermark and count late records."""
    effective_watermark = watermark_date or DEFAULT_WATERMARK_DATE
    wm_ts = pd.Timestamp(effective_watermark)

    dataset_breakdown: Dict[str, Dict[str, Any]] = {}
    total_checked = 0
    total_late = 0
    affected_products: Set[str] = set()
    late_order_ids: List[str] = []

    def _check_date_col(
        name: str,
        df: pd.DataFrame,
        col: str,
        id_col: Optional[str] = None,
    ) -> None:
        nonlocal total_checked, total_late
        if col not in df.columns:
            return
        parsed = pd.to_datetime(df[col], errors="coerce")
        valid_mask = parsed.notna()
        late_mask = valid_mask & (parsed < wm_ts)
        checked = int(valid_mask.sum())
        late_cnt = int(late_mask.sum())
        total_checked += checked
        total_late += late_cnt

        min_late_date = (
            parsed.loc[late_mask].min().strftime("%Y-%m-%d") if late_cnt > 0 else None
        )
        max_late_date = (
            parsed.loc[late_mask].max().strftime("%Y-%m-%d") if late_cnt > 0 else None
        )
        sample_ids: List[str] = []
        if late_cnt > 0 and id_col and id_col in df.columns:
            sample_ids = sorted(df.loc[late_mask, id_col].dropna().astype(str).tolist())
            if name == "orders_batch":
                late_order_ids.extend(sample_ids)
        if late_cnt > 0 and "product_id" in df.columns:
            affected_products.update(
                df.loc[late_mask, "product_id"].dropna().astype(str).tolist()
            )

        dataset_breakdown[name] = {
            "date_column": col,
            "checked_records": checked,
            "late_records": late_cnt,
            "late_ratio_pct": round((late_cnt / checked * 100.0) if checked else 0.0, 2),
            "earliest_late_date": min_late_date,
            "latest_late_date": max_late_date,
            "sample_late_ids": sample_ids[:15],
        }

    _check_date_col("orders_batch", orders_df, "order_date", "order_id")
    if payments_df is not None:
        _check_date_col("payments_batch", payments_df, "payment_time", "payment_id")
    if inventory_df is not None:
        _check_date_col("inventory_snapshot", inventory_df, "snapshot_date", "product_id")

    # Compute ratio against orders_batch when present, otherwise total checked
    orders_checked = dataset_breakdown.get("orders_batch", {}).get("checked_records", 0)
    orders_late = dataset_breakdown.get("orders_batch", {}).get("late_records", 0)
    ratio_denominator = orders_checked if orders_checked > 0 else total_checked
    ratio_numerator = orders_late if orders_checked > 0 else total_late
    late_ratio_pct = round(
        (ratio_numerator / ratio_denominator * 100.0) if ratio_denominator else 0.0, 2
    )
    triggered = total_late > 0

    sev = assign_severity(
        "INC-05",
        {
            "late_record_count": total_late,
            "late_ratio_pct": late_ratio_pct,
            "watermark_date": effective_watermark,
        },
    )

    evidence = {
        "watermark_date": effective_watermark,
        "watermark_source": watermark_source,
        "total_checked_records": total_checked,
        "late_record_count": total_late,
        "late_ratio_pct": late_ratio_pct,
        "dataset_breakdown": dataset_breakdown,
        "sample_late_order_ids": late_order_ids[:15],
        "affected_products": sorted(affected_products),
    }

    impact_msg = (
        f"{total_late} record(s) ({late_ratio_pct:.2f}% of orders batch) carry event dates "
        f"prior to watermark {effective_watermark}, impacting period cutoffs and SLA freshness."
        if triggered
        else f"No records arrived earlier than watermark {effective_watermark}."
    )

    return _build_incident(
        incident_id="INC-05",
        incident_name="Late-Arriving Data",
        triggered=triggered,
        severity_result=sev,
        triggered_rule=f"event_date < watermark ({effective_watermark})",
        evidence=evidence,
        affected_records=total_late,
        business_impact=impact_msg,
        recommended_next_checks=[
            "Confirm whether late records belong to a prior closed reporting period.",
            "Trigger incremental backfill/re-aggregation for affected date partitions.",
            "Define an explicit watermark_date in config/pipeline_config.json if policy differs.",
        ],
    )


# ---------------------------------------------------------------------------
# INC-06: Data Quality Breach
# ---------------------------------------------------------------------------
def detect_data_quality_breach(
    orders_df: pd.DataFrame,
    payments_df: pd.DataFrame,
    inventory_df: pd.DataFrame,
    dq_results_df: pd.DataFrame,
    max_failure_pct: float = 5.0,
) -> Dict[str, Any]:
    """Detect invalid dates, missing foreign keys, negative quantities, and DQ rule breaches."""
    raw_checks: List[Dict[str, Any]] = []
    affected_products: Set[str] = set()
    raw_failed_total = 0
    raw_checked_total = 0
    missing_fk_total = 0
    missing_fk_checked = 0

    def _record_raw_check(
        dataset: str,
        rule_name: str,
        checked: int,
        failed: int,
        is_fk: bool = False,
        prods: Optional[Set[str]] = None,
    ) -> None:
        nonlocal raw_failed_total, raw_checked_total, missing_fk_total, missing_fk_checked
        pct = round((failed / checked * 100.0) if checked else 0.0, 2)
        raw_checks.append(
            {
                "dataset": dataset,
                "rule_name": rule_name,
                "checked_count": int(checked),
                "failed_count": int(failed),
                "failure_pct": pct,
                "status": "FAILED" if failed > 0 else "PASSED",
                "source": "raw_dataset_scan",
            }
        )
        raw_checked_total += int(checked)
        raw_failed_total += int(failed)
        if is_fk:
            missing_fk_checked += int(checked)
            missing_fk_total += int(failed)
        if prods:
            affected_products.update(prods)

    # Orders raw checks
    n_orders = len(orders_df)
    if "order_date" in orders_df.columns:
        bad_date_mask = pd.to_datetime(orders_df["order_date"], errors="coerce").isna()
        prods = (
            set(orders_df.loc[bad_date_mask, "product_id"].dropna().astype(str).tolist())
            if "product_id" in orders_df.columns and bad_date_mask.any()
            else set()
        )
        _record_raw_check("orders_batch", "Invalid Order Date", n_orders, int(bad_date_mask.sum()), prods=prods)

    if "quantity" in orders_df.columns:
        qty_num = pd.to_numeric(orders_df["quantity"], errors="coerce")
        neg_qty_mask = qty_num.isna() | (qty_num <= 0)
        prods = (
            set(orders_df.loc[neg_qty_mask, "product_id"].dropna().astype(str).tolist())
            if "product_id" in orders_df.columns and neg_qty_mask.any()
            else set()
        )
        _record_raw_check("orders_batch", "Negative or Non-Positive Quantity", n_orders, int(neg_qty_mask.sum()), prods=prods)

    if "order_id" in orders_df.columns:
        miss_oid = orders_df["order_id"].isna() | (orders_df["order_id"].astype(str).str.strip() == "")
        _record_raw_check("orders_batch", "Missing Order ID", n_orders, int(miss_oid.sum()), is_fk=True)

    if "customer_id" in orders_df.columns:
        miss_cid = orders_df["customer_id"].isna() | (orders_df["customer_id"].astype(str).str.strip() == "")
        _record_raw_check("orders_batch", "Missing Customer Foreign Key", n_orders, int(miss_cid.sum()), is_fk=True)

    if "product_id" in orders_df.columns:
        miss_pid = orders_df["product_id"].isna() | (orders_df["product_id"].astype(str).str.strip() == "")
        _record_raw_check("orders_batch", "Missing Product Foreign Key", n_orders, int(miss_pid.sum()), is_fk=True)
        if "product_id" in inventory_df.columns:
            valid_prods = set(inventory_df["product_id"].dropna().astype(str).tolist())
            orphan_prod_mask = ~miss_pid & ~orders_df["product_id"].astype(str).isin(valid_prods)
            _record_raw_check(
                "orders_batch",
                "Unmatched Product Foreign Key in Inventory",
                n_orders,
                int(orphan_prod_mask.sum()),
                is_fk=True,
                prods=set(orders_df.loc[orphan_prod_mask, "product_id"].dropna().astype(str).tolist()),
            )

    # Payments raw checks
    n_payments = len(payments_df)
    if "payment_time" in payments_df.columns:
        bad_ptime = pd.to_datetime(payments_df["payment_time"], errors="coerce").isna()
        _record_raw_check("payments_batch", "Invalid Payment Timestamp", n_payments, int(bad_ptime.sum()))

    if "amount" in payments_df.columns:
        amt_num = pd.to_numeric(payments_df["amount"], errors="coerce")
        bad_amt = amt_num.isna() | (amt_num <= 0)
        _record_raw_check("payments_batch", "Invalid or Non-Positive Payment Amount", n_payments, int(bad_amt.sum()))

    if "order_id" in payments_df.columns:
        valid_oids = (
            set(orders_df["order_id"].dropna().astype(str).tolist())
            if "order_id" in orders_df.columns
            else set()
        )
        miss_pay_oid = (
            payments_df["order_id"].isna()
            | (payments_df["order_id"].astype(str).str.strip() == "")
            | (~payments_df["order_id"].astype(str).isin(valid_oids))
        )
        _record_raw_check(
            "payments_batch",
            "Missing/Unmatched Payment Order Foreign Key",
            n_payments,
            int(miss_pay_oid.sum()),
            is_fk=True,
        )

    # Inventory raw checks
    n_inv = len(inventory_df)
    if "snapshot_date" in inventory_df.columns:
        bad_sdate = pd.to_datetime(inventory_df["snapshot_date"], errors="coerce").isna()
        _record_raw_check("inventory_snapshot", "Invalid Snapshot Date", n_inv, int(bad_sdate.sum()))

    if "available_quantity" in inventory_df.columns:
        inv_qty = pd.to_numeric(inventory_df["available_quantity"], errors="coerce")
        neg_inv = inv_qty.isna() | (inv_qty < 0)
        prods = (
            set(inventory_df.loc[neg_inv, "product_id"].dropna().astype(str).tolist())
            if "product_id" in inventory_df.columns and neg_inv.any()
            else set()
        )
        _record_raw_check(
            "inventory_snapshot",
            "Negative Available Inventory Quantity",
            n_inv,
            int(neg_inv.sum()),
            prods=prods,
        )

    # Reported DQ results from Member 1's data_quality_results.csv
    reported_checks: List[Dict[str, Any]] = []
    reported_failed_total = 0
    reported_checked_total = 0
    reported_failed_rules = 0

    if dq_results_df is not None and not dq_results_df.empty:
        for _, row in dq_results_df.iterrows():
            checked = int(pd.to_numeric(row.get("checked_count", 0), errors="coerce") or 0)
            failed = int(pd.to_numeric(row.get("failed_count", 0), errors="coerce") or 0)
            status = str(row.get("status", "PASSED")).upper()
            pct = round((failed / checked * 100.0) if checked else 0.0, 2)
            reported_checked_total += checked
            reported_failed_total += failed
            if failed > 0 or status == "FAILED":
                reported_failed_rules += 1
            reported_checks.append(
                {
                    "run_id": str(row.get("run_id", "")),
                    "rule_name": str(row.get("rule_name", "")),
                    "checked_count": checked,
                    "failed_count": failed,
                    "failure_pct": pct,
                    "status": status,
                    "source": "data_quality_results.csv",
                }
            )

    raw_failed_rules = sum(1 for c in raw_checks if c["failed_count"] > 0)
    raw_failure_pct = round(
        (raw_failed_total / raw_checked_total * 100.0) if raw_checked_total else 0.0, 2
    )
    reported_failure_pct = round(
        (reported_failed_total / reported_checked_total * 100.0)
        if reported_checked_total
        else 0.0,
        2,
    )
    missing_fk_ratio_pct = round(
        (missing_fk_total / missing_fk_checked * 100.0) if missing_fk_checked else 0.0, 2
    )

    all_rule_pcts = [c["failure_pct"] for c in raw_checks] + [
        c["failure_pct"] for c in reported_checks
    ]
    max_rule_failure_pct = max(all_rule_pcts) if all_rule_pcts else 0.0

    # Combined total failed checks without losing visibility into either source
    total_failed_records = raw_failed_total + reported_failed_total
    overall_failure_pct = max(raw_failure_pct, reported_failure_pct)
    threshold_breached = (
        overall_failure_pct > max_failure_pct or max_rule_failure_pct > max_failure_pct
    )
    failed_rule_count = raw_failed_rules + reported_failed_rules
    triggered = total_failed_records > 0 or failed_rule_count > 0

    sev = assign_severity(
        "INC-06",
        {
            "threshold_pct": max_failure_pct,
            "overall_failure_pct": overall_failure_pct,
            "max_rule_failure_pct": max_rule_failure_pct,
            "total_failed_records": total_failed_records,
            "missing_fk_ratio_pct": missing_fk_ratio_pct,
            "failed_rule_count": failed_rule_count,
        },
    )

    evidence = {
        "configured_threshold_pct": float(max_failure_pct),
        "threshold_breached": threshold_breached,
        "overall_failure_pct": overall_failure_pct,
        "max_rule_failure_pct": max_rule_failure_pct,
        "raw_checked_total": raw_checked_total,
        "raw_failed_total": raw_failed_total,
        "raw_failure_pct": raw_failure_pct,
        "reported_checked_total": reported_checked_total,
        "reported_failed_total": reported_failed_total,
        "reported_failure_pct": reported_failure_pct,
        "total_failed_records": total_failed_records,
        "missing_fk_total": missing_fk_total,
        "missing_fk_ratio_pct": missing_fk_ratio_pct,
        "failed_rule_count": failed_rule_count,
        "raw_checks": raw_checks,
        "reported_dq_results": reported_checks,
        "affected_products": sorted(affected_products),
    }

    impact_msg = (
        f"{total_failed_records} failed DQ record(s) across {failed_rule_count} failed rule(s) "
        f"(raw={raw_failed_total}, reported_dq_log={reported_failed_total}; "
        f"max_overall_pct={overall_failure_pct:.2f}% vs threshold={max_failure_pct:.2f}%)."
        if triggered
        else "All raw dataset checks and logged DQ rules passed with zero failures."
    )

    return _build_incident(
        incident_id="INC-06",
        incident_name="Data Quality Breach",
        triggered=triggered,
        severity_result=sev,
        triggered_rule=f"failed_dq_records > 0 OR failure_pct > {max_failure_pct:.2f}%",
        evidence=evidence,
        affected_records=total_failed_records,
        business_impact=impact_msg,
        recommended_next_checks=[
            "Cross-check reported FAILED rules in data_quality_results.csv against raw source rows.",
            "Run quarantine_invalid_records on negative quantities, invalid dates, and broken FKs.",
            "Escalate if any rule failure percentage exceeds maximum_data_quality_failure_percentage.",
        ],
    )


# ---------------------------------------------------------------------------
# Full Pipeline Runner
# ---------------------------------------------------------------------------
def run_all_detections(
    base_dir: str = ".",
    paths_override: Optional[Dict[str, str]] = None,
    watermark_date: Optional[str] = None,
    amount_tolerance: float = 0.01,
) -> Dict[str, Any]:
    """Run all six incident detections, reconciliation, and business impact calculations."""
    inputs = load_inputs(base_dir=base_dir, paths_override=paths_override)
    config = inputs["pipeline_config"]
    schema_contract = inputs["schema_contract"]

    max_dq_pct = float(
        config.get("expected_thresholds", {}).get(
            "maximum_data_quality_failure_percentage", 5.0
        )
    )

    # Resolve watermark precedence: explicit arg > config > documented default
    if watermark_date is not None:
        wm_date = watermark_date
        wm_source = "runtime_argument"
    elif "watermark_date" in config:
        wm_date = str(config["watermark_date"])
        wm_source = "pipeline_config.json"
    else:
        wm_date = DEFAULT_WATERMARK_DATE
        wm_source = "default_monthly_cutoff (watermark_date not set in pipeline_config.json)"

    orders_df = inputs["orders"]
    payments_df = inputs["payments"]
    inventory_df = inputs["inventory"]
    runs_df = inputs["pipeline_runs"]
    tasks_df = inputs["pipeline_tasks"]
    logs_df = inputs["pipeline_logs"]
    dq_df = inputs["data_quality_results"]

    inc01 = detect_partial_load(runs_df, tasks_df, logs_df)
    inc02 = detect_duplicate_batch(orders_df, logs_df)
    inc03, reconciliation_df = detect_payment_reconciliation(
        orders_df, payments_df, amount_tolerance=amount_tolerance
    )
    inc04 = detect_schema_drift(
        {
            "orders_batch": orders_df,
            "payments_batch": payments_df,
            "inventory_snapshot": inventory_df,
        },
        schema_contract,
    )
    inc05 = detect_late_arriving_data(
        orders_df=orders_df,
        payments_df=payments_df,
        inventory_df=inventory_df,
        watermark_date=wm_date,
        watermark_source=wm_source,
    )
    inc06 = detect_data_quality_breach(
        orders_df=orders_df,
        payments_df=payments_df,
        inventory_df=inventory_df,
        dq_results_df=dq_df,
        max_failure_pct=max_dq_pct,
    )

    incidents = [inc01, inc02, inc03, inc04, inc05, inc06]
    business_impact = calculate_business_impact(
        orders_df=orders_df,
        payments_df=payments_df,
        inventory_df=inventory_df,
        incidents=incidents,
    )

    severity_counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    for inc in incidents:
        sev_label = inc["severity"]
        severity_counts[sev_label] = severity_counts.get(sev_label, 0) + 1

    triggered_incidents = [inc["incident_id"] for inc in incidents if inc["triggered"]]

    return {
        "schema_version": "1.0",
        "generated_by": "Member 2 - Reliability Engineer",
        "consumer": "Member 3 - AI Diagnosis Engine",
        "generated_at": _now_iso(),
        "input_paths": inputs["resolved_paths"],
        "allowed_recovery_operations": config.get("allowed_recovery_operations", []),
        "summary": {
            "total_incidents_evaluated": len(incidents),
            "triggered_incident_count": len(triggered_incidents),
            "triggered_incident_ids": triggered_incidents,
            "severity_counts": severity_counts,
            "watermark_date": wm_date,
            "dq_threshold_pct": max_dq_pct,
        },
        "incidents": incidents,
        "reconciliation_summary": inc03["evidence"],
        "business_impact_summary": business_impact,
        "reconciliation_dataframe": reconciliation_df,
    }
