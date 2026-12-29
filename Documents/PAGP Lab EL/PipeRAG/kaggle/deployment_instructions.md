# Kaggle deployment (live RAG playground)

The research dashboard runs on the Windows laptop from static files. Only the
playground chat needs this Kaggle API.

This path is a **single-process playground**. S1–S3 run retrieve-then-generate
on one GPU. S4 runs Trick A in-process (guess nprobe=4, overlap full search
with guess decode, confirm or restart). It is **not** the MPI across-query
benchmark: a second generator is not loaded, and S2 has no second query to
overlap.

## Prerequisites

- Kaggle notebook with GPU (T4 x2 is what the original experiments used).
- Dataset / working files:
  - `rag_data/index.faiss`
  - `rag_data/chunks.pkl`
- Kaggle Secret named **`NGROK_AUTH_TOKEN`** (ngrok dashboard → Your Authtoken).
  Never put the token in the notebook, HTML, JavaScript, or Git.

## 1. Copy backend files into the notebook

Upload or paste `backend/app.py`, `backend/rag_engine.py` into
`/kaggle/working/piperag_backend/`.

If this notebook already built `rag_data` in `/kaggle/working/rag_data`, point
`PIPERAG_DATA_DIR` there.

## 2. Install API extras

```python
!pip install -q fastapi uvicorn pyngrok
```

`faiss-cpu`, `sentence-transformers`, `transformers`, and `torch` should already
be present from the research notebook. Reinstall if this is a fresh session.

## 3. Start FastAPI + ngrok

```python
import os, sys, threading, time
from kaggle_secrets import UserSecretsClient
from pyngrok import ngrok
import uvicorn

os.environ["PIPERAG_DATA_DIR"] = "/kaggle/working/rag_data"
os.environ["PIPERAG_NPROBE"] = "64"          # playground default; not a benchmark knob
os.environ["PIPERAG_LOAD_ON_START"] = "1"
sys.path.insert(0, "/kaggle/working/piperag_backend")

token = UserSecretsClient().get_secret("NGROK_AUTH_TOKEN")
ngrok.set_auth_token(token)
public = ngrok.connect(8000, bind_tls=True)
print("Paste this into the dashboard API base URL field:")
print(public.public_url)

def run():
    uvicorn.run("app:app", host="0.0.0.0", port=8000, log_level="info")

threading.Thread(target=run, daemon=True).start()
```

Wait until `/api/health` reports `"loaded": true`. First load downloads
`all-MiniLM-L6-v2` and `Qwen/Qwen2.5-1.5B-Instruct` if they are not cached.

## 4. Connect the dashboard

1. Open the local dashboard (see README).
2. Go to **RAG Playground**.
3. Paste the ngrok HTTPS URL (no trailing path), for example
   `https://xxxx.ngrok-free.app`.
4. Click **Save & check**. Status should become **Connected**.
5. **Single setup**: pick S1–S4 and **Send**. **Comparison**: **Run all
   configurations** (S1→S2→S3→S4, same question). The UI marks whichever
   setup was fastest **on that request**; reruns can differ.


ngrok URLs change every session. Update the field; do not hardcode it in
`app.js`. Optional local override: `frontend/config.local.js` (gitignored).

## 5. GPU memory

Qwen2.5-1.5B-Instruct is loaded in float16 on `cuda:0`. The playground uses
**one** GPU. Do not launch MPI S3/S4 (two generator processes) in the same
session as this API.

Playground generation default is `max_new_tokens=64` (profile script used 64;
benchmarks used 16). The UI can request 1–256.

## 6. CORS

`app.py` allows all origins so the laptop static site can call ngrok. Restrict
this if you ever expose a long-lived host.

## Health contract

`GET /api/health` returns engine status, CUDA availability, chunk count, and
explicitly `"not_mpi_benchmark": true`.

`POST /api/query`

```json
{
  "question": "How is Joan Molinsky better known?",
  "top_k": 5,
  "max_new_tokens": 64,
  "setup": "s1",
  "search_condition": "light_search"
}
```
`setup` is `s1` | `s2` | `s3` | `s4`. `search_condition` is `light_search`
(nprobe=64, qpr=1) or `heavy_search` (nprobe=1024, qpr=6). Defaults: s1 +
light. Response includes `answer`, `retrieved_context`, timings,
`config`, `execution`, and for S4 `trick_a`.
`POST /api/compare` — same question through S1–S4 in order on one GPU (later
setups may be warmer):
```json
{
  "question": "How is Joan Molinsky better known?",
  "top_k": 5,
  "max_new_tokens": 64,
  "search_condition": "light_search"
}
```
Returns `results[]`, `fastest_setup`, `fastest_total_time_ms`, and
`variance_note`. Those timings are this request only, not the 32-run matrix.
Playground generation default is `max_new_tokens=64` (1–256). 
