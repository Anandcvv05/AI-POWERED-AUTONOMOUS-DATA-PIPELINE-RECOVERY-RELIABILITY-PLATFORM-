"""Automated tests for Member 3 - AI Engineer diagnosis & recovery modules.

Covers:
1. All six incident explanations (actual Member 2 outputs + injected triggered scenarios)
2. Valid JSON generation and strict A4 structured contract serialization
3. Invalid JSON, missing fields, wrong types, and invalid confidence label handling
4. Missing/partial evidence and unknown incident handling
5. AI service unavailable fallback, error redaction, and mocked valid AI provider path
6. Recovery recommendation completeness, ordering, and config allowlist compliance
7. No invented numerical values (strict grounding validator)
8. Human approval requirement and non-executing safety guarantee
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

from src.ai_diagnosis import (
    CONTRACT_VERSION,
    EXECUTION_MODE,
    analyze_all_incidents,
    analyze_incident,
    check_ai_service_availability,
    determine_dq_disposition,
    generate_diagnosis_reports,
    generate_fallback_diagnosis,
    generate_recovery_plan,
    validate_ai_response,
)
from src.ai_diagnosis.prompt_templates import (
    REQUIRED_DIAGNOSIS_FIELDS,
    VALID_CONFIDENCE_LEVELS,
)
from src.detection.metrics_generator import load_incident_results

REQUIRED_ACTION_FIELDS = {
    "action_id",
    "action_name",
    "purpose",
    "preconditions",
    "expected_result",
    "risk",
    "rollback_or_containment",
    "requires_human_approval",
}

_AI_ENV_KEYS = (
    "AI_MODE",
    "AI_PROVIDER",
    "AI_MODEL",
    "AI_BASE_URL",
    "AI_TIMEOUT_SECONDS",
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "OPENAI_BASE_URL",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "GEMINI_MODEL",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_MODEL",
)


def _clean_ai_env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in _AI_ENV_KEYS}


class TestAllSixIncidentExplanations(unittest.TestCase):
    """Test root-cause diagnosis on Member 2's real output and injected scenarios."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.member2_results = load_incident_results("reports/incident_results.json")
        cls.by_id = {inc["incident_id"]: inc for inc in cls.member2_results["incidents"]}

    def test_all_six_actual_incidents_valid_and_grounded(self) -> None:
        self.assertEqual(
            sorted(self.by_id.keys()),
            ["INC-01", "INC-02", "INC-03", "INC-04", "INC-05", "INC-06"],
        )
        for iid, inc in self.by_id.items():
            res = analyze_incident(inc, force_fallback=True)
            diag = res["diagnosis"]
            self.assertEqual(res["mode"], "FALLBACK")
            self.assertEqual(diag["incident_id"], iid)
            self.assertEqual(set(diag.keys()), set(REQUIRED_DIAGNOSIS_FIELDS))
            self.assertIn(diag["confidence"], VALID_CONFIDENCE_LEVELS)
            self.assertGreater(len(diag["evidence_refs"]), 0)
            self.assertGreater(len(diag["recommended_actions"]), 0)
            self.assertGreater(len(diag["risks"]), 0)
            # Confirm strict separation metadata exists
            self.assertGreater(len(res["confirmed_evidence"]), 0)
            self.assertGreater(len(res["possible_causes"]), 0)
            # Validate independently under strict grounding
            check = validate_ai_response(diag, incident_data=inc, strict_grounding=True)
            self.assertTrue(check["is_valid"], f"{iid} failed validation: {check['errors']}")
            self.assertEqual(check["ungrounded_numbers"], [])

    def test_actual_inc01_cites_counts_task_and_error_log(self) -> None:
        diag = generate_fallback_diagnosis(self.by_id["INC-01"])
        self.assertIn("500", diag["summary"])
        self.assertIn("320", diag["summary"])
        self.assertIn("180", diag["summary"])
        self.assertIn("RUN001", diag["summary"])
        self.assertIn("T003", diag["summary"])
        self.assertIn("ERR001", diag["summary"])
        self.assertIn("timeout", diag["likely_cause"].lower())
        self.assertEqual(diag["confidence"], "High")

    def test_actual_inc02_not_triggered(self) -> None:
        diag = generate_fallback_diagnosis(self.by_id["INC-02"])
        self.assertIn("NOT_TRIGGERED", diag["summary"])
        self.assertIn("duplicate_order_id_count=0", diag["summary"])

    def test_actual_inc03_cites_reconciliation_evidence(self) -> None:
        diag = generate_fallback_diagnosis(self.by_id["INC-03"])
        self.assertIn("150", diag["summary"])
        self.assertIn("2051171.43", diag["summary"])
        self.assertIn("ORD0351", diag["summary"])
        self.assertTrue(any("reconciliation_report.csv" in r for r in diag["evidence_refs"]))
        self.assertIn("disjoint", " ".join(diag["risks"]).lower())

    def test_actual_inc04_not_triggered(self) -> None:
        diag = generate_fallback_diagnosis(self.by_id["INC-04"])
        self.assertIn("NOT_TRIGGERED", diag["summary"])
        self.assertIn("config/schema_contract.json", diag["evidence_refs"])

    def test_actual_inc05_cites_watermark_and_backfill(self) -> None:
        diag = generate_fallback_diagnosis(self.by_id["INC-05"])
        self.assertIn("89", diag["summary"])
        self.assertIn("2026-12-01", diag["summary"])
        self.assertIn("2026-11-26", diag["summary"])
        self.assertIn("backfill", " ".join(diag["recommended_actions"]).lower())

    def test_actual_inc06_quarantine_and_source_discrepancy_medium_confidence(self) -> None:
        diag = generate_fallback_diagnosis(self.by_id["INC-06"])
        self.assertIn("16", diag["summary"])
        self.assertIn("5.0", diag["summary"])
        self.assertIn("QUARANTINE", diag["summary"])
        self.assertEqual(diag["confidence"], "Medium")
        self.assertTrue(any("Negative Quantity" in r for r in diag["evidence_refs"]))

    def test_injected_triggered_inc02_inc03_inc04_inc06_stop(self) -> None:
        inc02_trig = {
            "incident_id": "INC-02",
            "incident_name": "Duplicate Batch",
            "status": "TRIGGERED",
            "triggered": True,
            "severity": "High",
            "evidence": {
                "total_order_rows": 102,
                "unique_order_id_count": 100,
                "duplicate_order_id_count": 2,
                "duplicate_business_key_count": 2,
                "business_key_columns": ["customer_id", "product_id", "order_date"],
                "duplicate_ratio_pct": 1.96,
                "sample_duplicate_order_ids": ["ORD0010", "ORD0020"],
                "retry_or_duplicate_log_mentions": 1,
            },
        }
        d2 = generate_fallback_diagnosis(inc02_trig)
        self.assertIn("ORD0010", d2["summary"])
        self.assertIn("idempotent", " ".join(d2["recommended_actions"]).lower())
        self.assertEqual(d2["confidence"], "High")
        self.assertTrue(validate_ai_response(d2, incident_data=inc02_trig)["is_valid"])

        inc03_mix = {
            "incident_id": "INC-03",
            "incident_name": "Payment Reconciliation",
            "status": "TRIGGERED",
            "triggered": True,
            "severity": "Critical",
            "evidence": {
                "missing_payment_count": 1,
                "missing_payment_ratio_pct": 33.33,
                "orphan_payment_count": 1,
                "duplicate_payment_id_count": 1,
                "duplicate_order_payment_count": 1,
                "duplicate_payment_count": 2,
                "amount_mismatch_count": 1,
                "gross_amount_difference": 250.0,
                "matched_amount_difference": 50.0,
                "sample_missing_order_ids": ["O3"],
                "sample_orphan_payment_ids": ["PAY4"],
                "sample_duplicate_payment_ids": ["PAY1", "PAY3"],
                "sample_mismatch_order_ids": ["O1"],
            },
        }
        d3 = generate_fallback_diagnosis(inc03_mix)
        self.assertIn("duplicate payments", d3["likely_cause"].lower())
        self.assertIn("amount mismatches", d3["likely_cause"].lower())
        self.assertIn("orphan payments", d3["likely_cause"].lower())
        self.assertTrue(validate_ai_response(d3, incident_data=inc03_mix)["is_valid"])

        inc04_drift = {
            "incident_id": "INC-04",
            "incident_name": "Schema Drift",
            "status": "TRIGGERED",
            "triggered": True,
            "severity": "Critical",
            "evidence": {
                "added_count": 1,
                "removed_count": 1,
                "renamed_count": 1,
                "type_changed_count": 1,
                "total_schema_changes": 4,
                "dataset_details": {
                    "orders_batch": {
                        "added_columns": ["extra_col"],
                        "removed_columns": ["customer_id"],
                        "possible_renames": [{"old_name": "customer_id", "new_name": "cust_id"}],
                        "type_changes": [{"column": "quantity", "expected_type": "integer", "actual_type": "string"}],
                        "has_drift": True,
                    }
                },
            },
        }
        d4 = generate_fallback_diagnosis(inc04_drift)
        self.assertIn("compatible schema", " ".join(d4["recommended_actions"]).lower())
        self.assertTrue(validate_ai_response(d4, incident_data=inc04_drift)["is_valid"])

        inc06_stop = {
            "incident_id": "INC-06",
            "incident_name": "Data Quality Breach",
            "status": "TRIGGERED",
            "triggered": True,
            "severity": "Critical",
            "evidence": {
                "configured_threshold_pct": 5.0,
                "threshold_breached": True,
                "overall_failure_pct": 12.5,
                "max_rule_failure_pct": 25.0,
                "raw_checked_total": 40,
                "raw_failed_total": 5,
                "reported_checked_total": 0,
                "reported_failed_total": 0,
                "total_failed_records": 5,
                "missing_fk_total": 2,
                "missing_fk_ratio_pct": 10.0,
                "failed_rule_count": 2,
                "raw_checks": [
                    {
                        "dataset": "orders_batch",
                        "rule_name": "Invalid Order Date",
                        "checked_count": 20,
                        "failed_count": 3,
                        "failure_pct": 15.0,
                        "status": "FAILED",
                    },
                    {
                        "dataset": "orders_batch",
                        "rule_name": "Missing Customer Foreign Key",
                        "checked_count": 20,
                        "failed_count": 2,
                        "failure_pct": 10.0,
                        "status": "FAILED",
                    },
                ],
                "reported_dq_results": [],
            },
        }
        self.assertEqual(determine_dq_disposition(inc06_stop["evidence"], "Critical"), "STOP")
        self.assertEqual(
            determine_dq_disposition({"total_failed_records": 0, "failed_rule_count": 0}, "Low"),
            "ACCEPT",
        )
        d6 = generate_fallback_diagnosis(inc06_stop)
        self.assertIn("STOP", d6["summary"])
        self.assertTrue(validate_ai_response(d6, incident_data=inc06_stop)["is_valid"])
        p6 = generate_recovery_plan(inc06_stop)
        self.assertEqual(p6["dq_disposition"], "STOP")


