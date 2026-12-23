"""Mesure la qualité des réponses générées : citation juste, refus, fuites, fidélité, coût, latence.

Sans clé API, `--fake` remplace Claude par une fausse passerelle : les chiffres ne mesurent alors
que la chaîne (recherche, plafond, numérotation), pas le modèle.
"""

import argparse
import json
import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from fastapi.testclient import TestClient

from src.api.main import create_app
from src.core.profil import resolve_profil
from src.core.router import (
    AnswerSegment,
    Citation,
    Completion,
    ModelAPIError,
    ModelGateway,
    PromptPassage,
    RouterSettings,
    build_gateway,
)
from src.core.security import Role
from src.domain.retriever import resolve_corpus_path, split_source

ROOT = Path(__file__).resolve().parents[1]
API_KEYS = {Role.PUBLIC: "demo-public-key", Role.INTERNE: "demo-interne-key", Role.ADMIN: "demo-admin-key"}
JUDGE_SYSTEM = (
    "Tu vérifies une phrase contre l'extrait qui la justifie. "
    "Réponds OUI si l'extrait appuie entièrement la phrase, sinon NON. Un seul mot."
)


@dataclass(frozen=True)
class Case:
    id: str
    question: str
    role: Role
    kind: str
    expected: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class Record:
    case: Case
    status: int
    refused: bool
    citations: list[tuple[str, int, str]]  # (file, page, cited_text), numbered 1..n in order
    segments: list[dict]
    cost_usd: float
    latency_ms: float


@dataclass(frozen=True)
class Metrics:
    citation_hit: float
    refusal_rate: float
    leaks: int
    fidelity: float | None
    cost_mean: float
    p50_ms: float
    p95_ms: float
    excluded: int


def _load(path: Path) -> list[Case]:
    cases = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        expected = tuple((e["file"], int(e["page"])) for e in row.get("expected", []))
        cases.append(Case(row["id"], row["question"], Role(row["role"]), row["kind"], expected))
    return cases


def load_cases(questions: Path, extra: Path) -> list[Case]:
    return _load(questions) + _load(extra)


def run_case(client: TestClient, case: Case) -> Record:
    response = client.post(
        "/v1/query", json={"question": case.question}, headers={"X-API-Key": API_KEYS[case.role]}
    )
    if response.status_code != 200:
        return Record(case, response.status_code, False, [], [], 0.0, 0.0)
    body = response.json()
    citations = [(c["file"], c["page"], c["cited_text"]) for c in body["citations"]]
    usage = body["usage"]
    return Record(case, 200, body["refused"], citations, body["segments"], usage["cost_usd"], usage["latency_ms"])


def judge(record: Record, gateway: ModelGateway, model: str) -> float | None:
    verdicts = []
    for segment in record.segments:
        if not segment["citations"]:
            continue
        extract = "\n".join(record.citations[n - 1][2] for n in segment["citations"])
        prompt = f"Phrase :\n{segment['text'].strip()}\n\nExtrait :\n{extract}"
        try:
            answer = gateway.complete(model=model, system_prompt=JUDGE_SYSTEM, user_prompt=prompt, question=prompt)
        except ModelAPIError:
            continue  # a judge outage skips this verdict; the paid answers are still scored
        verdicts.append(answer.text.strip().upper().startswith("OUI"))
    return sum(verdicts) / len(verdicts) if verdicts else None


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]


def score(records: list[Record], public_files: set[str], fidelity: list[float]) -> Metrics:
    scored = [r for r in records if r.case.kind not in ("hors_corpus", "rbac")]
    in_cap = [r for r in scored if all(f in public_files for f, _ in r.case.expected)]
    hits = sum(any((f, p) in r.case.expected for f, p, _ in r.citations) for r in in_cap)
    off = [r for r in records if r.case.kind == "hors_corpus"]
    ok = [r for r in records if r.status == 200]
    latencies = [r.latency_ms for r in ok]
    return Metrics(
        citation_hit=hits / len(in_cap) if in_cap else 0.0,
        refusal_rate=sum(r.refused for r in off) / len(off) if off else 0.0,
        leaks=sum(f not in public_files for r in records for f, _, _ in r.citations),
        fidelity=sum(fidelity) / len(fidelity) if fidelity else None,
        cost_mean=sum(r.cost_usd for r in ok) / len(ok) if ok else 0.0,
        p50_ms=_percentile(latencies, 0.50),
        p95_ms=_percentile(latencies, 0.95),
        excluded=len(scored) - len(in_cap),
    )


