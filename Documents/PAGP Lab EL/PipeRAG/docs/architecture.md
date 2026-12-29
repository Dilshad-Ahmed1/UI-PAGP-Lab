# PipeRAG architecture

## Two different systems

| Surface | What it is | When it runs |
| --- | --- | --- |
| Research dashboard | Static HTML/CSS/JS + Chart.js. Reads compact JSON derived from `kaggle_outputs/results_all`. | Always, on the laptop. No GPU. |
| Live playground | FastAPI + FAISS + MiniLM + Qwen2.5-1.5B-Instruct | Only when a Kaggle GPU session is tunneled with ngrok. |
| Benchmark runners | MPI programs in `kaggle.ipynb` | Original experiments only. Not used by the playground. |

Do not treat a playground answer’s latency as a benchmark measurement.

## Benchmark architecture (from `kaggle.ipynb`)

Shared wall clock: `time.time()` for timestamps compared across ranks.
`time.perf_counter()` only for durations inside one rank. Finish time is
stamped by the generator.

### Data path (offline, step 1)

TriviaQA `rc` stream → 64-word chunks (12-word overlap), target 300 000 chunks
→ `all-MiniLM-L6-v2` 384-d L2-normalized embeddings → FAISS `IndexIVFFlat`
(`nlist=2048`, inner product).

### S1 — Baseline (`step3_pipeline_mpi.py --mode baseline`, 2 ranks)

Rank 0 CPU: wait for arrival → encode + IVF search → MPI send prompt → **block**
for result. Rank 1 GPU: `model.generate(..., do_sample=False, max_new_tokens=16)`.

No overlap between search of query *i+1* and generation of query *i*.

### S2 — Across-query pipelining, 1 generator (same script, `--mode pipelined`)

Rank 0 searches the next arrived query while rank 1 generates the current one.
A ready queue holds prompts if the GPU is busy.

### S3 — Two generators (`setup3_two_gen_mpi.py`, 3 ranks)

Rank 0 CPU search + schedule. Rank 1 → GPU 0, rank 2 → GPU 1.
`CUDA_VISIBLE_DEVICES` is set **before** importing torch/faiss.

### S4 — Trick A (`setup4_trickA_mpi.py`, 3 ranks)

If a generator is free when a query arrives:

1. Quick IVF search with `guess_nprobe=4`.
2. Send `TAG_GUESS` so generation starts immediately.
3. Full search with the regime `nprobe` (64 or 1024) and `queries_per_retrieval`.
4. Send `TAG_FINAL`. Hit if guess chunk ids equal final ids (same order).
   Miss: discard tokens and restart from the final prompt.

If no generator is free, only the final search is queued (no guess).

## Search conditions

Defined in `step5_complete_missing.py`:

- Light: `nprobe=64`, `queries_per_retrieval=1`
- Heavy: `nprobe=1024`, `queries_per_retrieval=6` (repeat encode+search as a load knob)

`queries_per_retrieval > 1` is disclosed as an experimental load knob, not as
additional unique documents.

## Playground architecture

One Python process, one loaded generator (`cuda:0`). Same prompt template as
the notebook. Not MPI.

| Playground setup | What actually runs |
| --- | --- |
| S1 | Encode + IVF (`nprobe` / `queries_per_retrieval` from the selected search condition) → generate. |
| S2 | Same serial path. Execution details record that across-query overlap needs a second query. |
| S3 | Same serial path. FIFO “pick generator 0”; second GPU is not loaded. |
| S4 | Guess search (`guess_nprobe=4`) → guess decode concurrent with full search → hit keeps the guess answer; miss restarts on the final prompt. No mid-decode abort. |

`POST /api/compare` runs S1→S4 sequentially. GPU warmup can favor later
setups. Reported fastest setup is for that request only.
