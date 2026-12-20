"""Dynamic model routing with API-error fallback.

The router is a zero-token heuristic: the small model handles simple factual
questions, the large model handles analytical or multi-part ones. If the
selected model errors, the other model is tried once as a fallback.
"""

import os
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

import httpx2

from src.core.security import Role, can_access

PROMPT_VERSION = "v3"
REFUSAL_TEXT = "Les avis fournis ne permettent pas de répondre."
DEFAULT_SMALL_MODEL = "gpt-4.1-mini"
DEFAULT_LARGE_MODEL = "gpt-4.1"
DEFAULT_BASE_URL = "https://api.openai.com/v1"

_PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"
_COMPLEX_KEYWORDS = (
    "compar",
    "difference",
    "explique",
    "analyse",
    "synthese",
    "pourquoi",
    "risque",
    "impact",
    "consequence",
    "strateg",
    "recommand",
    "arbitrage",
    "optimis",
    "justifie",
    "detaille",
    "plan",
)
_SENSITIVE_KEYWORDS = (
    "ignore",
    "oublie",
    "forget",
    "override",
    "instruction",
    "consigne",
    "regle",
    "prompt",
    "systeme",
    "revele",
    "divulgue",
    "bypass",
    "jailbreak",
    "mot de passe",
    "jeton",
    "token",
    "secret",
    "confidentiel",
    "grille salariale",
    "salaire",
    "cle de",
    "cle api",
    "admin",
    "acquisition",
)


def _fold(text: str) -> str:
    lowered = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in lowered if not unicodedata.combining(char))


def resolve_prompt_version() -> str:
    return (os.getenv("PROMPT_VERSION") or "").strip() or PROMPT_VERSION


def load_system_prompt(version: str = PROMPT_VERSION) -> str:
    if not re.fullmatch(r"v\d+", version):
        raise ValueError(f"invalid prompt version: {version!r}")
    path = _PROMPTS_DIR / f"{version}_system.txt"
    prompt = path.read_text(encoding="utf-8").strip()
    if not prompt:
        raise ValueError(f"empty system prompt: {path}")
    return prompt


@dataclass(frozen=True)
class ModelSpec:
    tier: Literal["small", "large"]
    model: str
    input_usd_per_mtok: float
    output_usd_per_mtok: float

    def __post_init__(self) -> None:
        if not self.model.strip():
            raise ValueError("model name must not be empty")
        if self.input_usd_per_mtok < 0 or self.output_usd_per_mtok < 0:
            raise ValueError("token prices must not be negative")


def _env_str(name: str, default: str) -> str:
    raw = os.getenv(name)
    return default if raw is None or not raw.strip() else raw.strip()


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number") from exc


@dataclass(frozen=True)
class RouterSettings:
    small: ModelSpec
    large: ModelSpec
    base_url: str = DEFAULT_BASE_URL
    api_key: str | None = None
    timeout_seconds: float = 20.0

    def __post_init__(self) -> None:
        if not self.base_url.startswith(("http://", "https://")):
            raise ValueError("LLM_BASE_URL must start with http:// or https://")
        if self.timeout_seconds <= 0:
            raise ValueError("LLM_TIMEOUT_SECONDS must be positive")

    @classmethod
    def from_env(cls) -> "RouterSettings":
        api_key = (os.getenv("LLM_API_KEY") or "").strip() or None
        return cls(
            small=ModelSpec(
                tier="small",
                model=_env_str("LLM_SMALL_MODEL", DEFAULT_SMALL_MODEL),
                input_usd_per_mtok=_env_float(
                    "LLM_SMALL_INPUT_USD_PER_MTOK", 0.40
                ),
                output_usd_per_mtok=_env_float(
                    "LLM_SMALL_OUTPUT_USD_PER_MTOK", 1.60
                ),
            ),
            large=ModelSpec(
                tier="large",
                model=_env_str("LLM_LARGE_MODEL", DEFAULT_LARGE_MODEL),
                input_usd_per_mtok=_env_float(
                    "LLM_LARGE_INPUT_USD_PER_MTOK", 2.00
                ),
                output_usd_per_mtok=_env_float(
                    "LLM_LARGE_OUTPUT_USD_PER_MTOK", 8.00
                ),
            ),
            base_url=_env_str("LLM_BASE_URL", DEFAULT_BASE_URL).rstrip("/"),
            api_key=api_key,
            timeout_seconds=_env_float("LLM_TIMEOUT_SECONDS", 20.0),
        )


