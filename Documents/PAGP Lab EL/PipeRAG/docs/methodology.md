# Methodology notes (from the original notebook)

## Workloads (`step1_build_data.py`)

200 TriviaQA evaluation questions, plus 10 unused warmup questions.

| Name | Arrival process |
| --- | --- |
| Slow | Uniform 2.0 s gap |
| Medium | Uniform 0.6 s gap (intended ≈ generation time G) |
| Fast | Uniform 0.2 s gap |
| Bursty | Exponential gaps; every 40 questions alternate mean 0.70 s and 0.12 s (seed 42) |

## Profiling (`step2_profile.py` / `profile_summary.json`)

Standalone CPU search vs nprobe, and a separate generation profile
(`max_new_tokens=64` in the profiler — **different** from the 16-token
benchmark cap). Do not mix profiler generation times with benchmark `mean_gen_s`.

## Metrics (JSON field names, units seconds unless noted)

| Field | Meaning |
| --- | --- |
| `throughput_qpm` | `num_queries / total_wall_time_s * 60` |
| `total_wall_time_s` | First arrival origin → last `t_gen_end` |
| `mean_e2e_s` | Mean of `t_gen_end - t_arrive` |
| `p95_e2e_s` | 95th percentile of e2e |
| `mean_search_s` | Final IVF search duration (S4: final search only) |
| `mean_wait_before_search_s` | `t_search_start - t_arrive` (S4: first of guess or final) |
| `mean_wait_for_gpu_s` | `t_gen_start - t_search_end` (S4: max with 0) |
| `mean_queue_wait_s` | wait before search + wait for GPU |
| `mean_ttft_s` | First kept output token − gen start |
| `mean_decode_s` | `gen_time - ttft` |
| `mean_gen_s` | Full generation (S4 includes wasted work on a miss) |
| `hit_rate` | Among guessed queries, fraction with matching chunk ids |
| `total_wasted_tokens` | Tokens thrown away on misses |

Latency breakdown charts use the notebook formula so parts sum to mean e2e:
wait before search, search not hidden by overlap, wait for GPU, TTFT, decode.

## Primary experiment matrix

32 files in `kaggle_outputs/results_all`:

`{light_search,heavy_search} × {slow,medium,fast,bursty} × {s1,s2,s3,s4}`

200 queries, `max_new_tokens=16`, `faiss_threads=1`, `top_k=5`.

`results_step4_all` is the heavy-search S2–S4 subset **copied** into
`results_all` (byte-identical in this download). Not a second condition.

## Supplementary (`kaggle_outputs/results`)

50-question medium tests (`test_base`, `test_pipe`, `test_pipe2`,
`test_s4_control`, `test_s4_g4`) and 30-question idle-sleep / yield
diagnostics. Shown separately; not averaged into the 32-run matrix.

## Answer equivalence

`step5_complete_missing.py` checked that S2/S3/S4 answers match S1 for each
200-question cell. The dashboard does not re-run that GPU check.

## What this platform does not claim

- Playground latency is not a benchmark number.
- Missing `plots1` PNGs are not reconstructed as fake screenshots; charts are
  redrawn from JSON.
- No metric is filled with zero when the field is absent (`null` in the compact
  index).
