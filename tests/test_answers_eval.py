import json
from pathlib import Path

import pytest

from evals.answers_eval import Case, Metrics, Record, format_markdown, main, score
from src.core.security import Role
from tests.test_retrieval_eval import _write_corpus, _write_questions


def _case(kind: str, expected=(("a.pdf", 1),)) -> Case:
    return Case(id=kind, question="q", role=Role.PUBLIC, kind=kind, expected=tuple(expected))


def _record(case: Case, citations, refused=False) -> Record:
    return Record(case, 200, refused, citations, [], 0.001, 100.0)


METRICS = Metrics(0.8, 1.0, 0, 1.0, 0.001, 900.0, 1500.0, 0)


def test_score_computes_rates() -> None:
    records = [
        _record(_case("texte"), [("a.pdf", 1, "x")]),  # hit
        _record(_case("texte", [("a.pdf", 2)]), [("interne.pdf", 4, "y")]),  # miss + leak
        _record(_case("hors_corpus", ()), [], refused=True),
        _record(_case("texte", [("interne.pdf", 1)]), []),  # above the cap: excluded
    ]
    m = score(records, public_files={"a.pdf"}, fidelity=[1.0, 0.5])
    assert (m.citation_hit, m.refusal_rate, m.leaks, m.fidelity, m.excluded) == (0.5, 1.0, 1, 0.75, 1)


def test_format_marks_fake_mode() -> None:
    assert "Non mesuré sur l'API réelle" in format_markdown(METRICS, "fake")
    assert "Non mesuré" not in format_markdown(METRICS, "api")


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CORPUS_PATH", str(_write_corpus(tmp_path / "corpus.jsonl")))
    monkeypatch.setenv("LLM_MAX_CLASSIFICATION", "public")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    _write_questions(tmp_path / "q.jsonl", [{
        "id": "q-dja", "question": "glyphosate DJA", "role": "public", "kind": "texte",
        "expected": [{"file": "a.pdf", "page": 1}],
    }])
    _write_questions(tmp_path / "x.jsonl", [{
        "id": "h1", "question": "Capitale de l'Australie ?", "role": "public",
        "kind": "hors_corpus", "expected": [],
    }])
    return tmp_path


def test_main_fake_end_to_end(env: Path) -> None:
    out = env / "out.md"
    code = main(["--questions", str(env / "q.jsonl"), "--extra", str(env / "x.jsonl"), "--fake", "--out", str(out)])
    assert code == 0
    text = out.read_text(encoding="utf-8")
    assert "Non mesuré sur l'API réelle" in text and "Citation juste" in text
    assert "| Refus hors corpus | 100 %" in text


def test_main_without_key_exits_2(env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--questions", str(env / "q.jsonl"), "--out", str(env / "out.md")]) == 2
    assert "LLM_API_KEY manquante" in capsys.readouterr().err


def test_judge_error_is_skipped_not_fatal() -> None:
    from evals.answers_eval import judge
    from src.core.router import ModelAPIError

    class Broken:
        def complete(self, **_):
            raise ModelAPIError(model="j", status_code=529)

    record = Record(_case("texte"), 200, False, [("a.pdf", 1, "x")], [{"text": "P.", "citations": [1]}], 0.0, 1.0)
    assert judge(record, Broken(), "j") is None