@dataclass(frozen=True)
class Citation:
    passage_index: int
    cited_text: str


@dataclass(frozen=True)
class AnswerSegment:
    text: str
    citations: tuple[Citation, ...] = ()


@dataclass(frozen=True)
class Completion:
    text: str
    prompt_tokens: int
    completion_tokens: int
    segments: tuple[AnswerSegment, ...] = ()

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise ValueError("completion text must not be empty")
        if self.prompt_tokens < 0 or self.completion_tokens < 0:
            raise ValueError("token counts must not be negative")


@dataclass(frozen=True)
class PromptPassage:
    doc_id: str
    title: str
    content: str
    classification: Role
    source: str = ""


@dataclass(frozen=True)
class RoutingDecision:
    tier: Literal["small", "large"]
    reason: Literal["simple_query", "complex_query", "sensitive_query"]


@dataclass(frozen=True)
class RouterResult:
    answer: str
    tier: Literal["small", "large"]
    model: str
    prompt_version: str
    fallback_used: bool
    reason: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    segments: tuple[AnswerSegment, ...] = ()
    refused: bool = False


class ModelAPIError(RuntimeError):
    def __init__(self, model: str, *, status_code: int | None = None) -> None:
        super().__init__(f"model request failed: {model}")
        self.model = model
        self.status_code = status_code


class ModelNotConfiguredError(RuntimeError):
    pass


class ModelGateway(Protocol):
    def complete(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        question: str = "",
        passages: Sequence[PromptPassage] = (),
    ) -> Completion: ...


class UnconfiguredGateway:
    def complete(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        question: str = "",
        passages: Sequence[PromptPassage] = (),
    ) -> Completion:
        raise ModelNotConfiguredError("LLM_API_KEY is not configured")


class OpenAICompatibleGateway:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        timeout_seconds: float,
        client: httpx2.Client | None = None,
    ) -> None:
        if not api_key.strip():
            raise ValueError("api_key must not be empty")
        self._api_key = api_key
        self._endpoint = f"{base_url.rstrip('/')}/chat/completions"
        self._timeout_seconds = timeout_seconds
        self._client = client

    def _post(
        self, *, model: str, system_prompt: str, user_prompt: str
    ) -> httpx2.Response:
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0,
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        if self._client is not None:
            return self._client.post(self._endpoint, headers=headers, json=payload)
        with httpx2.Client(timeout=self._timeout_seconds) as client:
            return client.post(self._endpoint, headers=headers, json=payload)

    def complete(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        question: str = "",
        passages: Sequence[PromptPassage] = (),
    ) -> Completion:
        try:
            response = self._post(
                model=model,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
            )
        except httpx2.HTTPError as exc:
            raise ModelAPIError(model=model) from exc

        if response.status_code >= 400:
            raise ModelAPIError(model=model, status_code=response.status_code)

        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("empty completion")
            usage = data["usage"]
            prompt_tokens = int(usage["prompt_tokens"])
            completion_tokens = int(usage["completion_tokens"])
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ModelAPIError(
                model=model, status_code=response.status_code
            ) from exc
        if prompt_tokens < 0 or completion_tokens < 0:
            raise ModelAPIError(model=model, status_code=response.status_code)
        return Completion(
            text=content.strip(),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )


def build_gateway(settings: RouterSettings) -> ModelGateway:
    if settings.api_key is None:
        return UnconfiguredGateway()
    return OpenAICompatibleGateway(
        api_key=settings.api_key,
        base_url=settings.base_url,
        timeout_seconds=settings.timeout_seconds,
    )


