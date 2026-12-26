"""Automated tests for Member 2 – Reliability Engineer detection & reporting modules.

Covers:
- All six incident rules (INC-01 through INC-06) on Member 1's actual datasets
- Injected edge cases: missing files, invalid values, duplicates, schema drift
  (added, removed, renamed, type-changed), late records, reconciliation mismatches
  (missing ref, orphan payment, duplicate payment_id, duplicate order payment,
  amount mismatch)
- Deterministic severity classification (Critical, High, Medium, Low)
- Business impact calculations and report generation
- Member 3 JSON handover interface
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest

import pandas as pd

from src.detection.business_impact import calculate_business_impact
from src.detection.incident_detector import (
    detect_data_quality_breach,
    detect_duplicate_batch,
    detect_late_arriving_data,
    detect_partial_load,
    detect_payment_reconciliation,
    detect_schema_drift,
    load_inputs,
    run_all_detections,
)
from src.detection.metrics_generator import (
    generate_reports,
    get_member3_payload,
    load_incident_results,
)
from src.detection.reconciliation import reconcile_orders_and_payments
from src.detection.severity_engine import SEVERITY_LEVELS, assign_severity


REQUIRED_INCIDENT_FIELDS = {
    "incident_id",
    "incident_name",
    "severity",
    "triggered_rule",
    "evidence",
    "affected_records",
    "business_impact",
    "recommended_next_checks",
}


class TestActualMember1Datasets(unittest.TestCase):
    """Verify detections strictly against Member 1's real raw CSVs and configs."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.results = run_all_detections(base_dir=".")
        cls.by_id = {inc["incident_id"]: inc for inc in cls.results["incidents"]}

    def test_all_six_incidents_present_with_required_schema(self) -> None:
        self.assertEqual(
            sorted(self.by_id.keys()),
            ["INC-01", "INC-02", "INC-03", "INC-04", "INC-05", "INC-06"],
        )
        for inc in self.results["incidents"]:
            self.assertTrue(REQUIRED_INCIDENT_FIELDS.issubset(inc.keys()))
            self.assertIn(inc["severity"], SEVERITY_LEVELS)
            self.assertIsInstance(inc["evidence"], dict)
            self.assertIsInstance(inc["recommended_next_checks"], list)
            self.assertGreater(len(inc["severity_reason"]), 0)

    def test_inc01_partial_load_on_actual_data(self) -> None:
        inc = self.by_id["INC-01"]
        self.assertTrue(inc["triggered"])
        self.assertEqual(inc["severity"], "Critical")
        self.assertEqual(inc["affected_records"], 180)
        self.assertEqual(inc["evidence"]["source_count"], 500)
        self.assertEqual(inc["evidence"]["loaded_count"], 320)
        self.assertEqual(inc["evidence"]["incomplete_runs"][0]["run_id"], "RUN001")

    def test_inc02_duplicate_batch_clean_on_actual_data(self) -> None:
        inc = self.by_id["INC-02"]
        self.assertFalse(inc["triggered"])
        self.assertEqual(inc["severity"], "Low")
        self.assertEqual(inc["affected_records"], 0)
        self.assertEqual(inc["evidence"]["duplicate_order_id_count"], 0)

    def test_inc03_payment_reconciliation_on_actual_data(self) -> None:
        inc = self.by_id["INC-03"]
        self.assertTrue(inc["triggered"])
        self.assertEqual(inc["severity"], "Critical")
        self.assertEqual(inc["evidence"]["missing_payment_count"], 150)
        self.assertEqual(inc["evidence"]["orphan_payment_count"], 0)
        self.assertEqual(inc["evidence"]["duplicate_payment_count"], 0)
        self.assertEqual(inc["evidence"]["amount_mismatch_count"], 0)
        self.assertAlmostEqual(
            inc["evidence"]["gross_amount_difference"], 2051171.43, places=2
        )
        self.assertAlmostEqual(
            inc["evidence"]["gross_amount_difference"],
            inc["evidence"]["total_expected_order_amount"]
            - inc["evidence"]["total_recorded_payment_amount"],
            places=2,
        )

    def test_inc04_schema_drift_clean_on_actual_data(self) -> None:
        inc = self.by_id["INC-04"]
        self.assertFalse(inc["triggered"])
        self.assertEqual(inc["severity"], "Low")
        self.assertEqual(inc["evidence"]["total_schema_changes"], 0)

    def test_inc05_late_arriving_data_on_actual_data(self) -> None:
        inc = self.by_id["INC-05"]
        self.assertTrue(inc["triggered"])
        self.assertEqual(inc["severity"], "High")
        self.assertEqual(inc["affected_records"], 89)
        self.assertEqual(inc["evidence"]["watermark_date"], "2026-12-01")

    def test_inc06_data_quality_on_actual_data(self) -> None:
        inc = self.by_id["INC-06"]
        self.assertTrue(inc["triggered"])
        self.assertEqual(inc["severity"], "Medium")
        self.assertEqual(inc["evidence"]["reported_failed_total"], 16)
        self.assertEqual(inc["evidence"]["raw_failed_total"], 0)
        self.assertFalse(inc["evidence"]["threshold_breached"])

    def test_business_impact_summary_numbers(self) -> None:
        bi = self.results["business_impact_summary"]
        self.assertEqual(bi["missing_order_count"], 180)
        self.assertEqual(bi["duplicate_order_count"], 0)
        self.assertAlmostEqual(bi["payment_amount_difference"], 2051171.43, places=2)
        self.assertEqual(bi["delayed_records"], 89)
        self.assertEqual(bi["dq_failed_records"], 16)
        self.assertGreater(bi["affected_product_count"], 0)
        self.assertGreater(len(bi["dashboard_metrics_at_risk"]), 0)


