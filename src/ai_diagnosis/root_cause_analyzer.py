"""AI root cause analyzer with provider auto-detection and safe fallback mode.

Supports environment-configured providers with zero hardcoded credentials:
- OPENAI_API_KEY (optional OPENAI_MODEL / AI_MODEL, OPENAI_BASE_URL / AI_BASE_URL)
- GEMINI_API_KEY or GOOGLE_API_KEY (optional GEMINI_MODEL / AI_MODEL)
- ANTHROPIC_API_KEY (optional ANTHROPIC_MODEL / AI_MODEL)

Optional overrides:
- AI_MODE=fallback|offline  -> force deterministic fallback mode
- AI_PROVIDER=openai|gemini|anthropic|openai_compatible
- AI_TIMEOUT_SECONDS (default: 15)

When no provider is configured, unreachable, times out, or returns invalid/ungrounded
output that fails the A4 contract validator, this module safely returns a validated
deterministic fallback diagnosis clearly labeled with mode="FALLBACK".
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from src.ai_diagnosis.fallback_engine import (
    build_fallback_bundle,
    extract_evidence_separation,
)
from src.ai_diagnosis.prompt_templates import build_messages
from src.ai_diagnosis.response_validator import validate_ai_response

LLMCallable = Callable[[List[Dict[str, str]]], Any]


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _get_timeout_seconds() -> float:
    raw = os.environ.get("AI_TIMEOUT_SECONDS", "15").strip()
    try:
        val = float(raw)
        return val if val > 0 else 15.0
    except ValueError:
        return 15.0


def _sanitize_error_message(message: str) -> str:
    """Redact any configured API key values if they accidentally appear in an exception."""
    sanitized = message
    for env_name in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY"):
        secret = os.environ.get(env_name, "").strip()
        if secret:
            sanitized = sanitized.replace(secret, "[REDACTED]")
    return sanitized


def check_ai_service_availability() -> Dict[str, Any]:
    """Inspect environment configuration to determine if an AI provider is available.

    Never returns credential values.
    """
    ai_mode = os.environ.get("AI_MODE", "auto").strip().lower()
    if ai_mode in {"fallback", "offline", "disabled", "none"}:
        return {
            "available": False,
            "mode": "FALLBACK",
            "provider": "deterministic_fallback",
            "model": None,
            "configured_env_var": "AI_MODE",
            "reason": f"AI_MODE is set to '{ai_mode}'; using deterministic fallback mode.",
        }

    preferred = os.environ.get("AI_PROVIDER", "").strip().lower()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    google_key = os.environ.get("GOOGLE_API_KEY", "").strip()
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()

    def _openai_info() -> Dict[str, Any]:
        return {
            "available": True,
            "mode": "AI",
            "provider": "openai_compatible" if preferred == "openai_compatible" else "openai",
            "model": (
                os.environ.get("OPENAI_MODEL")
                or os.environ.get("AI_MODEL")
                or "gpt-4o-mini"
            ).strip(),
            "configured_env_var": "OPENAI_API_KEY",
            "reason": "OPENAI_API_KEY is configured in environment.",
        }

    def _gemini_info() -> Dict[str, Any]:
        env_var = "GEMINI_API_KEY" if gemini_key else "GOOGLE_API_KEY"
        return {
            "available": True,
            "mode": "AI",
            "provider": "gemini",
            "model": (
                os.environ.get("GEMINI_MODEL")
                or os.environ.get("AI_MODEL")
                or "gemini-2.0-flash"
            ).strip(),
            "configured_env_var": env_var,
            "reason": f"{env_var} is configured in environment.",
        }

    def _anthropic_info() -> Dict[str, Any]:
        return {
            "available": True,
            "mode": "AI",
            "provider": "anthropic",
            "model": (
                os.environ.get("ANTHROPIC_MODEL")
                or os.environ.get("AI_MODEL")
                or "claude-3-5-sonnet-latest"
            ).strip(),
            "configured_env_var": "ANTHROPIC_API_KEY",
            "reason": "ANTHROPIC_API_KEY is configured in environment.",
        }

    if preferred in {"openai", "openai_compatible"}:
        if openai_key:
            return _openai_info()
        return {
            "available": False,
            "mode": "FALLBACK",
            "provider": "deterministic_fallback",
            "model": None,
            "configured_env_var": None,
            "reason": f"AI_PROVIDER='{preferred}' requested but OPENAI_API_KEY is not set.",
        }
    if preferred == "gemini":
        if gemini_key or google_key:
            return _gemini_info()
        return {
            "available": False,
            "mode": "FALLBACK",
            "provider": "deterministic_fallback",
            "model": None,
            "configured_env_var": None,
            "reason": "AI_PROVIDER='gemini' requested but GEMINI_API_KEY/GOOGLE_API_KEY is not set.",
        }
    if preferred == "anthropic":
        if anthropic_key:
            return _anthropic_info()
        return {
            "available": False,
            "mode": "FALLBACK",
            "provider": "deterministic_fallback",
            "model": None,
            "configured_env_var": None,
            "reason": "AI_PROVIDER='anthropic' requested but ANTHROPIC_API_KEY is not set.",
        }

    if openai_key:
        return _openai_info()
    if gemini_key or google_key:
        return _gemini_info()
    if anthropic_key:
        return _anthropic_info()

    return {
        "available": False,
        "mode": "FALLBACK",
        "provider": "deterministic_fallback",
        "model": None,
        "configured_env_var": None,
        "reason": (
            "No AI API key configured in environment "
            "(checked OPENAI_API_KEY, GEMINI_API_KEY, GOOGLE_API_KEY, ANTHROPIC_API_KEY)."
        ),
    }


def _http_post_json(
    url: str,
    headers: Dict[str, str],
    payload: Dict[str, Any],
    timeout_seconds: float,
) -> Dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url=url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw)


def _call_openai(messages: List[Dict[str, str]], model: str, timeout: float) -> str:
    api_key = os.environ["OPENAI_API_KEY"].strip()
    base_url = (
        os.environ.get("OPENAI_BASE_URL")
        or os.environ.get("AI_BASE_URL")
        or "https://api.openai.com/v1"
    ).rstrip("/")
    data = _http_post_json(
        url=f"{base_url}/chat/completions",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        payload={
            "model": model,
            "messages": messages,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
        },
        timeout_seconds=timeout,
    )
    return str(data["choices"][0]["message"]["content"])


def _call_gemini(messages: List[Dict[str, str]], model: str, timeout: float) -> str:
    api_key = (
        os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    ).strip()
    system_text = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    user_text = "\n\n".join(m["content"] for m in messages if m["role"] == "user")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        f"?key={api_key}"
    )
    data = _http_post_json(
        url=url,
        headers={"Content-Type": "application/json"},
        payload={
            "system_instruction": {"parts": [{"text": system_text}]},
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
            },
        },
        timeout_seconds=timeout,
    )
    return str(data["candidates"][0]["content"]["parts"][0]["text"])


def _call_anthropic(messages: List[Dict[str, str]], model: str, timeout: float) -> str:
    api_key = os.environ["ANTHROPIC_API_KEY"].strip()
    system_text = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    user_messages = [m for m in messages if m["role"] != "system"]
    data = _http_post_json(
        url="https://api.anthropic.com/v1/messages",
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        payload={
            "model": model,
            "max_tokens": 1024,
            "temperature": 0.0,
            "system": system_text,
            "messages": user_messages,
        },
        timeout_seconds=timeout,
    )
    return str(data["content"][0]["text"])


def _invoke_configured_provider(
    availability: Dict[str, Any],
    messages: List[Dict[str, str]],
) -> str:
    provider = availability["provider"]
    model = str(availability["model"])
    timeout = _get_timeout_seconds()
    if provider in {"openai", "openai_compatible"}:
        return _call_openai(messages, model, timeout)
    if provider == "gemini":
        return _call_gemini(messages, model, timeout)
    if provider == "anthropic":
        return _call_anthropic(messages, model, timeout)
    raise RuntimeError(f"Unsupported AI provider '{provider}'.")


def _compact_validation(validation: Dict[str, Any]) -> Dict[str, Any]:
    """Drop duplicated validated_response from envelope metadata."""
    return {k: v for k, v in validation.items() if k != "validated_response"}


def _fallback_envelope(
    incident_data: Dict[str, Any],
    fallback_reason: str,
    validation_status: str,
    ai_available: bool,
    provider: str,
    model: Optional[str],
    extra_context: Optional[Dict[str, Any]] = None,
    rejected_ai_validation: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    diagnosis, confirmed_evidence, possible_causes = build_fallback_bundle(
        incident_data,
        fallback_reason=fallback_reason,
        extra_context=extra_context,
    )
    incident_id = diagnosis["incident_id"]
    fallback_validation = _compact_validation(
        validate_ai_response(
            diagnosis,
            incident_data=incident_data,
            expected_incident_id=incident_id if incident_id != "UNKNOWN" else None,
            extra_context=extra_context,
            strict_grounding=True,
        )
    )
    validation_record = (
        _compact_validation(rejected_ai_validation)
        if rejected_ai_validation is not None
        else fallback_validation
    )
    triggered = (
        bool(incident_data["triggered"])
        if isinstance(incident_data, dict) and "triggered" in incident_data
        else str((incident_data or {}).get("status", "")).upper() == "TRIGGERED"
    )
    envelope: Dict[str, Any] = {
        "incident_id": incident_id,
        "incident_name": str((incident_data or {}).get("incident_name", incident_id)),
        "status": "TRIGGERED" if triggered else "NOT_TRIGGERED",
        "triggered": triggered,
        "severity": str((incident_data or {}).get("severity", "Low")),
        "mode": "FALLBACK",
        "provider": provider,
        "model": model,
        "ai_available": ai_available,
        "fallback_reason": fallback_reason,
        "validation_status": validation_status,
        "validation": validation_record,
        "diagnosis": diagnosis,
        "confirmed_evidence": confirmed_evidence,
        "possible_causes": possible_causes,
        "analyzed_at": _now_iso(),
    }
    if rejected_ai_validation is not None:
        envelope["fallback_validation"] = fallback_validation
    return envelope


def analyze_root_cause(
    incident_data: Dict[str, Any],
    llm_callable: Optional[LLMCallable] = None,
    extra_context: Optional[Dict[str, Any]] = None,
    force_fallback: bool = False,
) -> Dict[str, Any]:
    """Run AI root cause diagnosis with strict A4 validation and safe fallback."""
    if not isinstance(incident_data, dict):
        return _fallback_envelope(
            incident_data={},
            fallback_reason="Invalid incident_data payload (expected dict).",
            validation_status="FALLBACK_INVALID_INPUT",
            ai_available=False,
            provider="deterministic_fallback",
            model=None,
        )

    if force_fallback:
        return _fallback_envelope(
            incident_data=incident_data,
            fallback_reason="Fallback mode explicitly requested by caller.",
            validation_status="FALLBACK_FORCED",
            ai_available=False,
            provider="deterministic_fallback",
            model=None,
            extra_context=extra_context,
        )

    if llm_callable is not None:
        availability = {
            "available": True,
            "mode": "AI",
            "provider": "custom_callable",
            "model": getattr(llm_callable, "__name__", "custom_callable"),
            "reason": "Caller supplied llm_callable.",
        }
    else:
        availability = check_ai_service_availability()

    if not availability["available"]:
        return _fallback_envelope(
            incident_data=incident_data,
            fallback_reason=availability["reason"],
            validation_status="FALLBACK_NO_AI",
            ai_available=False,
            provider="deterministic_fallback",
            model=None,
            extra_context=extra_context,
        )

    messages = build_messages(incident_data, extra_context=extra_context)
    try:
        raw_response = (
            llm_callable(messages)
            if llm_callable is not None
            else _invoke_configured_provider(availability, messages)
        )
    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError, RuntimeError, Exception) as exc:
        safe_msg = _sanitize_error_message(str(exc))
        return _fallback_envelope(
            incident_data=incident_data,
            fallback_reason=f"AI service call failed ({type(exc).__name__}: {safe_msg})",
            validation_status="FALLBACK_AI_ERROR",
            ai_available=False,
            provider="deterministic_fallback",
            model=availability.get("model"),
            extra_context=extra_context,
        )

    incident_id = str(incident_data.get("incident_id", "")).strip() or None
    validation = validate_ai_response(
        raw_response,
        incident_data=incident_data,
        expected_incident_id=incident_id,
        extra_context=extra_context,
        strict_grounding=True,
    )
    if not validation["is_valid"]:
        reason = (
            "AI response rejected by A4 contract validator: "
            + "; ".join(validation["errors"])
        )
        return _fallback_envelope(
            incident_data=incident_data,
            fallback_reason=reason,
            validation_status="FALLBACK_AFTER_INVALID_AI_RESPONSE",
            ai_available=True,
            provider="deterministic_fallback",
            model=availability.get("model"),
            extra_context=extra_context,
            rejected_ai_validation=validation,
        )

    confirmed_evidence, possible_causes = extract_evidence_separation(
        incident_data,
        extra_context=extra_context,
    )
    triggered = (
        bool(incident_data["triggered"])
        if "triggered" in incident_data
        else str(incident_data.get("status", "")).upper() == "TRIGGERED"
    )
    return {
        "incident_id": validation["validated_response"]["incident_id"],
        "incident_name": str(incident_data.get("incident_name", incident_id or "UNKNOWN")),
        "status": "TRIGGERED" if triggered else "NOT_TRIGGERED",
        "triggered": triggered,
        "severity": str(incident_data.get("severity", "Low")),
        "mode": "AI",
        "provider": availability["provider"],
        "model": availability.get("model"),
        "ai_available": True,
        "fallback_reason": None,
        "validation_status": "VALID",
        "validation": _compact_validation(validation),
        "diagnosis": validation["validated_response"],
        "confirmed_evidence": confirmed_evidence,
        "possible_causes": possible_causes,
        "analyzed_at": _now_iso(),
    }