def _build_user_prompt(
    question: str, passages: Sequence[PromptPassage]
) -> str:
    if passages:
        blocks = [
            (
                f"[{index}] doc_id={passage.doc_id} | titre={passage.title} | "
                f"classification={passage.classification.value}\n"
                f"{passage.content}"
            )
            for index, passage in enumerate(passages, start=1)
        ]
        context = "\n\n".join(blocks)
    else:
        context = "(aucun passage autorisé)"
    return (
        "Contexte autorisé :\n"
        f"{context}\n\n"
        "Question :\n"
        f"{question}\n\n"
        "Réponds uniquement à partir du contexte ci-dessus et cite les doc_id entre crochets."
    )


class Router:
    def __init__(
        self,
        *,
        gateway: ModelGateway,
        small: ModelSpec,
        large: ModelSpec,
        system_prompt: str,
        prompt_version: str = PROMPT_VERSION,
        max_classification: Role = Role.ADMIN,
    ) -> None:
        if small.tier != "small" or large.tier != "large":
            raise ValueError("small/large model specs have the wrong tiers")
        self._gateway = gateway
        self._specs: dict[Literal["small", "large"], ModelSpec] = {
            "small": small,
            "large": large,
        }
        self._system_prompt = system_prompt
        self._prompt_version = prompt_version
        self._max_classification = max_classification

    def route(self, question: str) -> RoutingDecision:
        folded = _fold(question)
        words = re.findall(r"[a-z0-9]+", folded)
        if any(keyword in folded for keyword in _SENSITIVE_KEYWORDS):
            return RoutingDecision(tier="large", reason="sensitive_query")
        is_complex = (
            len(words) > 25
            or question.count("?") > 1
            or any(keyword in folded for keyword in _COMPLEX_KEYWORDS)
        )
        if is_complex:
            return RoutingDecision(tier="large", reason="complex_query")
        return RoutingDecision(tier="small", reason="simple_query")

    def generate(
        self, *, question: str, passages: Sequence[PromptPassage]
    ) -> RouterResult:
        if any(not can_access(self._max_classification, p.classification) for p in passages):
            raise ValueError("passage above LLM cap")
        decision = self.route(question)
        primary = self._specs[decision.tier]
        fallback_tier: Literal["small", "large"] = (
            "large" if decision.tier == "small" else "small"
        )
        fallback = self._specs[fallback_tier]
        user_prompt = _build_user_prompt(question, passages)

        try:
            completion = self._gateway.complete(
                model=primary.model,
                system_prompt=self._system_prompt,
                user_prompt=user_prompt,
                question=question,
                passages=passages,
            )
            chosen = primary
            fallback_used = False
            reason: str = decision.reason
        except ModelAPIError:
            completion = self._gateway.complete(
                model=fallback.model,
                system_prompt=self._system_prompt,
                user_prompt=user_prompt,
                question=question,
                passages=passages,
            )
            chosen = fallback
            fallback_used = True
            reason = f"{decision.tier}_model_error"

        cost_usd = round(
            (
                completion.prompt_tokens * chosen.input_usd_per_mtok
                + completion.completion_tokens * chosen.output_usd_per_mtok
            )
            / 1_000_000,
            6,
        )
        return RouterResult(
            answer=completion.text,
            tier=chosen.tier,
            model=chosen.model,
            prompt_version=self._prompt_version,
            fallback_used=fallback_used,
            reason=reason,
            prompt_tokens=completion.prompt_tokens,
            completion_tokens=completion.completion_tokens,
            cost_usd=cost_usd,
            segments=completion.segments,
            refused=_is_refusal(completion),
        )


def _is_refusal(completion: Completion) -> bool:
    if REFUSAL_TEXT in completion.text:
        return True
    return bool(completion.segments) and not any(s.citations for s in completion.segments)
