"""API contract tests with a stub engine (no GPU, no FAISS)."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["PIPERAG_LOAD_ON_START"] = "0"

import pytest
from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

import app as api  # noqa: E402
from rag_engine import QueryResult, SETUP_CATALOG, format_prompt  # noqa: E402


def _stub_result(question, top_k=5, setup="s1", search_condition="light_search", **_):
    nprobe = 1024 if search_condition == "heavy_search" else 64
    mode = SETUP_CATALOG[setup]["mode"]
    trick = None
    if setup == "s4":
        trick = {
            "guessed": True,
            "hit": True,
            "wasted_tokens": 0,
            "guess_chunk_ids": [0],
            "final_chunk_ids": [0],
        }
    return QueryResult(
        request_id=f"test{setup}",
        question=question,
        answer=f"TEST DATA ({setup})",
        retrieved_context=[{"chunk_id": 0, "score": 0.1, "text": "stub"}],
        retrieval_time_ms={"s1": 10.0, "s2": 11.0, "s3": 12.0, "s4": 8.0}[setup],
        generation_time_ms=20.0,
        total_time_ms={"s1": 31.0, "s2": 32.0, "s3": 33.0, "s4": 29.0}[setup],
        nprobe=nprobe,
        top_k=top_k,
        setup=setup,
        mode=mode,
        search_condition=search_condition,
        generated_tokens=4,
        implied_qpm=100.0,
        config={"label": SETUP_CATALOG[setup]["label"], "mode": mode, "nprobe": nprobe},
        execution={"note": "stub", "pipeline_overlap_this_request": setup == "s4", "steps": []},
        trick_a=trick,
    )


@pytest.fixture
def client(monkeypatch):
    class Stub:
        loaded = True
        load_error = None

        def health(self):
            return {
                "status": "ok",
                "engine": "sequential_playground",
                "not_mpi_benchmark": True,
                "loaded": True,
                "cuda_available": False,
                "device": "cpu",
                "nprobe": 64,
                "setups": ["s1", "s2", "s3", "s4"],
            }

        def query(self, question, top_k=5, max_new_tokens=64, setup="s1", search_condition="light_search"):
            return _stub_result(question, top_k=top_k, setup=setup, search_condition=search_condition)

        def query_all(self, question, top_k=5, max_new_tokens=64, search_condition="light_search", setups=None):
            return [
                self.query(question, top_k=top_k, max_new_tokens=max_new_tokens, setup=s, search_condition=search_condition)
                for s in (setups or ["s1", "s2", "s3", "s4"])
            ]

    monkeypatch.setattr(api, "engine", Stub())
    return TestClient(api.app)


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["not_mpi_benchmark"] is True
    assert body["loaded"] is True


def test_query_ok(client):
    r = client.post("/api/query", json={"question": "Who is Joan Molinsky?", "top_k": 5})
    assert r.status_code == 200
    body = r.json()
    assert body["request_id"]
    assert body["answer"] == "TEST DATA (s1)"
    assert body["architecture"] == "sequential_playground"
    assert body["setup"] == "s1"
    assert "retrieval_time_ms" in body
    assert "generation_time_ms" in body
    assert "total_time_ms" in body
    assert body["config"]["label"]


def test_query_setup_s4(client):
    r = client.post(
        "/api/query",
        json={"question": "Who is Joan Molinsky?", "setup": "s4", "search_condition": "heavy_search"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["setup"] == "s4"
    assert body["mode"] == "trickA"
    assert body["nprobe"] == 1024
    assert body["trick_a"]["hit"] is True


def test_query_unknown_setup(client):
    r = client.post("/api/query", json={"question": "hi", "setup": "s9"})
    assert r.status_code == 400


def test_compare_four_setups(client):
    r = client.post("/api/compare", json={"question": "How is Joan Molinsky better known?"})
    assert r.status_code == 200
    body = r.json()
    assert [x["setup"] for x in body["results"]] == ["s1", "s2", "s3", "s4"]
    assert body["fastest_setup"] == "s4"
    assert body["fastest_total_time_ms"] == 29.0
    assert "vary" in body["variance_note"].lower() or "this request" in body["variance_note"].lower()
    assert body["not_mpi_benchmark"] is True
    assert body["execution_order"] == ["s1", "s2", "s3", "s4"]
    assert {x["setup"]: x["answer"] for x in body["results"]}["s4"] == "TEST DATA (s4)"
    assert all("retrieved_context" in x for x in body["results"])


def test_query_empty_rejected(client):
    r = client.post("/api/query", json={"question": ""})
    assert r.status_code == 422


def test_format_prompt_matches_notebook():
    prompt = format_prompt("Q?", ["chunk-a", "chunk-b"])
    assert prompt.startswith("Answer the question concisely using only the provided context.")
    assert "[1] chunk-a" in prompt
    assert "[2] chunk-b" in prompt
    assert prompt.endswith("Question: Q?\nAnswer:")


def test_health_when_unloaded(monkeypatch):
    monkeypatch.setattr(
        api,
        "engine",
        SimpleNamespace(
            loaded=False,
            load_error="index missing",
            health=lambda: {
                "status": "not_loaded",
                "loaded": False,
                "load_error": "index missing",
                "not_mpi_benchmark": True,
            },
        ),
    )
    c = TestClient(api.app)
    r = c.get("/api/health")
    assert r.status_code == 200
    assert r.json()["loaded"] is False
    q = c.post("/api/query", json={"question": "hi"})
    assert q.status_code == 503
    cmp = c.post("/api/compare", json={"question": "hi"})
    assert cmp.status_code == 503
