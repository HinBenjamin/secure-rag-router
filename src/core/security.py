"""Security primitives: roles, RBAC, PII redaction, and identity (session cookie or API key)."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from fastapi import Header, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict


class Role(str, Enum):
    PUBLIC = "public"
    INTERNE = "interne"
    ADMIN = "admin"


class PIIType(str, Enum):
    EMAIL = "email"
    PHONE = "phone"
    IBAN = "iban"
    CARD = "card"
    IP_ADDRESS = "ip_address"


_ROLE_RANK: dict[Role, int] = {
    Role.PUBLIC: 0,
    Role.INTERNE: 1,
    Role.ADMIN: 2,
}


def can_access(role: Role, classification: Role) -> bool:
    return _ROLE_RANK[role] >= _ROLE_RANK[classification]


@dataclass(frozen=True)
class RedactionResult:
    text: str
    count: int
    types: tuple[PIIType, ...]


# shortcut: regex covers structured PII only; add an NER/DLP pass before
# relying on it for names or free-form PII.
_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_IBAN_PATTERN = re.compile(
    r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,4})?\b",
    re.IGNORECASE,
)
# Card: contiguous digits or 4-digit groups only, so numeric table rows
# ("0 5 10 20 50 100") are not taken for card numbers.
# shortcut: Amex 4-6-5 grouping no longer matched, add it if card PII matters.
_CARD_PATTERN = re.compile(
    r"(?<!\d)(?:\d{13,19}|\d{4}(?:[ -]\d{4}){2}[ -]\d{1,7})(?!\d)"
)
_PHONE_PATTERN = re.compile(
    r"(?<!\w)(?:(?:\+33|0033)[\s.-]?\(?0?\)?|0)[1-9](?:[\s.-]?\d{2}){4}(?!\w)"
)
# IPv4: skip dotted numbers after a Markdown heading mark or "section" / "§":
# those are document section numbers ("3.2.1.4").
# shortcut: a bare "3.2.1.4 Titre" line is still masked (an IP can open a line
# too); revisit if the real corpus shows many such headings.
_IPV4_PATTERN = re.compile(
    r"(?<![\d.])(?<!# )(?<![Ss]ection )(?<!§ )(?<!§)"
    r"(?:\d{1,3}\.){3}\d{1,3}(?!\d|\.\d)"
)


def _valid_card(value: str) -> bool:
    digits = re.sub(r"\D", "", value)
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for index, char in enumerate(reversed(digits)):
        number = int(char)
        if index % 2 == 1:
            number *= 2
            if number > 9:
                number -= 9
        total += number
    return total % 10 == 0


def _valid_iban(value: str) -> bool:
    compact = "".join(value.split()).upper()
    if not 15 <= len(compact) <= 34:
        return False
    rearranged = compact[4:] + compact[:4]
    digits = "".join(str(int(char, 36)) for char in rearranged)
    return int(digits) % 97 == 1


def _valid_ipv4(value: str) -> bool:
    return all(0 <= int(part) <= 255 for part in value.split("."))


_PII_PATTERNS: tuple[
    tuple[re.Pattern[str], PIIType, Callable[[str], bool] | None], ...
] = (
    (_EMAIL_PATTERN, PIIType.EMAIL, None),
    (_IBAN_PATTERN, PIIType.IBAN, _valid_iban),
    (_CARD_PATTERN, PIIType.CARD, _valid_card),
    (_PHONE_PATTERN, PIIType.PHONE, None),
    (_IPV4_PATTERN, PIIType.IP_ADDRESS, _valid_ipv4),
)


def _replace_pattern(
    text: str,
    pattern: re.Pattern[str],
    pii_type: PIIType,
    found: set[PIIType],
    validator: Callable[[str], bool] | None,
) -> tuple[str, int]:
    count = 0

    def _replace(match: re.Match[str]) -> str:
        nonlocal count
        value = match.group(0)
        if validator is not None and not validator(value):
            return value
        count += 1
        found.add(pii_type)
        return f"[REDACTED_{pii_type.name}]"

    return pattern.sub(_replace, text), count


def redact_pii(text: str) -> RedactionResult:
    found: set[PIIType] = set()
    total = 0
    for pattern, pii_type, validator in _PII_PATTERNS:
        text, count = _replace_pattern(text, pattern, pii_type, found, validator)
        total += count
    return RedactionResult(
        text=text,
        count=total,
        types=tuple(pii_type for pii_type in PIIType if pii_type in found),
    )


class Identity(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    user_id: str
    role: Role
    display_name: str = ""


def _identity(user) -> Identity:
    return Identity(user_id=user.user_id, role=user.role, display_name=user.display_name)


def session_identity(request: Request) -> Identity | None:
    """The logged-in user of the `session` cookie, or None (no cookie, expired, account gone or disabled)."""
    token = request.cookies.get("session")
    if not token:
        return None
    user_id = request.app.state.sessions.get(token)
    user = request.app.state.users.get(user_id) if user_id else None
    if user is None or user.disabled:
        request.app.state.sessions.delete(token)
        return None
    return _identity(user)


def get_identity(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> Identity:
    identity = session_identity(request)
    if identity is not None:
        return identity
    if x_api_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    user = request.app.state.users.by_api_key(x_api_key)
    if user is None or user.disabled:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    return _identity(user)