class TestSyntheticAndEdgeScenarios(unittest.TestCase):
    """Test injected incidents, edge cases, invalid values, and missing files."""

    def test_missing_file_raises_file_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                load_inputs(base_dir=tmp)

    def test_inc01_complete_load_and_missing_column(self) -> None:
        runs_ok = pd.DataFrame(
            [
                {
                    "run_id": "R1",
                    "pipeline_name": "Orders Pipeline",
                    "status": "SUCCESS",
                    "source_count": 100,
                    "processed_count": 100,
                    "rejected_count": 0,
                    "loaded_count": 100,
                }
            ]
        )
        inc = detect_partial_load(runs_ok)
        self.assertFalse(inc["triggered"])
        self.assertEqual(inc["severity"], "Low")
        self.assertEqual(inc["affected_records"], 0)

        with self.assertRaises(ValueError):
            detect_partial_load(pd.DataFrame([{"run_id": "R1"}]))

    def test_inc02_duplicate_ids_and_business_keys(self) -> None:
        orders = pd.DataFrame(
            [
                {
                    "order_id": "ORD1",
                    "customer_id": "C1",
                    "product_id": "P1",
                    "order_date": "2026-12-10",
                    "quantity": 2,
                    "unit_price": 100,
                    "discount": 0,
                },
                {
                    "order_id": "ORD1",
                    "customer_id": "C1",
                    "product_id": "P1",
                    "order_date": "2026-12-10",
                    "quantity": 2,
                    "unit_price": 100,
                    "discount": 0,
                },
                {
                    "order_id": "ORD2",
                    "customer_id": "C1",
                    "product_id": "P1",
                    "order_date": "2026-12-10",
                    "quantity": 2,
                    "unit_price": 100,
                    "discount": 0,
                },
            ]
        )
        inc = detect_duplicate_batch(orders)
        self.assertTrue(inc["triggered"])
        self.assertEqual(inc["evidence"]["duplicate_order_id_count"], 1)
        self.assertEqual(inc["evidence"]["duplicate_business_key_count"], 2)
        self.assertEqual(inc["severity"], "Critical")  # 2/3 = 66.67%

    def test_inc03_all_reconciliation_discrepancy_types(self) -> None:
        orders = pd.DataFrame(
            [
                {"order_id": "O1", "product_id": "P1", "quantity": 2, "unit_price": 500, "discount": 10},  # 900.0
                {"order_id": "O2", "product_id": "P2", "quantity": 1, "unit_price": 1000, "discount": 0},  # 1000.0
                {"order_id": "O3", "product_id": "P3", "quantity": 1, "unit_price": 250, "discount": 0},  # 250.0 (missing)
            ]
        )
        payments = pd.DataFrame(
            [
                {"payment_id": "PAY1", "order_id": "O1", "amount": 850.0, "payment_status": "SUCCESS"},  # mismatch 50
                {"payment_id": "PAY1", "order_id": "O1", "amount": 850.0, "payment_status": "SUCCESS"},  # dup payment_id
                {"payment_id": "PAY2", "order_id": "O2", "amount": 1000.0, "payment_status": "SUCCESS"},
                {"payment_id": "PAY3", "order_id": "O2", "amount": 1000.0, "payment_status": "PENDING"},  # dup order pay
                {"payment_id": "PAY4", "order_id": "O999", "amount": 99.0, "payment_status": "FAILED"},  # orphan
            ]
        )
        summary, details = reconcile_orders_and_payments(orders, payments)
        self.assertEqual(summary["missing_payment_count"], 1)
        self.assertEqual(summary["orphan_payment_count"], 1)
        self.assertEqual(summary["duplicate_payment_id_count"], 1)
        self.assertEqual(summary["duplicate_order_payment_count"], 1)
        self.assertEqual(summary["duplicate_payment_count"], 2)
        self.assertEqual(summary["amount_mismatch_count"], 1)
        self.assertAlmostEqual(summary["matched_amount_difference"], 50.0, places=2)
        self.assertAlmostEqual(summary["missing_payment_amount"], 250.0, places=2)
        self.assertEqual(
            set(details["discrepancy_type"].tolist()),
            {
                "MISSING_PAYMENT_REFERENCE",
                "ORPHAN_PAYMENT",
                "DUPLICATE_PAYMENT_ID",
                "DUPLICATE_ORDER_PAYMENT",
                "AMOUNT_MISMATCH",
            },
        )
        inc, _ = detect_payment_reconciliation(orders, payments)
        self.assertTrue(inc["triggered"])
        self.assertEqual(inc["severity"], "Critical")

    def test_inc04_added_removed_renamed_and_type_changed(self) -> None:
        contract = {
            "orders_batch": {
                "order_id": "string",
                "customer_id": "string",
                "order_date": "date",
                "quantity": "integer",
            }
        }
        drifted_df = pd.DataFrame(
            [
                {
                    "order_id": "ORD1",
                    "cust_id": "C1",  # renamed from customer_id
                    "order_date": "not-a-date",  # invalid date type
                    "quantity": "five",  # type changed integer -> string
                    "extra_col": "unexpected",  # added
                }
            ]
        )
        inc = detect_schema_drift({"orders_batch": drifted_df}, contract)
        self.assertTrue(inc["triggered"])
        self.assertEqual(inc["severity"], "Critical")
        details = inc["evidence"]["dataset_details"]["orders_batch"]
        self.assertIn("extra_col", details["added_columns"])
        self.assertIn("customer_id", details["removed_columns"])
        self.assertEqual(len(details["possible_renames"]), 1)
        self.assertEqual(details["possible_renames"][0]["old_name"], "customer_id")
        self.assertEqual(details["possible_renames"][0]["new_name"], "cust_id")
        changed_cols = {tc["column"] for tc in details["type_changes"]}
        self.assertIn("quantity", changed_cols)
        self.assertIn("order_date", changed_cols)

    def test_inc05_on_time_and_late_thresholds(self) -> None:
        orders = pd.DataFrame(
            [
                {"order_id": "O1", "product_id": "P1", "order_date": "2026-12-05"},
                {"order_id": "O2", "product_id": "P2", "order_date": "2026-11-28"},
            ]
        )
        inc_late = detect_late_arriving_data(orders, watermark_date="2026-12-01")
        self.assertTrue(inc_late["triggered"])
        self.assertEqual(inc_late["affected_records"], 1)
        self.assertEqual(inc_late["severity"], "Critical")  # 50%

        inc_ok = detect_late_arriving_data(orders, watermark_date="2026-11-01")
        self.assertFalse(inc_ok["triggered"])
        self.assertEqual(inc_ok["severity"], "Low")

    def test_inc06_invalid_values_breach_threshold(self) -> None:
        orders = pd.DataFrame(
            [
                {"order_id": "O1", "customer_id": "C1", "product_id": "P1", "order_date": "bad-date", "quantity": -2},
                {"order_id": "O2", "customer_id": None, "product_id": "P999", "order_date": "2026-12-10", "quantity": 1},
            ]
        )
        payments = pd.DataFrame(
            [
                {"payment_id": "PAY1", "order_id": "O1", "amount": -10.0, "payment_time": "2026-12-10 10:00:00"},
            ]
        )
        inv = pd.DataFrame(
            [
                {"product_id": "P1", "snapshot_date": "2026-12-10", "available_quantity": -5},
            ]
        )
        dq = pd.DataFrame()
        inc = detect_data_quality_breach(orders, payments, inv, dq, max_failure_pct=5.0)
        self.assertTrue(inc["triggered"])
        self.assertTrue(inc["evidence"]["threshold_breached"])
        self.assertEqual(inc["severity"], "Critical")
        self.assertGreaterEqual(inc["evidence"]["missing_fk_total"], 2)


