"""Validate original Kaggle JSON and the compact frontend index."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
KAGGLE = ROOT / "kaggle_outputs"
INDEX = ROOT / "PipeRAG" / "frontend" / "data" / "benchmark_index.json"

REGIMES = {
    "light_search": (64, 1),
    "heavy_search": (1024, 6),
}
PATTERNS = ["slow", "medium", "fast", "bursty"]


def test_index_exists_and_mapping_ok():
    data = json.loads(INDEX.read_text(encoding="utf-8"))
    assert data["all_mapping_ok"] is True
    assert data["step4_all_identical_to_heavy"] is True
    assert len(data["runs"]) == 32


def test_setup_modes_from_raw_files():
    expected = {1: "baseline", 2: "pipelined", 3: "pipelined", 4: "trickA"}
    for regime in REGIMES:
        for pat in PATTERNS:
            for s, mode in expected.items():
                path = KAGGLE / "results_all" / f"{regime}_{pat}_s{s}.json"
                d = json.loads(path.read_text(encoding="utf-8"))
                assert d["mode"] == mode
                nprobe, qpr = REGIMES[regime]
                assert d["nprobe"] == nprobe
                assert d["queries_per_retrieval"] == qpr
                assert d["num_queries"] == 200
                if s >= 3:
                    assert d.get("num_generators") == 2
                if s == 4:
                    assert d.get("guess_nprobe") == 4
                    assert "total_wasted_tokens" in d
                    assert d["hit_rate"] is None or 0.0 <= d["hit_rate"] <= 1.0


def test_missing_fields_are_null_not_zero_in_index():
    data = json.loads(INDEX.read_text(encoding="utf-8"))
    s1 = next(r for r in data["runs"] if r["setup"] == "s1")
    assert s1["hit_rate"] is None
    assert s1["total_wasted_tokens"] is None
    s4 = next(r for r in data["runs"] if r["setup"] == "s4")
    assert s4["hit_rate"] is not None
    assert isinstance(s4["total_wasted_tokens"], int)


def test_units_not_silently_converted():
    data = json.loads(INDEX.read_text(encoding="utf-8"))
    raw = json.loads(
        (KAGGLE / "results_all" / "heavy_search_fast_s4.json").read_text(encoding="utf-8")
    )
    compact = next(
        r
        for r in data["runs"]
        if r["search_condition"] == "heavy_search" and r["workload"] == "fast" and r["setup"] == "s4"
    )
    assert compact["throughput_qpm"] == raw["throughput_qpm"]
    assert compact["mean_e2e_s"] == raw["mean_e2e_s"]
    assert compact["p95_e2e_s"] == raw["p95_e2e_s"]
    assert compact["mean_search_s"] == raw["mean_search_s"]


def test_no_cross_condition_average_in_index():
    data = json.loads(INDEX.read_text(encoding="utf-8"))
    # Each run is one cell; dashboard must not pre-average light with heavy.
    keys = {(r["search_condition"], r["workload"], r["setup"]) for r in data["runs"]}
    assert len(keys) == 32


def test_supplementary_kept_separate():
    supp = json.loads(
        (ROOT / "PipeRAG" / "frontend" / "data" / "supplementary.json").read_text(encoding="utf-8")
    )
    names = {r["experiment_name"] for r in supp["runs"]}
    assert "test_base" in names
    assert "test_s4_control" in names
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    assert all(r.get("source_set") == "results_all" for r in index["runs"])


def test_step4_byte_identical_to_heavy():
    import hashlib

    for s in (2, 3, 4):
        for pat in PATTERNS:
            a = (KAGGLE / "results_step4_all" / f"res_s{s}_{pat}.json").read_bytes()
            b = (KAGGLE / "results_all" / f"heavy_search_{pat}_s{s}.json").read_bytes()
            assert hashlib.sha256(a).digest() == hashlib.sha256(b).digest()


def test_latency_breakdown_sums_to_mean_e2e():
    data = json.loads(INDEX.read_text(encoding="utf-8"))
    for r in data["runs"]:
        parts = r["latency_breakdown_s"]
        total = sum(parts.values())
        assert total == pytest.approx(r["mean_e2e_s"], rel=2e-3, abs=5e-3)
