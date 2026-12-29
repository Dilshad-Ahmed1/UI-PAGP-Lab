"""FastAPI playground API for PipeRAG.

Intended to run on Kaggle (GPU). The research dashboard does not need this
process; only live inference does.
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from rag_engine import (
    DEFAULT_MAX_NEW_TOKENS,
    DEFAULT_NPROBE,
    DEFAULT_TOP_K,
    SEARCH_CONDITIONS,
    SETUP_CATALOG,
    QueryResult,
    RagEngine,
)

DATA_DIR = os.environ.get("PIPERAG_DATA_DIR", "/kaggle/working/rag_data")
NPROBE = int(os.environ.get("PIPERAG_NPROBE", str(DEFAULT_NPROBE)))
LOAD_ON_START = os.environ.get("PIPERAG_LOAD_ON_START", "1") not in ("0", "false", "False")

engine = RagEngine(data_dir=DATA_DIR, nprobe=NPROBE)

VARIANCE_NOTE = (
    "Answers and latency can vary between runs of the same setup. "
    "Figures below are measurements for this request, not a claim that one "
    "configuration always wins."
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if LOAD_ON_START:
        try:
            engine.load()
        except Exception as exc:  # noqa: BLE001 — report via /api/health
            engine.load_error = str(exc)
            engine.loaded = False
    yield


app = FastAPI(
    title="PipeRAG Live Inference",
    description=(
        "Playground API: S1–S3 sequential retrieve-then-generate; S4 Trick A "
        "in-process. This is not the MPI across-query benchmark architecture."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1)
    top_k: int = Field(DEFAULT_TOP_K, ge=1, le=20)
    max_new_tokens: int = Field(DEFAULT_MAX_NEW_TOKENS, ge=1, le=256)
    setup: str = Field("s1", description="s1, s2, s3, or s4")
    search_condition: str = Field("light_search")


class CompareRequest(BaseModel):
    question: str = Field(..., min_length=1)
    top_k: int = Field(DEFAULT_TOP_K, ge=1, le=20)
    max_new_tokens: int = Field(DEFAULT_MAX_NEW_TOKENS, ge=1, le=256)
    search_condition: str = Field("light_search")
    setups: list[str] = Field(default_factory=lambda: ["s1", "s2", "s3", "s4"])


class QueryResponse(BaseModel):
    request_id: str
    question: str
    answer: str
    retrieved_context: list[dict[str, Any]]
    retrieval_time_ms: float
    generation_time_ms: float
    total_time_ms: float
    nprobe: int
    top_k: int
    architecture: str = "sequential_playground"
    setup: str = "s1"
    mode: str = "baseline"
    search_condition: str = "light_search"
    max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS
    generated_tokens: int = 0
    implied_qpm: float | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    execution: dict[str, Any] = Field(default_factory=dict)
    trick_a: dict[str, Any] | None = None


class CompareResponse(BaseModel):
    question: str
    search_condition: str
    top_k: int
    max_new_tokens: int
    execution_order: list[str]
    results: list[QueryResponse]
    fastest_setup: str | None
    fastest_total_time_ms: float | None
    variance_note: str
    wall_time_ms: float
    not_mpi_benchmark: bool = True


def _to_response(result: QueryResult) -> QueryResponse:
    return QueryResponse(
        request_id=result.request_id,
        question=result.question,
        answer=result.answer,
        retrieved_context=result.retrieved_context,
        retrieval_time_ms=result.retrieval_time_ms,
        generation_time_ms=result.generation_time_ms,
        total_time_ms=result.total_time_ms,
        nprobe=result.nprobe,
        top_k=result.top_k,
        setup=result.setup,
        mode=result.mode,
        search_condition=result.search_condition,
        max_new_tokens=result.max_new_tokens,
        generated_tokens=result.generated_tokens,
        implied_qpm=result.implied_qpm,
        config=result.config,
        execution=result.execution,
        trick_a=result.trick_a,
    )


def _ensure_ready() -> None:
    if not engine.loaded:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "engine_not_ready",
                "message": engine.load_error or "Models are not loaded yet.",
            },
        )


def _validate_setup(setup: str) -> str:
    sid = setup.lower()
    if sid not in SETUP_CATALOG:
        raise HTTPException(status_code=400, detail=f"Unknown setup {setup!r}")
    return sid


def _validate_regime(name: str) -> str:
    if name not in SEARCH_CONDITIONS:
        raise HTTPException(status_code=400, detail=f"Unknown search_condition {name!r}")
    return name


@app.get("/api/health")
def health():
    return engine.health()


@app.post("/api/query", response_model=QueryResponse)
def query(body: QueryRequest):
    _ensure_ready()
    setup = _validate_setup(body.setup)
    regime = _validate_regime(body.search_condition)
    try:
        result = engine.query(
            body.question.strip(),
            top_k=body.top_k,
            max_new_tokens=body.max_new_tokens,
            setup=setup,
            search_condition=regime,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return _to_response(result)


@app.post("/api/compare", response_model=CompareResponse)
def compare(body: CompareRequest):
    _ensure_ready()
    regime = _validate_regime(body.search_condition)
    order = [_validate_setup(s) for s in body.setups]
    if not order:
        raise HTTPException(status_code=400, detail="setups must be non-empty")
    import time

    t0 = time.perf_counter()
    try:
        if hasattr(engine, "query_all"):
            results = engine.query_all(
                body.question.strip(),
                top_k=body.top_k,
                max_new_tokens=body.max_new_tokens,
                search_condition=regime,
                setups=order,
            )
        else:
            results = [
                engine.query(
                    body.question.strip(),
                    top_k=body.top_k,
                    max_new_tokens=body.max_new_tokens,
                    setup=sid,
                    search_condition=regime,
                )
                for sid in order
            ]
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    payloads = [_to_response(r) for r in results]
    fastest = min(payloads, key=lambda r: r.total_time_ms) if payloads else None
    wall_ms = (time.perf_counter() - t0) * 1000.0
    return CompareResponse(
        question=body.question.strip(),
        search_condition=regime,
        top_k=body.top_k,
        max_new_tokens=body.max_new_tokens,
        execution_order=order,
        results=payloads,
        fastest_setup=fastest.setup if fastest else None,
        fastest_total_time_ms=fastest.total_time_ms if fastest else None,
        variance_note=VARIANCE_NOTE,
        wall_time_ms=round(wall_ms, 2),
    )


@app.get("/")
def root():
    return {
        "service": "PipeRAG playground API",
        "docs": "/docs",
        "health": "/api/health",
        "query": "POST /api/query",
        "compare": "POST /api/compare",
        "setups": list(SETUP_CATALOG.keys()),
    }
