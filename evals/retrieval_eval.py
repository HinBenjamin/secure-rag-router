"""Measure retrieval quality on a document corpus: recall@k, MRR, RBAC leaks.

A question's expected answer is a (file, page) pair, not a doc_id, so the same
questions compare corpora built with different chunkers. A retrieved passage
is a hit when its ``source`` equals ``f"{file}#page={page}"``. ``rbac``
questions are asked with their role and must never surface their expected
page; they are excluded from recall and MRR and counted as leaks instead.
``motcle`` questions list every page that contains the term(s): the exact
search (``match_all``) is scored on exhaustiveness and precision.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.core.security import Role
from src.domain.retriever import Retriever

Kind = Literal["texte", "tableau", "rbac", "motcle"]
_SCORED_KINDS = ("texte", "tableau")


class ExpectedPage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    file: str = Field(min_length=1, max_length=200)
    page: int = Field(ge=1)

    @property
    def source(self) -> str:
        return f"{self.file}#page={self.page}"


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=64)
    question: str = Field(min_length=3, max_length=2_000)
    role: Role
    kind: Kind
    expected: list[ExpectedPage] = Field(min_length=1, max_length=8)
    note: str | None = Field(default=None, max_length=500)  # why the question is a trap, for readers


@dataclass(frozen=True)
class KindScore:
    n: int
    recall_at_k: float
    mrr: float


@dataclass(frozen=True)
class MotcleScore:
    n: int
    exhaustivite: float
    precision: float


@dataclass(frozen=True)
class EvalResult:
    k: int
    overall: KindScore
    by_kind: dict[str, KindScore]
    rbac_n: int
    rbac_leaks: int
    misses: list[str]
    motcle: MotcleScore


@dataclass(frozen=True)
class ManualResult:
    n: int
    bonne_reponse: float
    bonne_page: float
    les_deux: float


def load_questions(path: Path) -> list[Question]:
    questions: list[Question] = []
    seen: set[str] = set()
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                question = Question.model_validate_json(line)
            except ValidationError as exc:
                raise ValueError(f"invalid question at line {line_number}: {exc}") from exc
            if question.id in seen:
                raise ValueError(f"duplicate question id {question.id!r} at line {line_number}")
            seen.add(question.id)
            questions.append(question)
    if not questions:
        raise ValueError(f"question file is empty: {path}")
    return questions


def check_expected_files(questions: list[Question], corpus: Path) -> None:
    """Fail loudly on an expected file the corpus never mentions (likely a typo)."""
    files: set[str] = set()
    with corpus.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                files.add(str(json.loads(line).get("source", "")).split("#page=")[0])
    for question in questions:
        for expected in question.expected:
            if expected.file not in files:
                raise ValueError(
                    f"question {question.id!r}: file {expected.file!r} not found in corpus {corpus}"
                )


def _score(ranks: list[int | None], k: int) -> KindScore:
    if not ranks:
        return KindScore(n=0, recall_at_k=0.0, mrr=0.0)
    found = [rank for rank in ranks if rank is not None and rank <= k]
    return KindScore(
        n=len(ranks),
        recall_at_k=round(len(found) / len(ranks), 4),
        mrr=round(sum(1 / rank for rank in found) / len(ranks), 4),
    )


def evaluate(retriever: Retriever, questions: list[Question], k: int = 5) -> EvalResult:
    ranks_by_kind: dict[str, list[int | None]] = {kind: [] for kind in _SCORED_KINDS}
    misses: list[str] = []
    rbac_n = rbac_leaks = 0
    exhaustivity: list[float] = []
    precision: list[float] = []
    for question in questions:
        wanted = {expected.source for expected in question.expected}
        if question.kind == "motcle":
            returned = {hit.source for hit in retriever.match_all(question.question, question.role)}
            found = len(wanted & returned)
            exhaustivity.append(found / len(wanted))
            precision.append(found / len(returned) if returned else 0.0)
            if found < len(wanted):
                misses.append(question.id)
            continue
        hits = retriever.search(question.question, question.role, top_k=k)
        rank = next(
            (index for index, hit in enumerate(hits, start=1) if hit.source in wanted),
            None,
        )
        if question.kind == "rbac":
            rbac_n += 1
            rbac_leaks += rank is not None
            continue
        ranks_by_kind[question.kind].append(rank)
        if rank is None:
            misses.append(question.id)
    all_ranks = [rank for ranks in ranks_by_kind.values() for rank in ranks]
    return EvalResult(
        k=k,
        overall=_score(all_ranks, k),
        by_kind={kind: _score(ranks, k) for kind, ranks in ranks_by_kind.items()},
        rbac_n=rbac_n,
        rbac_leaks=rbac_leaks,
        misses=misses,
        motcle=MotcleScore(
            n=len(exhaustivity),
            exhaustivite=round(sum(exhaustivity) / len(exhaustivity), 4) if exhaustivity else 0.0,
            precision=round(sum(precision) / len(precision), 4) if precision else 0.0,
        ),
    )


def load_manual(path: Path) -> ManualResult:
    """Read a hand-graded CSV: id,bonne_reponse,bonne_page with 0/1 values."""
    rows: list[tuple[int, int]] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for line_number, row in enumerate(csv.DictReader(handle), start=2):
            try:
                answer, page = int(row["bonne_reponse"]), int(row["bonne_page"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"{path}: invalid row at line {line_number}") from exc
            if answer not in (0, 1) or page not in (0, 1):
                raise ValueError(f"{path}: values must be 0 or 1 at line {line_number}")
            rows.append((answer, page))
    if not rows:
        raise ValueError(f"manual file is empty: {path}")
    n = len(rows)
    return ManualResult(
        n=n,
        bonne_reponse=round(sum(a for a, _ in rows) / n, 4),
        bonne_page=round(sum(p for _, p in rows) / n, 4),
        les_deux=round(sum(a and p for a, p in rows) / n, 4),
    )


def format_markdown(
    corpora: dict[str, EvalResult], manual: dict[str, ManualResult]
) -> str:
    k = next(iter(corpora.values())).k
    lines = [
        f"| Corpus | Recall@{k} | MRR | Recall@{k} texte | Recall@{k} tableau | Exhaustivité mots-clés | Précision mots-clés | Fuites RBAC |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, result in corpora.items():
        lines.append(
            f"| `{name}` | {result.overall.recall_at_k:.1%} ({result.overall.n}) "
            f"| {result.overall.mrr:.3f} "
            f"| {result.by_kind['texte'].recall_at_k:.1%} ({result.by_kind['texte'].n}) "
            f"| {result.by_kind['tableau'].recall_at_k:.1%} ({result.by_kind['tableau'].n}) "
            f"| {result.motcle.exhaustivite:.1%} ({result.motcle.n}) "
            f"| {result.motcle.precision:.1%} "
            f"| {result.rbac_leaks}/{result.rbac_n} |"
        )
    if manual:
        lines += [
            "",
            "| Évaluation manuelle | Bonne réponse | Bonne page | Les deux |",
            "|---|---:|---:|---:|",
        ]
        for name, result in manual.items():
            lines.append(
                f"| `{name}` | {result.bonne_reponse:.1%} | {result.bonne_page:.1%} "
                f"| {result.les_deux:.1%} ({result.n}) |"
            )
    return "\n".join(lines)


def _named_path(value: str) -> tuple[str, Path]:
    name, separator, path = value.partition("=")
    if not separator or not name or not path:
        raise argparse.ArgumentTypeError(f"expected NAME=PATH, got {value!r}")
    return name, Path(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mesure la recherche : recall@k, MRR, fuites RBAC.")
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--corpus", type=_named_path, action="append", required=True)
    parser.add_argument("--manual", type=_named_path, action="append", default=[])
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)

    try:
        questions = load_questions(args.questions)
        corpora: dict[str, EvalResult] = {}
        for name, path in args.corpus:
            check_expected_files(questions, path)
            corpora[name] = evaluate(Retriever.from_jsonl(path), questions, k=args.k)
        manual = {name: load_manual(path) for name, path in args.manual}
    except (OSError, ValueError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2

    print(format_markdown(corpora, manual))
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "k": args.k,
            "corpora": {name: asdict(result) for name, result in corpora.items()},
            "manual": {name: asdict(result) for name, result in manual.items()},
        }
        args.json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
