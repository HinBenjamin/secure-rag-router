"""Strict public API contract.

The response envelope is the same in the stub and in the final implementation:
clients and evals can be written once against this shape.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.core.security import PIIType, Role
from src.domain.registry import ChangeInfo, SubstanceSummary


class QueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(
        min_length=3,
        max_length=2_000,
        description="Question en langage naturel.",
    )
    top_k: int = Field(
        default=4,
        ge=1,
        le=8,
        description="Nombre maximum de passages retournés par le retriever.",
    )


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    classification: Role
    score: float = Field(
        ge=0.0,
        le=1.0,
        description="Pertinence normalisée entre 0 et 1.",
    )
    source: str = Field(
        min_length=1,
        max_length=200,
        description="Emplacement du passage, par exemple fichier.pdf#page=12.",
    )


class RoutingInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tier: Literal["small", "large", "stub"]
    model: str = Field(min_length=1, max_length=100)
    prompt_version: str = Field(min_length=1, max_length=20)
    fallback_used: bool = False
    reason: str = Field(min_length=1, max_length=200)


class SecurityInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pii_redacted: bool
    redaction_count: int = Field(ge=0)
    redacted_types: list[PIIType] = Field(default_factory=list, max_length=8)


class UsageInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    cost_usd: float = Field(ge=0.0, le=100.0)
    latency_ms: float = Field(ge=0.0)


class CitationOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: int = Field(ge=1)
    file: str = Field(min_length=1, max_length=200)
    page: int = Field(ge=0)
    title: str = Field(min_length=1, max_length=200)
    cited_text: str = Field(max_length=5_000)


class SegmentOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=10_000)
    citations: list[int] = Field(default_factory=list, max_length=8)


class QueryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=64)
    role: Role
    answer: str = Field(min_length=1, max_length=10_000)
    sources: list[Source] = Field(default_factory=list, max_length=8)
    routing: RoutingInfo
    security: SecurityInfo
    usage: UsageInfo
    segments: list[SegmentOut] = Field(default_factory=list, max_length=100)
    citations: list[CitationOut] = Field(default_factory=list, max_length=8)
    refused: bool = False


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=2, max_length=200, description="Termes à chercher, tous requis.")
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=50)
    file: str | None = Field(default=None, min_length=1, max_length=200, description="Limiter à cet avis (nom du PDF).")


class ValueSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=2, max_length=200, description="Nom, sigle ou numéro CAS.")


class ValueFicheRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    cle: str = Field(min_length=1, max_length=120)


class ValueSearchResponse(BaseModel):
    results: list[SubstanceSummary]


class ChangesResponse(BaseModel):
    changes: list[ChangeInfo]


class SearchHit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: str
    title: str
    classification: Role
    file: str
    page: int = Field(ge=0)
    reference: str | None = None
    published_at: str | None = None
    extract: str = Field(description="Extrait recopié tel quel.")
    highlights: list[tuple[int, int]] = Field(
        default_factory=list, description="Positions (début, fin) des termes dans l'extrait."
    )
    warning: str | None = Field(default=None, description="« tableau_a_verifier » : tableau douteux.")


class SearchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    role: Role
    total: int = Field(ge=0)
    offset: int = Field(ge=0)
    hits: list[SearchHit]


class StatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    available: bool
    updated_at: str | None = None
    documents: int | None = None
    rejected_count: int = 0
    rejected_files: list[str] = Field(default_factory=list, description="Rôle admin uniquement.")
    changes: int | None = Field(default=None, description="Changements nouveaux visibles ; null = registre indisponible.")
    rejected_lists: list[str] = Field(default_factory=list, description="Listes officielles mises de côté.")


class RecentDocument(BaseModel):
    file: str
    title: str
    reference: str
    published_at: str
    classification: Role


class RecentDocumentsResponse(BaseModel):
    documents: list[RecentDocument]


class MeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    display_name: str
    role: Role
    depot: bool = False


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]
    version: str = Field(min_length=1, max_length=20)
