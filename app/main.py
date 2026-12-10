"""The web API: POST /ask and GET /health. Run:
uvicorn app.main:app --host 127.0.0.1 --port 8001

The collection and the raw-page cache are read once at startup. After a new index is built the
API must be restarted to see it.
"""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Annotated

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from fastapi import FastAPI, Request
from pydantic import BaseModel, StringConstraints

from app.ask import AskResponse, ask
from app.config import Settings, cache_path, load_settings, pdf_sha256
from app.extract import load_cache
from app.reader import AnswerReader, load_reader
from app.rerank import Scorer, load_reranker
from app.search import open_collection
from app.select import Selector, load_query_rewriter, load_selector


class Health(BaseModel):
    index_ready: bool
    collection: str | None
    chunks: int
    scope: str
    reranker: bool = False  # True when the local re-ranker model is loaded
    selector: str = "local"  # "llm" when the optional model selector is switched on
    query_rewrite: bool = False
    reader: str = "local"  # "openrouter" when the optional online reader is switched on


def open_index(
    settings: Settings, embedding_function: chromadb.EmbeddingFunction
) -> tuple[chromadb.Collection | None, dict[int, str]]:
    """The collection for the current settings (None when missing) and the raw-page cache.

    A missing PDF or index folder is not an error here: the API starts and answers
    `unavailable`, so the emergency and refusal rules still work.
    """
    raw_pages = load_cache(cache_path(settings))
    if not settings.pdf_path.exists() or not settings.chroma_dir.exists():
        return None, raw_pages
    client = chromadb.PersistentClient(
        path=str(settings.chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
    )
    collection = open_collection(
        settings, pdf_sha256(settings.pdf_path), client, embedding_function
    )
    return collection, raw_pages


def create_app(
    settings: Settings | None = None,
    embedding_function: chromadb.EmbeddingFunction | None = None,
    reranker_loader: Callable[[Settings], Scorer | None] | None = None,
    selector_loader: Callable[[Settings], Selector | None] | None = None,
    query_rewriter_loader: Callable[[Settings], Callable[[str], str] | None] | None = None,
    reader_loader: Callable[[Settings], AnswerReader | None] | None = None,
) -> FastAPI:
    """Build the API. Tests pass their own settings and a fake embedder.

    `reranker_loader` and `selector_loader` are called once at startup. Without them the API runs
    Step A (cosine only) and never contacts a model.
    """
    settings = settings or load_settings()
    Question = Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=settings.question_max_chars
        ),
    ]

    class AskRequest(BaseModel):
        question: Question

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        embedder = embedding_function or DefaultEmbeddingFunction()
        application.state.settings = settings
        application.state.collection, application.state.raw_pages = open_index(settings, embedder)
        application.state.reranker = reranker_loader(settings) if reranker_loader else None
        application.state.selector = selector_loader(settings) if selector_loader else None
        application.state.query_rewriter = (
            query_rewriter_loader(settings) if query_rewriter_loader else None
        )
        application.state.reader = reader_loader(settings) if reader_loader else None
        yield

    api = FastAPI(title="Clinic Reference Assistant", lifespan=lifespan)

    @api.post("/ask", response_model=AskResponse)
    def ask_endpoint(body: AskRequest, request: Request) -> AskResponse:
        state = request.app.state
        return ask(
            body.question,
            state.collection,
            state.settings,
            state.raw_pages,
            state.reranker,
            state.selector,
            state.query_rewriter,
            state.reader,
        )

    @api.get("/health", response_model=Health)
    def health(request: Request) -> Health:
        state = request.app.state
        collection = state.collection
        return Health(
            index_ready=collection is not None,
            collection=collection.name if collection is not None else None,
            chunks=collection.count() if collection is not None else 0,
            scope=state.settings.scope,
            reranker=state.reranker is not None,
            selector="llm" if state.selector is not None else "local",
            query_rewrite=state.query_rewriter is not None,
            reader="openrouter" if state.reader is not None else "local",
        )

    return api


app = create_app(
    reranker_loader=load_reranker,
    selector_loader=load_selector,
    query_rewriter_loader=load_query_rewriter,
    reader_loader=load_reader,
)
