from urllib.request import urlopen
import json

base = "http://127.0.0.1:8080"
paths = [
    "/",
    "/style.css",
    "/app.js",
    "/config.js",
    "/data/benchmark_index.json",
    "/data/trajectories.json",
    "/data/workloads.json",
    "/data/supplementary.json",
]
for p in paths:
    r = urlopen(base + p)
    body = r.read()
    print(r.status, p, len(body))
html = urlopen(base + "/").read().decode("utf-8", "replace")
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
    assert f'id="{sid}"' in html, sid
print("sections_ok")
idx = json.loads(urlopen(base + "/data/benchmark_index.json").read())
assert len(idx["runs"]) == 32
assert idx["all_mapping_ok"] is True
print("runs", len(idx["runs"]), "mapping", idx["all_mapping_ok"])