class TestJsonContractValidation(unittest.TestCase):
    """Test valid/invalid JSON, missing fields, confidence labels, and grounding."""

    def setUp(self) -> None:
        self.inc = {
            "incident_id": "INC-01",
            "incident_name": "Partial Pipeline Load",
            "status": "TRIGGERED",
            "triggered": True,
            "severity": "Critical",
            "evidence": {
                "source_count": 500,
                "loaded_count": 320,
                "missing_records": 180,
                "missing_ratio_pct": 36.0,
                "incomplete_runs": [
                    {
                        "run_id": "RUN001",
                        "status": "FAILED",
                        "source_count": 500,
                        "processed_count": 500,
                        "rejected_count": 0,
                        "loaded_count": 320,
                        "missing_records": 180,
                        "failed_tasks": [
                            {
                                "task_id": "T003",
                                "task_name": "Load",
                                "task_status": "FAILED",
                                "rows_read": 500,
                                "rows_written": 320,
                                "duration_seconds": 390,
                            }
                        ],
                        "error_logs": [
                            {
                                "timestamp": "2026-12-26 08:10:00",
                                "stage": "Load",
                                "severity": "ERROR",
                                "error_code": "ERR001",
                                "message": "Timeout after loading 320 records",
                            }
                        ],
                    }
                ],
            },
        }
        self.valid_obj = {
            "incident_id": "INC-01",
            "summary": "RUN001 loaded 320 of 500 records (180 missing, 36%).",
            "evidence_refs": ["pipeline_runs.csv:RUN001", "pipeline_logs.csv:ERR001"],
            "likely_cause": "Confirmed timeout ERR001 during T003 after 390s; possible target lock contention.",
            "recommended_actions": ["Validate staging records before replay_batch_to_temporary_target."],
            "risks": ["Duplicate writes if checkpoint is not verified."],
            "confidence": "High",
        }

    def test_valid_json_and_fenced_json(self) -> None:
        raw = json.dumps(self.valid_obj)
        res = validate_ai_response(raw, incident_data=self.inc)
        self.assertTrue(res["is_valid"])
        self.assertEqual(res["contract_version"], CONTRACT_VERSION)
        self.assertEqual(res["validated_response"]["incident_id"], "INC-01")

        fenced = f"```json\n{raw}\n```"
        res_fenced = validate_ai_response(fenced, incident_data=self.inc)
        self.assertTrue(res_fenced["is_valid"])

    def test_rejects_malformed_json_and_non_objects(self) -> None:
        for bad in ("{not valid json", "", "[]", '"hello"', None, 123):
            res = validate_ai_response(bad)
            self.assertFalse(res["is_valid"], f"Expected rejection for {bad!r}")
            self.assertGreater(len(res["errors"]), 0)

    def test_rejects_missing_fields_and_invalid_confidence(self) -> None:
        missing = dict(self.valid_obj)
        del missing["risks"]
        del missing["evidence_refs"]
        res = validate_ai_response(missing)
        self.assertFalse(res["is_valid"])
        self.assertTrue(any("risks" in e and "evidence_refs" in e for e in res["errors"]))

        for bad_conf in ("Very High", "high", "certain", 0.95, "90%", "", None):
            obj = dict(self.valid_obj, confidence=bad_conf)
            res = validate_ai_response(obj)
            self.assertFalse(res["is_valid"], f"Expected invalid confidence: {bad_conf!r}")
            self.assertTrue(any("confidence" in e for e in res["errors"]))

    def test_rejects_mismatched_incident_id_and_empty_evidence_refs(self) -> None:
        wrong_id = dict(self.valid_obj, incident_id="INC-03")
        res = validate_ai_response(wrong_id, incident_data=self.inc)
        self.assertFalse(res["is_valid"])

        empty_refs = dict(self.valid_obj, evidence_refs=[])
        res2 = validate_ai_response(empty_refs, incident_data=self.inc)
        self.assertFalse(res2["is_valid"])

    def test_rejects_invented_numerical_values(self) -> None:
        hallucinated = dict(
            self.valid_obj,
            summary="RUN001 lost 180 records worth 999999.99 affecting 42 customers.",
            likely_cause="Possible timeout exceeding 999s causing a 7x slowdown.",
        )
        res = validate_ai_response(hallucinated, incident_data=self.inc, strict_grounding=True)
        self.assertFalse(res["is_valid"])
        for num in ("999999.99", "42", "999s", "7x"):
            self.assertIn(num, res["ungrounded_numbers"])

    def test_allows_comma_formatted_numbers(self) -> None:
        inc03 = {
            "incident_id": "INC-03",
            "triggered": True,
            "evidence": {"missing_payment_count": 150, "gross_amount_difference": 2051171.43},
        }
        obj = {
            "incident_id": "INC-03",
            "summary": "150 orders lack payments with gross difference 2,051,171.43.",
            "evidence_refs": ["reports/reconciliation_report.csv"],
            "likely_cause": "Possible delayed payment capture (unconfirmed).",
            "recommended_actions": ["Investigate missing references."],
            "risks": ["Unreliable realized revenue KPI."],
            "confidence": "High",
        }
        res = validate_ai_response(obj, incident_data=inc03, strict_grounding=True)
        self.assertTrue(res["is_valid"], f"Unexpected errors: {res['errors']}")

    def test_report_generation_produces_valid_json_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            paths = generate_diagnosis_reports(
                json_path="reports/incident_results.json",
                reports_dir=tmp_dir,
                force_fallback=True,
            )
            for path in paths.values():
                self.assertTrue(os.path.exists(path))
                with open(path, "r", encoding="utf-8") as fh:
                    parsed = json.load(fh)
                self.assertIsInstance(parsed, dict)

            with open(paths["ai_diagnosis_report_json"], "r", encoding="utf-8") as fh:
                diag_rep = json.load(fh)
            self.assertEqual(diag_rep["summary"]["total_incidents_analyzed"], 6)
            self.assertEqual(diag_rep["summary"]["validated_contract_count"], 6)
            self.assertEqual(diag_rep["execution_mode"], "FALLBACK")

            with open(paths["recovery_recommendations_json"], "r", encoding="utf-8") as fh:
                rec_rep = json.load(fh)
            self.assertEqual(rec_rep["execution_mode"], EXECUTION_MODE)
            self.assertFalse(rec_rep["executed"])
            self.assertEqual(rec_rep["summary"]["total_plans_generated"], 6)


