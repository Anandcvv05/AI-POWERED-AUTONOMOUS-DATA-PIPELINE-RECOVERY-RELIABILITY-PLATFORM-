# Member 3 -> Member 4 Handover Guide

**From:** Member 3 - AI Engineer  
**To:** Member 4 - Dashboard & Recovery Simulation  
**Branch:** `member3-ai-engine`

## Generated Artifacts

| File | Description |
| --- | --- |
| `reports/ai_diagnosis_report.json` | Validated A4 root-cause diagnosis for INC-01 through INC-06 with mode labels (`AI` / `FALLBACK`), evidence refs, confirmed evidence vs possible causes |
| `reports/recovery_recommendations.json` | Ordered, non-executing recovery action plans for INC-01 through INC-06 with preconditions, risk, rollback/containment, and human-approval gates |

## Safety Guarantees

- **No recovery execution:** Every plan sets `"execution_mode": "RECOMMEND_ONLY_NO_AUTO_EXECUTION"` and `"executed": false`.
- **Human approval required:** All `DATA_RECOVERY`, `PIPELINE_CONTROL`, and `GOVERNANCE_CHANGE` actions set `"requires_human_approval": true`.
- **No invented metrics:** Member 2's deterministic CSV/JSON outputs remain the single source of truth for numeric calculations and business impact.
- **No hardcoded credentials:** AI providers are configured solely via environment variables (`OPENAI_API_KEY`, `GEMINI_API_KEY` / `GOOGLE_API_KEY`, `ANTHROPIC_API_KEY`, optional `AI_PROVIDER`, `AI_MODEL`, `AI_BASE_URL`, `AI_MODE=fallback`).
- **Automatic fallback:** When AI is unavailable or returns malformed/ungrounded JSON, the engine safely falls back to deterministic rule-based explanations labeled `"mode": "FALLBACK"`.

## Python Integration Interface for Member 4

```python
from src.ai_diagnosis import (
    analyze_incident,
    generate_recovery_plan,
    validate_ai_response,
    generate_fallback_diagnosis,
)
from src.detection.metrics_generator import load_incident_results

results = load_incident_results("reports/incident_results.json")
inc01 = results["incidents"][0]

# 1. Analyze an incident (uses AI when configured, else validated FALLBACK)
diagnosis_envelope = analyze_incident(inc01)
print(diagnosis_envelope["mode"])                    # "AI" or "FALLBACK"
print(diagnosis_envelope["validation_status"])       # "VALID", "FALLBACK_NO_AI", "FALLBACK_AFTER_INVALID_AI_RESPONSE", etc.
print(diagnosis_envelope["diagnosis"]["confidence"]) # "High" | "Medium" | "Low"
print(diagnosis_envelope["confirmed_evidence"])      # Confirmed factual bullets
print(diagnosis_envelope["possible_causes"])         # Unconfirmed hypotheses

# 2. Generate ordered, non-executing recovery recommendations
plan = generate_recovery_plan(inc01)
for action in plan["actions"]:
    print(action["order"], action["action_id"], action["action_name"], "approval=", action["requires_human_approval"])

# 3. Validate any external/custom AI response against the A4 contract
validation = validate_ai_response(raw_json_or_dict, incident_data=inc01)
assert validation["is_valid"]

# 4. Generate deterministic fallback directly (strict 7-field A4 dict)
fallback_diag = generate_fallback_diagnosis(inc01)
```

## Regenerate Reports

```bash
python -m src.ai_diagnosis.ai_diagnosis
```

## A4 Structured Output Contract

Every `diagnosis` object in `reports/ai_diagnosis_report.json` (and every return value of `generate_fallback_diagnosis`) strictly contains:

- `incident_id` (`INC-01` .. `INC-06`)
- `summary` (confirmed evidence summary)
- `evidence_refs` (`list[str]`)
- `likely_cause` (evidence-based hypothesis, distinct from confirmed facts)
- `recommended_actions` (`list[str]`)
- `risks` (`list[str]`)
- `confidence` (`"High"` | `"Medium"` | `"Low"`)

## Recovery Action Schema

Every item in `recovery_plans[].actions` contains:

- `order` (`int`)
- `action_id`
- `action_name`
- `action_type` (`READ_ONLY_CHECK` | `DATA_RECOVERY` | `PIPELINE_CONTROL` | `GOVERNANCE_CHANGE`)
- `purpose`
- `preconditions` (`list[str]`)
- `expected_result`
- `risk`
- `rollback_or_containment`
- `requires_human_approval` (`bool`)
- `allowed_operation_ref` (matches `config/pipeline_config.json` `allowed_recovery_operations`, or `null`)

## Business Impact Overlap Caution

Per Member 2's handover notes (`MEMBER3_HANDOVER.md`), `INC-01` unloaded order revenue exposure (estimated via average order value) and `INC-03` unpaid order total (exact sum for `ORD0351`-`ORD0500`) should **not** be displayed as guaranteed disjoint totals without run-level unloaded order IDs.
