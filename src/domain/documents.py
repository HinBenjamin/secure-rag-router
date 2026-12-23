"""Per-document metadata (reference, date, summary) with role filtering.

A document a role may not see is reported exactly like an unknown one, so
the API never reveals that it exists.
"""

import os
from pathlib import Path

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, ValidationError, field_validator

from src.core.security import Role, can_access


class DocumentInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    file: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    # 1.1.0 files say "saisine" and "conclusions": still read
    reference: str = Field(default="", max_length=40, validation_alias=AliasChoices("reference", "saisine"))
    published_at: str = Field(min_length=1, max_length=20)
    classification: Role
    summary: str = Field(default="", max_length=20_000, validation_alias=AliasChoices("summary", "conclusions"))

    @field_validator("file")
    @classmethod
    def _bare_file_name(cls, value: str) -> str:
        if "/" in value or "\\" in value or value in {".", ".."}:
            raise ValueError("file must be a bare file name")
        return value


class DocumentIndex:
    def __init__(self, documents: list[DocumentInfo]) -> None:
        self._by_file = {document.file: document for document in documents}

    def __len__(self) -> int:
        return len(self._by_file)

    @classmethod
    def from_jsonl(cls, path: Path) -> "DocumentIndex":
        documents: list[DocumentInfo] = []
        seen: set[str] = set()
        with path.open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    document = DocumentInfo.model_validate_json(line)
                except ValidationError as exc:
                    raise ValueError(f"invalid document at line {line_number}: {exc}") from exc
                if document.file in seen:
                    raise ValueError(f"duplicate file {document.file!r} at line {line_number}")
                seen.add(document.file)
                documents.append(document)
        return cls(documents)

    def recent(self, role: Role, limit: int) -> list[DocumentInfo]:
        """Newest first by ISO date; undated ("s.d.") last."""
        readable = [d for d in self._by_file.values() if can_access(role, d.classification)]
        readable.sort(key=lambda d: (d.published_at[:1].isdigit(), d.published_at), reverse=True)
        return readable[:limit]

    def get(self, file: str, role: Role) -> DocumentInfo | None:
        document = self._by_file.get(file)
        if document is None or not can_access(role, document.classification):
            return None
        return document


def _env_path(name: str) -> Path | None:
    value = (os.getenv(name) or "").strip()
    return Path(value) if value else None


def resolve_documents_path() -> Path | None:
    return _env_path("DOCUMENTS_PATH")


def resolve_pdf_dir() -> Path | None:
    return _env_path("PDF_DIR")
