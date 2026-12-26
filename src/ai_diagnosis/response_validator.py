"""Advanced Requirement A4: AI Output Structured Contract & Grounding Validator.

Validates every AI (or fallback) diagnosis response against:
- Exact required fields:
  incident_id, summary, evidence_refs, likely_cause, recommended_actions, risks, confidence
- Valid JSON object structure (rejects malformed JSON, non-objects, missing/wrong types)
- Allowed confidence labels: High | Medium | Low
- Strict numeric grounding against deterministic Member 2 evidence (prevents invented metrics)
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from src.ai_diagnosis.prompt_templates import (
    REQUIRED_DIAGNOSIS_FIELDS,
    SUPPORTED_INCIDENT_IDS,
    VALID_CONFIDENCE_LEVELS,
)

CONTRACT_VERSION = "A4-v1.0"

_INCIDENT_ID_RE = re.compile(r"^INC-0[1-6]$")
_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)

# Strip non-metric identifiers before scanning prose for numeric literals.
_ISO_DATETIME_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?Z?\b")
_ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_TIME_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
_ID_TOKEN_RE = re.compile(
    r"\b(?:INC|RUN|ORD|PAY|PROD|ERR|REC|CUST|WH|TASK|SKU|INV|REQ|KEY|SLA|A|V|T|O|P|C|R)[-_]?\d+[A-Za-z0-9_-]*\b",
    re.IGNORECASE,
)
_FILE_VER_RE = re.compile(r"\bv\d+(?:\.\d+)*\b", re.IGNORECASE)
_ROLE_LABEL_RE = re.compile(r"\bMember\s+[1-4]\b", re.IGNORECASE)
_SHA_OR_CODE_RE = re.compile(r"\b[A-Za-z]{2,}\d+[A-Za-z0-9_]*\b")
_NUMERIC_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])(-?\d{1,3}(?:,\d{3})+|-?\d+)(?:\.(\d+))?(?:%|ms|s|x)?(?![A-Za-z0-9_])"
)
_TEXT_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_])(-?\d{1,3}(?:,\d{3})+|-?\d+)(?:\.(\d+))?(?:%|ms|s|x)?(?![A-Za-z0-9_])"
)


def extract_json_object(raw_response: Any) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """Parse a dict or JSON string (optionally fenced) into a JSON object dict."""
    if isinstance(raw_response, dict):
        return dict(raw_response), []
    if not isinstance(raw_response, str):
        return None, [
            f"Response must be a JSON string or dict, got {type(raw_response).__name__}."
        ]

    text = raw_response.strip()
    if not text:
        return None, ["Response string is empty."]

    fence_match = _CODE_FENCE_RE.match(text)
    if fence_match:
        text = fence_match.group(1).strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, [f"Malformed JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})."]

    if not isinstance(parsed, dict):
        return None, [f"Parsed JSON root must be an object/dict, got {type(parsed).__name__}."]

    return parsed, []


def _parse_number_match(int_part: str, frac_part: Optional[str]) -> Optional[float]:
    raw = int_part.replace(",", "")
    if frac_part is not None:
        raw = f"{raw}.{frac_part}"
    try:
        return float(raw)
    except ValueError:
        return None


def _strip_non_metric_tokens(text: str) -> str:
    cleaned = _ISO_DATETIME_RE.sub(" ", text)
    cleaned = _ISO_DATE_RE.sub(" ", cleaned)
    cleaned = _TIME_RE.sub(" ", cleaned)
    cleaned = _ROLE_LABEL_RE.sub(" ", cleaned)
    cleaned = _ID_TOKEN_RE.sub(" ", cleaned)
    cleaned = _FILE_VER_RE.sub(" ", cleaned)
    cleaned = _SHA_OR_CODE_RE.sub(" ", cleaned)
    return cleaned


def _collect_numbers_from_obj(obj: Any, values: Set[float]) -> None:
    """Recursively collect numeric values and numeric literals from trusted input data."""
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        values.add(float(obj))
        return
    if isinstance(obj, str):
        cleaned = _strip_non_metric_tokens(obj)
        for match in _TEXT_NUMBER_RE.finditer(cleaned):
            num = _parse_number_match(match.group(1), match.group(2))
            if num is not None:
                values.add(num)
        return
    if isinstance(obj, dict):
        for v in obj.values():
            _collect_numbers_from_obj(v, values)
        return
    if isinstance(obj, (list, tuple, set)):
        for item in obj:
            _collect_numbers_from_obj(item, values)


def extract_allowed_numbers(
    incident_data: Dict[str, Any],
    extra_context: Optional[Dict[str, Any]] = None,
) -> Set[float]:
    """Extract all grounded numeric values present in deterministic Member 2 input data."""
    values: Set[float] = set()
    _collect_numbers_from_obj(incident_data, values)
    if extra_context:
        _collect_numbers_from_obj(extra_context, values)
    return values


def _is_number_grounded(candidate: float, allowed: Set[float]) -> bool:
    for ref in allowed:
        if abs(candidate - ref) <= 1e-6:
            return True
        # Permit positive prose expressing the magnitude of a negative evidence metric
        # (e.g., "shortfall of 50.00" when evidence stores -50.0).
        if candidate >= 0 and ref < 0 and abs(candidate - abs(ref)) <= 1e-6:
            return True
        # Permit standard 2-decimal rounding match for identical floating-point quantities.
        if ref != 0 and abs(round(ref, 2) - candidate) <= 1e-6 and abs(candidate - ref) < 0.0051:
            return True
    return False


def _iter_prose_fields(response_obj: Dict[str, Any]) -> Iterable[Tuple[str, str]]:
    for key in ("summary", "likely_cause"):
        val = response_obj.get(key)
        if isinstance(val, str):
            yield key, val
    for list_key in ("recommended_actions", "risks"):
        items = response_obj.get(list_key)
        if isinstance(items, list):
            for idx, item in enumerate(items):
                if isinstance(item, str):
                    yield f"{list_key}[{idx}]", item


def find_ungrounded_numbers(
    response_obj: Dict[str, Any],
    incident_data: Dict[str, Any],
    extra_context: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Return numeric literals found in response prose that do not exist in incident_data."""
    allowed = extract_allowed_numbers(incident_data, extra_context=extra_context)
    ungrounded: List[str] = []
    seen: Set[str] = set()

    for _, text in _iter_prose_fields(response_obj):
        cleaned = _strip_non_metric_tokens(text)
        for match in _NUMERIC_TOKEN_RE.finditer(cleaned):
            token = match.group(0)
            num = _parse_number_match(match.group(1), match.group(2))
            if num is None:
                continue
            if not _is_number_grounded(num, allowed):
                if token not in seen:
                    seen.add(token)
                    ungrounded.append(token)
    return ungrounded


