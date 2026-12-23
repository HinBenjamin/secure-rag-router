import json
import os
import time
from collections.abc import Callable
from datetime import date
from typing import TypeVar
from pathlib import Path
from time import perf_counter
from urllib.parse import parse_qs
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, RedirectResponse

from src.api.schemas import (
    HealthResponse,
    MeResponse,
    QueryRequest,
    CitationOut,
    QueryResponse,
    RecentDocument,
    RecentDocumentsResponse,
    RoutingInfo,
    SegmentOut,
    SearchHit,
    SearchRequest,
    SearchResponse,
    SecurityInfo,
    Source,
    StatusResponse,
    UsageInfo,
    ChangesResponse,
    ValueFicheRequest,
    ValueSearchRequest,
    ValueSearchResponse,
)
from src.core.profil import SiteProfil, resolve_profil
from src.core.router import (
    ModelAPIError,
    ModelGateway,
    ModelNotConfiguredError,
    PromptPassage,
    Router,
    RouterSettings,
    build_gateway,
    load_system_prompt,
    resolve_prompt_version,
)
from src.core.security import (
    Identity,
    PIIType,
    Role,
    can_access,
    get_identity,
    redact_pii,
    session_identity,
)
from src.core.access_log import AccessLog, resolve_access_log_path
from src.core.accounts import UserStore, resolve_users_path, verify_password
from src.core.sessions import LoginThrottle, SessionStore
from src.core.telemetry import (
    log_query_completed,
    log_query_failed,
    log_search_completed,
)
from src.domain.documents import (
    DocumentIndex,
    DocumentInfo,
    resolve_documents_path,
    resolve_pdf_dir,
)
from src.domain import depot
from src.domain.extract import make_extract, query_terms
from src.domain.registry import Registry, SubstanceFiche, resolve_changes_path, resolve_values_path
from src.domain.retriever import Retriever, resolve_corpus_path, split_source

APP_VERSION = "0.3.0"
INDEX_HTML = Path(__file__).resolve().parent / "static" / "index.html"
SEARCH_HTML = Path(__file__).resolve().parent / "static" / "search.html"
LOGIN_HTML = Path(__file__).resolve().parent / "static" / "login.html"
VALUES_HTML = Path(__file__).resolve().parent / "static" / "values.html"
THEME_CSS = Path(__file__).resolve().parent / "static" / "theme.css"
# Access depends on the X-API-Key header, which shared caches do not key on.
NO_STORE = "private, no-store"
T = TypeVar("T")


def resolve_llm_max_classification(provider: str = "openai-compatible") -> Role:
    """Highest document classification that may be sent to the LLM (public by default for the external Claude API)."""
    default = Role.PUBLIC if provider == "anthropic" else Role.ADMIN
    value = (os.getenv("LLM_MAX_CLASSIFICATION") or "").strip() or default.value
    try:
        return Role(value)
    except ValueError:
        raise ValueError(f"invalid LLM_MAX_CLASSIFICATION: {value!r}") from None


def _number_citations(segments, hits) -> tuple[list[SegmentOut], list[CitationOut]]:
    """One number per (file, page), in order of first citation."""
    citations: dict[tuple[str, int], CitationOut] = {}
    out: list[SegmentOut] = []
    for segment in segments:
        numbers: list[int] = []
        for citation in segment.citations:
            hit = hits[citation.passage_index]
            key = split_source(hit.source)
            if key not in citations:
                citations[key] = CitationOut(
                    number=len(citations) + 1,
                    file=key[0],
                    page=key[1],
                    title=hit.title,
                    cited_text=citation.cited_text[:5_000],
                )
            if citations[key].number not in numbers:
                numbers.append(citations[key].number)
        out.append(SegmentOut(text=segment.text, citations=sorted(numbers)))
    return out, list(citations.values())


def _elapsed_ms(started: float) -> float:
    return round((perf_counter() - started) * 1000, 3)