class TestSeverityEngine(unittest.TestCase):
    """Verify deterministic classification across Critical, High, Medium, Low."""

    def test_inc01_severity_tiers(self) -> None:
        self.assertEqual(
            assign_severity("INC-01", {"missing_records": 0, "missing_ratio_pct": 0.0, "source_count": 100, "loaded_count": 100})["severity"],
            "Low",
        )
        self.assertEqual(
            assign_severity("INC-01", {"missing_records": 5, "missing_ratio_pct": 5.0, "source_count": 100, "loaded_count": 95})["severity"],
            "Medium",
        )
        self.assertEqual(
            assign_severity("INC-01", {"missing_records": 15, "missing_ratio_pct": 15.0, "source_count": 100, "loaded_count": 85})["severity"],
            "High",
        )
        self.assertEqual(
            assign_severity("INC-01", {"missing_records": 30, "missing_ratio_pct": 30.0, "source_count": 100, "loaded_count": 70})["severity"],
            "Critical",
        )

    def test_inc04_severity_tiers(self) -> None:
        self.assertEqual(
            assign_severity("INC-04", {"added_count": 0, "removed_count": 0, "renamed_count": 0, "type_changed_count": 0})["severity"],
            "Low",
        )
        self.assertEqual(
            assign_severity("INC-04", {"added_count": 1, "removed_count": 0, "renamed_count": 0, "type_changed_count": 0})["severity"],
            "Medium",
        )
        self.assertEqual(
            assign_severity("INC-04", {"added_count": 0, "removed_count": 0, "renamed_count": 1, "type_changed_count": 0})["severity"],
            "High",
        )
        self.assertEqual(
            assign_severity("INC-04", {"added_count": 0, "removed_count": 1, "renamed_count": 0, "type_changed_count": 0})["severity"],
            "Critical",
        )

    def test_unknown_incident_id_raises(self) -> None:
        with self.assertRaises(ValueError):
            assign_severity("INC-99", {})


