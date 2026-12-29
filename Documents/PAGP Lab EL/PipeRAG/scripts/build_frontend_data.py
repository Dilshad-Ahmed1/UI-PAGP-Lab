"""Build compact frontend JSON from original Kaggle benchmark files.

Preserves original metric names and units. Does not invent measurements.
"""
from __future__ import annotations

import json
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KAGGLE = ROOT / "kaggle_outputs"
OUT = ROOT / "PipeRAG" / "frontend" / "data"

SETUPS = {
    1: {
        "id": "s1",
        "label": "S1 Baseline RAG",
        "notebook_name": "Setup 1: Baseline",
        "mode": "baseline",
        "mpi_ranks": 2,
        "generators": 1,
        "script": "step3_pipeline_mpi.py --mode baseline",
    },
    2: {
        "id": "s2",
        "label": "S2 Pipelined, 1 generator",
        "notebook_name": "Setup 2: Pipelined, 1 gen",
        "mode": "pipelined",
        "mpi_ranks": 2,
        "generators": 1,
        "script": "step3_pipeline_mpi.py --mode pipelined",
    },
    3: {
        "id": "s3",
        "label": "S3 Pipelined, 2 generators",
        "notebook_name": "Setup 3: Pipelined, 2 gen",
        "mode": "pipelined",
        "mpi_ranks": 3,
        "generators": 2,
        "script": "setup3_two_gen_mpi.py",
    },
    4: {
        "id": "s4",
        "label": "S4 Two generators + Trick A",
        "notebook_name": "Setup 4: 2 gen + Trick A",
        "mode": "trickA",
        "mpi_ranks": 3,
        "generators": 2,
        "script": "setup4_trickA_mpi.py",
    },
}

REGIMES = {
    "light_search": {"nprobe": 64, "queries_per_retrieval": 1, "label": "Light search"},
    "heavy_search": {"nprobe": 1024, "queries_per_retrieval": 6, "label": "Heavy search"},
}
PATTERNS = ["slow", "medium", "fast", "bursty"]

SUMMARY_KEYS = [
    "mode",
    "num_generators",
    "jobs_per_generator",
    "queries_file",
    "num_queries",
    "nprobe",
    "guess_nprobe",
    "faiss_threads",
    "queries_per_retrieval",
    "max_new_tokens",
    "clock",
    "idle_sleep_ms",
    "pick",
    "total_wall_time_s",
    "throughput_qpm",
    "mean_e2e_s",
    "median_e2e_s",
    "p95_e2e_s",
    "mean_queue_wait_s",
    "mean_wait_before_search_s",
    "mean_wait_for_gpu_s",
    "mean_search_s",
    "mean_ttft_s",
    "mean_decode_s",
    "mean_gen_s",
    "mean_report_delay_s",
    "num_guessed",
    "guess_fraction",
    "hit_rate",
    "mean_guess_search_s",
    "mean_hidden_search_s",
    "total_wasted_tokens",
    "mean_wasted_tokens_per_guess",
    "mean_wasted_time_per_guess_s",
]

TRAJ_KEYS = [
    "qid",
    "gen_rank",
    "arrival_offset",
    "t_arrive",
    "t_search_start",
    "t_search_end",
    "t_dispatch",
    "t_gen_start",
    "t_first_token",
    "t_gen_end",
    "e2e_latency",
    "wait_before_search",
    "wait_for_gpu",
    "queue_wait",
    "search_time",
    "ttft",
    "decode_time",
    "gen_time",
    "guess_used",
    "hit",
    "wasted_tokens",
    "wasted_time",
    "t_guess_start",
]


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def summarize(d: dict) -> dict:
    out = {}
    for k in SUMMARY_KEYS:
        if k in d:
            out[k] = d[k]
        else:
            out[k] = None
    return out


def trajectory(d: dict) -> dict:
    rows = d.get("per_query") or []
    packed = {k: [] for k in TRAJ_KEYS}
    for r in rows:
        for k in TRAJ_KEYS:
            packed[k].append(r.get(k, None))
    return packed


def mean(xs):
    vals = [x for x in xs if x is not None]
    return sum(vals) / len(vals) if vals else None


def breakdown(d: dict) -> dict:
    """Same parts as notebook step5b/fix_fig1/step6: parts add to mean e2e."""
    parts = {
        "Wait before search": [],
        "Search (not hidden)": [],
        "Wait for GPU": [],
        "GPU prefill (TTFT)": [],
        "GPU decode": [],
    }
    for r in d.get("per_query") or []:
        first = r["t_guess_start"] if r.get("t_guess_start") is not None else r["t_search_start"]
        wait_gpu = max(0.0, r["t_gen_start"] - r["t_search_end"])
        parts["Wait before search"].append(first - r["t_arrive"])
        parts["Search (not hidden)"].append(max(0.0, r["t_gen_start"] - first - wait_gpu))
        parts["Wait for GPU"].append(wait_gpu)
        parts["GPU prefill (TTFT)"].append(r["ttft"])
        parts["GPU decode"].append(r["decode_time"])
    return {k: (sum(v) / len(v) if v else None) for k, v in parts.items()}


