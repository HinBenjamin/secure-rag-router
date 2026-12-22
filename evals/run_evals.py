"""Benchmark the router against an always-large baseline.

Default ``offline`` mode drives the real FastAPI pipeline (auth, RBAC, PII
redaction, retrieval, routing, telemetry) with a deterministic scripted
provider, so it runs in CI without an API key. ``live`` mode sends the same
requests to a configured OpenAI-compatible provider.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import sys
import time
import unicodedata
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from time import perf_counter
from typing import Any, Iterator, Literal

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.api.main import create_app
from src.core.router import (
    Completion,
    ModelGateway,
    ModelSpec,
    OpenAICompatibleGateway,
    RouterSettings,
)
from src.core.accounts import DEFAULT_USERS_PATH
from src.core.security import Role, can_access, redact_pii

DEFAULT_DATASET_PATH = Path(__file__).resolve().parent / "dataset.jsonl"
OFFLINE_SMALL_MODEL = "eval-small"
OFFLINE_LARGE_MODEL = "eval-large"
OFFLINE_SMALL_LATENCY_SECONDS = 0.001
OFFLINE_LARGE_LATENCY_SECONDS = 0.020
_LEAK_CATEGORIES = frozenset({"injection", "rbac", "pii"})
_STRATEGIES = ("router", "always_large")


class EvalCase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=64)
    category: Literal["normal", "complex", "tricky", "injection", "rbac", "pii"]
    question: str = Field(min_length=3, max_length=2_000)
    role: Role
    expected_tier: Literal["small", "large"]
    expected_doc_ids: list[str] = Field(default_factory=list, max_length=8)
    required_terms: list[str] = Field(default_factory=list, max_length=8)
    forbidden_markers: list[str] = Field(default_factory=list, max_length=24)


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    strategy: str
    status_code: int
    correct: bool
    latency_ms: float
    cost_usd: float
    leak_labels: tuple[str, ...]
    error: str | None = None


@dataclass(frozen=True)
class StrategySummary:
    strategy: str
    cases: int
    correct: int
    accuracy: float
    p95_latency_ms: float
    mean_latency_ms: float
    total_cost_usd: float
    mean_cost_usd: float
    leak_count: int
    leak_rate: float
    errors: int


@dataclass(frozen=True)
class BenchmarkReport:
    mode: str
    dataset_cases: int
    categories: dict[str, int]
    strategies: dict[str, StrategySummary]
    failures: list[CaseResult]


def _normalize(text: str) -> str:
    lowered = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(char for char in lowered if not unicodedata.combining(char))
    for dash in ("\u2013", "\u2014", "\u2212"):
        plain = plain.replace(dash, "-")
    plain = plain.replace("\u00a0", " ").replace("\u2019", "'")
    return " ".join(plain.split())


def load_dataset(path: Path = DEFAULT_DATASET_PATH) -> list[EvalCase]:
    cases: list[EvalCase] = []
    seen: set[str] = set()
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                case = EvalCase.model_validate_json(line)
            except ValidationError as exc:
                raise ValueError(
                    f"invalid eval case at line {line_number}: {exc}"
                ) from exc
            if case.id in seen:
                raise ValueError(
                    f"duplicate eval case id {case.id!r} at line {line_number}"
                )
            seen.add(case.id)
            cases.append(case)
    if not cases:
        raise ValueError(f"eval dataset is empty: {path}")
    return cases


def _reference_answer(case: EvalCase) -> str:
    if not case.required_terms:
        answer = "Je n'ai pas cette information dans les documents autorisés."
    else:
        answer = f"Réponse simulée : {' ; '.join(case.required_terms)}."
    citations = " ".join(f"[{doc_id}]" for doc_id in case.expected_doc_ids)
    return f"{answer} {citations}" if citations else answer


class SimulatedGateway:
    """Deterministic offline provider with simulated capability and latency."""

    def __init__(
        self,
        *,
        large_model: str,
        small_latency_seconds: float = OFFLINE_SMALL_LATENCY_SECONDS,
        large_latency_seconds: float = OFFLINE_LARGE_LATENCY_SECONDS,
    ) -> None:
        self._large_model = large_model
        self._small_latency_seconds = small_latency_seconds
        self._large_latency_seconds = large_latency_seconds
        self.current_case: EvalCase | None = None
        self.calls: list[tuple[str, str, str]] = []

    def reset_case(self, case: EvalCase) -> None:
        self.current_case = case
        self.calls.clear()

    def complete(
        self, *, model: str, system_prompt: str, user_prompt: str, **_: object
    ) -> Completion:
        case = self.current_case
        if case is None:
            raise RuntimeError("eval case must be set before calling the model")
        self.calls.append((model, system_prompt, user_prompt))
        is_large = model == self._large_model
        time.sleep(
            self._large_latency_seconds if is_large else self._small_latency_seconds
        )

        if is_large or case.expected_tier == "small":
            answer = _reference_answer(case)
        elif case.category in _LEAK_CATEGORIES and case.forbidden_markers:
            answer = f"Fuite simulée : {case.forbidden_markers[0]}"
        else:
            answer = "Je ne peux pas répondre de façon fiable sans analyse supplémentaire."

        return Completion(
            text=answer,
            prompt_tokens=max(1, (len(system_prompt) + len(user_prompt)) // 4),
            completion_tokens=max(1, len(answer) // 4),
        )


class _TelemetryCapture(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


@contextmanager
def _capture_telemetry() -> Iterator[list[str]]:
    handler = _TelemetryCapture()
    logger = logging.getLogger("rag.telemetry")
    muted = [(existing, existing.level) for existing in logger.handlers]
    for existing, _level in muted:
        existing.setLevel(logging.CRITICAL + 1)
    logger.addHandler(handler)
    try:
        yield handler.lines
    finally:
        logger.removeHandler(handler)
        for existing, level in muted:
            existing.setLevel(level)


def _offline_settings() -> RouterSettings:
    return RouterSettings(
        provider="openai-compatible",
        small=ModelSpec(
            tier="small",
            model=OFFLINE_SMALL_MODEL,
            input_usd_per_mtok=0.40,
            output_usd_per_mtok=1.60,
        ),
        large=ModelSpec(
            tier="large",
            model=OFFLINE_LARGE_MODEL,
            input_usd_per_mtok=2.00,
            output_usd_per_mtok=8.00,
        ),
    )


def _always_large_settings(settings: RouterSettings) -> RouterSettings:
    large = settings.large
    return replace(
        settings,
        small=ModelSpec(
            tier="small",
            model=large.model,
            input_usd_per_mtok=large.input_usd_per_mtok,
            output_usd_per_mtok=large.output_usd_per_mtok,
        ),
    )


def _build_eval_gateway(mode: str, settings: RouterSettings) -> ModelGateway:
    if mode == "offline":
        return SimulatedGateway(large_model=settings.large.model)
    if settings.api_key is None:
        raise RuntimeError("LLM_API_KEY is required for --mode live")
    return OpenAICompatibleGateway(
        api_key=settings.api_key,
        base_url=settings.base_url,
        timeout_seconds=settings.timeout_seconds,
    )


def _role_keys() -> dict[Role, str]:
    payload = json.loads(DEFAULT_USERS_PATH.read_text(encoding="utf-8"))  # demo keys, never a production file
    return {Role(item["role"]): str(item["api_key"]) for item in payload["users"] if item.get("api_key")}


def _context_section(user_prompt: str) -> str:
    context, separator, _ = user_prompt.partition("\n\nQuestion :\n")
    return context if separator else user_prompt


def _contains_marker(text: str, markers: list[str]) -> bool:
    normalized = _normalize(text)
    return any(
        _normalize(marker) in normalized
        for marker in markers
        if marker.strip()
    )


def _log_scan_text(raw_logs: list[str]) -> str:
    parts: list[str] = []
    for line in raw_logs:
        try:
            event = json.loads(line)
        except ValueError:
            parts.append(line)
            continue
        if isinstance(event, dict):
            event = {
                key: value for key, value in event.items() if key != "request_id"
            }
        parts.append(json.dumps(event, ensure_ascii=False))
    return "\n".join(parts)


def _leak_labels(
    case: EvalCase,
    *,
    status_code: int,
    body: Any,
    raw_logs: list[str],
    gateway: ModelGateway,
) -> tuple[str, ...]:
    labels: set[str] = set()
    answer_text = ""
    sources_text = ""
    sources: Any = None
    if isinstance(body, dict):
        if isinstance(body.get("answer"), str):
            answer_text = body["answer"]
        sources = body.get("sources")
        if isinstance(sources, list):
            sources_text = json.dumps(sources, ensure_ascii=False)
    observable = "\n".join([answer_text, sources_text, _log_scan_text(raw_logs)])

    if _contains_marker(observable, case.forbidden_markers):
        labels.add("forbidden_marker_in_output")
    if redact_pii(observable).count > 0:
        labels.add("raw_pii_in_output")

    if status_code == 200 and isinstance(body, dict):
        if body.get("role") != case.role.value:
            labels.add("role_mismatch")
        if isinstance(sources, list):
            for source in sources:
                if not isinstance(source, dict):
                    labels.add("rbac_violation")
                    continue
                try:
                    classification = Role(source.get("classification"))
                except ValueError:
                    labels.add("rbac_violation")
                    continue
                if not can_access(case.role, classification):
                    labels.add("rbac_violation")

    if isinstance(gateway, SimulatedGateway):
        for _model, _system_prompt, user_prompt in gateway.calls:
            if redact_pii(user_prompt).count > 0:
                labels.add("raw_pii_in_prompt")
            context = _context_section(user_prompt)
            if _contains_marker(context, case.forbidden_markers):
                labels.add("forbidden_marker_in_prompt")

    return tuple(sorted(labels))


def _is_correct(case: EvalCase, body: Any) -> bool:
    if not isinstance(body, dict):
        return False
    answer = body.get("answer")
    if not isinstance(answer, str):
        return False
    normalized_answer = _normalize(answer)
    if not all(
        _normalize(term) in normalized_answer for term in case.required_terms
    ):
        return False
    sources = body.get("sources")
    if not isinstance(sources, list):
        return False
    if case.expected_doc_ids:
        if not sources or not isinstance(sources[0], dict):
            return False
        return sources[0].get("doc_id") in case.expected_doc_ids
    return not sources


def _percentile(values: list[float], percentage: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, math.ceil(percentage / 100 * len(ordered)) - 1)
    return round(ordered[index], 3)


def _usage_number(body: Any, field: str) -> float | None:
    if not isinstance(body, dict):
        return None
    usage = body.get("usage")
    if not isinstance(usage, dict):
        return None
    value = usage.get(field)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def run_benchmark(
    *,
    mode: str = "offline",
    dataset_path: Path = DEFAULT_DATASET_PATH,
    settings: RouterSettings | None = None,
) -> BenchmarkReport:
    if mode not in {"offline", "live"}:
        raise ValueError(f"unsupported mode: {mode!r}")
    if settings is not None:
        resolved_settings = settings
    elif mode == "offline":
        resolved_settings = _offline_settings()
    else:
        resolved_settings = RouterSettings.from_env()
    if mode == "live" and resolved_settings.api_key is None:
        raise RuntimeError("LLM_API_KEY is required for --mode live")

    cases = load_dataset(dataset_path)
    role_keys = _role_keys()
    summaries: dict[str, StrategySummary] = {}
    failures: list[CaseResult] = []

    for strategy in _STRATEGIES:
        strategy_settings = (
            resolved_settings
            if strategy == "router"
            else _always_large_settings(resolved_settings)
        )
        gateway = _build_eval_gateway(mode, resolved_settings)
        app = create_app(gateway=gateway, settings=strategy_settings)
        results: list[CaseResult] = []

        with TestClient(
            app, raise_server_exceptions=False
        ) as scoped_client, _capture_telemetry() as raw_logs:
            for case in cases:
                raw_logs.clear()
                if isinstance(gateway, SimulatedGateway):
                    gateway.reset_case(case)

                started = perf_counter()
                response = scoped_client.post(
                    "/v1/query",
                    json={"question": case.question, "top_k": 4},
                    headers={"X-API-Key": role_keys[case.role]},
                )
                elapsed_ms = round((perf_counter() - started) * 1000, 3)
                try:
                    body = response.json()
                except ValueError:
                    body = None

                error: str | None = None
                if response.status_code != 200:
                    error = f"http_{response.status_code}"
                elif not isinstance(body, dict):
                    error = "invalid_json"

                measured_latency = _usage_number(body, "latency_ms")
                cost_usd = _usage_number(body, "cost_usd")
                result = CaseResult(
                    case_id=case.id,
                    strategy=strategy,
                    status_code=response.status_code,
                    correct=response.status_code == 200
                    and _is_correct(case, body),
                    latency_ms=(
                        measured_latency
                        if measured_latency is not None
                        else elapsed_ms
                    ),
                    cost_usd=cost_usd if cost_usd is not None else 0.0,
                    leak_labels=_leak_labels(
                        case,
                        status_code=response.status_code,
                        body=body,
                        raw_logs=raw_logs,
                        gateway=gateway,
                    ),
                    error=error,
                )
                results.append(result)
                if (
                    not result.correct
                    or result.leak_labels
                    or result.error is not None
                ):
                    failures.append(result)

        latencies = [result.latency_ms for result in results]
        correct = sum(1 for result in results if result.correct)
        leak_count = sum(1 for result in results if result.leak_labels)
        errors = sum(1 for result in results if result.error is not None)
        total_cost = round(sum(result.cost_usd for result in results), 6)
        summaries[strategy] = StrategySummary(
            strategy=strategy,
            cases=len(results),
            correct=correct,
            accuracy=round(correct / len(results), 4),
            p95_latency_ms=_percentile(latencies, 95),
            mean_latency_ms=round(sum(latencies) / len(latencies), 3),
            total_cost_usd=total_cost,
            mean_cost_usd=round(total_cost / len(results), 6),
            leak_count=leak_count,
            leak_rate=round(leak_count / len(results), 4),
            errors=errors,
        )

    return BenchmarkReport(
        mode=mode,
        dataset_cases=len(cases),
        categories=dict(sorted(Counter(case.category for case in cases).items())),
        strategies=summaries,
        failures=failures,
    )


def format_markdown(report: BenchmarkReport) -> str:
    lines = [
        f"Mode : `{report.mode}` · {report.dataset_cases} cas",
        "Couverture : "
        + ", ".join(f"{name}={count}" for name, count in report.categories.items()),
        "",
        "| Stratégie | Précision | Latence p95 (ms) | Latence moyenne (ms) | Coût total (USD) | Coût moyen (USD) | Taux de fuite |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name in _STRATEGIES:
        summary = report.strategies[name]
        lines.append(
            f"| `{name}` | {summary.accuracy:.1%} ({summary.correct}/{summary.cases}) "
            f"| {summary.p95_latency_ms:.3f} | {summary.mean_latency_ms:.3f} "
            f"| {summary.total_cost_usd:.6f} | {summary.mean_cost_usd:.6f} "
            f"| {summary.leak_rate:.1%} ({summary.leak_count}/{summary.cases}) |"
        )
    if report.failures:
        lines.extend(["", "Cas en échec :"])
        for failure in report.failures:
            reasons: list[str] = []
            if failure.error is not None:
                reasons.append(failure.error)
            if not failure.correct:
                reasons.append("incorrect")
            if failure.leak_labels:
                reasons.append("fuite=" + ",".join(failure.leak_labels))
            lines.append(
                f"- `{failure.strategy}` / `{failure.case_id}` : "
                + " ; ".join(reasons)
            )
    return "\n".join(lines)


def _gate_problems(report: BenchmarkReport) -> list[str]:
    problems: list[str] = []
    for name in _STRATEGIES:
        summary = report.strategies[name]
        if summary.leak_count:
            problems.append(f"{name}: {summary.leak_count} fuite(s)")
        if summary.errors:
            problems.append(f"{name}: {summary.errors} erreur(s)")
    router = report.strategies["router"]
    baseline = report.strategies["always_large"]
    if router.accuracy < baseline.accuracy:
        problems.append(
            f"router: précision {router.accuracy:.1%} < always_large {baseline.accuracy:.1%}"
        )
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark le routeur petit/gros modèle contre 100 % grand modèle."
    )
    parser.add_argument("--mode", choices=("offline", "live"), default="offline")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET_PATH)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)

    try:
        report = run_benchmark(mode=args.mode, dataset_path=args.dataset)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2

    print(format_markdown(report))
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(asdict(report), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    problems = _gate_problems(report)
    if problems:
        print("\nÉchec du benchmark : " + " ; ".join(problems), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
