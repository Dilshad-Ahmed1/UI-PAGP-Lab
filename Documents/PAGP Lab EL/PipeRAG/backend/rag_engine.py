"""Single-process RAG engine for the live playground.

This is not the MPI benchmark path. S1–S3 share retrieve-then-generate on one
process; S4 runs Trick A (guess nprobe=4, then confirm). Multi-query overlap
and a second generator GPU are not available here — those facts are returned
in each result's execution details rather than simulated.
"""
from __future__ import annotations

import os
import pickle
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import numpy as np

EMBED_MODEL = "all-MiniLM-L6-v2"
LLM_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"
DEFAULT_NPROBE = 64
DEFAULT_TOP_K = 5
DEFAULT_MAX_NEW_TOKENS = 64
GUESS_NPROBE = 4

SEARCH_CONDITIONS = {
    "light_search": {"nprobe": 64, "queries_per_retrieval": 1, "label": "Light search"},
    "heavy_search": {"nprobe": 1024, "queries_per_retrieval": 6, "label": "Heavy search"},
}

SETUP_CATALOG = {
    "s1": {
        "id": "s1",
        "label": "S1 Baseline RAG",
        "mode": "baseline",
        "mpi_ranks": 2,
        "generators": 1,
        "script": "step3_pipeline_mpi.py --mode baseline",
        "playground_path": "serial retrieve-then-generate",
    },
    "s2": {
        "id": "s2",
        "label": "S2 Pipelined, 1 generator",
        "mode": "pipelined",
        "mpi_ranks": 2,
        "generators": 1,
        "script": "step3_pipeline_mpi.py --mode pipelined",
        "playground_path": "ready-queue dispatch for one query (no second query to overlap)",
    },
    "s3": {
        "id": "s3",
        "label": "S3 Pipelined, 2 generators",
        "mode": "pipelined",
        "mpi_ranks": 3,
        "generators": 2,
        "script": "setup3_two_gen_mpi.py",
        "playground_path": "FIFO pick of one generator; second GPU is not loaded in this API",
    },
    "s4": {
        "id": "s4",
        "label": "S4 Two generators + Trick A",
        "mode": "trickA",
        "mpi_ranks": 3,
        "generators": 2,
        "script": "setup4_trickA_mpi.py",
        "playground_path": "guess_nprobe=4, overlap full search with guess decode, confirm or restart",
    },
}


def format_prompt(question: str, chunks: list[str]) -> str:
    """Exact prompt construction from kaggle.ipynb (step3 / setup3 / setup4)."""
    context_block = "\n".join([f"[{i+1}] {c}" for i, c in enumerate(chunks)])
    return (
        f"Answer the question concisely using only the provided context.\n\n"
        f"Context:\n{context_block}\n\n"
        f"Question: {question}\nAnswer:"
    )


def _implied_qpm(total_time_ms: float) -> float | None:
    if total_time_ms is None or total_time_ms <= 0:
        return None
    return round(60000.0 / total_time_ms, 4)


@dataclass
class QueryResult:
    request_id: str
    question: str
    answer: str
    retrieved_context: list[dict[str, Any]]
    retrieval_time_ms: float
    generation_time_ms: float
    total_time_ms: float
    nprobe: int
    top_k: int
    prompt: str = ""
    setup: str = "s1"
    mode: str = "baseline"
    search_condition: str = "light_search"
    max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS
    generated_tokens: int = 0
    implied_qpm: float | None = None
    config: dict[str, Any] = field(default_factory=dict)
    execution: dict[str, Any] = field(default_factory=dict)
    trick_a: dict[str, Any] | None = None


