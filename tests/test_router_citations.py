import pytest

from src.core.router import (
    REFUSAL_TEXT,
    AnswerSegment,
    Citation,
    Completion,
    ModelSpec,
    PromptPassage,
    Router,
    load_system_prompt,
)
from src.core.security import Role


class ScriptedGateway:
    def __init__(self, completion: Completion) -> None:
        self.completion = completion
        self.calls: list[dict] = []

    def complete(self, **kwargs) -> Completion:
        self.calls.append(kwargs)
        return self.completion


def _passage(level: str) -> PromptPassage:
    return PromptPassage(
        "a-p3-c1", "Avis A, p. 3", "DJA 0,5 mg/kg", Role(level), source="a.pdf#page=3"
    )


def _router(
    completion: Completion, max_classification: Role = Role.ADMIN
) -> tuple[Router, ScriptedGateway]:
    gateway = ScriptedGateway(completion)
    router = Router(
        gateway=gateway,
        small=ModelSpec(tier="small", model="s", input_usd_per_mtok=1, output_usd_per_mtok=1),
        large=ModelSpec(tier="large", model="l", input_usd_per_mtok=1, output_usd_per_mtok=1),
        system_prompt="s",
        max_classification=max_classification,
    )
    return router, gateway


def test_generate_returns_segments_and_citations() -> None:
    seg = (AnswerSegment("Le seuil est 0,5 mg/kg.", (Citation(0, "DJA 0,5 mg/kg"),)),)
    router, gw = _router(Completion("Le seuil est 0,5 mg/kg.", 10, 5, seg))
    result = router.generate(question="Quel seuil ?", passages=[_passage("public")])
    assert result.segments == seg and result.refused is False
    assert gw.calls[0]["question"] == "Quel seuil ?"
    assert gw.calls[0]["passages"][0].source == "a.pdf#page=3"


def test_refusal_phrase_marks_refused() -> None:
    router, _ = _router(Completion(REFUSAL_TEXT, 10, 5, (AnswerSegment(REFUSAL_TEXT),)))
    assert router.generate(question="Capitale ?", passages=[_passage("public")]).refused


def test_segments_without_any_citation_are_refused() -> None:
    router, _ = _router(
        Completion("Je pense que oui.", 10, 5, (AnswerSegment("Je pense que oui."),))
    )
    assert router.generate(question="Q ?", passages=[_passage("public")]).refused


def test_completion_without_segments_is_not_refused() -> None:
    router, _ = _router(Completion("Réponse [a-p3-c1].", 10, 5))
    assert router.generate(question="Q ?", passages=[_passage("public")]).refused is False


def test_passage_above_cap_never_reaches_gateway() -> None:
    router, gw = _router(Completion("x", 1, 1), max_classification=Role.PUBLIC)
    with pytest.raises(ValueError, match="above LLM cap"):
        router.generate(question="Q ?", passages=[_passage("interne")])
    assert gw.calls == []


def test_v3_prompt_states_the_refusal_phrase() -> None:
    assert REFUSAL_TEXT in load_system_prompt("v3")


def test_no_passage_refuses_without_calling_the_model() -> None:
    router, gw = _router(Completion("x", 1, 1))
    result = router.generate(question="Q ?", passages=[])
    assert result.refused and result.answer == REFUSAL_TEXT
    assert (result.cost_usd, result.prompt_tokens) == (0.0, 0)
    assert gw.calls == []