def percentiles(xs, ps):
    if not xs:
        return {f"p{p}": None for p in ps}
    s = sorted(xs)
    n = len(s)
    out = {}
    for p in ps:
        if n == 1:
            out[f"p{p}"] = s[0]
            continue
        k = (n - 1) * (p / 100.0)
        f = int(k)
        c = min(f + 1, n - 1)
        out[f"p{p}"] = s[f] + (s[c] - s[f]) * (k - f)
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    runs = []
    trajectories = {}
    mapping_checks = []
    overlap = []

    for regime in REGIMES:
        for pat in PATTERNS:
            for s in (1, 2, 3, 4):
                path = KAGGLE / "results_all" / f"{regime}_{pat}_s{s}.json"
                d = json.loads(path.read_text(encoding="utf-8"))
                run_id = f"{regime}|{pat}|s{s}"
                summary = summarize(d)
                summary.update(
                    {
                        "run_id": run_id,
                        "source_file": f"kaggle_outputs/results_all/{path.name}",
                        "source_set": "results_all",
                        "setup": f"s{s}",
                        "setup_n": s,
                        "workload": pat,
                        "search_condition": regime,
                        "latency_breakdown_s": breakdown(d),
                    }
                )
                lats = [r["e2e_latency"] for r in d["per_query"]]
                extra = percentiles(lats, [50, 90, 95, 99])
                extra["max_e2e_s"] = max(lats) if lats else None
                extra["min_e2e_s"] = min(lats) if lats else None
                summary["tail_from_per_query_s"] = extra
                runs.append(summary)
                trajectories[run_id] = trajectory(d)

                expected_mode = SETUPS[s]["mode"]
                actual_mode = d.get("mode")
                gens = d.get("num_generators")
                mapping_checks.append(
                    {
                        "run_id": run_id,
                        "expected_mode": expected_mode,
                        "actual_mode": actual_mode,
                        "mode_ok": actual_mode == expected_mode
                        or (s == 2 and actual_mode == "pipelined" and gens in (None, 1)),
                        "nprobe_ok": d.get("nprobe") == REGIMES[regime]["nprobe"],
                        "qpr_ok": d.get("queries_per_retrieval")
                        == REGIMES[regime]["queries_per_retrieval"],
                        "num_generators": gens,
                    }
                )

    # Step 4 overlap with heavy_search s2-s4
    for s in (2, 3, 4):
        for pat in PATTERNS:
            a = KAGGLE / "results_step4_all" / f"res_s{s}_{pat}.json"
            b = KAGGLE / "results_all" / f"heavy_search_{pat}_s{s}.json"
            ha, hb = file_sha(a), file_sha(b)
            overlap.append(
                {
                    "step4_file": a.name,
                    "results_all_file": b.name,
                    "identical": ha == hb,
                    "sha256_match": ha == hb,
                }
            )

    supplementary = []
    for path in sorted((KAGGLE / "results").glob("*.json")):
        d = json.loads(path.read_text(encoding="utf-8"))
        summary = summarize(d)
        summary.update(
            {
                "run_id": f"supplementary|{path.stem}",
                "source_file": f"kaggle_outputs/results/{path.name}",
                "source_set": "results_supplementary",
                "experiment_name": path.stem,
                "latency_breakdown_s": breakdown(d),
            }
        )
        supplementary.append(summary)

    workloads = {}
    for name in PATTERNS:
        qpath = KAGGLE / "rag_data" / f"queries_{name}.json"
        qs = json.loads(qpath.read_text(encoding="utf-8"))
        workloads[name] = {
            "count": len(qs),
            "arrival_offsets": [q["arrival_offset"] for q in qs],
            "span_s": qs[-1]["arrival_offset"] if qs else 0,
            "sample_questions": [q["question"] for q in qs[:8]],
        }

    profile = json.loads((KAGGLE / "rag_data" / "profile_summary.json").read_text(encoding="utf-8"))
    warmup = json.loads((KAGGLE / "rag_data" / "warmup_questions.json").read_text(encoding="utf-8"))

    notes = {
        "plots1_status": (
            "Original PNG plots were referenced by the notebook as "
            "fig1_latency_breakdown.png, fig2_per_query_trajectory.png, "
            "fig3_tail_latency_cdf.png, fig4_bottleneck_sensitivity.png, "
            "fig5_queue_backlog.png (plus earlier fig2_bursty_trajectory / "
            "fig3_throughput_bottleneck). The downloaded kaggle_outputs/plots1 "
            "directory did not contain PNG files, so the dashboard recreates "
            "those figures interactively from raw JSON."
        ),
        "results_step4_all": (
            "Notebook step5_complete_missing.py copies results_step4_all/"
            "res_s{2,3,4}_{pattern}.json into results_all/heavy_search_{pattern}_s{2,3,4}.json. "
            "Those 12 files are the same experiments, not a second condition. "
            "The dashboard uses results_all as the primary 32-run matrix and "
            "lists step4 only as provenance."
        ),
        "supplementary": (
            "kaggle_outputs/results/ holds 50-question medium-schedule tests "
            "(test_base, test_pipe, test_pipe2, test_s4_control, test_s4_g4) "
            "and 30-question idle-sleep/yield diagnostics. Displayed separately."
        ),
        "units": {
            "total_wall_time_s": "seconds",
            "throughput_qpm": "questions per minute",
            "mean_e2e_s": "seconds",
            "median_e2e_s": "seconds",
            "p95_e2e_s": "seconds",
            "mean_queue_wait_s": "seconds",
            "mean_wait_before_search_s": "seconds",
            "mean_wait_for_gpu_s": "seconds",
            "mean_search_s": "seconds",
            "mean_ttft_s": "seconds",
            "mean_decode_s": "seconds",
            "mean_gen_s": "seconds",
            "mean_report_delay_s": "seconds",
            "hit_rate": "fraction of guessed queries whose guess chunk ids matched the final search",
            "total_wasted_tokens": "count of generated tokens discarded on Trick A misses",
            "mean_wasted_tokens_per_guess": "tokens",
            "mean_wasted_time_per_guess_s": "seconds",
        },
        "setup_mapping_source": (
            "kaggle.ipynb cell step4_run_setup.py SETUPS dict and "
            "step5b_plot_results.py NAMES. Confirmed against JSON 'mode' and "
            "num_generators fields in results_all."
        ),
        "s2_num_generators": (
            "S2 JSON files omit num_generators (single-generator MPI size=2 script). "
            "S3/S4 store num_generators=2."
        ),
        "live_playground": (
            "The FastAPI playground is sequential retrieve-then-generate on one "
            "process. It is not the MPI benchmark serving path."
        ),
    }

    index = {
        "project": "PipeRAG",
        "title": (
            "PipeRAG: Performance Optimization of Distributed Retrieval-Augmented "
            "Generation Through Across-Query Pipelining and Speculative Early Generation"
        ),
        "dataset": "TriviaQA (mandarjoshi/trivia_qa, rc split)",
        "embed_model": "sentence-transformers/all-MiniLM-L6-v2",
        "llm_model": "Qwen/Qwen2.5-1.5B-Instruct",
        "index": "FAISS IndexIVFFlat, nlist=2048, METRIC_INNER_PRODUCT on L2-normalized 384-d vectors",
        "target_chunks": 300000,
        "chunk_words": 64,
        "chunk_overlap": 12,
        "eval_queries": 200,
        "top_k": 5,
        "max_new_tokens_benchmark": 16,
        "setups": SETUPS,
        "regimes": REGIMES,
        "workloads": {
            "slow": "2.0 s uniform gap (arrival gap > S+G; little queueing)",
            "medium": "0.6 s uniform gap (arrival gap ≈ G; pipelining regime)",
            "fast": "0.2 s uniform gap (arrival gap < G; backlog)",
            "bursty": "Poisson gaps alternating quiet (mean 0.70 s) and burst (mean 0.12 s) every 40 questions",
        },
        "runs": runs,
        "notes": notes,
        "mapping_checks": mapping_checks,
        "step4_overlap": overlap,
        "all_mapping_ok": all(c["mode_ok"] and c["nprobe_ok"] and c["qpr_ok"] for c in mapping_checks),
        "step4_all_identical_to_heavy": all(x["identical"] for x in overlap),
    }

    (OUT / "benchmark_index.json").write_text(json.dumps(index), encoding="utf-8")
    (OUT / "trajectories.json").write_text(json.dumps(trajectories), encoding="utf-8")
    (OUT / "supplementary.json").write_text(
        json.dumps({"runs": supplementary, "notes": notes["supplementary"]}),
        encoding="utf-8",
    )
    (OUT / "workloads.json").write_text(json.dumps(workloads), encoding="utf-8")
    (OUT / "profile_summary.json").write_text(json.dumps(profile), encoding="utf-8")
    (OUT / "warmup_questions.json").write_text(json.dumps(warmup), encoding="utf-8")

    print("runs", len(runs))
    print("mapping_ok", index["all_mapping_ok"])
    print("step4_identical", index["step4_all_identical_to_heavy"])
    print("out", OUT)


if __name__ == "__main__":
    main()