def create_app(
    gateway: ModelGateway | None = None,
    settings: RouterSettings | None = None,
    users_path: Path | None = None,
    now: Callable[[], float] = time.monotonic,
    profil: SiteProfil | None = None,
) -> FastAPI:
    profil = profil if profil is not None else resolve_profil()
    resolved_settings = settings if settings is not None else RouterSettings.from_env()
    resolved_gateway = (
        gateway if gateway is not None else build_gateway(resolved_settings)
    )
    prompt_version = resolve_prompt_version()
    system_prompt = load_system_prompt(prompt_version, profil)
    # a prompt stating another refusal sentence would make refusal detection fail silently
    if "réponds exactement :" in system_prompt and profil.refus not in system_prompt:
        raise ValueError(f"prompt {prompt_version} does not contain the profile refusal sentence")
    llm_max_classification = resolve_llm_max_classification(resolved_settings.provider)
    router = Router(
        gateway=resolved_gateway,
        small=resolved_settings.small,
        large=resolved_settings.large,
        system_prompt=system_prompt,
        prompt_version=prompt_version,
        max_classification=llm_max_classification,
        refusal_text=profil.refus,
    )
    retriever = Retriever.from_jsonl(resolve_corpus_path())
    documents_path = resolve_documents_path()
    documents = (
        DocumentIndex.from_jsonl(documents_path) if documents_path else DocumentIndex([])
    )
    values_path = resolve_values_path()
    # an invalid file stops the start-up, like the corpus; no file = registry unavailable
    registry = (Registry.from_jsonl(values_path, resolve_changes_path()) if values_path and values_path.exists()
                else Registry([], []))
    pdf_dir = resolve_pdf_dir()
    # pinned at start-up like the levels: `current` may move to a new release before the restart
    pdf_root = pdf_dir.resolve() if pdf_dir else None

    depot_root = depot.resolve_depot_path()

    def home_path() -> str:
        """Lists only, no avis: the registry is the page worth landing on."""
        return "/valeurs" if registry.available() and len(documents) == 0 else "/recherche"

    def _registry_or_404() -> Registry:
        if not registry.available():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registre indisponible")
        return registry

    def _document_or_404(file: str, role: Role) -> DocumentInfo:
        document = documents.get(file, role)
        if document is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document introuvable")
        return document

    app = FastAPI(
        title="Secure RAG Router",
        version=APP_VERSION,
        description=(
            "API RAG sécurisée : retrieval RBAC, masquage PII, "
            "routage de modèles avec fallback."
        ),
    )
    app.state.users = UserStore(users_path or resolve_users_path())
    app.state.sessions = SessionStore(now=now)
    app.state.throttle = LoginThrottle(now=now)
    journal = AccessLog(resolve_access_log_path())

    @app.get("/", include_in_schema=False)
    def home() -> RedirectResponse:
        return RedirectResponse(home_path(), status_code=status.HTTP_303_SEE_OTHER)

    @app.get("/demo", include_in_schema=False)
    def demo_page() -> FileResponse:
        return FileResponse(INDEX_HTML, media_type="text/html")

    @app.get("/recherche", include_in_schema=False, response_model=None)
    def search_page(request: Request) -> FileResponse | RedirectResponse:
        if session_identity(request) is None:
            return RedirectResponse("/connexion", status_code=status.HTTP_303_SEE_OTHER)
        return FileResponse(SEARCH_HTML, media_type="text/html", headers={"Cache-Control": NO_STORE})

    @app.get("/valeurs", include_in_schema=False, response_model=None)
    def values_page(request: Request) -> FileResponse | RedirectResponse:
        if session_identity(request) is None:
            return RedirectResponse("/connexion", status_code=status.HTTP_303_SEE_OTHER)
        return FileResponse(VALUES_HTML, media_type="text/html", headers={"Cache-Control": NO_STORE})

    @app.get("/theme.css", include_in_schema=False)
    def theme() -> FileResponse:
        return FileResponse(THEME_CSS, media_type="text/css", headers={"Cache-Control": "public, max-age=3600"})

    @app.get("/connexion", include_in_schema=False)
    def login_page() -> FileResponse:
        return FileResponse(LOGIN_HTML, media_type="text/html")

    @app.post("/connexion", include_in_schema=False)
    async def login(request: Request) -> RedirectResponse:
        body = await request.body()
        form = parse_qs(body.decode("utf-8", "replace")) if len(body) <= 4096 else {}
        user_id = form.get("user_id", [""])[0].strip()
        password = form.get("password", [""])[0]
        throttle, users = app.state.throttle, app.state.users
        user = users.get(user_id) if user_id else None
        if throttle.locked(user_id) or user is None or user.disabled or not user.password_hash \
                or not verify_password(password, user.password_hash):
            if user_id:
                throttle.failed(user_id)
            # a mistyped password may sit in the id field: only known ids are written
            journal.record("login_failed", user.user_id if user else "inconnu", user.role.value if user else None)
            return RedirectResponse("/connexion?erreur=1", status_code=status.HTTP_303_SEE_OTHER)
        throttle.succeeded(user_id)
        journal.record("login_ok", user.user_id, user.role.value)
        response = RedirectResponse(home_path(), status_code=status.HTTP_303_SEE_OTHER)
        response.set_cookie("session", app.state.sessions.create(user.user_id), httponly=True,
                            samesite="strict", path="/", secure=request.url.scheme == "https")
        return response

    @app.post("/deconnexion", include_in_schema=False)
    def logout(request: Request) -> RedirectResponse:
        token = request.cookies.get("session")
        identity = session_identity(request)
        if identity is not None:
            journal.record("logout", identity.user_id, identity.role.value)
        if token:
            app.state.sessions.delete(token)
        response = RedirectResponse("/connexion", status_code=status.HTTP_303_SEE_OTHER)
        response.delete_cookie("session", path="/", httponly=True, samesite="strict")
        return response

    @app.get("/v1/me", response_model=MeResponse, tags=["ops"])
    def me(response: Response, identity: Identity = Depends(get_identity)) -> MeResponse:
        response.headers["Cache-Control"] = NO_STORE
        return MeResponse(user_id=identity.user_id, display_name=identity.display_name, role=identity.role,
                          depot=depot_root is not None and identity.role == Role.ADMIN)

    @app.get("/v1/profil", tags=["ops"])
    def profil_texts(request: Request, response: Response) -> dict:
        """Page texts of the profile, never the AI settings. Without login only the tool name: the login
        page needs nothing else, and a client's other texts (examples, level names) stay inside."""
        response.headers["Cache-Control"] = NO_STORE
        try:
            get_identity(request, request.headers.get("X-API-Key"))
        except HTTPException:
            return {"outil": profil.interface["outil"]}
        return profil.interface

    @app.get("/healthz", response_model=HealthResponse, tags=["ops"])
    def healthz() -> HealthResponse:
        return HealthResponse(status="ok", version=app.version)

    @app.post("/v1/search", response_model=SearchResponse, tags=["search"])
    def search(
        payload: SearchRequest,
        response: Response,
        identity: Identity = Depends(get_identity),
    ) -> SearchResponse:
        request_id = uuid4().hex
        started = perf_counter()
        terms = query_terms(payload.query)
        if not terms:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="La requête ne contient aucun terme cherchable.",
            )
        matches = retriever.match_all(payload.query, identity.role)
        if payload.file:  # a forbidden avis has no allowed match: same empty answer as an unknown one
            matches = [match for match in matches if split_source(match.source)[0] == payload.file]
        hits: list[SearchHit] = []
        for match in matches[payload.offset : payload.offset + payload.limit]:
            file, page = split_source(match.source)
            extract, highlights = make_extract(match.content, terms)
            document = documents.get(file, identity.role)
            hits.append(
                SearchHit(
                    doc_id=match.doc_id,
                    title=match.title,
                    classification=match.classification,
                    file=file,
                    page=page,
                    reference=document.reference if document else None,
                    published_at=document.published_at if document else None,
                    extract=extract,
                    highlights=highlights,
                    warning=match.warning,
                )
            )
        log_search_completed(
            request_id=request_id,
            role=identity.role.value,
            total=len(matches),
            latency_ms=_elapsed_ms(started),
        )
        response.headers["X-Request-ID"] = request_id
        return SearchResponse(
            request_id=request_id,
            role=identity.role,
            total=len(matches),
            offset=payload.offset,
            hits=hits,
        )

    def _rejected_level(item: dict) -> Role:
        """A name is shown to roles allowed to read its folder; no or unknown level = admin (hide when unsure)."""
        try:
            return Role(item.get("level", Role.ADMIN.value))
        except ValueError:
            return Role.ADMIN

    @app.get("/v1/status", response_model=StatusResponse, tags=["search"])
    def update_status(response: Response, identity: Identity = Depends(get_identity)) -> StatusResponse:
        response.headers["Cache-Control"] = NO_STORE
        path = os.environ.get("STATUS_PATH")  # read at each request: the nightly run rewrites it
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8")) if path else None
            rejected = [(item["file"], _rejected_level(item)) for item in data["rejected"]]
        except (OSError, ValueError, KeyError, TypeError):
            data = None
        changes = len(registry.new_changes(identity.role)) if registry.available() else None
        if not isinstance(data, dict):
            return StatusResponse(available=False, changes=changes)
        published = data.get("published") is True  # a failed run left the previous release online
        lists = data.get("rejected_lists")
        return StatusResponse(
            available=True,
            updated_at=data.get("updated_at") if published else None,
            documents=data.get("documents") if published else None,
            rejected_count=len(rejected),
            rejected_files=[file for file, level in rejected if can_access(identity.role, level)],
            changes=changes,
            # official lists are public: every role may see which file was set aside
            rejected_lists=[str(item.get("file", ""))[:200] for item in lists if isinstance(item, dict)]
            if isinstance(lists, list) else [],
        )

    @app.post("/v1/valeurs/recherche", response_model=ValueSearchResponse, tags=["valeurs"])
    def value_search(
        payload: ValueSearchRequest, response: Response, identity: Identity = Depends(get_identity)
    ) -> ValueSearchResponse:
        response.headers["Cache-Control"] = NO_STORE
        return ValueSearchResponse(results=_registry_or_404().search(payload.query, identity.role))

    @app.post("/v1/valeurs/fiche", response_model=SubstanceFiche, tags=["valeurs"])
    def value_fiche(
        payload: ValueFicheRequest, response: Response, identity: Identity = Depends(get_identity)
    ) -> SubstanceFiche:
        response.headers["Cache-Control"] = NO_STORE
        fiche = _registry_or_404().fiche(payload.cle, identity.role, date.today())
        if fiche is None:  # hidden and unknown give the same answer
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Substance introuvable")
        return fiche

    @app.get("/v1/valeurs/changements", response_model=ChangesResponse, tags=["valeurs"])
    def value_changes(response: Response, identity: Identity = Depends(get_identity)) -> ChangesResponse:
        response.headers["Cache-Control"] = NO_STORE
        return ChangesResponse(changes=_registry_or_404().new_changes(identity.role))

    @app.post("/v1/depot", status_code=status.HTTP_201_CREATED, tags=["documents"])
    async def drop_pdf(
        request: Request, niveau: str, nom: str, identity: Identity = Depends(get_identity)
    ) -> dict[str, str]:
        if depot_root is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dépôt non configuré")
        try:
            if identity.role != Role.ADMIN:
                raise depot.DepotError(status.HTTP_403_FORBIDDEN, "Seule la direction peut déposer des documents.")
            depot.check(niveau, nom)
            # not a "simple" type: a same-site form cannot send it without a CORS preflight, which fails here
            if request.headers.get("content-type") != "application/pdf":
                raise depot.DepotError(415, "Envoyez le fichier en application/pdf.")
            if int(request.headers.get("content-length") or 0) > depot.MAX_BYTES:
                raise depot.DepotError(413, "Fichier trop gros (50 Mo au plus).")
            data = bytearray()
            async for chunk in request.stream():
                data += chunk
                if len(data) > depot.MAX_BYTES:
                    raise depot.DepotError(413, "Fichier trop gros (50 Mo au plus).")
            await run_in_threadpool(depot.save, depot_root, niveau, nom, data)
        except depot.DepotError as error:
            journal.record("depot", identity.user_id, identity.role.value, f"{niveau}/{nom}"[:250], error.status)
            raise HTTPException(status_code=error.status, detail=str(error)) from None
        journal.record("depot", identity.user_id, identity.role.value, f"{niveau}/{nom}", status.HTTP_201_CREATED)
        return {"nom": nom, "niveau": niveau}

    @app.get("/v1/documents", response_model=RecentDocumentsResponse, tags=["documents"])
    def recent_documents(
        response: Response, limite: int = Query(5, ge=1, le=50), identity: Identity = Depends(get_identity)
    ) -> RecentDocumentsResponse:
        response.headers["Cache-Control"] = NO_STORE
        return RecentDocumentsResponse(documents=[
            RecentDocument(**d.model_dump(include={"file", "title", "reference", "published_at", "classification"}))
            for d in documents.recent(identity.role, limite)
        ])

    @app.get("/v1/documents/{file}", response_model=DocumentInfo, tags=["documents"])
    def document_fiche(
        file: str, response: Response, identity: Identity = Depends(get_identity)
    ) -> DocumentInfo:
        response.headers["Cache-Control"] = NO_STORE
        return _logged("fiche", file, identity, lambda: _document_or_404(file, identity.role))

    @app.get("/v1/documents/{file}/pdf", tags=["documents"])
    def document_pdf(file: str, identity: Identity = Depends(get_identity)) -> FileResponse:
        return _logged("pdf", file, identity, lambda: _pdf_response(file, identity))

    def _logged(event: str, file: str, identity: Identity, serve: Callable[[], T]) -> T:
        try:
            result = serve()
        except HTTPException as error:
            journal.record(event, identity.user_id, identity.role.value, file, error.status_code)
            raise
        journal.record(event, identity.user_id, identity.role.value, file, 200)
        return result

    def _pdf_response(file: str, identity: Identity) -> FileResponse:
        document = _document_or_404(file, identity.role)
        if pdf_root is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document introuvable")
        path = (pdf_root / document.file).resolve()
        if path.parent != pdf_root or not path.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document introuvable")
        return FileResponse(path, media_type="application/pdf", headers={"Cache-Control": NO_STORE})

    @app.post("/v1/query", response_model=QueryResponse, tags=["rag"])
    def query(
        payload: QueryRequest,
        response: Response,
        identity: Identity = Depends(get_identity),
    ) -> QueryResponse:
        request_id = uuid4().hex
        started = perf_counter()

        redacted_question = redact_pii(payload.question)
        # Passages above the LLM cap are never retrieved for the prompt.
        llm_role = (
            identity.role
            if can_access(llm_max_classification, identity.role)
            else llm_max_classification
        )
        hits = retriever.search(redacted_question.text, llm_role, payload.top_k)
        redaction_count = redacted_question.count
        redacted_types = set(redacted_question.types)

        passages: list[PromptPassage] = []
        sources: list[Source] = []
        for hit in hits:
            redacted_title = redact_pii(hit.title)
            redacted_content = redact_pii(hit.content)
            redaction_count += redacted_title.count + redacted_content.count
            redacted_types.update(redacted_title.types)
            redacted_types.update(redacted_content.types)
            passages.append(
                PromptPassage(
                    doc_id=hit.doc_id,
                    title=redacted_title.text,
                    content=redacted_content.text,
                    classification=hit.classification,
                    source=hit.source,
                )
            )
            sources.append(
                Source(
                    doc_id=hit.doc_id,
                    title=hit.title,
                    classification=hit.classification,
                    score=hit.score,
                    source=hit.source,
                )
            )

        try:
            generation = router.generate(
                question=redacted_question.text,
                passages=passages,
            )
        except ModelNotConfiguredError:
            latency_ms = _elapsed_ms(started)
            log_query_failed(
                request_id=request_id,
                role=identity.role.value,
                error_type="model_not_configured",
                latency_ms=latency_ms,
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="LLM provider is not configured",
                headers={"X-Request-ID": request_id},
            ) from None
        except ModelAPIError as exc:
            latency_ms = _elapsed_ms(started)
            log_query_failed(
                request_id=request_id,
                role=identity.role.value,
                error_type="model_api_error",
                error_model=exc.model,
                error_status=exc.status_code,
                latency_ms=latency_ms,
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="LLM provider failed",
                headers={"X-Request-ID": request_id},
            ) from None
        except Exception:
            latency_ms = _elapsed_ms(started)
            log_query_failed(
                request_id=request_id,
                role=identity.role.value,
                error_type="internal_error",
                latency_ms=latency_ms,
            )
            raise

        latency_ms = _elapsed_ms(started)
        usage = UsageInfo(
            prompt_tokens=generation.prompt_tokens,
            completion_tokens=generation.completion_tokens,
            cost_usd=generation.cost_usd,
            latency_ms=latency_ms,
        )
        routing = RoutingInfo(
            tier=generation.tier,
            model=generation.model,
            prompt_version=generation.prompt_version,
            fallback_used=generation.fallback_used,
            reason=generation.reason,
        )
        security = SecurityInfo(
            pii_redacted=redaction_count > 0,
            redaction_count=redaction_count,
            redacted_types=[
                pii_type for pii_type in PIIType if pii_type in redacted_types
            ],
        )
        log_query_completed(
            request_id=request_id,
            role=identity.role.value,
            tier=generation.tier,
            model=generation.model,
            prompt_version=generation.prompt_version,
            fallback_used=generation.fallback_used,
            reason=generation.reason,
            prompt_tokens=generation.prompt_tokens,
            completion_tokens=generation.completion_tokens,
            cost_usd=generation.cost_usd,
            latency_ms=latency_ms,
            source_count=len(sources),
            pii_redaction_count=redaction_count,
        )
        response.headers["X-Request-ID"] = request_id
        segments, citations = ([], []) if generation.refused else _number_citations(generation.segments, hits)
        return QueryResponse(
            request_id=request_id,
            role=identity.role,
            answer=profil.refus if generation.refused else generation.answer,
            sources=sources,
            routing=routing,
            security=security,
            usage=usage,
            segments=segments,
            citations=citations,
            refused=generation.refused,
        )

    return app


app = create_app()