class TestMissingEvidenceAndFallback(unittest.TestCase):
    """Test missing evidence handling, AI unavailability, and invalid AI fallback."""

    def test_missing_evidence_and_unknown_incident(self) -> None:
        minimal = {"incident_id": "INC-01"}
        diag = generate_fallback_diagnosis(minimal)
        self.assertEqual(diag["incident_id"], "INC-01")
        self.assertEqual(diag["confidence"], "Low")
        self.assertEqual(diag["evidence_refs"], [])
        self.assertTrue(validate_ai_response(diag, incident_data=minimal)["is_valid"])

        unknown = {"incident_id": "INC-99", "evidence": {"foo": "bar"}}
        diag_u = generate_fallback_diagnosis(unknown)
        self.assertEqual(diag_u["confidence"], "Low")
        self.assertTrue(validate_ai_response(diag_u, incident_data=unknown)["is_valid"])

        empty_res = analyze_incident({}, force_fallback=True)
        self.assertEqual(empty_res["mode"], "FALLBACK")
        self.assertEqual(empty_res["diagnosis"]["confidence"], "Low")

    def test_ai_unavailable_when_no_env_keys(self) -> None:
        with patch.dict(os.environ, _clean_ai_env(), clear=True):
            avail = check_ai_service_availability()
            self.assertFalse(avail["available"])
            self.assertEqual(avail["mode"], "FALLBACK")
            res = analyze_incident({"incident_id": "INC-01", "evidence": {"source_count": 10}})
            self.assertEqual(res["mode"], "FALLBACK")
            self.assertEqual(res["validation_status"], "FALLBACK_NO_AI")

    def test_ai_mode_override_forces_fallback(self) -> None:
        env = _clean_ai_env()
        env["OPENAI_API_KEY"] = "test-secret-key"
        env["AI_MODE"] = "fallback"
        with patch.dict(os.environ, env, clear=True):
            avail = check_ai_service_availability()
            self.assertFalse(avail["available"])
            self.assertEqual(avail["mode"], "FALLBACK")

    def test_provider_detection_and_error_redaction(self) -> None:
        secret = "super-secret-value-123"
        env = _clean_ai_env()
        env["OPENAI_API_KEY"] = secret
        with patch.dict(os.environ, env, clear=True):
            avail = check_ai_service_availability()
            self.assertTrue(avail["available"])
            self.assertEqual(avail["provider"], "openai")
            with patch(
                "src.ai_diagnosis.root_cause_analyzer._invoke_configured_provider",
                side_effect=urllib.error.URLError(f"connection failed for key {secret}"),
            ):
                res = analyze_incident(
                    {
                        "incident_id": "INC-01",
                        "triggered": True,
                        "evidence": {"source_count": 100, "loaded_count": 80, "missing_records": 20},
                    }
                )
            self.assertEqual(res["mode"], "FALLBACK")
            self.assertEqual(res["validation_status"], "FALLBACK_AI_ERROR")
            self.assertNotIn(secret, res["fallback_reason"])
            self.assertIn("[REDACTED]", res["fallback_reason"])

    def test_valid_ai_callable_and_invalid_ai_fallback(self) -> None:
        inc = {
            "incident_id": "INC-02",
            "incident_name": "Duplicate Batch",
            "status": "TRIGGERED",
            "triggered": True,
            "severity": "Medium",
            "evidence": {
                "total_order_rows": 10,
                "unique_order_id_count": 9,
                "duplicate_order_id_count": 1,
                "duplicate_business_key_count": 1,
                "duplicate_ratio_pct": 10.0,
                "sample_duplicate_order_ids": ["ORD0005"],
                "retry_or_duplicate_log_mentions": 1,
            },
        }

        def good_llm(_messages):
            return json.dumps(
                {
                    "incident_id": "INC-02",
                    "summary": "1 duplicate order ID (ORD0005) found out of 10 rows (10%).",
                    "evidence_refs": ["orders_batch.csv:ORD0005"],
                    "likely_cause": "Confirmed retry mention (1); possible non-idempotent retry replay.",
                    "recommended_actions": ["Deduplicate staging and enforce idempotency."],
                    "risks": ["Revenue overstatement risk."],
                    "confidence": "High",
                }
            )

        ok_res = analyze_incident(inc, llm_callable=good_llm)
        self.assertEqual(ok_res["mode"], "AI")
        self.assertEqual(ok_res["validation_status"], "VALID")
        self.assertTrue(ok_res["validation"]["is_valid"])

        def bad_llm(_messages):
            return "{broken json!!!"

        bad_res = analyze_incident(inc, llm_callable=bad_llm)
        self.assertEqual(bad_res["mode"], "FALLBACK")
        self.assertEqual(bad_res["validation_status"], "FALLBACK_AFTER_INVALID_AI_RESPONSE")
        self.assertFalse(bad_res["validation"]["is_valid"])
        self.assertTrue(bad_res["fallback_validation"]["is_valid"])

        def hallucinating_llm(_messages):
            return json.dumps(
                {
                    "incident_id": "INC-02",
                    "summary": "1 duplicate caused $77777.00 revenue loss.",
                    "evidence_refs": ["orders_batch.csv:ORD0005"],
                    "likely_cause": "Possible retry issue.",
                    "recommended_actions": ["Deduplicate staging."],
                    "risks": ["Overstated revenue."],
                    "confidence": "High",
                }
            )

        hal_res = analyze_incident(inc, llm_callable=hallucinating_llm)
        self.assertEqual(hal_res["mode"], "FALLBACK")
        self.assertEqual(hal_res["validation_status"], "FALLBACK_AFTER_INVALID_AI_RESPONSE")
        self.assertIn("77777.00", hal_res["validation"]["ungrounded_numbers"])


