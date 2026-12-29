/* PipeRAG dashboard. Presentation only — measurements come from data/*.json */
(() => {
  const COLORS = { s1: "#257de0", s2: "#f47230", s3: "#00b894", s4: "#f2a600" };
  const SETUP_ORDER = ["s1", "s2", "s3", "s4"];
  const WORKS = ["slow", "medium", "fast", "bursty"];
  const PARTS = [
    ["Wait before search", "#f2a600"],
    ["Search (not hidden)", "#257de0"],
    ["Wait for GPU", "#f47230"],
    ["GPU prefill (TTFT)", "#00b894"],
    ["GPU decode", "#6a4ce2"],
  ];

  const charts = {};
  const state = {
    index: null,
    trajectories: null,
    supplementary: null,
    workloads: null,
    profile: null,
    warmup: null,
    mermaidReady: false,
  };

  const $ = (id) => document.getElementById(id);
  const fmt = (v, d = 3) => (v === null || v === undefined ? "—" : Number(v).toFixed(d));
  const fmtMaybe = (v, d = 3) =>
    v === null || v === undefined ? '<span class="missing">missing</span>' : Number(v).toFixed(d);

  function setupLabel(s) {
    const meta = state.index.setups[Number(String(s).replace("s", ""))];
    return meta ? meta.label : s;
  }

  async function loadJSON(path) {
    const res = await fetch(path);
    if (!res.ok) throw new Error(`Failed to load ${path}`);
    return res.json();
  }

  function runsFiltered({ regime, work, setup, source = "results_all" }) {
    let rows = source === "supplementary" ? state.supplementary.runs : state.index.runs;
    if (regime && regime !== "all" && regime !== "both") {
      rows = rows.filter((r) => r.search_condition === regime);
    }
    if (work && work !== "all") rows = rows.filter((r) => r.workload === work);
    if (setup && setup !== "all") rows = rows.filter((r) => r.setup === setup);
    return rows;
  }

  function destroyChart(id) {
    if (charts[id]) {
      charts[id].destroy();
      delete charts[id];
    }
  }

  function makeChart(id, config) {
    destroyChart(id);
    const el = $(id);
    if (!el) return;
    charts[id] = new Chart(el, config);
  }

  function chartDefaults() {
    Chart.defaults.color = "#93a4bf";
    Chart.defaults.borderColor = "rgba(148,163,184,0.16)";
    Chart.defaults.font.family = "IBM Plex Sans";
  }

  /* ---------- Overview ---------- */
  function renderOverview() {
    const heavyFast = runsFiltered({ regime: "heavy_search", work: "fast" });
    const lightSlow = runsFiltered({ regime: "light_search", work: "slow" });
    const s1ff = heavyFast.find((r) => r.setup === "s1");
    const s4ff = heavyFast.find((r) => r.setup === "s4");
    const s1ls = lightSlow.find((r) => r.setup === "s1");
    $("overview-kpis").innerHTML = [
      kpi("Heavy × fast S1 throughput", s1ff.throughput_qpm, "qpm"),
      kpi("Heavy × fast S4 throughput", s4ff.throughput_qpm, "qpm"),
      kpi("Light × slow S1 mean e2e", s1ls.mean_e2e_s, "s"),
      kpi("Primary matrix", 32, "runs × 200 queries"),
    ].join("");

    $("overview-setups").innerHTML = `
      <table class="data">
        <thead><tr><th>Setup</th><th>JSON mode</th><th>MPI ranks</th><th>GPUs</th><th>Script</th></tr></thead>
        <tbody>${Object.values(state.index.setups)
          .map(
            (s) => `<tr>
            <td><span class="badge ${s.id}">${s.label}</span></td>
            <td class="mono">${s.mode}</td>
            <td>${s.mpi_ranks}</td>
            <td>${s.generators}</td>
            <td class="mono">${s.script}</td>
          </tr>`
          )
          .join("")}</tbody>
      </table>
      <p class="metric-sub">Mapping checks: ${state.index.all_mapping_ok ? "all 32 files match" : "FAILED"}.
      Step-4 files identical to heavy S2–S4: ${state.index.step4_all_identical_to_heavy}.</p>`;

    const findings = [];
    for (const regime of ["light_search", "heavy_search"]) {
      for (const work of WORKS) {
        const cell = runsFiltered({ regime, work });
        const qpm = Object.fromEntries(cell.map((r) => [r.setup, r.throughput_qpm]));
        const e2e = Object.fromEntries(cell.map((r) => [r.setup, r.mean_e2e_s]));
        const bestT = SETUP_ORDER.reduce((a, b) => (qpm[a] >= qpm[b] ? a : b));
        const bestL = SETUP_ORDER.reduce((a, b) => (e2e[a] <= e2e[b] ? a : b));
        findings.push(
          `<li><strong>${regime.replace("_", " ")} / ${work}:</strong> highest throughput ${setupLabel(bestT)} (${qpm[bestT]} qpm);
           lowest mean e2e ${setupLabel(bestL)} (${e2e[bestL]} s).
           S1 ${qpm.s1} qpm / ${e2e.s1} s · S4 ${qpm.s4} qpm / ${e2e.s4} s.</li>`
        );
      }
    }
    $("overview-findings").innerHTML = `<ul>${findings.join("")}</ul>`;
  }

  function kpi(label, value, sub) {
    const display =
      typeof value === "number" && !Number.isInteger(value) ? value.toFixed(2) : value;
    return `<article class="card kpi-card"><div class="metric-label">${label}</div>
      <div class="metric-value">${display}</div>
      <div class="metric-sub">${sub}</div></article>`;
  }

 /* ---------- Architecture ---------- */
 async function renderArchitecture() {
  $("pipe-demo").innerHTML = `
    <div class="pipe-row"><div class="pipe-label">S1 Q1</div><div class="pipe-track">
      <div class="pipe-seg" style="left:2%;width:18%;background:var(--s1)">S</div>
      <div class="pipe-seg" style="left:20%;width:40%;background:var(--accent-2)">G</div>
    </div></div>
    <div class="pipe-row"><div class="pipe-label">S1 Q2</div><div class="pipe-track">
      <div class="pipe-seg" style="left:60%;width:18%;background:var(--s1)">S</div>
      <div class="pipe-seg" style="left:78%;width:20%;background:var(--accent-2)">G</div>
    </div></div>
    <div class="pipe-row"><div class="pipe-label">S2 Q1</div><div class="pipe-track">
      <div class="pipe-seg" style="left:2%;width:18%;background:var(--s2)">S</div>
      <div class="pipe-seg" style="left:20%;width:40%;background:var(--accent-2)">G</div>
    </div></div>
    <div class="pipe-row"><div class="pipe-label">S2 Q2</div><div class="pipe-track">
      <div class="pipe-seg" style="left:22%;width:18%;background:var(--s2)">S</div>
      <div class="pipe-seg" style="left:60%;width:28%;background:var(--accent-2)">G</div>
    </div></div>
    <p class="metric-sub">Illustration of overlap, not a measured trace. Measured traces are on Workload Analysis.</p>`;

  if (!window.mermaid) return;

  const archSection = $("architecture") || document.querySelector("#architecture");
  const nodes = Array.from(document.querySelectorAll("#architecture .mermaid"));
  if (!nodes.length) return;

  // Wait one frame if the tab/section just became visible so SVG bounding boxes aren't 0
  if (archSection && archSection.offsetParent === null) return;

  if (!state.mermaidReady) {
    mermaid.initialize({
      startOnLoad: false,
      theme: "dark",
      securityLevel: "loose",
      themeVariables: {
        primaryColor: "#162033",
        primaryTextColor: "#e8eef8",
        lineColor: "#7c9cff",
        secondaryColor: "#111827",
        tertiaryColor: "#0b1220",
      },
    });
    state.mermaidReady = true;
  }

  // Reset any previously failed/processed nodes before re-running
  for (const el of nodes) {
    if (!el.dataset.mermaidSource) {
      el.dataset.mermaidSource = el.textContent.trim();
    }
    if (!el.querySelector("svg")) {
      el.removeAttribute("data-processed");
      el.textContent = el.dataset.mermaidSource;
    }
  }

  const pending = nodes.filter((el) => !el.querySelector("svg"));
  if (pending.length) {
    try {
      await mermaid.run({ nodes: pending });
    } catch (err) {
      console.error("Mermaid render failed:", err);
    }
  }
}

  /* ---------- Configurations ---------- */
  function renderConfigurations() {
    const regime = $("cfg-regime").value;
    const html = SETUP_ORDER.map((sid) => {
      const n = Number(sid[1]);
      const meta = state.index.setups[n];
      const rows = runsFiltered({ regime, setup: sid });
      const mean = (key) => {
        const xs = rows.map((r) => r[key]).filter((v) => v !== null && v !== undefined);
        return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null;
      };
      return `<article class="card">
        <h3><span class="badge ${sid}">${meta.label}</span></h3>
        <p><strong>Mode:</strong> <span class="mono">${meta.mode}</span> ·
           <strong>Ranks:</strong> ${meta.mpi_ranks} · <strong>Generators:</strong> ${meta.generators}</p>
        <p>${describeSetup(sid)}</p>
        <table class="data">
          <tr><th>Orientation mean over 4 workloads (${regime})</th><th></th></tr>
          <tr><td>Throughput (qpm)</td><td>${fmt(mean("throughput_qpm"), 2)}</td></tr>
          <tr><td>Mean e2e (s)</td><td>${fmt(mean("mean_e2e_s"))}</td></tr>
          <tr><td>P95 e2e (s)</td><td>${fmt(mean("p95_e2e_s"))}</td></tr>
          <tr><td>Mean GPU wait (s)</td><td>${fmt(mean("mean_wait_for_gpu_s"))}</td></tr>
        </table>
        <p class="metric-sub">The four-workload mean is labeled as such and is not used in the benchmarking charts.</p>
      </article>`;
    }).join("");
    $("cfg-cards").innerHTML = html;
  }

  function describeSetup(sid) {
    return {
      s1: "Strict serial: wait for the scheduled arrival, search, send the prompt, block until generation finishes, then take the next query. Retrieval never overlaps generation.",
      s2: "Same two ranks as S1, but rank 0 searches arrived queries into a ready queue while rank 1 generates. Dispatch when the GPU is free.",
      s3: "Three ranks. Rank 0 searches; ranks 1–2 each own one GPU. FIFO pick of idle generators in the recorded heavy runs (idle_sleep_ms=0, pick=fifo).",
      s4: "Same two-GPU layout plus Trick A (guess_nprobe=4, pick=lowest, idle_sleep_ms=1). Early decode from a cheap IVF guess; confirm or restart when final ids arrive.",
    }[sid];
  }

  /* ---------- Benchmarking ---------- */
  function renderBenchmarking() {
    const regime = $("bm-regime").value;
    const work = $("bm-work").value;
    const setup = $("bm-setup").value;
    const regimes = regime === "both" ? ["light_search", "heavy_search"] : [regime];
    const works = work === "all" ? WORKS : [work];
    const setups = setup === "all" ? SETUP_ORDER : [setup];

    const labels = [];
    const grouped = [];
    for (const rg of regimes) {
      for (const w of works) {
        labels.push(regimes.length > 1 ? `${rg.replace("_search", "")}/${w}` : w);
        grouped.push({ rg, w });
      }
    }

    const series = (key) =>
      setups.map((sid) => ({
        label: setupLabel(sid),
        backgroundColor: COLORS[sid],
        borderColor: COLORS[sid],
        data: grouped.map(({ rg, w }) => {
          const r = state.index.runs.find(
            (x) => x.search_condition === rg && x.workload === w && x.setup === sid
          );
          return r ? r[key] : null;
        }),
      }));

    const common = {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { boxWidth: 12 } } },
      scales: { y: { beginAtZero: true } },
    };

    makeChart("chart-qpm", {
      type: "bar",
      data: { labels, datasets: series("throughput_qpm") },
      options: { ...common, plugins: { ...common.plugins, tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${c.raw} qpm` } } } },
    });

    makeChart("chart-e2e", {
      type: "bar",
      data: {
        labels,
        datasets: [
          ...setups.map((sid) => ({
            label: `${setupLabel(sid)} mean`,
            backgroundColor: COLORS[sid],
            data: grouped.map(({ rg, w }) => lookup(rg, w, sid, "mean_e2e_s")),
          })),
          ...setups.map((sid) => ({
            label: `${setupLabel(sid)} P95`,
            backgroundColor: COLORS[sid] + "55",
            data: grouped.map(({ rg, w }) => lookup(rg, w, sid, "p95_e2e_s")),
          })),
        ],
      },
      options: common,
    });

    makeChart("chart-parts", {
      type: "bar",
      data: {
        labels: setups.map(setupLabel),
        datasets: [
          { label: "mean_search_s", backgroundColor: "#257de0", data: metricAcrossSetups("mean_search_s") },
          { label: "mean_wait_for_gpu_s", backgroundColor: "#f47230", data: metricAcrossSetups("mean_wait_for_gpu_s") },
          { label: "mean_ttft_s", backgroundColor: "#00b894", data: metricAcrossSetups("mean_ttft_s") },
          { label: "mean_gen_s", backgroundColor: "#a78bfa", data: metricAcrossSetups("mean_gen_s") },
        ],
      },
      options: {
        ...common,
        plugins: {
          ...common.plugins,
          title: {
            display: work === "all" || regime === "both",
            text: work === "all" || regime === "both"
              ? "Showing first matching cell per setup under current filters — open a single workload for a clean comparison"
              : "",
          },
        },
      },
    });

    function metricAcrossSetups(key) {
      return setups.map((sid) => {
        const r = state.index.runs.find(
          (x) =>
            x.setup === sid &&
            (regime === "both" || x.search_condition === regime) &&
            (work === "all" || x.workload === work)
        );
        return r ? r[key] : null;
      });
    }

    const stackLabels = grouped.map(({ rg, w }) =>
      regimes.length > 1 ? `${rg.replace("_search", "")}/${w}` : w
    );
    makeChart("chart-stack", {
      type: "bar",
      data: {
        labels: stackLabels,
        datasets: PARTS.flatMap(([name, color]) =>
          setups.map((sid) => ({
            label: setups.length === 1 ? name : `${sid.toUpperCase()} ${name}`,
            backgroundColor: color,
            stack: sid,
            data: grouped.map(({ rg, w }) => {
              const r = lookupRun(rg, w, sid);
              return r ? r.latency_breakdown_s[name] : null;
            }),
          }))
        ),
      },
      options: {
        ...common,
        plugins: {
          ...common.plugins,
          title: {
            display: true,
            text:
              setups.length === 1
                ? `Breakdown for ${setupLabel(setups[0])} (parts sum to mean e2e)`
                : "One stacked bar per setup (not averaged). Each stack uses the notebook e2e parts.",
          },
        },
        scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true } },
      },
    });

    const tableRows = [];
    for (const rg of regimes) {
      for (const w of works) {
        for (const sid of setups) {
          const r = lookupRun(rg, w, sid);
          if (r) tableRows.push(r);
        }
      }
    }
    $("bm-table").innerHTML = tableHTML(tableRows);

    function lookup(rg, w, sid, key) {
      const r = lookupRun(rg, w, sid);
      return r ? r[key] : null;
    }
  }

  function lookupRun(rg, w, sid) {
    return state.index.runs.find(
      (x) => x.search_condition === rg && x.workload === w && x.setup === sid
    );
  }

  function tableHTML(rows) {
    const cols = [
      ["setup", "Setup"],
      ["search_condition", "Search"],
      ["workload", "Workload"],
      ["throughput_qpm", "qpm"],
      ["mean_e2e_s", "mean e2e s"],
      ["p95_e2e_s", "P95 s"],
      ["mean_search_s", "search s"],
      ["mean_wait_for_gpu_s", "GPU wait s"],
      ["mean_ttft_s", "TTFT s"],
      ["mean_gen_s", "gen s"],
      ["hit_rate", "hit rate"],
      ["total_wasted_tokens", "wasted tok"],
    ];
    return `<thead><tr>${cols.map((c) => `<th>${c[1]}</th>`).join("")}</tr></thead><tbody>${rows
      .map(
        (r) => `<tr>${cols
          .map(([k]) => {
            const v = r[k];
            if (v === null || v === undefined) return `<td class="missing">missing</td>`;
            if (typeof v === "number") return `<td>${Number.isInteger(v) ? v : v.toFixed(4)}</td>`;
            return `<td>${v}</td>`;
          })
          .join("")}</tr>`
      )
      .join("")}</tbody>`;
  }

  /* ---------- Workloads ---------- */
  function inFlight(arrivals, finishes, steps = 240) {
    const tmax = Math.max(...finishes, 1);
    const xs = [];
    const ys = [];
    for (let i = 0; i < steps; i++) {
      const t = (tmax * i) / (steps - 1);
      xs.push(t);
      let n = 0;
      for (let j = 0; j < arrivals.length; j++) {
        if (arrivals[j] <= t && finishes[j] > t) n += 1;
      }
      ys.push(n);
    }
    return { xs, ys };
  }

  function cdf(values) {
    const s = [...values].sort((a, b) => a - b);
    return { x: s, y: s.map((_, i) => (i + 1) / s.length) };
  }

  function renderWorkloads() {
    const regime = $("wl-regime").value;
    const work = $("wl-work").value;
    const cells = SETUP_ORDER.map((sid) => lookupRun(regime, work, sid));
    $("wl-kpis").innerHTML = cells
      .map(
        (r) => `<article class="card">
        <div class="metric-label">${setupLabel(r.setup)}</div>
        <div class="metric-value">${r.throughput_qpm} qpm</div>
        <div class="metric-sub">mean e2e ${fmt(r.mean_e2e_s)} s · P95 ${fmt(r.p95_e2e_s)} s · GPU wait ${fmt(r.mean_wait_for_gpu_s)} s</div>
      </article>`
      )
      .join("");

    const wmeta = state.workloads[work];
    $("wl-desc").textContent = `${state.index.workloads[work]} · ${wmeta.count} queries · span ${wmeta.span_s.toFixed(2)} s`;

    const trajSets = SETUP_ORDER.map((sid) => {
      const tr = state.trajectories[`${regime}|${work}|${sid}`];
      return {
        label: setupLabel(sid),
        borderColor: COLORS[sid],
        backgroundColor: "transparent",
        pointRadius: 0,
        borderWidth: 1.6,
        data: tr.qid.map((q, i) => ({ x: q, y: tr.e2e_latency[i] })),
      };
    });
    makeChart("chart-traj", {
      type: "line",
      data: { datasets: trajSets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        parsing: false,
        scales: { x: { type: "linear", title: { display: true, text: "qid" } }, y: { title: { display: true, text: "e2e s" } } },
      },
    });

    makeChart("chart-cdf", {
      type: "line",
      data: {
        datasets: SETUP_ORDER.map((sid) => {
          const tr = state.trajectories[`${regime}|${work}|${sid}`];
          const c = cdf(tr.e2e_latency);
          return {
            label: setupLabel(sid),
            borderColor: COLORS[sid],
            pointRadius: 0,
            data: c.x.map((x, i) => ({ x, y: c.y[i] })),
          };
        }),
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        parsing: false,
        scales: { x: { title: { display: true, text: "e2e s" } }, y: { min: 0, max: 1, title: { display: true, text: "CDF" } } },
      },
    });

    makeChart("chart-backlog", {
      type: "line",
      data: {
        datasets: SETUP_ORDER.map((sid) => {
          const tr = state.trajectories[`${regime}|${work}|${sid}`];
          const inf = inFlight(tr.t_arrive, tr.t_gen_end);
          return {
            label: setupLabel(sid),
            borderColor: COLORS[sid],
            pointRadius: 0,
            data: inf.xs.map((x, i) => ({ x, y: inf.ys[i] })),
          };
        }),
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        parsing: false,
        scales: {
          x: { title: { display: true, text: "wall time s" } },
          y: { title: { display: true, text: "in flight" }, beginAtZero: true },
        },
      },
    });

    makeChart("chart-wl-parts", {
      type: "bar",
      data: {
        labels: SETUP_ORDER.map(setupLabel),
        datasets: [
          { label: "queue wait s", backgroundColor: "#f2a600", data: cells.map((r) => r.mean_queue_wait_s) },
          { label: "search s", backgroundColor: "#257de0", data: cells.map((r) => r.mean_search_s) },
          { label: "gen s", backgroundColor: "#a78bfa", data: cells.map((r) => r.mean_gen_s) },
        ],
      },
      options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true } } },
    });

    makeChart("chart-arrivals", {
      type: "scatter",
      data: {
        datasets: [
          {
            label: "arrival_offset s",
            backgroundColor: "#7c9cff",
            data: wmeta.arrival_offsets.map((t, i) => ({ x: t, y: 1 })),
            pointRadius: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { display: false, min: 0, max: 2 }, x: { title: { display: true, text: "arrival offset s" } } },
      },
    });
  }

  /* ---------- Speculative ---------- */
  function renderSpeculative() {
    const s4 = state.index.runs.filter((r) => r.setup === "s4");
    const guessed = s4.reduce((a, r) => a + (r.num_guessed || 0), 0);
    const wasted = s4.reduce((a, r) => a + (r.total_wasted_tokens || 0), 0);
    $("spec-kpis").innerHTML = [
      kpi("S4 cells", s4.length, "in the primary matrix"),
      kpi("Guessed queries (sum of cells)", guessed, "not a pooled rate"),
      kpi("Wasted tokens (sum of cells)", wasted, "discarded on misses"),
    ].join("");

    const labels = s4.map((r) => `${r.search_condition.replace("_search", "")}/${r.workload}`);
    makeChart("chart-hit", {
      type: "bar",
      data: {
        labels,
        datasets: [
          { label: "hit_rate", backgroundColor: "#00b894", data: s4.map((r) => r.hit_rate) },
          { label: "guess_fraction", backgroundColor: "#7c9cff", data: s4.map((r) => r.guess_fraction) },
        ],
      },
      options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true, max: 1 } } },
    });
    makeChart("chart-waste", {
      type: "bar",
      data: {
        labels,
        datasets: [{ label: "total_wasted_tokens", backgroundColor: "#f47230", data: s4.map((r) => r.total_wasted_tokens) }],
      },
      options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true } } },
    });

    $("spec-table").innerHTML = `<thead><tr>
      <th>Cell</th><th>guessed</th><th>guess fraction</th><th>hit rate</th>
      <th>mean guess search s</th><th>mean hidden search s</th>
      <th>wasted tokens</th><th>mean wasted tok/guess</th><th>mean wasted time s</th>
      <th>mean e2e s</th></tr></thead><tbody>${s4
        .map(
          (r) => `<tr>
        <td>${r.search_condition} / ${r.workload}</td>
        <td>${r.num_guessed}</td>
        <td>${fmt(r.guess_fraction, 4)}</td>
        <td>${fmtMaybe(r.hit_rate, 4)}</td>
        <td>${fmtMaybe(r.mean_guess_search_s)}</td>
        <td>${fmtMaybe(r.mean_hidden_search_s)}</td>
        <td>${r.total_wasted_tokens}</td>
        <td>${fmtMaybe(r.mean_wasted_tokens_per_guess, 3)}</td>
        <td>${fmtMaybe(r.mean_wasted_time_per_guess_s)}</td>
        <td>${fmt(r.mean_e2e_s)}</td>
      </tr>`
        )
        .join("")}</tbody>`;
  }

  /* ---------- Explorer ---------- */
  let exSort = { key: "throughput_qpm", dir: -1 };

  function explorerRows() {
    const src = $("ex-src").value;
    const q = $("ex-q").value.trim().toLowerCase();
    let rows = src === "supplementary" ? state.supplementary.runs : state.index.runs;
    const setup = $("ex-setup").value;
    const work = $("ex-work").value;
    const reg = $("ex-reg").value;
    if (setup !== "all") rows = rows.filter((r) => r.setup === setup);
    if (work !== "all") rows = rows.filter((r) => r.workload === work);
    if (reg !== "all") rows = rows.filter((r) => r.search_condition === reg);
    if (q) {
      rows = rows.filter((r) => JSON.stringify(r).toLowerCase().includes(q));
    }
    rows = [...rows].sort((a, b) => {
      const av = a[exSort.key];
      const bv = b[exSort.key];
      if (av === null || av === undefined) return 1;
      if (bv === null || bv === undefined) return -1;
      if (av < bv) return -1 * exSort.dir;
      if (av > bv) return 1 * exSort.dir;
      return 0;
    });
    return rows;
  }

  function renderExplorer() {
    const rows = explorerRows();
    const cols = [
      "run_id",
      "setup",
      "search_condition",
      "workload",
      "mode",
      "throughput_qpm",
      "mean_e2e_s",
      "p95_e2e_s",
      "mean_search_s",
      "mean_wait_for_gpu_s",
      "mean_ttft_s",
      "hit_rate",
      "total_wasted_tokens",
      "source_file",
    ];
    $("ex-table").innerHTML = `<thead><tr>${cols
      .map((c) => `<th data-k="${c}">${c}</th>`)
      .join("")}</tr></thead><tbody>${rows
      .map(
        (r, i) =>
          `<tr data-i="${i}">${cols
            .map((c) => {
              const v = r[c];
              if (v === null || v === undefined) return `<td class="missing">missing</td>`;
              return `<td>${typeof v === "number" ? v : v}</td>`;
            })
            .join("")}</tr>`
      )
      .join("")}</tbody>`;
    $("ex-table").querySelectorAll("th").forEach((th) => {
      th.onclick = () => {
        const k = th.dataset.k;
        exSort.dir = exSort.key === k ? -exSort.dir : -1;
        exSort.key = k;
        renderExplorer();
      };
    });
    $("ex-table").querySelectorAll("tbody tr").forEach((tr, i) => {
      tr.onclick = () => {
        $("ex-table").querySelectorAll("tbody tr").forEach((x) => x.classList.remove("selected"));
        tr.classList.add("selected");
        $("ex-json").textContent = JSON.stringify(rows[i], null, 2);
      };
    });
    window.__piperag_ex_rows = rows;
  }

  function exportCSV() {
    const rows = window.__piperag_ex_rows || [];
    if (!rows.length) return;
    const keys = Object.keys(rows[0]).filter((k) => k !== "latency_breakdown_s" && k !== "tail_from_per_query_s" && k !== "jobs_per_generator");
    const lines = [keys.join(",")];
    rows.forEach((r) => {
      lines.push(
        keys
          .map((k) => {
            const v = r[k];
            if (v === null || v === undefined) return "";
            const s = String(v).replaceAll('"', '""');
            return `"${s}"`;
          })
          .join(",")
      );
    });
    const blob = new Blob([lines.join("\n")], { type: "text/csv" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "piperag_filtered_runs.csv";
    a.click();
  }

  /* ---------- Playground ---------- */
  let pgMode = "single";

  function apiBase() {
    return ($("api-base").value || window.PIPERAG_CONFIG.apiBaseUrl || "").replace(/\/$/, "");
  }

  function setApiStatus(kind, text, detail) {
    $("api-status").textContent = text;
    $("api-detail").textContent = detail || "";
    $("api-dot").className = "status-dot " + (kind === "on" ? "on" : kind === "wait" ? "wait" : "off");
    $("side-dot").className = $("api-dot").className;
    $("side-api").textContent = text;
    $("api-badge").className = "badge " + (kind === "on" ? "ok" : kind === "wait" ? "warn" : "bad");
  }

  function apiHeaders(extra) {
    return Object.assign(
      { "ngrok-skip-browser-warning": "true", Accept: "application/json" },
      extra || {}
    );
  }

  async function checkHealth() {
    const base = apiBase();
    if (!base) {
      setApiStatus("off", "Disconnected", "Set an HTTPS ngrok URL for the Kaggle API.");
      return;
    }
    setApiStatus("wait", "Checking…", base);
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), 8000);
    try {
      const res = await fetch(`${base}/api/health`, {
        signal: ctrl.signal,
        headers: apiHeaders(),
      });
      clearTimeout(t);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const body = await res.json();
      if (body.loaded) {
        setApiStatus(
          "on",
          "Connected",
          `${base} · device=${body.device} · chunks=${body.num_chunks ?? "?"} · MPI benchmark path: no`
        );
      } else {
        setApiStatus("wait", "API up, engine not loaded", body.load_error || JSON.stringify(body));
      }
    } catch (err) {
      clearTimeout(t);
      setApiStatus("off", "Disconnected", err.name === "AbortError" ? "Health check timed out" : String(err));
    }
  }

  function addBubble(cls, html) {
    const el = document.createElement("div");
    el.className = "bubble " + cls;
    el.innerHTML = html;
    $("chat-log").appendChild(el);
    $("chat-log").scrollTop = $("chat-log").scrollHeight;
  }

  function escapeHtml(s) {
    return String(s ?? "").replace(/</g, "&lt;");
  }

  function queryPayload(question) {
    return {
      question,
      top_k: Number($("chat-k").value || 5),
      max_new_tokens: Number($("chat-tokens").value || 64),
      setup: $("chat-setup").value,
      search_condition: $("chat-regime").value,
    };
  }

  function setPlaygroundMode(mode) {
    pgMode = mode;
    $("pg-mode-single").classList.toggle("active", mode === "single");
    $("pg-mode-compare").classList.toggle("active", mode === "compare");
    $("pg-single").hidden = mode !== "single";
    $("pg-compare").hidden = mode !== "compare";
    $("pg-setup-field").style.display = mode === "single" ? "" : "none";
    $("chat-send").hidden = mode !== "single";
    $("pg-mode-hint").textContent =
      mode === "single"
        ? "Single setup: one retrieve-then-generate (or Trick A for S4) on the live engine."
        : "Comparison: the same question is submitted to S1, S2, S3, then S4. Timings are this request only.";
  }

  function renderContextList(ctx) {
    if (!ctx || !ctx.length) return "<p class='metric-sub'>No retrieved_context in response.</p>";
    return ctx
      .map(
        (c, i) =>
          `<div class="ctx-item"><strong>[${i + 1}] id=${c.chunk_id} score=${c.score ?? "n/a"}</strong><div>${escapeHtml(c.text)}</div></div>`
      )
      .join("");
  }

  function renderSingleMeta(body) {
    const cfg = body.config || {};
    const ex = body.execution || {};
    const ta = body.trick_a;
    const steps = (ex.steps || [])
      .map((s) => `<li><span class="mono">${s.name}</span> · ${s.ms} ms${s.tokens != null ? ` · ${s.tokens} tok` : ""}</li>`)
      .join("");
    $("chat-meta").innerHTML = `
      <div>request_id: <span class="mono">${body.request_id}</span></div>
      <div>setup: <span class="badge ${body.setup || "s1"}">${cfg.label || (body.setup || "s1").toUpperCase()}</span> · mode <span class="mono">${body.mode || cfg.mode || "—"}</span></div>
      <div>search_condition: ${body.search_condition || cfg.search_condition} · nprobe=${body.nprobe} · top_k=${body.top_k} · max_new_tokens=${body.max_new_tokens ?? "—"}</div>
      <div>device: ${cfg.device || "—"} · do_sample=${cfg.do_sample === false ? "false" : cfg.do_sample ?? "—"}</div>
      <div>retrieval_time_ms: ${body.retrieval_time_ms}</div>
      <div>generation_time_ms: ${body.generation_time_ms}</div>
      <div>total_time_ms: ${body.total_time_ms}</div>
      <div>generated_tokens: ${body.generated_tokens ?? "—"} · implied_qpm: ${body.implied_qpm ?? "—"}</div>
      <div>architecture: ${body.architecture || "unspecified"} · MPI path: no</div>
      <div>playground_path: ${escapeHtml(cfg.playground_path || "")}</div>
      <p>${escapeHtml(ex.note || "")}</p>
      ${steps ? `<ol>${steps}</ol>` : ""}
      ${
        ta
          ? `<p>Trick A: ${ta.hit ? "hit" : "miss"} · wasted_tokens=${ta.wasted_tokens} · guess_ids=[${(ta.guess_chunk_ids || []).join(", ")}] · final_ids=[${(ta.final_chunk_ids || []).join(", ")}]</p>`
          : ""
      }`;
    $("chat-ctx").innerHTML = renderContextList(body.retrieved_context);
  }

  function renderCompareView(payload) {
    const results = payload.results || [];
    const fastest = payload.fastest_setup;
    $("pg-fastest").hidden = !fastest;
    if (fastest) {
      const win = results.find((r) => r.setup === fastest);
      $("pg-fastest").innerHTML = `<strong>Fastest this request: ${(win && win.config && win.config.label) || fastest.toUpperCase()}</strong>
        · total ${payload.fastest_total_time_ms} ms
        · order ${payload.execution_order.join(" → ")}
        · compare wall ${payload.wall_time_ms} ms.
        ${escapeHtml(payload.variance_note || "")}`;
    }

    $("pg-answers").innerHTML = results
      .map((r) => {
        const label = (r.config && r.config.label) || r.setup.toUpperCase();
        const isFast = r.setup === fastest;
        return `<article class="pg-col${isFast ? " fastest" : ""}">
          <h4><span class="badge ${r.setup}">${label}</span>${isFast ? ' <span class="badge fast">fastest this request</span>' : ""}</h4>
          <div class="answer">${escapeHtml(r.answer)}</div>
          <p class="metric-sub">${r.total_time_ms} ms total · retrieve ${r.retrieval_time_ms} · generate ${r.generation_time_ms}${
            r.trick_a ? ` · Trick A ${r.trick_a.hit ? "hit" : "miss"}` : ""
          }</p>
        </article>`;
      })
      .join("");

    $("pg-contexts").innerHTML = results
      .map((r) => {
        const label = (r.config && r.config.label) || r.setup.toUpperCase();
        const ids = ((r.execution && r.execution.chunk_ids) || (r.retrieved_context || []).map((c) => c.chunk_id)).join(", ");
        return `<article class="pg-col${r.setup === fastest ? " fastest" : ""}">
          <h4><span class="badge ${r.setup}">${label}</span></h4>
          <p class="metric-sub">chunk ids: [${escapeHtml(ids)}]</p>
          <div class="ctx-scroll">${renderContextList(r.retrieved_context)}</div>
        </article>`;
      })
      .join("");

    $("pg-metrics").innerHTML = `<thead><tr>
      <th>Setup</th><th>total ms</th><th>retrieval ms</th><th>generation ms</th>
      <th>tokens</th><th>implied qpm</th><th>nprobe</th><th>mode</th>
      <th>overlap</th><th>Trick A</th></tr></thead><tbody>${results
        .map((r) => {
          const ta = r.trick_a;
          return `<tr class="${r.setup === fastest ? "selected" : ""}">
            <td>${r.setup}</td>
            <td>${r.total_time_ms}</td>
            <td>${r.retrieval_time_ms}</td>
            <td>${r.generation_time_ms}</td>
            <td>${r.generated_tokens ?? "—"}</td>
            <td>${r.implied_qpm ?? "—"}</td>
            <td>${r.nprobe}</td>
            <td>${r.mode}</td>
            <td>${r.execution && r.execution.pipeline_overlap_this_request ? "yes" : "no"}</td>
            <td>${ta ? `${ta.hit ? "hit" : "miss"} / waste ${ta.wasted_tokens}` : "—"}</td>
          </tr>`;
        })
        .join("")}</tbody>`;

    $("pg-exec").textContent = JSON.stringify(
      {
        variance_note: payload.variance_note,
        search_condition: payload.search_condition,
        top_k: payload.top_k,
        max_new_tokens: payload.max_new_tokens,
        execution_order: payload.execution_order,
        fastest_setup: payload.fastest_setup,
        wall_time_ms: payload.wall_time_ms,
        results: results.map((r) => ({
          setup: r.setup,
          request_id: r.request_id,
          config: r.config,
          execution: r.execution,
          trick_a: r.trick_a,
          timings_ms: {
            retrieval: r.retrieval_time_ms,
            generation: r.generation_time_ms,
            total: r.total_time_ms,
          },
        })),
      },
      null,
      2
    );

    makeChart("chart-pg-latency", {
      type: "bar",
      data: {
        labels: results.map((r) => (r.config && r.config.label) || r.setup.toUpperCase()),
        datasets: [
          {
            label: "retrieval_time_ms",
            backgroundColor: "#257de0",
            data: results.map((r) => r.retrieval_time_ms),
          },
          {
            label: "generation_time_ms",
            backgroundColor: "#a78bfa",
            data: results.map((r) => r.generation_time_ms),
          },
          {
            label: "total_time_ms",
            backgroundColor: results.map((r) => (r.setup === fastest ? "#34d399" : "#94a3b8")),
            data: results.map((r) => r.total_time_ms),
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { boxWidth: 12 } },
          title: { display: true, text: "This request only — reruns can reorder the bars" },
        },
        scales: { y: { beginAtZero: true, title: { display: true, text: "ms" } } },
      },
    });
  }

  async function parseJsonResponse(res) {
    const text = await res.text();
    let body;
    try {
      body = JSON.parse(text);
    } catch {
      throw new Error(`Invalid response (HTTP ${res.status}): ${text.slice(0, 400)}`);
    }
    if (!res.ok) throw new Error(`Request failed (${res.status}): ${JSON.stringify(body)}`);
    return body;
  }

  async function sendQuery() {
    const q = $("chat-q").value.trim();
    if (!q) {
      addBubble("err", "Empty input — enter a question.");
      return;
    }
    const base = apiBase();
    if (!base) {
      addBubble("err", "Backend disconnected. Save an API base URL first.");
      return;
    }
    const payload = queryPayload(q);
    addBubble("user", escapeHtml(q));
    addBubble("bot", `Loading ${payload.setup.toUpperCase()}…`);
    const pending = $("chat-log").lastChild;
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), window.PIPERAG_CONFIG.requestTimeoutMs);
    try {
      const res = await fetch(`${base}/api/query`, {
        method: "POST",
        headers: apiHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify(payload),
        signal: ctrl.signal,
      });
      clearTimeout(t);
      const body = await parseJsonResponse(res);
      if (typeof body.answer !== "string") {
        pending.className = "bubble err";
        pending.textContent = "Invalid response: missing answer field.";
        return;
      }
      pending.textContent = body.answer;
      renderSingleMeta(body);
    } catch (err) {
      clearTimeout(t);
      pending.className = "bubble err";
      pending.textContent =
        err.name === "AbortError" ? "Request timeout." : `Failed request: ${String(err)}`;
    }
  }

  async function runAllConfigurations() {
    setPlaygroundMode("compare");
    const q = $("chat-q").value.trim();
    if (!q) {
      $("pg-fastest").hidden = false;
      $("pg-fastest").textContent = "Empty input — enter a question.";
      return;
    }
    const base = apiBase();
    if (!base) {
      $("pg-fastest").hidden = false;
      $("pg-fastest").textContent = "Backend disconnected. Save an API base URL first.";
      return;
    }
    const payload = queryPayload(q);
    delete payload.setup;
    $("pg-fastest").hidden = false;
    $("pg-fastest").textContent = "Running S1 → S2 → S3 → S4 on the live engine…";
    $("pg-answers").innerHTML = "";
    $("pg-contexts").innerHTML = "";
    const ctrl = new AbortController();
    const timeout = window.PIPERAG_CONFIG.compareTimeoutMs || window.PIPERAG_CONFIG.requestTimeoutMs * 4;
    const t = setTimeout(() => ctrl.abort(), timeout);
    try {
      const res = await fetch(`${base}/api/compare`, {
        method: "POST",
        headers: apiHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify(payload),
        signal: ctrl.signal,
      });
      clearTimeout(t);
      const body = await parseJsonResponse(res);
      if (!Array.isArray(body.results) || !body.results.length) {
        $("pg-fastest").textContent = "Invalid compare response: missing results.";
        return;
      }
      renderCompareView(body);
    } catch (err) {
      clearTimeout(t);
      $("pg-fastest").hidden = false;
      $("pg-fastest").textContent =
        err.name === "AbortError" ? "Compare request timed out." : `Failed request: ${String(err)}`;
    }
  }

  /* ---------- Methodology ---------- */
  function renderMethodology() {
    const p = state.profile;
    const rows = Object.entries(p.search)
      .map(
        ([np, v]) =>
          `<tr><td>${np}</td><td>${(v.mean_s * 1000).toFixed(2)}</td><td>${(v.p95_s * 1000).toFixed(2)}</td></tr>`
      )
      .join("");
    $("profile-table").innerHTML = `<table class="data"><thead><tr><th>nprobe</th><th>mean search ms</th><th>P95 search ms</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="metric-sub">Profiler generation (64 tokens): mean_ttft_s=${p.generation.mean_ttft_s.toFixed(4)},
      mean_gen_s=${p.generation.mean_gen_s.toFixed(4)}. Different token cap from the 16-token matrix.</p>`;
    $("provenance").innerHTML = `${state.index.notes.results_step4_all}<br><br>${state.index.notes.supplementary}<br><br>${state.index.notes.plots1_status}`;
  }

  /* ---------- Nav ---------- */
  const renderers = {
    overview: renderOverview,
    architecture: renderArchitecture,
    configurations: renderConfigurations,
    benchmarking: renderBenchmarking,
    workloads: renderWorkloads,
    speculative: renderSpeculative,
    explorer: renderExplorer,
    playground: () => setPlaygroundMode(pgMode),
    methodology: renderMethodology,
  };

  function showSection(id) {
    if (!renderers[id]) id = "overview";
    document.querySelectorAll(".section").forEach((s) => s.classList.toggle("active", s.id === id));
    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.section === id));
    if (location.hash !== "#" + id) history.replaceState(null, "", "#" + id);
    const fn = renderers[id];
    if (fn) fn();
  }

  async function main() {
    chartDefaults();
    try {
      lucide.createIcons();
    } catch (_) {}
    const [index, trajectories, supplementary, workloads, profile, warmup] = await Promise.all([
      loadJSON("data/benchmark_index.json"),
      loadJSON("data/trajectories.json"),
      loadJSON("data/supplementary.json"),
      loadJSON("data/workloads.json"),
      loadJSON("data/profile_summary.json"),
      loadJSON("data/warmup_questions.json"),
    ]);
    Object.assign(state, { index, trajectories, supplementary, workloads, profile, warmup });

    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => showSection(btn.dataset.section));
    });
    $("cfg-regime").addEventListener("change", renderConfigurations);
    ["bm-regime", "bm-work", "bm-setup"].forEach((id) => $(id).addEventListener("change", renderBenchmarking));
    ["wl-regime", "wl-work"].forEach((id) => $(id).addEventListener("change", renderWorkloads));
    ["ex-q", "ex-src", "ex-setup", "ex-work", "ex-reg"].forEach((id) =>
      $(id).addEventListener("input", renderExplorer)
    );
    $("ex-export").addEventListener("click", exportCSV);

    const stored = localStorage.getItem("piperag_api_base") || window.PIPERAG_CONFIG.apiBaseUrl || "";
    $("api-base").value = stored;
    $("api-save").addEventListener("click", () => {
      localStorage.setItem("piperag_api_base", $("api-base").value.trim());
      checkHealth();
    });
    $("chat-send").addEventListener("click", sendQuery);
    $("chat-run-all").addEventListener("click", runAllConfigurations);
    $("pg-mode-single").addEventListener("click", () => setPlaygroundMode("single"));
    $("pg-mode-compare").addEventListener("click", () => setPlaygroundMode("compare"));
    $("chat-sample").addEventListener("click", () => {
      const pool = [
        ...state.warmup.map((w) => w.question),
        ...state.workloads.slow.sample_questions,
      ];
      $("chat-q").value = pool[Math.floor(Math.random() * pool.length)];
    });
    setPlaygroundMode("single");

    const initial = (location.hash || "#overview").slice(1);
    showSection(initial);
    checkHealth();
    setInterval(checkHealth, window.PIPERAG_CONFIG.healthPollMs);
    window.addEventListener("hashchange", () => showSection((location.hash || "#overview").slice(1)));
  }

  window.addEventListener("DOMContentLoaded", main);
})();