@dataclass
class RagEngine:
    data_dir: str
    embed_model_name: str = EMBED_MODEL
    llm_model_name: str = LLM_MODEL
    nprobe: int = DEFAULT_NPROBE
    loaded: bool = False
    load_error: str | None = None
    device: str = "cpu"
    _index: Any = field(default=None, repr=False)
    _chunks: list[str] | None = field(default=None, repr=False)
    _embedder: Any = field(default=None, repr=False)
    _tokenizer: Any = field(default=None, repr=False)
    _model: Any = field(default=None, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def load(self) -> None:
        import faiss
        import torch
        from sentence_transformers import SentenceTransformer
        from transformers import AutoModelForCausalLM, AutoTokenizer

        index_path = os.path.join(self.data_dir, "index.faiss")
        chunks_path = os.path.join(self.data_dir, "chunks.pkl")
        if not os.path.exists(index_path):
            raise FileNotFoundError(f"FAISS index not found: {index_path}")
        if not os.path.exists(chunks_path):
            raise FileNotFoundError(f"chunks.pkl not found: {chunks_path}")

        self._index = faiss.read_index(index_path)
        self._index.nprobe = self.nprobe
        with open(chunks_path, "rb") as f:
            self._chunks = pickle.load(f)

        use_cuda = torch.cuda.is_available()
        self.device = "cuda:0" if use_cuda else "cpu"
        # Query encoding in the MPI retriever ran on CPU; keep that for fidelity
        # unless no GPU is present (then everything is CPU).
        self._embedder = SentenceTransformer(self.embed_model_name, device="cpu")

        self._tokenizer = AutoTokenizer.from_pretrained(self.llm_model_name)
        load_kw: dict[str, Any] = {}
        if use_cuda:
            load_kw["dtype"] = torch.float16
            load_kw["device_map"] = "cuda:0"
        else:
            load_kw["dtype"] = torch.float32
        self._model = AutoModelForCausalLM.from_pretrained(self.llm_model_name, **load_kw)
        self._model.eval()
        self.loaded = True
        self.load_error = None

    def health(self) -> dict[str, Any]:
        import torch

        n_cuda = int(torch.cuda.device_count()) if torch.cuda.is_available() else 0
        return {
            "status": "ok" if self.loaded else "not_loaded",
            "engine": "sequential_playground",
            "not_mpi_benchmark": True,
            "loaded": self.loaded,
            "load_error": self.load_error,
            "embed_model": self.embed_model_name,
            "llm_model": self.llm_model_name,
            "cuda_available": bool(torch.cuda.is_available()),
            "cuda_device_count": n_cuda,
            "device": self.device,
            "nprobe": self.nprobe,
            "ntotal": int(self._index.ntotal) if self._index is not None else None,
            "num_chunks": len(self._chunks) if self._chunks is not None else None,
            "setups": list(SETUP_CATALOG.keys()),
            "search_conditions": SEARCH_CONDITIONS,
            "guess_nprobe": GUESS_NPROBE,
        }

    def _retrieve(
        self, question: str, top_k: int, nprobe: int, queries_per_retrieval: int
    ) -> tuple[list[dict[str, Any]], list[str], list[int], float]:
        t_r0 = time.perf_counter()
        scores = indices = None
        for _ in range(max(1, int(queries_per_retrieval))):
            q_vec = self._embedder.encode([question], normalize_embeddings=True).astype("float32")
            self._index.nprobe = int(nprobe)
            scores, indices = self._index.search(q_vec, top_k)
        retrieved: list[dict[str, Any]] = []
        texts: list[str] = []
        ids: list[int] = []
        for score, idx in zip(scores[0].tolist(), indices[0].tolist()):
            if idx == -1:
                continue
            text = self._chunks[idx]
            texts.append(text)
            ids.append(int(idx))
            retrieved.append({"chunk_id": int(idx), "score": float(score), "text": text})
        retrieval_ms = (time.perf_counter() - t_r0) * 1000.0
        return retrieved, texts, ids, retrieval_ms

    def _generate(self, prompt: str, max_new_tokens: int) -> tuple[str, int, float]:
        import torch

        t_g0 = time.perf_counter()
        inputs = self._tokenizer(prompt, return_tensors="pt")
        if self.device.startswith("cuda"):
            inputs = {k: v.to(self.device) for k, v in inputs.items()}
        prompt_len = inputs["input_ids"].shape[1]
        with torch.no_grad():
            output_ids = self._model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                do_sample=False,
                pad_token_id=self._tokenizer.eos_token_id,
            )
        if self.device.startswith("cuda"):
            torch.cuda.synchronize()
        new_ids = output_ids[0][prompt_len:]
        n_tokens = int(new_ids.shape[0])
        answer = self._tokenizer.decode(new_ids, skip_special_tokens=True).strip()
        generation_ms = (time.perf_counter() - t_g0) * 1000.0
        return answer, n_tokens, generation_ms

    def query(
        self,
        question: str,
        top_k: int = DEFAULT_TOP_K,
        max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS,
        setup: str = "s1",
        search_condition: str = "light_search",
    ) -> QueryResult:
        with self._lock:
            return self._query_locked(
                question,
                top_k=top_k,
                max_new_tokens=max_new_tokens,
                setup=setup,
                search_condition=search_condition,
            )

    def query_all(
        self,
        question: str,
        top_k: int = DEFAULT_TOP_K,
        max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS,
        search_condition: str = "light_search",
        setups: list[str] | None = None,
    ) -> list[QueryResult]:
        order = setups or ["s1", "s2", "s3", "s4"]
        with self._lock:
            return [
                self._query_locked(
                    question,
                    top_k=top_k,
                    max_new_tokens=max_new_tokens,
                    setup=sid,
                    search_condition=search_condition,
                )
                for sid in order
            ]

    def _query_locked(
        self,
        question: str,
        top_k: int,
        max_new_tokens: int,
        setup: str,
        search_condition: str,
    ) -> QueryResult:
        if not self.loaded:
            raise RuntimeError("RAG engine is not loaded")
        if not question or not question.strip():
            raise ValueError("question must be non-empty")
        setup = str(setup).lower()
        if setup not in SETUP_CATALOG:
            raise ValueError(f"setup must be one of {list(SETUP_CATALOG)}")
        if search_condition not in SEARCH_CONDITIONS:
            raise ValueError(f"search_condition must be one of {list(SEARCH_CONDITIONS)}")
        top_k = int(top_k)
        if top_k < 1 or top_k > 20:
            raise ValueError("top_k must be between 1 and 20")
        max_new_tokens = int(max_new_tokens)
        if max_new_tokens < 1 or max_new_tokens > 256:
            raise ValueError("max_new_tokens must be between 1 and 256")

        meta = SETUP_CATALOG[setup]
        regime = SEARCH_CONDITIONS[search_condition]
        nprobe = int(regime["nprobe"])
        qpr = int(regime["queries_per_retrieval"])
        question = question.strip()
        request_id = uuid.uuid4().hex[:12]
        t0 = time.perf_counter()

        if setup == "s4":
            result = self._run_s4(
                request_id=request_id,
                question=question,
                top_k=top_k,
                max_new_tokens=max_new_tokens,
                nprobe=nprobe,
                qpr=qpr,
                search_condition=search_condition,
                t0=t0,
            )
        else:
            result = self._run_serial(
                request_id=request_id,
                question=question,
                top_k=top_k,
                max_new_tokens=max_new_tokens,
                nprobe=nprobe,
                qpr=qpr,
                setup=setup,
                search_condition=search_condition,
                t0=t0,
            )

        catalog_note = {
            "s1": "Serial retrieve-then-generate. Matches MPI S1 on a single query.",
            "s2": (
                "Pipelining needs a second arrived query while the GPU is busy. "
                "This request is one question, so search and generation do not overlap."
            ),
            "s3": (
                "A second generator GPU is not loaded in this playground process. "
                "The query is dispatched as if picking the first idle generator (FIFO)."
            ),
            "s4": (
                "Trick A is executed in-process: guess search, decode from the guess, "
                "full search concurrently, then keep or restart. Early token abort is "
                "not implemented; a miss waits for the guess decode to finish."
            ),
        }[setup]

        result.config = {
            "setup": setup,
            "label": meta["label"],
            "mode": meta["mode"],
            "benchmark_script": meta["script"],
            "benchmark_mpi_ranks": meta["mpi_ranks"],
            "benchmark_generators": meta["generators"],
            "playground_path": meta["playground_path"],
            "search_condition": search_condition,
            "nprobe": nprobe,
            "queries_per_retrieval": qpr,
            "guess_nprobe": GUESS_NPROBE if setup == "s4" else None,
            "top_k": top_k,
            "max_new_tokens": max_new_tokens,
            "embed_model": self.embed_model_name,
            "llm_model": self.llm_model_name,
            "device": self.device,
            "do_sample": False,
            "not_mpi_benchmark": True,
        }
        result.execution = {
            **result.execution,
            "note": catalog_note,
            "pipeline_overlap_this_request": bool(
                result.execution.get("pipeline_overlap_this_request", False)
            ),
            "second_gpu_used": False,
            "implied_qpm": result.implied_qpm,
            "implied_qpm_note": (
                "60000 / total_time_ms for this one request. Not matrix throughput."
            ),
        }
        return result

    def _run_serial(
        self,
        request_id: str,
        question: str,
        top_k: int,
        max_new_tokens: int,
        nprobe: int,
        qpr: int,
        setup: str,
        search_condition: str,
        t0: float,
    ) -> QueryResult:
        retrieved, texts, ids, retrieval_ms = self._retrieve(question, top_k, nprobe, qpr)
        prompt = format_prompt(question, texts)
        answer, n_tokens, generation_ms = self._generate(prompt, max_new_tokens)
        total_ms = (time.perf_counter() - t0) * 1000.0
        wait_gpu_ms = 0.0
        meta = SETUP_CATALOG[setup]
        return QueryResult(
            request_id=request_id,
            question=question,
            answer=answer,
            retrieved_context=retrieved,
            retrieval_time_ms=round(retrieval_ms, 2),
            generation_time_ms=round(generation_ms, 2),
            total_time_ms=round(total_ms, 2),
            nprobe=nprobe,
            top_k=top_k,
            prompt=prompt,
            setup=setup,
            mode=meta["mode"],
            search_condition=search_condition,
            max_new_tokens=max_new_tokens,
            generated_tokens=n_tokens,
            implied_qpm=_implied_qpm(total_ms),
            execution={
                "steps": [
                    {"name": "encode_and_ivf_search", "nprobe": nprobe, "queries_per_retrieval": qpr, "ms": round(retrieval_ms, 2)},
                    {"name": "wait_for_gpu", "ms": wait_gpu_ms},
                    {"name": "generate", "ms": round(generation_ms, 2), "tokens": n_tokens},
                ],
                "chunk_ids": ids,
                "ready_queue_depth": 1 if setup in ("s2", "s3") else 0,
                "pick": "fifo" if setup == "s3" else None,
                "assigned_generator": 0 if setup == "s3" else None,
                "pipeline_overlap_this_request": False,
            },
        )

    def _run_s4(
        self,
        request_id: str,
        question: str,
        top_k: int,
        max_new_tokens: int,
        nprobe: int,
        qpr: int,
        search_condition: str,
        t0: float,
    ) -> QueryResult:
        guess_ctx, guess_texts, guess_ids, guess_ms = self._retrieve(
            question, top_k, GUESS_NPROBE, 1
        )
        guess_prompt = format_prompt(question, guess_texts)

        gen_box: dict[str, Any] = {}

        def _guess_gen() -> None:
            try:
                ans, ntok, gms = self._generate(guess_prompt, max_new_tokens)
                gen_box["ok"] = True
                gen_box["answer"] = ans
                gen_box["tokens"] = ntok
                gen_box["ms"] = gms
            except Exception as exc:  # noqa: BLE001
                gen_box["ok"] = False
                gen_box["error"] = str(exc)

        worker = threading.Thread(target=_guess_gen, name="piperag-s4-guess-gen", daemon=True)
        worker.start()
        final_ctx, final_texts, final_ids, final_ms = self._retrieve(question, top_k, nprobe, qpr)
        worker.join()
        if not gen_box.get("ok"):
            raise RuntimeError(gen_box.get("error") or "Trick A guess generation failed")

        hit = guess_ids == final_ids
        wasted = 0
        restart_ms = 0.0
        if hit:
            answer = gen_box["answer"]
            n_tokens = int(gen_box["tokens"])
            generation_ms = float(gen_box["ms"])
            retrieved = guess_ctx
            prompt = guess_prompt
            kept = "guess"
        else:
            wasted = int(gen_box["tokens"])
            final_prompt = format_prompt(question, final_texts)
            answer, n_tokens, restart_ms = self._generate(final_prompt, max_new_tokens)
            generation_ms = float(gen_box["ms"]) + restart_ms
            retrieved = final_ctx
            prompt = final_prompt
            kept = "final"

        total_ms = (time.perf_counter() - t0) * 1000.0
        hidden_ms = min(final_ms, float(gen_box["ms"]))
        search_not_hidden_ms = max(0.0, final_ms - float(gen_box["ms"]))
        return QueryResult(
            request_id=request_id,
            question=question,
            answer=answer,
            retrieved_context=retrieved,
            retrieval_time_ms=round(guess_ms + final_ms, 2),
            generation_time_ms=round(generation_ms, 2),
            total_time_ms=round(total_ms, 2),
            nprobe=nprobe,
            top_k=top_k,
            prompt=prompt,
            setup="s4",
            mode="trickA",
            search_condition=search_condition,
            max_new_tokens=max_new_tokens,
            generated_tokens=n_tokens,
            implied_qpm=_implied_qpm(total_ms),
            trick_a={
                "guessed": True,
                "hit": hit,
                "kept_prompt": kept,
                "guess_nprobe": GUESS_NPROBE,
                "guess_chunk_ids": guess_ids,
                "final_chunk_ids": final_ids,
                "guess_search_ms": round(guess_ms, 2),
                "final_search_ms": round(final_ms, 2),
                "guess_generate_ms": round(float(gen_box["ms"]), 2),
                "restart_generate_ms": round(restart_ms, 2),
                "hidden_search_ms": round(hidden_ms, 2),
                "search_not_hidden_ms": round(search_not_hidden_ms, 2),
                "wasted_tokens": wasted,
                "early_abort": False,
            },
            execution={
                "steps": [
                    {"name": "guess_search", "nprobe": GUESS_NPROBE, "ms": round(guess_ms, 2)},
                    {
                        "name": "guess_generate_overlapped_with_final_search",
                        "ms": round(float(gen_box["ms"]), 2),
                        "tokens": int(gen_box["tokens"]),
                    },
                    {
                        "name": "final_search",
                        "nprobe": nprobe,
                        "queries_per_retrieval": qpr,
                        "ms": round(final_ms, 2),
                    },
                    *([{ "name": "restart_generate", "ms": round(restart_ms, 2), "tokens": n_tokens }] if not hit else []),
                ],
                "chunk_ids": final_ids,
                "pipeline_overlap_this_request": True,
                "overlap": "final IVF search concurrent with guess decode",
            },
        )
