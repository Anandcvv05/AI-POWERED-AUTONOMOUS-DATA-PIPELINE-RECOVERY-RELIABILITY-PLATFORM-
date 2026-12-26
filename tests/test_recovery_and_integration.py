"""Unit and integration tests for Member 4 (Recovery/UI Engineer).

Covers:
- Human-in-the-loop approval enforcement (blocked without approval / rejected / mismatch)
- Three reversible recovery simulations (replay, deduplicate, quarantine)
- Snapshot rollback restoration verifying exact reversibility
- Post-recovery verification checks (schema, conservation, uniqueness, raw integrity)
- Append-only audit log recording, filtering, summary, and CSV export
- Full 4-member integration status and pipeline state loading
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from app import check_integration_status, load_platform_state, run_integrated_pipeline
from audit_log import (
    append_audit_event,
    export_audit_log_csv,
    filter_audit_log,
    get_audit_summary,
    load_audit_log,
)
from recovery_simulator import (
    create_approval_request,
    execute_recovery_simulation,
    list_simulations,
    record_approval_decision,
    rollback_simulation,
)
from verification import verify_recovery_simulation

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestMember4RecoveryAndIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="member4_test_"))
        self.sim_root = self.tmp_dir / "recovery_sim"
        self.audit_path = self.tmp_dir / "recovery_audit_log.json"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _approve(self, incident_id: str, operation: str, approver: str = "Tanya") -> dict:
        req = create_approval_request(incident_id=incident_id, operation=operation)
        return record_approval_decision(
            req,
            approver=approver,
            approved=True,
            reason="Approved in automated test",
            audit_log_path=self.audit_path,
        )

    def test_recovery_blocked_without_human_approval(self) -> None:
        with self.assertRaises(PermissionError):
            execute_recovery_simulation(
                incident_id="INC-01",
                operation="replay_batch_to_temporary_target",
                approval=None,
                sim_root=self.sim_root,
                audit_log_path=self.audit_path,
            )

        summary = get_audit_summary(self.audit_path)
        self.assertEqual(summary["blocked_attempts"], 1)

    def test_recovery_blocked_when_rejected_or_mismatched(self) -> None:
        req = create_approval_request(
            incident_id="INC-01",
            operation="replay_batch_to_temporary_target",
        )
        rejected = record_approval_decision(
            req,
            approver="Tanya",
            approved=False,
            reason="Not ready",
            audit_log_path=self.audit_path,
        )
        with self.assertRaises(PermissionError):
            execute_recovery_simulation(
                incident_id="INC-01",
                operation="replay_batch_to_temporary_target",
                approval=rejected,
                sim_root=self.sim_root,
                audit_log_path=self.audit_path,
            )

        # Mismatched operation must also be blocked
        approved_other = self._approve("INC-01", "deduplicate_staging")
        with self.assertRaises(PermissionError):
            execute_recovery_simulation(
                incident_id="INC-01",
                operation="replay_batch_to_temporary_target",
                approval=approved_other,
                sim_root=self.sim_root,
                audit_log_path=self.audit_path,
            )

    def test_replay_simulation_verify_and_rollback(self) -> None:
        approval = self._approve("INC-01", "replay_batch_to_temporary_target")
        sim = execute_recovery_simulation(
            incident_id="INC-01",
            operation="replay_batch_to_temporary_target",
            approval=approval,
            loaded_count_override=320,
            sim_root=self.sim_root,
            audit_log_path=self.audit_path,
        )
        self.assertEqual(sim["metrics_before"]["row_count"], 320)
        self.assertEqual(sim["metrics_after"]["row_count"], 500)
        self.assertEqual(sim["metrics_after"]["replayed_rows"], 180)
        self.assertFalse(sim["raw_data_modified"])

        ver = verify_recovery_simulation(sim, audit_log_path=self.audit_path)
        self.assertEqual(ver["overall_status"], "PASSED")
        self.assertEqual(ver["failed_count"], 0)

        rolled = rollback_simulation(
            sim["sim_id"],
            actor="Tanya",
            reason="Verify reversibility",
            sim_root=self.sim_root,
            audit_log_path=self.audit_path,
        )
        self.assertTrue(rolled["rolled_back"])
        self.assertEqual(rolled["restored_row_count"], 320)

        ver_after_rb = verify_recovery_simulation(rolled, audit_log_path=self.audit_path)
        self.assertEqual(ver_after_rb["overall_status"], "PASSED")

        self.assertEqual(len(list_simulations(self.sim_root)), 1)

    def test_deduplicate_simulation_and_rollback(self) -> None:
        raw_orders = pd.read_csv(REPO_ROOT / "data" / "raw" / "orders_batch.csv").head(20)
        with_dups = pd.concat([raw_orders, raw_orders.iloc[:4]], ignore_index=True)

        approval = self._approve("INC-02", "deduplicate_staging")
        sim = execute_recovery_simulation(
            incident_id="INC-02",
            operation="deduplicate_staging",
            approval=approval,
            input_df=with_dups,
            sim_root=self.sim_root,
            audit_log_path=self.audit_path,
        )
        self.assertEqual(sim["metrics_before"]["row_count"], 24)
        self.assertEqual(sim["metrics_after"]["row_count"], 20)
        self.assertEqual(sim["metrics_after"]["removed_duplicate_rows"], 4)

        ver = verify_recovery_simulation(sim, audit_log_path=self.audit_path)
        self.assertEqual(ver["overall_status"], "PASSED")

        rolled = rollback_simulation(
            sim["sim_id"],
            actor="Tanya",
            sim_root=self.sim_root,
            audit_log_path=self.audit_path,
        )
        self.assertEqual(rolled["restored_row_count"], 24)

    def test_quarantine_simulation_conservation_and_rollback(self) -> None:
        raw_orders = pd.read_csv(REPO_ROOT / "data" / "raw" / "orders_batch.csv").head(20).copy()
        raw_orders.loc[0, "quantity"] = -3
        raw_orders.loc[1, "order_date"] = "invalid-date"
        raw_orders.loc[2, "order_id"] = ""

        approval = self._approve("INC-06", "quarantine_invalid_records")
        sim = execute_recovery_simulation(
            incident_id="INC-06",
            operation="quarantine_invalid_records",
            approval=approval,
            input_df=raw_orders,
            sim_root=self.sim_root,
            audit_log_path=self.audit_path,
        )
        self.assertEqual(sim["metrics_before"]["row_count"], 20)
        self.assertEqual(sim["metrics_after"]["clean_rows"], 17)
        self.assertEqual(sim["metrics_after"]["quarantined_rows"], 3)
        self.assertEqual(sim["metrics_after"]["accounted_total"], 20)

        ver = verify_recovery_simulation(sim, audit_log_path=self.audit_path)
        self.assertEqual(ver["overall_status"], "PASSED")

        rolled = rollback_simulation(
            sim["sim_id"],
            actor="Tanya",
            sim_root=self.sim_root,
            audit_log_path=self.audit_path,
        )
        self.assertEqual(rolled["restored_row_count"], 20)
        self.assertFalse(Path(sim["quarantine_path"]).exists())

    def test_audit_log_filtering_and_csv_export(self) -> None:
        append_audit_event(
            event_type="APPROVAL_GRANTED",
            incident_id="INC-01",
            operation="replay_batch_to_temporary_target",
            actor="Tanya",
            decision="APPROVED",
            status="SUCCESS",
            log_path=self.audit_path,
        )
        append_audit_event(
            event_type="APPROVAL_REJECTED",
            incident_id="INC-05",
            operation="replay_batch_to_temporary_target",
            actor="Tanya",
            decision="REJECTED",
            status="SUCCESS",
            log_path=self.audit_path,
        )
        filtered = filter_audit_log(incident_id="INC-01", log_path=self.audit_path)
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0]["decision"], "APPROVED")

        csv_out = self.tmp_dir / "audit_export.csv"
        export_audit_log_csv(csv_out, log_path=self.audit_path)
        exported_df = pd.read_csv(csv_out)
        self.assertEqual(len(exported_df), 2)

        full = load_audit_log(self.audit_path)
        self.assertEqual(len(full["events"]), 2)

    def test_four_member_integration_and_pipeline_refresh(self) -> None:
        status = check_integration_status(audit_log_path=self.audit_path)
        for member, info in status.items():
            self.assertTrue(info["ready"], f"{member} not ready: {info}")

        state = load_platform_state(audit_log_path=self.audit_path)
        self.assertIsNotNone(state["incident_results"])
        self.assertIsNotNone(state["ai_diagnosis_report"])
        self.assertIsNotNone(state["recovery_report"])
        self.assertFalse(state["business_impact_df"].empty)

        temp_reports = self.tmp_dir / "reports"
        result = run_integrated_pipeline(
            base_dir=REPO_ROOT,
            reports_dir=temp_reports,
            audit_log_path=self.audit_path,
            force_fallback=True,
        )
        self.assertEqual(result["triggered_incidents"], 4)
        self.assertEqual(result["ai_mode"], "FALLBACK")
        self.assertTrue((temp_reports / "incident_results.json").exists())
        self.assertTrue((temp_reports / "ai_diagnosis_report.json").exists())
        self.assertTrue((temp_reports / "recovery_recommendations.json").exists())


if __name__ == "__main__":
    unittest.main()
