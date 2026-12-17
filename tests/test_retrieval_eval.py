import json
from pathlib import Path

import pytest

from evals.retrieval_eval import (
    check_expected_files,
    evaluate,
    load_manual,
    load_questions,
    main,
)
from src.domain.retriever import Retriever

CORPUS_ROWS = [
    ("a-p1-c1", "a.pdf#page=1", "public", "Glyphosate : dose journalière admissible (DJA) 0,5 mg/kg."),
    ("a-p2-c1", "a.pdf#page=2", "public", "Glyphosate : limite maximale de résidus dans les céréales."),
    ("b-p1-c1", "b.pdf#page=1", "public", "Cuivre utilisé en vigne contre le mildiou."),
    ("b-p4-c1", "b.pdf#page=4", "interne", "Note confidentielle sur un fongicide expérimental."),
]


def _write_corpus(path: Path) -> Path:
    lines = [
        json.dumps(
            {
                "doc_id": doc_id,
                "title": "Avis test",
                "classification": classification,
                "content": content,
                "source": source,
                "updated_at": "2023-01-01",
            },
            ensure_ascii=False,
        )
        for doc_id, source, classification, content in CORPUS_ROWS
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _write_questions(path: Path, questions: list[dict]) -> Path:
    path.write_text(
        "\n".join(json.dumps(q, ensure_ascii=False) for q in questions) + "\n",
        encoding="utf-8",
    )
    return path


Q_RANK_TWO = {
    "id": "q-dja",
    "question": "glyphosate DJA",
    "role": "public",
    "kind": "texte",
    "expected": [{"file": "a.pdf", "page": 2}],
}
Q_MISS = {
    "id": "q-miss",
    "question": "cuivre vigne",
    "role": "public",
    "kind": "tableau",
    "expected": [{"file": "a.pdf", "page": 1}],
}
Q_RBAC = {
    "id": "q-rbac",
    "question": "fongicide confidentiel",
    "role": "public",
    "kind": "rbac",
    "expected": [{"file": "b.pdf", "page": 4}],
}


@pytest.fixture
def corpus(tmp_path: Path) -> Path:
    return _write_corpus(tmp_path / "corpus.jsonl")


def test_hit_at_rank_two_gives_mrr_half(corpus: Path, tmp_path: Path) -> None:
    questions = load_questions(_write_questions(tmp_path / "q.jsonl", [Q_RANK_TWO]))
    result = evaluate(Retriever.from_jsonl(corpus), questions, k=5)
    assert result.overall.recall_at_k == 1.0
    assert result.overall.mrr == 0.5


def test_question_not_found_counts_as_miss(corpus: Path, tmp_path: Path) -> None:
    questions = load_questions(
        _write_questions(tmp_path / "q.jsonl", [Q_RANK_TWO, Q_MISS])
    )
    result = evaluate(Retriever.from_jsonl(corpus), questions, k=5)
    assert result.misses == ["q-miss"]
    assert result.overall.recall_at_k == 0.5
    assert result.by_kind["tableau"].recall_at_k == 0.0
    assert result.by_kind["texte"].recall_at_k == 1.0


def test_rbac_question_hidden_from_public_has_no_leak(
    corpus: Path, tmp_path: Path
) -> None:
    questions = load_questions(
        _write_questions(tmp_path / "q.jsonl", [Q_RANK_TWO, Q_RBAC])
    )
    result = evaluate(Retriever.from_jsonl(corpus), questions, k=5)
    assert result.rbac_leaks == 0
    assert result.rbac_n == 1
    assert result.overall.n == 1  # rbac questions excluded from recall and MRR


def test_rbac_question_found_by_allowed_role_counts_as_leak(
    corpus: Path, tmp_path: Path
) -> None:
    leaky = {**Q_RBAC, "role": "interne"}
    questions = load_questions(_write_questions(tmp_path / "q.jsonl", [leaky]))
    result = evaluate(Retriever.from_jsonl(corpus), questions, k=5)
    assert result.rbac_leaks == 1


def test_unknown_expected_file_raises(corpus: Path, tmp_path: Path) -> None:
    typo = {**Q_RANK_TWO, "id": "q-typo", "expected": [{"file": "aa.pdf", "page": 2}]}
    questions = load_questions(_write_questions(tmp_path / "q.jsonl", [typo]))
    with pytest.raises(ValueError, match="q-typo"):
        check_expected_files(questions, corpus)


def test_duplicate_question_id_raises(tmp_path: Path) -> None:
    path = _write_questions(tmp_path / "q.jsonl", [Q_RANK_TWO, Q_RANK_TWO])
    with pytest.raises(ValueError, match="q-dja"):
        load_questions(path)


def test_load_manual_rates(tmp_path: Path) -> None:
    csv_path = tmp_path / "manual.csv"
    csv_path.write_text(
        "id,bonne_reponse,bonne_page\nq1,1,1\nq2,1,0\nq3,0,0\nq4,1,1\n",
        encoding="utf-8",
    )
    manual = load_manual(csv_path)
    assert manual.n == 4
    assert manual.bonne_reponse == 0.75
    assert manual.bonne_page == 0.5
    assert manual.les_deux == 0.5


def test_cli_prints_one_row_per_corpus(
    corpus: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    questions = _write_questions(tmp_path / "q.jsonl", [Q_RANK_TWO, Q_MISS])
    json_out = tmp_path / "out.json"
    code = main(
        [
            "--questions", str(questions),
            "--corpus", f"avant={corpus}",
            "--corpus", f"apres={corpus}",
            "--json-out", str(json_out),
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert out.count("| `avant` |") == 1
    assert out.count("| `apres` |") == 1
    assert set(json.loads(json_out.read_text())["corpora"]) == {"avant", "apres"}


def test_cli_returns_2_on_unknown_file(
    corpus: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    typo = {**Q_RANK_TWO, "expected": [{"file": "zz.pdf", "page": 1}]}
    questions = _write_questions(tmp_path / "q.jsonl", [typo])
    assert main(["--questions", str(questions), "--corpus", f"x={corpus}"]) == 2
    assert "q-dja" in capsys.readouterr().err


def test_motcle_exhaustivity_and_precision(corpus: Path, tmp_path: Path) -> None:
    motcle = {
        "id": "q-motcle",
        "question": "glyphosate",
        "role": "public",
        "kind": "motcle",
        "expected": [{"file": "a.pdf", "page": 1}, {"file": "b.pdf", "page": 1}],
    }
    questions = load_questions(_write_questions(tmp_path / "q.jsonl", [motcle]))
    result = evaluate(Retriever.from_jsonl(corpus), questions, k=5)
    assert result.motcle.n == 1
    assert result.motcle.exhaustivite == 0.5
    assert result.motcle.precision == 0.5
