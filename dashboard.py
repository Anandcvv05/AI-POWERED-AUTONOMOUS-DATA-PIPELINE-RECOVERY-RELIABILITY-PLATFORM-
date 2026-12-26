"""Streamlit Incident & Recovery Dashboard for Member 4 (Recovery/UI Engineer).

Provides a multi-tab operational UI integrating:
- Member 1: Raw/staging datasets, pipeline configuration, and schema contracts.
- Member 2: Deterministic incident detection, severity, reconciliation, and business impact.
- Member 3: Validated AI/Fallback root-cause diagnoses and non-executing recovery plans.
- Member 4: Human-in-the-loop approval gates, reversible recovery simulations,
  post-recovery verification, and append-only audit history.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from audit_log import (
    DEFAULT_AUDIT_LOG_PATH,
    filter_audit_log,
    get_audit_summary,
    load_audit_log,
)
from recovery_simulator import (
    OPERATION_LABELS,
    create_approval_request,
    execute_recovery_simulation,
    get_allowed_operations,
    list_simulations,
    record_approval_decision,
    rollback_simulation,
)
from verification import verify_recovery_simulation

SEVERITY_COLORS = {
    "Critical": "#dc2626",
    "High": "#ea580c",
    "Medium": "#d97706",
    "Low": "#16a34a",
}

STATUS_BADGES = {
    "PASSED": "🟢 PASSED",
    "PASSED_WITH_WARNINGS": "🟡 PASSED WITH WARNINGS",
    "WARNING": "🟡 WARNING",
    "FAILED": "🔴 FAILED",
    "TRIGGERED": "🔴 TRIGGERED",
    "NOT_TRIGGERED": "🟢 NOT TRIGGERED",
    "APPROVED": "🟢 APPROVED",
    "REJECTED": "🔴 REJECTED",
    "PENDING": "🟡 PENDING",
    "SIMULATED": "🔵 SIMULATED",
    "ROLLED_BACK": "⚪ ROLLED BACK",
}


def _severity_badge_html(severity: str) -> str:
    color = SEVERITY_COLORS.get(severity, "#475569")
    return (
        f'<span style="background:{color};color:white;padding:3px 10px;'
        f'border-radius:12px;font-weight:600;font-size:0.85rem;">{severity}</span>'
    )


def _format_currency(value: Any) -> str:
    try:
        return f"${float(value):,.2f}"
    except (TypeError, ValueError):
        return "$0.00"


def _render_overview_tab(st: Any, state: dict[str, Any]) -> None:
    st.subheader("Executive Overview & Business Impact")

    incident_results = state.get("incident_results") or {}
    incidents = incident_results.get("incidents", [])
    summary = incident_results.get("summary", {})
    sev_counts = summary.get("severity_counts", {})
    impact_df: pd.DataFrame = state.get("business_impact_df", pd.DataFrame())
    audit_summary = get_audit_summary(state.get("audit_log_path", DEFAULT_AUDIT_LOG_PATH))

    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("Incidents Evaluated", summary.get("total_incidents_evaluated", len(incidents)))
    col2.metric("Triggered Incidents", summary.get("triggered_incident_count", 0))
    col3.metric("Critical", sev_counts.get("Critical", 0))
    col4.metric("High / Medium", sev_counts.get("High", 0) + sev_counts.get("Medium", 0))
    col5.metric("Audit Events", audit_summary.get("total_events", 0))

    st.warning(
        "**Business Impact Overlap Caution:** Per Member 2 & Member 3 handover notes, "
        "`INC-01` unloaded order revenue exposure (estimated via average order value) and "
        "`INC-03` unpaid order total (exact sum for `ORD0351`–`ORD0500`) should **not** be "
        "treated as guaranteed disjoint totals without run-level unloaded order ID mapping."
    )

    if not incidents:
        st.info("No incident detection results found. Run the integrated pipeline first.")
        return

    chart_col1, chart_col2 = st.columns(2)
    with chart_col1:
        st.markdown("#### Incidents by Severity")
        sev_order = ["Critical", "High", "Medium", "Low"]
        sev_data = pd.DataFrame(
            {"Severity": sev_order, "Count": [sev_counts.get(s, 0) for s in sev_order]}
        ).set_index("Severity")
        st.bar_chart(sev_data)

    with chart_col2:
        st.markdown("#### Affected Records by Incident")
        affected_df = pd.DataFrame(
            [
                {
                    "Incident": inc["incident_id"],
                    "Affected Records": int(inc.get("affected_records", 0)),
                }
                for inc in incidents
            ]
        ).set_index("Incident")
        st.bar_chart(affected_df)

    st.markdown("#### Incident Summary")
    inc_table = pd.DataFrame(
        [
            {
                "Incident ID": inc["incident_id"],
                "Incident Name": inc["incident_name"],
                "Status": STATUS_BADGES.get(inc["status"], inc["status"]),
                "Severity": inc["severity"],
                "Affected Records": inc.get("affected_records", 0),
                "Business Impact": inc.get("business_impact", ""),
            }
            for inc in incidents
        ]
    )
    st.dataframe(inc_table, use_container_width=True, hide_index=True)

    if not impact_df.empty:
        st.markdown("#### Business Impact Breakdown (Member 2 Source of Truth)")
        display_impact = impact_df.copy()
        for money_col in ["payment_amount_difference", "revenue_exposure"]:
            if money_col in display_impact.columns:
                display_impact[money_col] = display_impact[money_col].apply(_format_currency)
        st.dataframe(display_impact, use_container_width=True, hide_index=True)


def _render_diagnosis_tab(st: Any, state: dict[str, Any]) -> None:
    st.subheader("Incident Investigation & AI Root-Cause Diagnosis")

    incident_results = state.get("incident_results") or {}
    incidents = incident_results.get("incidents", [])
    diagnosis_report = state.get("ai_diagnosis_report") or {}
    recovery_report = state.get("recovery_report") or {}

    if not incidents:
        st.info("No incidents loaded. Run the integrated pipeline to populate diagnoses.")
        return

    diagnoses_by_id = {d["incident_id"]: d for d in diagnosis_report.get("diagnoses", [])}
    plans_by_id = {p["incident_id"]: p for p in recovery_report.get("recovery_plans", [])}

    options = [f"{inc['incident_id']} — {inc['incident_name']} ({inc['severity']})" for inc in incidents]
    selected_idx = st.selectbox("Select Incident", range(len(options)), format_func=lambda i: options[i])
    inc = incidents[selected_idx]
    inc_id = inc["incident_id"]
    diag_env = diagnoses_by_id.get(inc_id)
    plan = plans_by_id.get(inc_id)

    top1, top2, top3 = st.columns([1.2, 1, 1])
    with top1:
        st.markdown(f"### {inc_id}: {inc['incident_name']}")
        st.markdown(_severity_badge_html(inc["severity"]), unsafe_allow_html=True)
    with top2:
        st.metric("Status", inc["status"])
        st.metric("Affected Records", inc.get("affected_records", 0))
    with top3:
        if diag_env:
            st.metric("Diagnosis Mode", diag_env.get("mode", "FALLBACK"))
            st.metric("Confidence", diag_env.get("diagnosis", {}).get("confidence", "N/A"))

    st.info(f"**Business Impact:** {inc.get('business_impact', 'N/A')}")
    metrics_at_risk = inc.get("dashboard_metrics_at_risk", [])
    if metrics_at_risk:
        st.write("**Dashboard Metrics at Risk:** " + " · ".join(f"`{m}`" for m in metrics_at_risk))

    if diag_env:
        st.divider()
        st.markdown("#### Member 3 — AI / Fallback Root-Cause Diagnosis")
        st.caption(
            f"Validation status: `{diag_env.get('validation_status', 'UNKNOWN')}` | "
            f"Provider: `{diag_env.get('provider', 'deterministic_fallback')}`"
        )
        diag = diag_env.get("diagnosis", {})
        st.write(f"**Summary:** {diag.get('summary', '')}")
        st.write(f"**Likely Cause (Hypothesis):** {diag.get('likely_cause', '')}")

        ev_col, cause_col = st.columns(2)
        with ev_col:
            st.markdown("**Confirmed Evidence**")
            for item in diag_env.get("confirmed_evidence", []):
                st.markdown(f"- {item}")
        with cause_col:
            st.markdown("**Possible Causes (Unconfirmed)**")
            for item in diag_env.get("possible_causes", []):
                st.markdown(f"- {item}")

        rec_col, risk_col = st.columns(2)
        with rec_col:
            st.markdown("**Recommended Actions**")
            for action in diag.get("recommended_actions", []):
                st.markdown(f"- {action}")
        with risk_col:
            st.markdown("**Risks & Guardrails**")
            for risk in diag.get("risks", []):
                st.markdown(f"- {risk}")

        with st.expander("View Evidence References"):
            for ref in diag.get("evidence_refs", []):
                st.code(ref, language=None)

    if plan:
        st.divider()
        st.markdown("#### Member 3 — Ordered Recovery Plan (Recommend-Only)")
        st.caption(
            f"Execution mode: `{plan.get('execution_mode')}` | Executed automatically: `{plan.get('executed')}`"
        )
        plan_rows = [
            {
                "Order": a["order"],
                "Action ID": a["action_id"],
                "Action Name": a["action_name"],
                "Type": a["action_type"],
                "Human Approval Required": "Yes" if a["requires_human_approval"] else "No",
                "Allowed Operation": a.get("allowed_operation_ref") or "—",
                "Risk": a["risk"],
            }
            for a in plan.get("actions", [])
        ]
        st.dataframe(pd.DataFrame(plan_rows), use_container_width=True, hide_index=True)

    with st.expander("Inspect Raw Member 2 Evidence JSON"):
        st.json(inc.get("evidence", {}))

    recon_df: pd.DataFrame = state.get("reconciliation_df", pd.DataFrame())
    if inc_id == "INC-03" and not recon_df.empty:
        with st.expander("Inspect Payment Reconciliation Exceptions (Member 2)"):
            st.dataframe(recon_df.head(50), use_container_width=True, hide_index=True)


def _render_recovery_tab(st: Any, state: dict[str, Any]) -> None:
    st.subheader("Human-Approved Reversible Recovery Simulator")
    st.caption(
        "All simulations run in an isolated sandbox (`data/recovery_sim/`). "
        "Original `data/raw/` and `data/staging/` files are never modified."
    )

    incident_results = state.get("incident_results") or {}
    incidents = incident_results.get("incidents", [])
    incident_ids = [inc["incident_id"] for inc in incidents] or ["INC-01", "INC-02", "INC-03", "INC-04", "INC-05", "INC-06"]
    allowed_ops = get_allowed_operations()
    audit_path = state.get("audit_log_path", DEFAULT_AUDIT_LOG_PATH)

    if "pending_approval" not in st.session_state:
        st.session_state["pending_approval"] = None
    if "last_verification" not in st.session_state:
        st.session_state["last_verification"] = None
    if "verification_history" not in st.session_state:
        st.session_state["verification_history"] = []

    col_left, col_right = st.columns([1, 1])
    with col_left:
        st.markdown("#### Step 1: Select Incident & Recovery Operation")
        sel_incident = st.selectbox("Target Incident", incident_ids, key="sim_incident")
        sel_operation = st.selectbox(
            "Allowed Recovery Operation",
            allowed_ops,
            format_func=lambda op: f"{OPERATION_LABELS.get(op, op)} ({op})",
            key="sim_operation",
        )
        loaded_override = None
        inject_demo = False
        if sel_operation == "replay_batch_to_temporary_target":
            loaded_override = st.number_input(
                "Baseline Partial Loaded Rows (before replay)",
                min_value=0,
                max_value=500,
                value=320,
                step=10,
                help="Defaults to 320 to mirror RUN001 partial load in Member 1 data.",
            )
        else:
            inject_demo = st.checkbox(
                "Inject 3 synthetic test rows into isolated simulation copy (if dataset is currently clean)",
                value=True,
                help="Demonstrates dedup/quarantine reversibly without touching raw or staging files.",
            )

    with col_right:
        st.markdown("#### Step 2: Human Approval Gate (Required)")
        approver_name = st.text_input("Approver Name", value="Tanya (Member 4)", key="approver_name")
        approval_reason = st.text_area(
            "Approval / Rejection Rationale",
            value="Reviewed Member 2 evidence and Member 3 diagnosis; approved isolated reversible simulation.",
            height=90,
            key="approval_reason",
        )

        btn_approve, btn_reject = st.columns(2)
        if btn_approve.button("✅ Approve Recovery", use_container_width=True, type="primary"):
            if not approver_name.strip():
                st.error("Please enter an approver name.")
            else:
                req = create_approval_request(
                    incident_id=sel_incident,
                    operation=sel_operation,
                    requested_by="Incident Dashboard",
                    notes=approval_reason,
                )
                decided = record_approval_decision(
                    req,
                    approver=approver_name,
                    approved=True,
                    reason=approval_reason,
                    audit_log_path=audit_path,
                )
                st.session_state["pending_approval"] = decided
                st.success(f"Approved by {approver_name} (Request `{decided['request_id']}`).")

        if btn_reject.button("⛔ Reject Recovery", use_container_width=True):
            if not approver_name.strip():
                st.error("Please enter an approver name.")
            else:
                req = create_approval_request(
                    incident_id=sel_incident,
                    operation=sel_operation,
                    requested_by="Incident Dashboard",
                    notes=approval_reason,
                )
                decided = record_approval_decision(
                    req,
                    approver=approver_name,
                    approved=False,
                    reason=approval_reason,
                    audit_log_path=audit_path,
                )
                st.session_state["pending_approval"] = decided
                st.warning(f"Rejected by {approver_name}. Recovery execution remains blocked.")

    current_approval = st.session_state.get("pending_approval")
    is_matching_approved = bool(
        current_approval
        and current_approval.get("approved")
        and current_approval.get("incident_id") == sel_incident
        and current_approval.get("operation") == sel_operation
    )

    st.markdown("#### Step 3: Execute Isolated Recovery Simulation")
    if is_matching_approved:
        st.success(
            f"Gate OPEN — Approved for **{sel_incident}** / `{sel_operation}` "
            f"by **{current_approval['approver']}**."
        )
    else:
        st.info(
            "Gate LOCKED — Explicit human approval matching the selected incident and operation "
            "is required before execution."
        )

    if st.button(
        "▶️ Execute Reversible Recovery Simulation",
        disabled=not is_matching_approved,
        use_container_width=True,
    ):
        try:
            sim_record = execute_recovery_simulation(
                incident_id=sel_incident,
                operation=sel_operation,
                approval=current_approval,
                loaded_count_override=int(loaded_override) if loaded_override is not None else None,
                inject_demo_issues=inject_demo,
                audit_log_path=audit_path,
            )
            verification = verify_recovery_simulation(sim_record, audit_log_path=audit_path)
            st.session_state["last_verification"] = verification
            st.session_state["verification_history"].insert(0, verification)
            st.success(f"Simulation `{sim_record['sim_id']}` completed! {sim_record['summary']}")
            st.session_state["pending_approval"] = None
        except Exception as exc:
            st.error(f"Simulation blocked or failed: {exc}")

    st.divider()
    st.markdown("#### Simulation History & Rollback Controls")
    sims = list_simulations()
    if not sims:
        st.info("No simulations have been executed yet.")
        return

    for sim in sims[:10]:
        status_label = STATUS_BADGES.get(sim["status"], sim["status"])
        with st.expander(f"{sim['sim_id']} | {sim['incident_id']} | {sim['operation']} | {status_label}"):
            st.write(sim["summary"])
            m1, m2 = st.columns(2)
            m1.markdown("**Before Recovery**")
            m1.json(sim["metrics_before"])
            m2.markdown("**After Recovery**")
            m2.json(sim["metrics_after"])

            action_c1, action_c2 = st.columns(2)
            if action_c1.button(f"Run Verification ({sim['sim_id']})", key=f"verify_{sim['sim_id']}"):
                ver = verify_recovery_simulation(sim, audit_log_path=audit_path)
                st.session_state["last_verification"] = ver
                st.session_state["verification_history"].insert(0, ver)
                st.success(f"Verification {ver['overall_status']} ({ver['passed_count']} passed, {ver['failed_count']} failed).")

            if not sim.get("rolled_back"):
                if action_c2.button(f"↩️ Rollback ({sim['sim_id']})", key=f"rollback_{sim['sim_id']}"):
                    rolled = rollback_simulation(
                        sim["sim_id"],
                        actor=approver_name or "Operator",
                        reason="Manual rollback from dashboard",
                        audit_log_path=audit_path,
                    )
                    ver = verify_recovery_simulation(rolled, audit_log_path=audit_path)
                    st.session_state["last_verification"] = ver
                    st.session_state["verification_history"].insert(0, ver)
                    st.warning(f"Rolled back `{sim['sim_id']}` to pre-recovery snapshot.")
                    st.rerun()

            if sim.get("quarantine_path") and Path(sim["quarantine_path"]).exists():
                st.markdown("**Quarantined Records Preview**")
                st.dataframe(pd.read_csv(sim["quarantine_path"]).head(20), use_container_width=True, hide_index=True)


def _render_verification_tab(st: Any, state: dict[str, Any]) -> None:
    st.subheader("Post-Recovery Verification")
    history: list[dict[str, Any]] = st.session_state.get("verification_history", [])
    audit_path = state.get("audit_log_path", DEFAULT_AUDIT_LOG_PATH)

    if not history:
        st.info("Run a recovery simulation (or click **Run Verification** on an existing simulation) to inspect checks here.")
        sims = list_simulations()
        if sims:
            if st.button("Verify Latest Simulation"):
                ver = verify_recovery_simulation(sims[0], audit_log_path=audit_path)
                st.session_state["verification_history"] = [ver]
                st.rerun()
        return

    latest = history[0]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Overall Status", latest["overall_status"])
    c2.metric("Passed Checks", latest["passed_count"])
    c3.metric("Warnings", latest["warning_count"])
    c4.metric("Failed Checks", latest["failed_count"])

    st.markdown(f"**Latest Verification:** `{latest['verification_id']}` for simulation `{latest['sim_id']}` (`{latest['incident_id']}` / `{latest['operation']}`)")
    checks_df = pd.DataFrame(latest["checks"])
    if not checks_df.empty:
        checks_df["status"] = checks_df["status"].apply(lambda s: STATUS_BADGES.get(s, s))
        st.dataframe(checks_df, use_container_width=True, hide_index=True)

    if len(history) > 1:
        st.markdown("#### Previous Verification Runs (Session)")
        summary_df = pd.DataFrame(
            [
                {
                    "Verification ID": h["verification_id"],
                    "Sim ID": h["sim_id"],
                    "Incident": h["incident_id"],
                    "Operation": h["operation"],
                    "Sim Status": h.get("sim_status", ""),
                    "Overall": h["overall_status"],
                    "Passed": h["passed_count"],
                    "Warnings": h["warning_count"],
                    "Failed": h["failed_count"],
                    "Verified At": h["verified_at"],
                }
                for h in history
            ]
        )
        st.dataframe(summary_df, use_container_width=True, hide_index=True)


def _render_audit_tab(st: Any, state: dict[str, Any]) -> None:
    st.subheader("Recovery Audit History")
    audit_path = state.get("audit_log_path", DEFAULT_AUDIT_LOG_PATH)
    summary = get_audit_summary(audit_path)
    full_log = load_audit_log(audit_path)
    events = full_log.get("events", [])

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Total Events", summary["total_events"])
    c2.metric("Approved", summary["approvals_granted"])
    c3.metric("Rejected", summary["approvals_rejected"])
    c4.metric("Simulated", summary["simulations_executed"])
    c5.metric("Rolled Back", summary["simulations_rolled_back"])
    c6.metric("Verified", summary["verifications_completed"])

    f1, f2, f3 = st.columns(3)
    inc_filter = f1.selectbox("Filter by Incident", ["ALL", "INC-01", "INC-02", "INC-03", "INC-04", "INC-05", "INC-06", "ALL-PIPELINE"])
    type_options = ["ALL"] + sorted({e.get("event_type", "") for e in events if e.get("event_type")})
    type_filter = f2.selectbox("Filter by Event Type", type_options)
    dec_options = ["ALL"] + sorted({e.get("decision", "") for e in events if e.get("decision")})
    dec_filter = f3.selectbox("Filter by Decision", dec_options)

    filtered = filter_audit_log(
        incident_id=inc_filter,
        event_type=type_filter,
        decision=dec_filter,
        log_path=audit_path,
    )

    if not filtered:
        st.info("No audit events match the selected filters.")
    else:
        rows = [
            {
                "Event ID": e.get("event_id"),
                "Timestamp": e.get("timestamp"),
                "Event Type": e.get("event_type"),
                "Incident": e.get("incident_id"),
                "Operation": e.get("operation") or "—",
                "Actor": e.get("actor"),
                "Decision": e.get("decision"),
                "Status": e.get("status"),
                "Reason": e.get("reason", ""),
            }
            for e in reversed(filtered)
        ]
        df = pd.DataFrame(rows)
        st.dataframe(df, use_container_width=True, hide_index=True)

        dl1, dl2 = st.columns(2)
        dl1.download_button(
            "Download Audit Log (CSV)",
            data=df.to_csv(index=False).encode("utf-8"),
            file_name="recovery_audit_log.csv",
            mime="text/csv",
            use_container_width=True,
        )
        dl2.download_button(
            "Download Audit Log (JSON)",
            data=json.dumps(full_log, indent=2).encode("utf-8"),
            file_name="recovery_audit_log.json",
            mime="application/json",
            use_container_width=True,
        )


def _render_integration_tab(
    st: Any,
    state: dict[str, Any],
    run_pipeline_fn: Callable[[], dict[str, Any]] | None,
) -> None:
    st.subheader("All-4-Member Integration Status")
    integration = state.get("integration_status", {})

    rows = []
    for member, info in integration.items():
        rows.append(
            {
                "Module": member,
                "Status": "🟢 Ready" if info.get("ready") else "🔴 Missing",
                "Details": info.get("details", ""),
            }
        )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.markdown("#### Re-run Integrated Pipeline (Members 1 → 2 → 3 → 4)")
    st.caption(
        "Re-executes Member 2 deterministic incident detection and Member 3 AI/Fallback "
        "diagnosis over Member 1's existing raw datasets (raw files remain untouched)."
    )
    if run_pipeline_fn and st.button("🔄 Run Integrated Pipeline Refresh", type="primary"):
        with st.spinner("Running Member 2 detection & Member 3 AI diagnosis..."):
            result = run_pipeline_fn()
        st.success(
            f"Pipeline refresh completed — {result.get('triggered_incidents', 0)} triggered "
            f"incident(s) analyzed in `{result.get('ai_mode', 'FALLBACK')}` mode."
        )
        st.rerun()


def render_dashboard(
    state: dict[str, Any],
    *,
    run_pipeline_fn: Callable[[], dict[str, Any]] | None = None,
) -> None:
    """Render the complete Streamlit dashboard UI."""
    import streamlit as st

    st.set_page_config(
        page_title="Autonomous Data Pipeline Reliability Platform",
        page_icon="🛡️",
        layout="wide",
    )

    st.title("🛡️ Autonomous Data Pipeline Recovery & Reliability Platform")
    st.caption(
        "Integrated platform combining Member 1 (Data/Ingestion), Member 2 (Detection & Impact), "
        "Member 3 (AI Root-Cause Diagnosis), and Member 4 (Dashboard, Approval, Recovery Simulation, Verification & Audit)."
    )

    with st.sidebar:
        st.header("Platform Controls")
        status_map = state.get("integration_status", {})
        for label, info in status_map.items():
            icon = "🟢" if info.get("ready") else "🔴"
            st.markdown(f"{icon} **{label}**")
        st.divider()
        diag_mode = (state.get("ai_diagnosis_report") or {}).get("execution_mode", "FALLBACK")
        st.metric("AI Diagnosis Mode", diag_mode)
        st.caption("Safety Guarantee: No automatic recovery execution. Raw data is read-only.")

    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(
        [
            "📊 Overview & Impact",
            "🧠 Diagnosis & Plans",
            "🛠️ Recovery Simulator",
            "✅ Verification",
            "📜 Audit History",
            "🔗 Integration",
        ]
    )

    with tab1:
        _render_overview_tab(st, state)
    with tab2:
        _render_diagnosis_tab(st, state)
    with tab3:
        _render_recovery_tab(st, state)
    with tab4:
        _render_verification_tab(st, state)
    with tab5:
        _render_audit_tab(st, state)
    with tab6:
        _render_integration_tab(st, state, run_pipeline_fn)
