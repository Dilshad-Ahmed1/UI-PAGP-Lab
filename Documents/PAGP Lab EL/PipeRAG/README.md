# PipeRAG research platform

Dashboard for the Kaggle experiments on **across-query pipelining** and **Trick A** (speculative early generation) for distributed RAG.

The dashboard is static. It does **not** need a GPU. Live chat needs a Kaggle FastAPI process tunneled with ngrok.

## Audit findings (from `kaggle.ipynb` and JSON files)

Verified configuration mapping (`step4_run_setup.py` and each file’s `mode` field):

| Label | JSON `mode` | MPI | What it is |
| --- | --- | --- | --- |
| S1 | `baseline` | 2 ranks | Serial retrieve-then-generate |
| S2 | `pipelined` | 2 ranks | Across-query pipelining, 1 GPU |
| S3 | `pipelined` + `num_generators: 2` | 3 ranks | Two GPU generators |
| S4 | `trickA` | 3 ranks | Two generators + `guess_nprobe=4` |

- Light search: `nprobe=64`, `queries_per_retrieval=1`
- Heavy search: `nprobe=1024`, `queries_per_retrieval=6`
- Workloads: slow 2.0 s, medium 0.6 s, fast 0.2 s, bursty Poisson phases
- Primary matrix: 32 files in `kaggle_outputs/results_all` (200 queries each)
- `results_step4_all` is **byte-identical** to `results_all/heavy_search_*_s{2,3,4}.json` (notebook copy). The UI uses the 32-file matrix once.
- `kaggle_outputs/results/` is a separate 50- and 30-query diagnostic set (Results Explorer → Supplementary).
- Original `plots1` PNGs were **not** in the download; charts are rebuilt from JSON.
- `index.faiss` and `chunks.pkl` were not in this download. Live RAG needs them on Kaggle.

Times in JSON are **seconds**. Throughput is **questions per minute**. Missing Trick A fields render as *missing*, not zero.

## Step-by-step: run the dashboard on Windows

1. Install Python 3.10+ if needed (`python --version`).
2. Open PowerShell and go to the project folder:

```powershell
cd "C:\Users\dilsh\Documents\PAGP Lab EL\PipeRAG"
```

3. Start the local server:

```powershell
python serve.py --port 8080
```

4. In a browser, open [http://127.0.0.1:8080/](http://127.0.0.1:8080/)
5. Use the left sidebar: Overview, Architecture, Configurations, Benchmarking, Workloads, Speculative Generation, Results Explorer, Playground, Methodology.
6. Leave this window running while you use the site. Stop with `Ctrl+C`.

Equivalent without `serve.py`:

```powershell
cd "C:\Users\dilsh\Documents\PAGP Lab EL\PipeRAG\frontend"
python -m http.server 8080
```

Do **not** open `index.html` as a `file://` URL. The dashboard fetches JSON via HTTP.

### Optional API URL without editing `app.js`

Paste the ngrok URL in **RAG Playground** (saved in `localStorage`).  
Or set `apiBaseUrl` in `frontend/config.js`, or create gitignored `frontend/config.local.js` that assigns `window.PIPERAG_CONFIG.apiBaseUrl` and add a script tag yourself.

## Step-by-step: run tests (no GPU)

```powershell
cd "C:\Users\dilsh\Documents\PAGP Lab EL\PipeRAG"
pip install pytest httpx fastapi pydantic numpy
pytest -q tests
```

These tests parse the benchmark files, check S1–S4 mapping, confirm step-4 overlap, keep missing speculative fields as `null`, and exercise the API with a **stub** engine labeled as test data. They do **not** run Qwen or FAISS.

## Step-by-step: live playground (Kaggle GPU)

The laptop cannot run the full RAG models without `index.faiss` / `chunks.pkl` and a GPU. Use Kaggle.

1. In Kaggle: **Add-ons → Secrets** → add `NGROK_AUTH_TOKEN` (from the ngrok dashboard). Never put the token in HTML, JS, Git, or the notebook text.
2. Copy `backend/app.py` and `backend/rag_engine.py` into `/kaggle/working/piperag_backend/`.
3. Point `PIPERAG_DATA_DIR` at the notebook’s `rag_data` (must contain `index.faiss` and `chunks.pkl`).
4. Follow [kaggle/deployment_instructions.md](kaggle/deployment_instructions.md) to install FastAPI/uvicorn/pyngrok and start the tunnel.
5. Copy the printed `https://….ngrok-free.app` URL.
6. On the laptop dashboard → **RAG Playground** → paste URL → **Save & check**.
7. Wait until health shows `loaded: true`, then send a question.

Playground architecture is one process / one GPU. S4 Trick A runs in-process. It is **not** the MPI S1–S4 benchmark.

Playground modes:

- **Single setup** — choose S1–S4 and send one question.
- **Comparison** — **Run all configurations** (`POST /api/compare`) and compare answers, retrieved chunk ids, latency, and implied qpm for **that request**. The fastest badge is not a ranking of the research matrix.

Contract:

- `GET /api/health`
- `POST /api/query` with `{"question": "...", "top_k": 5, "setup": "s1", "search_condition": "light_search"}`
- `POST /api/compare` with the same question (runs S1–S4 in order)

## Rebuild compact JSON after changing Kaggle outputs

From the parent folder that contains both `kaggle_outputs/` and `PipeRAG/`:

```powershell
cd "C:\Users\dilsh\Documents\PAGP Lab EL"
python PipeRAG\scripts\build_frontend_data.py
```

## Layout

```
PipeRAG/
  frontend/     static dashboard + compact data/
  backend/      FastAPI + rag_engine (Kaggle)
  kaggle/       ngrok / Kaggle notes
  docs/
  tests/
  scripts/build_frontend_data.py
  serve.py
```

Large files (`index.faiss`, `chunks.pkl`, model weights, ngrok tokens) stay out of Git.
