from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")


def test_nine_sections_present():
    for sid in (
        "overview",
        "architecture",
        "configurations",
        "benchmarking",
        "workloads",
        "speculative",
        "explorer",
        "playground",
        "methodology",
    ):
        assert f'id="{sid}"' in HTML


def test_config_and_assets_linked():
    assert "config.js" in HTML
    assert "app.js" in HTML
    assert "style.css" in HTML
    assert "chart.js" in HTML.lower() or "Chart.min.js" in HTML or "chart.umd" in HTML
    assert "mermaid" in HTML.lower()


def test_config_separates_api_url():
    cfg = (ROOT / "frontend" / "config.js").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "PIPERAG_CONFIG" in cfg
    assert "ngrok-skip-browser-warning" in js
    assert "apiBaseUrl" in cfg
    assert "compareTimeoutMs" in cfg


def test_playground_modes_and_compare():
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "Run all configurations" in HTML
    assert 'id="pg-mode-single"' in HTML
    assert 'id="pg-mode-compare"' in HTML
    assert 'id="chart-pg-latency"' in HTML
    assert 'id="pg-answers"' in HTML
    assert 'id="pg-contexts"' in HTML
    assert 'id="pg-fastest"' in HTML
    assert "/api/compare" in js
    assert "fastest this request" in js
    assert "this request only" in js.lower() or "This request only" in js


def test_data_files_exist():
    data = ROOT / "frontend" / "data"
    for name in (
        "benchmark_index.json",
        "trajectories.json",
        "supplementary.json",
        "workloads.json",
        "profile_summary.json",
        "warmup_questions.json",
    ):
        assert (data / name).exists(), name
