"""Structured JSON telemetry for query outcomes.

Events never include raw questions, answers, or context; only identifiers,
routing metadata, usage, cost, latency, and error classification.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Any

_LOGGER = logging.getLogger("rag.telemetry")
if not _LOGGER.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    _LOGGER.addHandler(_handler)
_LOGGER.setLevel(logging.INFO)
_LOGGER.propagate = False


def _emit(level: str, event: str, fields: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": level,
        "event": event,
        **fields,
    }
    line = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    if level == "error":
        _LOGGER.error(line)
    else:
        _LOGGER.info(line)
    return payload


def log_query_completed(
    *,
    request_id: str,
    role: str,
    tier: str,
    model: str,
    prompt_version: str,
    fallback_used: bool,
    reason: str,
    prompt_tokens: int,
    completion_tokens: int,
    cost_usd: float,
    latency_ms: float,
    source_count: int,
    pii_redaction_count: int,
) -> dict[str, Any]:
    return _emit(
        "info",
        "query.completed",
        {
            "request_id": request_id,
            "role": role,
            "tier": tier,
            "model": model,
            "prompt_version": prompt_version,
            "fallback_used": fallback_used,
            "reason": reason,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "cost_usd": cost_usd,
            "latency_ms": latency_ms,
            "source_count": source_count,
            "pii_redaction_count": pii_redaction_count,
        },
    )


def log_query_failed(
    *,
    request_id: str,
    role: str,
    error_type: str,
    latency_ms: float,
    error_model: str | None = None,
    error_status: int | None = None,
) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "request_id": request_id,
        "role": role,
        "error_type": error_type,
        "latency_ms": latency_ms,
    }
    if error_model is not None:
        fields["error_model"] = error_model
    if error_status is not None:
        fields["error_status"] = error_status
    return _emit("error", "query.failed", fields)


def log_search_completed(
    *, request_id: str, role: str, total: int, latency_ms: float
) -> dict[str, Any]:
    # The query text is never logged.
    return _emit(
        "info",
        "search.completed",
        {"request_id": request_id, "role": role, "total": total, "latency_ms": latency_ms},
    )