class TestReportsAndMember3Handover(unittest.TestCase):
    """Test report generation and clean JSON interface for Member 3."""

    def test_generate_reports_and_member3_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_reports:
            paths = generate_reports(base_dir=".", reports_dir=tmp_reports)
            for p in paths.values():
                self.assertTrue(os.path.exists(p), f"Missing report: {p}")

            loaded = load_incident_results(paths["incident_results_json"])
            self.assertEqual(loaded["schema_version"], "1.0")
            self.assertEqual(len(loaded["incidents"]), 6)
            # Confirm strict JSON round-trip
            dumped = json.dumps(loaded)
            self.assertIsInstance(json.loads(dumped), dict)

            m3_all = get_member3_payload(json_path=paths["incident_results_json"])
            m3_trig = get_member3_payload(
                json_path=paths["incident_results_json"], only_triggered=True
            )
            self.assertEqual(len(m3_all["incidents"]), 6)
            self.assertEqual(len(m3_trig["incidents"]), 4)
            self.assertIn("allowed_recovery_operations", m3_trig)
            self.assertIn("business_impact_summary", m3_trig)

    def test_business_impact_rejects_no_ai_estimates(self) -> None:
        orders = pd.DataFrame(
            [{"order_id": "O1", "product_id": "P1", "quantity": 2, "unit_price": 100, "discount": 0}]
        )
        impact = calculate_business_impact(orders, pd.DataFrame(), pd.DataFrame(), [])
        self.assertEqual(impact["calculation_method"], "deterministic_python_pandas")
        self.assertAlmostEqual(impact["total_orders_value"], 200.0, places=2)


if __name__ == "__main__":
    unittest.main()