def _validate_string_list(
    obj: Dict[str, Any],
    field_name: str,
    errors: List[str],
    allow_empty: bool = True,
) -> Optional[List[str]]:
    value = obj.get(field_name)
    if not isinstance(value, list):
        errors.append(f"Field '{field_name}' must be a list of strings.")
        return None
    if not allow_empty and len(value) == 0:
        errors.append(f"Field '{field_name}' must contain at least one item.")
        return None
    cleaned: List[str] = []
    for idx, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            errors.append(f"Field '{field_name}[{idx}]' must be a non-empty string.")
            continue
        cleaned.append(item.strip())
    return cleaned


def validate_ai_response(
    response: Any,
    incident_data: Optional[Dict[str, Any]] = None,
    expected_incident_id: Optional[str] = None,
    extra_context: Optional[Dict[str, Any]] = None,
    strict_grounding: bool = True,
    require_evidence_refs: Optional[bool] = None,
) -> Dict[str, Any]:
    """Validate an AI diagnosis response against the A4 structured output contract.

    Returns a structured validation dictionary suitable for Member 4 dashboard logging:
    {
        "is_valid": bool,
        "errors": list[str],
        "warnings": list[str],
        "ungrounded_numbers": list[str],
        "validated_response": dict | None,
        "contract_version": "A4-v1.0",
    }
    """
    errors: List[str] = []
    warnings: List[str] = []
    ungrounded: List[str] = []

    parsed, parse_errors = extract_json_object(response)
    if parse_errors or parsed is None:
        return {
            "is_valid": False,
            "errors": parse_errors,
            "warnings": warnings,
            "ungrounded_numbers": ungrounded,
            "validated_response": None,
            "contract_version": CONTRACT_VERSION,
        }

    missing_fields = [field for field in REQUIRED_DIAGNOSIS_FIELDS if field not in parsed]
    if missing_fields:
        errors.append(f"Missing required field(s): {', '.join(missing_fields)}.")

    unexpected_fields = sorted(set(parsed.keys()) - set(REQUIRED_DIAGNOSIS_FIELDS))
    if unexpected_fields:
        warnings.append(
            f"Unexpected extra field(s) ignored in normalized output: {', '.join(unexpected_fields)}."
        )

    # incident_id
    incident_id_raw = parsed.get("incident_id")
    incident_id: Optional[str] = None
    if "incident_id" in parsed:
        if not isinstance(incident_id_raw, str) or not incident_id_raw.strip():
            errors.append("Field 'incident_id' must be a non-empty string.")
        else:
            incident_id = incident_id_raw.strip()
            expected_id = expected_incident_id or (
                str(incident_data.get("incident_id")).strip()
                if incident_data and incident_data.get("incident_id")
                else None
            )
            if expected_id and incident_id != expected_id:
                errors.append(
                    f"Field 'incident_id' ('{incident_id}') does not match expected '{expected_id}'."
                )
            elif not expected_id and not _INCIDENT_ID_RE.match(incident_id):
                warnings.append(
                    f"Field 'incident_id' ('{incident_id}') is outside standard set {SUPPORTED_INCIDENT_IDS}."
                )

    # summary & likely_cause
    summary_raw = parsed.get("summary")
    summary: Optional[str] = None
    if "summary" in parsed:
        if not isinstance(summary_raw, str) or not summary_raw.strip():
            errors.append("Field 'summary' must be a non-empty string.")
        else:
            summary = summary_raw.strip()

    likely_cause_raw = parsed.get("likely_cause")
    likely_cause: Optional[str] = None
    if "likely_cause" in parsed:
        if not isinstance(likely_cause_raw, str) or not likely_cause_raw.strip():
            errors.append("Field 'likely_cause' must be a non-empty string.")
        else:
            likely_cause = likely_cause_raw.strip()

    # evidence_refs
    has_nonempty_input_evidence = bool(
        incident_data
        and isinstance(incident_data.get("evidence"), dict)
        and len(incident_data["evidence"]) > 0
    )
    must_have_refs = (
        require_evidence_refs
        if require_evidence_refs is not None
        else has_nonempty_input_evidence
    )
    evidence_refs: Optional[List[str]] = None
    if "evidence_refs" in parsed:
        evidence_refs = _validate_string_list(
            parsed,
            "evidence_refs",
            errors,
            allow_empty=not must_have_refs,
        )

    # recommended_actions & risks
    recommended_actions: Optional[List[str]] = None
    if "recommended_actions" in parsed:
        recommended_actions = _validate_string_list(
            parsed,
            "recommended_actions",
            errors,
            allow_empty=False,
        )

    risks: Optional[List[str]] = None
    if "risks" in parsed:
        risks = _validate_string_list(
            parsed,
            "risks",
            errors,
            allow_empty=False,
        )

    # confidence
    confidence_raw = parsed.get("confidence")
    confidence: Optional[str] = None
    if "confidence" in parsed:
        if not isinstance(confidence_raw, str) or confidence_raw not in VALID_CONFIDENCE_LEVELS:
            errors.append(
                f"Invalid 'confidence' label {confidence_raw!r}. "
                f"Expected exact string in {list(VALID_CONFIDENCE_LEVELS)}."
            )
        else:
            confidence = confidence_raw

    # Grounding check against deterministic Member 2 incident metrics
    if incident_data is not None and not missing_fields:
        ungrounded = find_ungrounded_numbers(
            parsed,
            incident_data,
            extra_context=extra_context,
        )
        if ungrounded:
            msg = (
                "Response contains ungrounded/possibly invented numeric value(s) not present in "
                f"deterministic evidence: {', '.join(ungrounded)}."
            )
            if strict_grounding:
                errors.append(msg)
            else:
                warnings.append(msg)

    is_valid = len(errors) == 0
    normalized: Optional[Dict[str, Any]] = None
    if is_valid:
        normalized = {
            "incident_id": incident_id,
            "summary": summary,
            "evidence_refs": evidence_refs,
            "likely_cause": likely_cause,
            "recommended_actions": recommended_actions,
            "risks": risks,
            "confidence": confidence,
        }

    return {
        "is_valid": is_valid,
        "errors": errors,
        "warnings": warnings,
        "ungrounded_numbers": ungrounded,
        "validated_response": normalized,
        "contract_version": CONTRACT_VERSION,
    }