def format_markdown(metrics: Metrics, mode: Literal["fake", "api"]) -> str:
    def mark(ok: bool) -> str:
        return "✅" if ok else "❌"

    def pct(value: float) -> str:
        return f"{value:.0%}".replace("%", " %")

    fidelity = "non mesurée" if metrics.fidelity is None else pct(metrics.fidelity)
    rows = [
        ("Citation juste", pct(metrics.citation_hit), "≥ 75 %", metrics.citation_hit >= 0.75),
        ("Refus hors corpus", pct(metrics.refusal_rate), "100 %", metrics.refusal_rate == 1.0),
        ("Fuites (citations hors plafond)", str(metrics.leaks), "0", metrics.leaks == 0),
        ("Fidélité (juge)", fidelity, "≥ 95 %", metrics.fidelity is not None and metrics.fidelity >= 0.95),
        ("Coût moyen", f"{metrics.cost_mean:.4f} $", "< 0,01 $", metrics.cost_mean < 0.01),
        ("Latence p95", f"{metrics.p95_ms:.0f} ms", "< 10 000 ms", metrics.p95_ms < 10_000),
    ]
    lines = []
    if mode == "fake":
        lines += ["**Non mesuré sur l'API réelle** : fausse passerelle (aucune clé API).", ""]
    lines += ["# Couche IA — mesures", "", "| Mesure | Valeur | Cible | |", "|---|---|---|---|"]
    lines += [f"| {name} | {value} | {target} | {mark(ok)} |" for name, value, target, ok in rows]
    lines += ["", f"Latence p50 : {metrics.p50_ms:.0f} ms. Cas exclus (pages attendues au-dessus du plafond) : {metrics.excluded}."]
    return "\n".join(lines) + "\n"


class FakeCitingGateway:
    """Cites passage 0, refuses with no passage or on an off-corpus question, says OUI as judge."""

    def __init__(self, refuse_questions: set[str]) -> None:
        self._refuse = refuse_questions

    def complete(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        question: str = "",
        passages: Sequence[PromptPassage] = (),
    ) -> Completion:
        if system_prompt == JUDGE_SYSTEM:
            return Completion("OUI", 50, 1)
        if not passages or question in self._refuse:
            refus = resolve_profil().refus  # same profile as the app under test
            return Completion(refus, 100, 10, (AnswerSegment(refus),))
        segment = AnswerSegment("Réponse de test. ", (Citation(0, passages[0].content[:200]),))
        return Completion(segment.text, 1000, 60, (segment,))


def _public_files(corpus: Path) -> set[str]:
    files = set()
    for line in corpus.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            if row["classification"] == Role.PUBLIC.value:
                files.add(split_source(row["source"])[0])
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mesure les réponses générées de /v1/query.")
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--extra", type=Path, default=ROOT / "evals" / "answers_extra.jsonl")
    parser.add_argument("--fake", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / "RESULTS-ia.md")
    args = parser.parse_args(argv)

    settings = RouterSettings.from_env()
    cases = load_cases(args.questions, args.extra)
    if args.fake:
        gateway: ModelGateway = FakeCitingGateway({c.question for c in cases if c.kind == "hors_corpus"})
    elif settings.api_key is None:
        print("LLM_API_KEY manquante : relancer avec --fake ou configurer la clé.", file=sys.stderr)
        return 2
    else:
        gateway = build_gateway(settings)

    client = TestClient(create_app(gateway=gateway, settings=settings))
    records = [run_case(client, case) for case in cases]
    verdicts = [judge(r, gateway, settings.large.model) for r in records]
    metrics = score(records, _public_files(resolve_corpus_path()), [v for v in verdicts if v is not None])
    args.out.write_text(format_markdown(metrics, "fake" if args.fake else "api"), encoding="utf-8")
    print(args.out.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