class TestRecoveryRecommendationsAndHandover(unittest.TestCase):
    """Test recovery plan completeness, allowlist, ordering, and human approval."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.member2_results = load_incident_results("reports/incident_results.json")

    def test_all_six_recovery_plans_complete_and_non_executing(self) -> None:
        bundle = analyze_all_incidents(
            json_path="reports/incident_results.json",
            force_fallback=True,
        )
        plans = bundle["recovery_report"]["recovery_plans"]
        self.assertEqual(len(plans), 6)
        self.assertFalse(bundle["recovery_report"]["executed"])
        self.assertEqual(bundle["recovery_report"]["execution_mode"], EXECUTION_MODE)

        for plan in plans:
            self.assertFalse(plan["executed"])
            self.assertEqual(plan["execution_mode"], EXECUTION_MODE)
            self.assertTrue(plan["requires_human_approval"])
            actions = plan["actions"]
            self.assertGreater(len(actions), 0)
            orders = [a["order"] for a in actions]
            self.assertEqual(orders, list(range(1, len(actions) + 1)))
            for action in actions:
                self.assertTrue(REQUIRED_ACTION_FIELDS.issubset(action.keys()))
                self.assertIsInstance(action["preconditions"], list)
                self.assertGreater(len(action["preconditions"]), 0)
                self.assertIsInstance(action["requires_human_approval"], bool)
                if action["action_type"] in {"DATA_RECOVERY", "PIPELINE_CONTROL", "GOVERNANCE_CHANGE"}:
                    self.assertTrue(
                        action["requires_human_approval"],
                        f"{action['action_id']} must require human approval",
                    )

    def test_allowed_operations_filtering(self) -> None:
        inc = {"incident_id": "INC-01", "triggered": True, "evidence": {"source_count": 10}}
        restricted = generate_recovery_plan(inc, allowed_operations=["quarantine_invalid_records"])
        replay_action = next(a for a in restricted["actions"] if a["action_id"] == "REC-INC01-03")
        self.assertIsNone(replay_action["allowed_operation_ref"])
        self.assertIn("not currently listed", replay_action["risk"])


if __name__ == "__main__":
    unittest.main()
