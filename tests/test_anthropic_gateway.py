import json
from pathlib import Path

import httpx2
import pytest

from src.core.router import (
    AnthropicGateway,
    ModelAPIError,
    OpenAICompatibleGateway,
    PromptPassage,
    RouterSettings,
    UnconfiguredGateway,
    build_gateway,
)
from src.core.security import Role

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "anthropic_citations_response.json").read_text(
        encoding="utf-8"
    )
)
PASSAGES = [
    PromptPassage("a-p1-c1", "Avis A, p. 1", "DJA 0,5 mg/kg.", Role.PUBLIC, source="a.pdf#page=1"),
    PromptPassage("a-p2-c1", "Avis A, p. 2", "LMR céréales.", Role.PUBLIC, source="a.pdf#page=2"),
]


def _gateway(handler) -> AnthropicGateway:
    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    return AnthropicGateway(api_key="k", timeout_seconds=5, client=client)


def _complete(gateway: AnthropicGateway, passages=PASSAGES):
    return gateway.complete(
        model="claude-haiku-5-5",
        system_prompt="s",
        user_prompt="ignored",
        question="Quel seuil ?",
        passages=passages,
    )


def test_request_sends_search_results_with_citations() -> None:
    seen: dict = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen["url"] = str(request.url)
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        return httpx2.Response(200, json=FIXTURE)

    _complete(_gateway(handler))
    assert seen["url"].endswith("/v1/messages")
    assert seen["headers"]["anthropic-version"] == "2026-10-21"
    assert seen["headers"]["x-api-key"] == "k"
    content = seen["body"]["messages"][0]["content"]
    assert content[0]["type"] == "search_result"
    assert content[0]["source"] == "a.pdf#page=1"
    assert content[0]["citations"] == {"enabled": True}
    assert content[0]["content"] == [{"type": "text", "text": "DJA 0,5 mg/kg."}]
    assert content[-1] == {"type": "text", "text": "Quel seuil ?"}
    assert seen["body"]["system"] == "s" and seen["body"]["model"] == "claude-haiku-5-5"


def test_request_without_passages_sends_only_the_question() -> None:
    seen: dict = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen["body"] = json.loads(request.content)
        return httpx2.Response(200, json=FIXTURE | {"content": [{"type": "text", "text": "Non."}]})

    _complete(_gateway(handler), passages=[])
    assert seen["body"]["messages"][0]["content"] == [{"type": "text", "text": "Quel seuil ?"}]


def test_response_becomes_cited_segments() -> None:
    completion = _complete(_gateway(lambda request: httpx2.Response(200, json=FIXTURE)))
    cited = [s.citations[0].passage_index for s in completion.segments if s.citations]
    assert cited == [0, 1]
    assert len(completion.segments) == 3
    assert completion.text.startswith("La DJA du glyphosate")
    assert completion.segments[0].citations[0].cited_text.startswith("Glyphosate : dose")
    assert (completion.prompt_tokens, completion.completion_tokens) == (900, 60)


def test_citation_index_out_of_range_raises() -> None:
    bad = json.loads(json.dumps(FIXTURE))
    bad["content"][2]["citations"][0]["search_result_index"] = 5
    with pytest.raises(ModelAPIError):
        _complete(_gateway(lambda request: httpx2.Response(200, json=bad)))


def test_empty_answer_raises() -> None:
    empty = FIXTURE | {"content": []}
    with pytest.raises(ModelAPIError):
        _complete(_gateway(lambda request: httpx2.Response(200, json=empty)))


def test_http_500_raises_model_api_error() -> None:
    with pytest.raises(ModelAPIError) as err:
        _complete(_gateway(lambda request: httpx2.Response(500, json={})))
    assert err.value.status_code == 500


def _clear_llm_env(monkeypatch) -> None:
    for name in (
        "LLM_PROVIDER", "LLM_API_KEY", "LLM_BASE_URL", "LLM_SMALL_MODEL", "LLM_LARGE_MODEL",
        "LLM_SMALL_INPUT_USD_PER_MTOK", "LLM_SMALL_OUTPUT_USD_PER_MTOK",
        "LLM_LARGE_INPUT_USD_PER_MTOK", "LLM_LARGE_OUTPUT_USD_PER_MTOK",
    ):
        monkeypatch.delenv(name, raising=False)


def test_settings_default_to_anthropic(monkeypatch) -> None:
    _clear_llm_env(monkeypatch)
    s = RouterSettings.from_env()
    assert (s.provider, s.small.model, s.large.model, s.base_url) == (
        "anthropic", "claude-haiku-5-5", "claude-sonnet-5-5", "https://api.anthropic.com"
    )
    assert (s.small.input_usd_per_mtok, s.small.output_usd_per_mtok) == (0.10, 0.50)
    assert (s.large.input_usd_per_mtok, s.large.output_usd_per_mtok) == (2.00, 10.00)


def test_openai_compatible_keeps_its_defaults(monkeypatch) -> None:
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", "openai-compatible")
    s = RouterSettings.from_env()
    assert (s.small.model, s.base_url) == ("gpt-4.1-mini", "https://api.openai.com/v1")


def test_unknown_provider_is_rejected(monkeypatch) -> None:
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", "mistral")
    with pytest.raises(ValueError):
        RouterSettings.from_env()


def test_build_gateway_picks_provider(monkeypatch) -> None:
    _clear_llm_env(monkeypatch)
    assert isinstance(build_gateway(RouterSettings.from_env()), UnconfiguredGateway)
    monkeypatch.setenv("LLM_API_KEY", "k")
    assert isinstance(build_gateway(RouterSettings.from_env()), AnthropicGateway)
    monkeypatch.setenv("LLM_PROVIDER", "openai-compatible")
    assert isinstance(build_gateway(RouterSettings.from_env()), OpenAICompatibleGateway)


def test_non_public_passage_never_leaves() -> None:
    sent: list = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, json=FIXTURE)

    internal = PromptPassage("b-p4-c1", "Note", "Confidentiel.", Role.INTERNE, source="b.pdf#page=4")
    with pytest.raises(ValueError, match="non-public"):
        _complete(_gateway(handler), passages=[PASSAGES[0], internal])
    assert sent == []


def test_truncated_answer_raises() -> None:
    cut = FIXTURE | {"stop_reason": "max_tokens"}
    with pytest.raises(ModelAPIError):
        _complete(_gateway(lambda request: httpx2.Response(200, json=cut)))
