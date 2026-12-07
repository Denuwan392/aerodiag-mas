interface TopologyComponent {
  component_id: string;
  component_type: string;
  subsystem: string;
  owner_agent: string;
  upstream: string[];
  downstream: string[];
  sensors: string[];
  fault_modes: string[];
  description: string;
}

interface TopologySensor {
  sensor_id: string;
  attached_to: string;
  units: string;
  rate_hz: number;
  nominal_mean: number;
  nominal_std: number;
  owner_agent: string;
}

interface UnmodelledSystem {
  id: string;
  name: string;
  status: string;
  note: string;
}

interface TopologyResponse {
  system_name: string;
  components: Record<string, TopologyComponent>;
  sensors: Record<string, TopologySensor>;
  agent_scopes: Record<string, { name: string; components: string[]; sensors: string[]; responsibilities: string }>;
  unmodelled_systems: UnmodelledSystem[];
}

interface ScenarioItem {
  scenario_id: string;
  category: string;
  n_samples: number;
  duration_s: number;
  operation_code: string;
}

interface DiagnosticHypothesis {
  hypothesis_id: string;
  component_id: string;
  fault_mode: string;
  fault_class: string;
  support_score: number;
  supporting_evidence: string[];
  contradictory_evidence: string[];
  unavailable_evidence: string[];
  estimated_onset_s: number | null;
  estimated_parameter: number | null;
  parameter_name: string | null;
  proposed_by: string;
  explanation: string;
}

interface DiagnosticConclusion {
  strategy: string;
  scenario_id: string;
  sim_time_s: number;
  fault_detected: boolean;
  detection_time_s: number | null;
  isolation_time_s: number | null;
  status: string;
  primary_hypothesis: DiagnosticHypothesis | null;
  candidate_hypotheses: DiagnosticHypothesis[];
  ambiguity_group: string[];
  downstream_symptoms: string[];
  abort_recommendation: string;
  uncertainty_reason: string;
  evidence_provenance: string[];
  explanation: string;
  wall_time_ms: number;
  total_messages: number;
  communication_bytes: number;
}

interface AgentSnapshot {
  agent_id: string;
  jid: string;
  role: string;
  state: string;
  available: boolean;
  local_scope_components: string[];
  local_scope_sensors: string[];
  latest_observations: Record<string, number | null>;
  active_anomalies: string[];
  active_hypotheses: DiagnosticHypothesis[];
  pending_requests: string[];
  messages_sent: number;
  messages_received: number;
  state_history: Array<{ state: string; sim_time_s: number; reason: string }>;
}

interface MessageLogEntry {
  seq: number;
  message_id: string;
  conversation_id: string;
  sender: string;
  recipient: string;
  performative: string;
  observation_timestamp_s: number;
  wall_timestamp_utc: string;
  component_id: string | null;
  evidence_summary: string;
  outcome: string;
}

interface ReplayState {
  scenario_id: string;
  strategy: string;
  data_category: string;
  running: boolean;
  paused: boolean;
  finished: boolean;
  speed: number;
  tick_index: number;
  total_ticks: number;
  sim_time_s: number;
  component_health: Record<string, string>;
  sensor_residuals: Record<
    string,
    {
      value: number | null;
      baseline: number;
      residual: number;
      normalized_residual: number;
      anomaly_active: boolean;
      anomaly_kind: string;
      missing_duration_s: number;
      slope_per_s: number;
    }
  >;
  agent_snapshots: AgentSnapshot[];
  message_log: MessageLogEntry[];
  total_messages: number;
  conclusion: DiagnosticConclusion | null;
  evaluation: {
    ground_truth: Record<string, unknown>;
    metrics: Record<string, unknown>;
  } | null;
}

interface SeriesPayload {
  scenario_id: string;
  series: Record<string, { t: number[]; observed: number[]; expected: number[]; residual: number[] }>;
}

let topology: TopologyResponse | null = null;
let scenarios: ScenarioItem[] = [];
let currentState: ReplayState | null = null;
let selectedComponentId: string | null = "EY244";
let selectedSensorId = "E242";
let cachedSeries: SeriesPayload | null = null;
let ws: WebSocket | null = null;

const HEALTH_COLORS: Record<string, string> = {
  normal: "#22c55e",
  anomaly_detected: "#f59e0b",
  suspected_root_cause: "#f59e0b",
  supported_diagnosis: "#ef4444",
  downstream_symptom: "#a855f7",
  missing_data: "#64748b",
  agent_unavailable: "#94a3b8",
  not_modelled: "#334155",
};

function esc(value: unknown): string {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function el<T extends HTMLElement>(id: string): T {
  const found = document.getElementById(id);
  if (!found) {
    throw new Error(`Missing DOM element: ${id}`);
  }
  return found as T;
}

async function fetchJson<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, options);
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}: ${await res.text()}`);
  }
  return (await res.json()) as T;
}

function connectWebSocket(): void {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/replay`);
  const pill = el<HTMLSpanElement>("conn-pill");
  let pollTimer: number | null = null;
  const startPolling = () => {
    if (pollTimer !== null) return;
    pollTimer = window.setInterval(async () => {
      try {
        currentState = await fetchJson<ReplayState>("/api/replay/state");
        pill.textContent = "XMPP / Live: Polling";
        pill.className = "pill pill-ok";
        renderAll();
      } catch {
        // ignore transient poll error
      }
    }, 450);
  };
  ws.onopen = () => {
    if (pollTimer !== null) {
      window.clearInterval(pollTimer);
      pollTimer = null;
    }
    pill.textContent = "XMPP / WS: Connected";
    pill.className = "pill pill-ok";
  };
  ws.onclose = () => {
    pill.textContent = "XMPP / WS: Reconnecting…";
    pill.className = "pill pill-warn";
    startPolling();
    setTimeout(connectWebSocket, 2000);
  };
  ws.onmessage = (ev) => {
    currentState = JSON.parse(ev.data) as ReplayState;
    renderAll();
  };
}

function setupTabs(): void {
  const buttons = document.querySelectorAll<HTMLButtonElement>(".tabbar .tab");
  buttons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      buttons.forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll<HTMLElement>(".tab-panel").forEach((p) => {
        p.classList.toggle("active", p.id === `tab-${target}`);
      });
      if (target === "sensors" && currentState) {
        void loadAndRenderSeries(currentState.scenario_id);
      } else if (target === "evaluation") {
        void loadAndRenderEvaluationDashboard();
      }
    });
  });
}

function setupControls(): void {
  el<HTMLButtonElement>("btn-play").addEventListener("click", () => {
    const scenarioId = el<HTMLSelectElement>("quick-scenario").value;
    const strategy = el<HTMLSelectElement>("quick-strategy").value;
    const speed = Number(el<HTMLSelectElement>("quick-speed").value);
    void startReplay({ scenario_id: scenarioId, strategy, speed });
  });
  el<HTMLButtonElement>("btn-pause").addEventListener("click", () => {
    const paused = currentState?.paused;
    void fetchJson(paused ? "/api/replay/resume" : "/api/replay/pause", { method: "POST" });
  });
  el<HTMLButtonElement>("btn-step").addEventListener("click", () => {
    void fetchJson("/api/replay/step", { method: "POST" });
  });
  el<HTMLButtonElement>("btn-stop").addEventListener("click", () => {
    void fetchJson("/api/replay/stop", { method: "POST" });
  });
  el<HTMLButtonElement>("btn-eval").addEventListener("click", async () => {
    try {
      await fetchJson("/api/replay/evaluate", { method: "POST" });
    } catch (e) {
      alert(String(e));
    }
  });
  el<HTMLButtonElement>("btn-export").addEventListener("click", () => {
    window.open("/api/replay/export", "_blank");
  });
  el<HTMLSelectElement>("sensor-select").addEventListener("change", (ev) => {
    selectedSensorId = (ev.target as HTMLSelectElement).value;
    renderSensorCharts();
  });
  el<HTMLSelectElement>("perf-filter").addEventListener("change", () => renderComms());
  el<HTMLSelectElement>("quick-scenario").addEventListener("change", (ev) => {
    const sid = (ev.target as HTMLSelectElement).value;
    void loadAndRenderSeries(sid);
  });

  el<HTMLFormElement>("lab-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const disabledAgents = Array.from(
      document.querySelectorAll<HTMLInputElement>('input[name="disabled_agent"]:checked')
    ).map((x) => x.value);
    const dropSensors = Array.from(
      document.querySelectorAll<HTMLInputElement>('input[name="mask_sensor"]:checked')
    ).map((x) => x.value);
    void startReplay({
      scenario_id: el<HTMLSelectElement>("lab-scenario").value,
      strategy: el<HTMLSelectElement>("lab-strategy").value,
      speed: Number(el<HTMLInputElement>("lab-speed").value),
      message_drop_prob: Number(el<HTMLInputElement>("lab-drop-prob").value),
      message_delay_ms: Number(el<HTMLInputElement>("lab-delay-ms").value),
      drop_rate: Number(el<HTMLInputElement>("lab-drop-rate").value),
      seed: Number(el<HTMLInputElement>("lab-seed").value),
      disabled_agents: disabledAgents,
      disable_sensor_integrity: el<HTMLInputElement>("lab-no-sensor-agent").checked,
      disable_cross_queries: el<HTMLInputElement>("lab-no-cross").checked,
      drop_sensors: dropSensors,
    });
  });
}

async function startReplay(body: Record<string, unknown>): Promise<void> {
  await fetchJson("/api/replay/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  cachedSeries = null;
  if (typeof body.scenario_id === "string") {
    void loadAndRenderSeries(body.scenario_id);
  }
}

async function loadAndRenderSeries(scenarioId: string): Promise<void> {
  if (cachedSeries && cachedSeries.scenario_id === scenarioId) {
    renderSensorCharts();
    return;
  }
  cachedSeries = await fetchJson<SeriesPayload>(`/api/scenarios/${encodeURIComponent(scenarioId)}/series?stride=5`);
  renderSensorCharts();
}

function renderAll(): void {
  if (!currentState) return;
  renderStatusStrip(currentState);
  renderSchematic(currentState);
  renderInspector(currentState);
  renderAgents(currentState);
  renderComms();
  renderExplanation(currentState);
  renderLabOutput(currentState);
  if (cachedSeries && cachedSeries.scenario_id === currentState.scenario_id) {
    renderSensorCharts();
  }
}

function renderStatusStrip(st: ReplayState): void {
  el("kpi-scenario").textContent = st.scenario_id;
  el("kpi-strategy").textContent = st.strategy;
  el("kpi-time").textContent = `${st.sim_time_s.toFixed(1)} s (${st.tick_index}/${st.total_ticks})`;
  const online = st.agent_snapshots.filter((a) => a.available).length;
  const totalAgents = st.agent_snapshots.length || 5;
  el("kpi-agents").textContent = `${online} / ${totalAgents}`;

  const anoms = Object.values(st.sensor_residuals).filter((s) => s.anomaly_active).length;
  el("kpi-anomalies").textContent = String(anoms);

  const provPill = el("provenance-pill");
  provPill.textContent = st.data_category;
  provPill.className = st.data_category.startsWith("Category 4") ? "pill pill-warn" : "pill pill-info";

  const conc = st.conclusion;
  const kpiConc = el("kpi-conclusion");
  const kpiUnc = el("kpi-uncertainty");
  if (!conc) {
    kpiConc.textContent = st.running ? "Monitoring telemetry…" : "Awaiting replay…";
    kpiUnc.textContent = "—";
  } else if (!conc.fault_detected) {
    kpiConc.textContent = "NOMINAL — No fault detected";
    kpiConc.style.color = "var(--normal)";
    kpiUnc.textContent = "Abort: None";
  } else if (conc.primary_hypothesis) {
    const h = conc.primary_hypothesis;
    kpiConc.textContent = `${h.component_id}.${h.fault_mode} (support ${h.support_score.toFixed(2)}) [${conc.status}]`;
    kpiConc.style.color = conc.status === "DIAGNOSIS_SUPPORTED" ? "var(--fault)" : "var(--anomaly)";
    kpiUnc.textContent = `Abort: ${conc.abort_recommendation}${conc.ambiguity_group.length > 1 ? ` | Ambig: ${conc.ambiguity_group.length}` : ""}`;
  } else {
    kpiConc.textContent = `${conc.status} (Anomalies unresolved)`;
    kpiConc.style.color = "var(--anomaly)";
    kpiUnc.textContent = `Abort: ${conc.abort_recommendation}`;
  }

  el<HTMLButtonElement>("btn-pause").textContent = st.paused ? "Resume" : "Pause";
}

function renderSchematic(st: ReplayState): void {
  const wrap = el("schematic-container");
  const h = st.component_health;
  const r = st.sensor_residuals;

  const box = (id: string, x: number, y: number, w: number, hh: number, label: string, sub: string): string => {
    const status = h[id] ?? "normal";
    const col = HEALTH_COLORS[status] ?? "#22c55e";
    const sel = selectedComponentId === id ? 'stroke-width="3"' : 'stroke-width="1.6"';
    return `
      <g class="comp-node" data-comp="${id}">
        <rect x="${x}" y="${y}" width="${w}" height="${hh}" rx="6" fill="#0f1724" stroke="${col}" ${sel}/>
        <rect x="${x}" y="${y}" width="6" height="${hh}" rx="2" fill="${col}"/>
        <text x="${x + 14}" y="${y + 20}" fill="#e6edf3" font-size="12" font-weight="700" font-family="ui-monospace,monospace">${label}</text>
        <text x="${x + 14}" y="${y + 35}" fill="#8b9bb4" font-size="10">${sub}</text>
      </g>`;
  };

  const sensorBadge = (sid: string, x: number, y: number, unit: string): string => {
    const sr = r[sid];
    const val = sr && sr.value !== null ? sr.value.toFixed(sid === "ST516" ? 0 : 2) : "NaN";
    const col = sr?.missing_duration_s && sr.missing_duration_s > 5 ? "#64748b" : sr?.anomaly_active ? "#f59e0b" : "#38bdf8";
    return `
      <g>
        <rect x="${x}" y="${y}" width="84" height="22" rx="4" fill="#131f30" stroke="${col}" stroke-width="1"/>
        <text x="${x + 5}" y="${y + 14}" fill="#e6edf3" font-size="10" font-family="ui-monospace,monospace">${sid}: ${val}${unit}</text>
      </g>`;
  };

  wrap.innerHTML = `
    <svg viewBox="0 0 960 400" role="img" aria-label="NASA ADAPT-Lite Electrical Power System Schematic">
      <!-- Agent Zone Frames -->
      <rect x="10" y="10" width="240" height="200" rx="8" fill="rgba(56,189,248,0.03)" stroke="#1e3a5f" stroke-dasharray="4 4"/>
      <text x="20" y="27" fill="#38bdf8" font-size="10" font-weight="600">AGENT A: POWER SOURCE</text>

      <rect x="260" y="10" width="445" height="380" rx="8" fill="rgba(168,85,247,0.03)" stroke="#3b2d5f" stroke-dasharray="4 4"/>
      <text x="272" y="27" fill="#c084fc" font-size="10" font-weight="600">AGENT B: POWER DISTRIBUTION</text>

      <rect x="715" y="10" width="235" height="380" rx="8" fill="rgba(34,197,94,0.03)" stroke="#1d4d35" stroke-dasharray="4 4"/>
      <text x="727" y="27" fill="#4ade80" font-size="10" font-weight="600">AGENT C: LOAD BANK 2</text>

      <!-- Power Buses -->
      <g stroke="#475569" stroke-width="2.5" fill="none">
        <line x1="115" y1="90" x2="140" y2="90"/>
        <line x1="230" y1="90" x2="280" y2="90"/>
        <line x1="370" y1="90" x2="410" y2="90"/>
        <!-- Split to AC & DC branches -->
        <polyline points="500,90 520,90 520,75 540,75"/>
        <line x1="610" y1="75" x2="625" y2="75"/>
        <line x1="695" y1="75" x2="540" y2="155" opacity="0"/>
        <!-- AC branch row 2 -->
        <polyline points="695,75 705,75 705,155 540,155"/>
        <polyline points="625,155 700,155 700,90 735,90"/>
        <polyline points="700,155 700,185 735,185"/>
        <line x1="815" y1="90" x2="845" y2="90"/>
        <line x1="815" y1="185" x2="845" y2="185"/>
        <!-- DC branch -->
        <polyline points="500,90 520,90 520,300 540,300"/>
        <line x1="625" y1="300" x2="735" y2="300"/>
        <line x1="815" y1="300" x2="845" y2="300"/>
      </g>

      ${box("BAT2", 25, 65, 90, 48, "BAT2", "24V 100Ah")}
      ${box("CB236", 140, 65, 90, 48, "CB236", "70A Cmd CB")}
      ${box("EY244", 280, 65, 90, 48, "EY244", "Main Relay")}
      ${box("EY260", 410, 65, 90, 48, "EY260", "LB2 Relay")}

      ${box("CB262", 540, 50, 75, 46, "CB262", "70A CB")}
      ${box("INV2", 625, 50, 72, 46, "INV2", "24DC->120AC")}
      ${box("CB266", 540, 132, 85, 46, "CB266", "10A AC CB")}

      ${box("EY272", 735, 66, 80, 46, "EY272", "L2C Relay")}
      ${box("AC483", 845, 66, 92, 46, "AC483", "80Ω AC Load")}

      ${box("EY275", 735, 162, 80, 46, "EY275", "L2F Relay")}
      ${box("FAN416", 845, 162, 92, 46, "FAN416", "120W AC Fan")}

      ${box("CB280", 540, 276, 85, 46, "CB280", "4A DC CB")}
      ${box("EY284", 735, 276, 80, 46, "EY284", "L2H Relay")}
      ${box("DC485", 845, 276, 92, 46, "DC485", "9.5Ω DC Load")}

      <!-- Sensor Badges -->
      ${sensorBadge("TE228", 25, 125, "°F")}
      ${sensorBadge("ISH236", 140, 125, "")}
      ${sensorBadge("E240", 140, 154, "V")}
      ${sensorBadge("IT240", 140, 182, "A")}

      ${sensorBadge("ESH244A", 280, 125, "")}
      ${sensorBadge("E242", 280, 154, "V")}
      ${sensorBadge("E265", 625, 102, "V")}
      ${sensorBadge("E281", 540, 334, "V")}

      ${sensorBadge("IT267", 735, 120, "A")}
      ${sensorBadge("ST516", 845, 218, "rpm")}
      ${sensorBadge("IT281", 735, 334, "A")}
    </svg>
  `;

  wrap.querySelectorAll<SVGGElement>(".comp-node").forEach((node) => {
    node.addEventListener("click", () => {
      selectedComponentId = node.dataset.comp ?? null;
      renderSchematic(st);
      renderInspector(st);
    });
  });
}

function renderInspector(st: ReplayState): void {
  const box = el("component-inspector");
  if (!topology || !selectedComponentId || !topology.components[selectedComponentId]) {
    box.innerHTML = `<p class="muted">Click any component in the schematic to inspect its live readings and evidence.</p>`;
    return;
  }
  const comp = topology.components[selectedComponentId];
  const health = st.component_health[comp.component_id] ?? "normal";
  const matchingHyps = (st.conclusion?.candidate_hypotheses ?? []).filter(
    (h) => h.component_id === comp.component_id
  );
  const sensorRows = comp.sensors
    .map((sid) => {
      const sr = st.sensor_residuals[sid];
      const u = topology?.sensors[sid]?.units ?? "";
      return `<li><span class="mono">${sid}</span>: ${sr?.value ?? "NaN"} ${u} (res=${sr?.residual ?? 0}, ${sr?.anomaly_kind ?? "nominal"})</li>`;
    })
    .join("");

  box.innerHTML = `
    <dl class="inspector-kv">
      <dt>Component</dt><dd>${esc(comp.component_id)} (${esc(comp.component_type)})</dd>
      <dt>Status</dt><dd style="color:${HEALTH_COLORS[health] ?? "#fff"}">${esc(health.toUpperCase())}</dd>
      <dt>Owner Agent</dt><dd>${esc(comp.owner_agent)}</dd>
      <dt>Upstream</dt><dd>${esc(comp.upstream.join(", ") || "Source Root")}</dd>
      <dt>Downstream</dt><dd>${esc(comp.downstream.join(", ") || "Terminal Load")}</dd>
    </dl>
    <p>${esc(comp.description)}</p>
    <h4>Attached Sensors</h4>
    <ul>${sensorRows || "<li class='muted'>No direct sensor attached (requires neighbor evidence)</li>"}</ul>
    <h4>Active Hypotheses for ${esc(comp.component_id)}</h4>
    ${
      matchingHyps.length
        ? matchingHyps
            .map(
              (h) => `
        <div class="hyp-box">
          <strong>${esc(h.component_id)}.${esc(h.fault_mode)}</strong> — score <span class="mono">${h.support_score.toFixed(2)}</span><br/>
          <span class="muted">Supporting:</span> ${esc(h.supporting_evidence.join(", ") || "none")}<br/>
          <span class="muted">Contradicting:</span> ${esc(h.contradictory_evidence.join(", ") || "none")}<br/>
          <span class="muted">Unavailable:</span> ${esc(h.unavailable_evidence.join(", ") || "none")}
        </div>`
            )
            .join("")
        : `<p class="muted">No active fault hypothesis targeting ${esc(comp.component_id)}.</p>`
    }
  `;

  const gtBox = el("gt-eval-box");
  if (st.evaluation) {
    gtBox.classList.remove("hidden");
    const gt = st.evaluation.ground_truth;
    const m = st.evaluation.metrics;
    gtBox.innerHTML = `
      <strong>Post-Inference Evaluation</strong><br/>
      Ground Truth: <span class="mono">${gt.is_nominal ? "NOMINAL" : `${esc(gt.component)}.${esc(gt.mode)} @ t=${esc(gt.injection_time_s)}s`}</span><br/>
      Component Isolated: <strong>${m.component_isolated ? "YES" : "NO"}</strong> |
      Mode Identified: <strong>${m.mode_identified ? "YES" : "NO"}</strong> |
      DXC'10 Cost: <span class="mono">${esc(m.dxc10_cost_case)} (${esc(m.dxc10_cost)})</span>
    `;
  } else {
    gtBox.classList.add("hidden");
  }
}

function renderAgents(st: ReplayState): void {
  const grid = el("agents-grid");
  grid.innerHTML = st.agent_snapshots
    .map((ag) => {
      const obsHtml = Object.entries(ag.latest_observations)
        .map(([k, v]) => `<span class="mono">${esc(k)}=${v !== null ? v.toFixed(2) : "NaN"}</span>`)
        .join(" | ");
      const hypHtml = ag.active_hypotheses
        .slice(0, 2)
        .map((h) => `<li>${esc(h.component_id)}.${esc(h.fault_mode)} (${h.support_score.toFixed(2)})</li>`)
        .join("");
      const histHtml = ag.state_history
        .slice(-6)
        .reverse()
        .map((s) => `<li><span class="mono">t=${s.sim_time_s}s</span> ${esc(s.state)} — ${esc(s.reason)}</li>`)
        .join("");
      return `
        <article class="agent-card">
          <header>
            <h3>${esc(ag.role)}</h3>
            <span class="pill ${ag.available ? "pill-info" : "pill-danger"}">${ag.available ? esc(ag.state) : "OFFLINE"}</span>
          </header>
          <div class="kv-mini muted mono">JID: ${esc(ag.jid)}</div>
          <div class="kv-mini"><strong>Scope:</strong> ${esc(ag.local_scope_components.slice(0, 6).join(", ") || "Cross-system")}</div>
          <div class="kv-mini"><strong>Latest Obs:</strong> ${obsHtml || "<span class='muted'>Event-driven</span>"}</div>
          <div class="kv-mini"><strong>Msgs Sent / Recv:</strong> <span class="mono">${ag.messages_sent} / ${ag.messages_received}</span> | Pending: <span class="mono">${ag.pending_requests.length}</span></div>
          <div class="kv-mini"><strong>Hypotheses:</strong><ul>${hypHtml || "<li class='muted'>None</li>"}</ul></div>
          <div class="kv-mini"><strong>State Transitions:</strong><ul class="history-list">${histHtml}</ul></div>
        </article>`;
    })
    .join("");
}

function renderSensorCharts(): void {
  const stack = el("sensor-charts");
  if (!cachedSeries || !cachedSeries.series[selectedSensorId]) {
    stack.innerHTML = `<p class="muted">Loading telemetry series…</p>`;
    return;
  }
  const s = cachedSeries.series[selectedSensorId];
  const meta = topology?.sensors[selectedSensorId];
  el("sensor-meta").textContent = meta
    ? `${meta.attached_to} | ${meta.rate_hz} Hz | ${meta.units} | Nominal μ=${meta.nominal_mean.toFixed(2)}`
    : "";

  const cursorT = currentState?.sim_time_s ?? 240;
  stack.innerHTML = `
    <div class="chart-box">${drawLineSvg("Observed vs Expected Baseline", s.t, s.observed, s.expected, cursorT, meta?.units ?? "", "#38bdf8", "#22c55e")}</div>
    <div class="chart-box">${drawLineSvg("Residual (Observed - Expected)", s.t, s.residual, s.t.map(() => 0), cursorT, meta?.units ?? "", "#f59e0b", "#475569")}</div>
  `;
}

function drawLineSvg(
  title: string,
  ts: number[],
  y1: number[],
  y2: number[],
  cursorT: number,
  unit: string,
  c1: string,
  c2: string
): string {
  if (!ts.length) return `<p class="muted">No samples for ${esc(title)}</p>`;
  const W = 880, H = 200, padL = 58, padR = 16, padT = 24, padB = 28;
  const minT = ts[0], maxT = Math.max(ts[ts.length - 1], 1);
  const allY = y1.concat(y2);
  let minY = Math.min(...allY), maxY = Math.max(...allY);
  if (Math.abs(maxY - minY) < 1e-6) { minY -= 1; maxY += 1; }
  const margin = 0.08 * (maxY - minY);
  minY -= margin; maxY += margin;

  const sx = (t: number) => padL + ((t - minT) / (maxT - minT)) * (W - padL - padR);
  const sy = (y: number) => H - padB - ((y - minY) / (maxY - minY)) * (H - padT - padB);
  const pts = (arr: number[]) => arr.map((y, i) => `${sx(ts[i]).toFixed(1)},${sy(y).toFixed(1)}`).join(" ");
  const cx = sx(Math.min(maxT, Math.max(minT, cursorT))).toFixed(1);

  return `
    <svg viewBox="0 0 ${W} ${H}">
      <text x="${padL}" y="15" fill="#e6edf3" font-size="11.5" font-weight="600">${esc(title)} (${esc(unit)})</text>
      <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${H - padB}" stroke="#2b3d57"/>
      <line x1="${padL}" y1="${H - padB}" x2="${W - padR}" y2="${H - padB}" stroke="#2b3d57"/>
      <text x="6" y="${padT + 6}" fill="#8b9bb4" font-size="10" font-family="monospace">${maxY.toFixed(2)}</text>
      <text x="6" y="${H - padB}" fill="#8b9bb4" font-size="10" font-family="monospace">${minY.toFixed(2)}</text>
      <text x="${padL}" y="${H - 8}" fill="#8b9bb4" font-size="10" font-family="monospace">${minT.toFixed(0)}s</text>
      <text x="${W - 42}" y="${H - 8}" fill="#8b9bb4" font-size="10" font-family="monospace">${maxT.toFixed(0)}s</text>
      <polyline fill="none" stroke="${c2}" stroke-width="1.4" stroke-dasharray="4 3" points="${pts(y2)}"/>
      <polyline fill="none" stroke="${c1}" stroke-width="1.8" points="${pts(y1)}"/>
      <line x1="${cx}" y1="${padT}" x2="${cx}" y2="${H - padB}" stroke="#ef4444" stroke-width="1.2" stroke-dasharray="3 3"/>
    </svg>`;
}

function renderComms(): void {
  if (!currentState) return;
  const msgs = currentState.message_log;
  el("comm-stats").textContent = `${currentState.total_messages} XMPP messages recorded`;
  const filter = el<HTMLSelectElement>("perf-filter").value;
  const filtered = filter === "all" ? msgs : msgs.filter((m) => m.performative === filter);

  el("comms-tbody").innerHTML = filtered
    .slice()
    .reverse()
    .map(
      (m) => `
      <tr>
        <td class="mono">${m.seq}</td>
        <td class="mono">${m.observation_timestamp_s.toFixed(1)}s</td>
        <td class="mono">${esc(m.sender)} → ${esc(m.recipient)}</td>
        <td><span class="pill pill-info">${esc(m.performative.toUpperCase())}</span></td>
        <td class="mono">${esc(m.conversation_id)}</td>
        <td>${esc(m.evidence_summary)}</td>
        <td class="mono">${esc(m.outcome)}</td>
      </tr>`
    )
    .join("");

  // Draw live interaction graph
  const pos: Record<string, [number, number]> = {
    source_agent: [75, 70],
    distribution_agent: [285, 70],
    load_agent: [75, 230],
    sensor_agent: [285, 230],
    reporting_agent: [180, 150],
  };
  const counts: Record<string, number> = {};
  for (const m of msgs) {
    const key = `${m.sender}|${m.recipient}`;
    counts[key] = (counts[key] ?? 0) + 1;
  }
  const edges = Object.entries(counts)
    .map(([k, n]) => {
      const [a, b] = k.split("|");
      const p1 = pos[a], p2 = pos[b];
      if (!p1 || !p2) return "";
      const mx = (p1[0] + p2[0]) / 2, my = (p1[1] + p2[1]) / 2;
      return `
        <line x1="${p1[0]}" y1="${p1[1]}" x2="${p2[0]}" y2="${p2[1]}" stroke="#38bdf8" stroke-width="${Math.min(4, 1 + n * 0.2)}" opacity="0.65"/>
        <circle cx="${mx}" cy="${my}" r="9" fill="#0b111a" stroke="#38bdf8"/>
        <text x="${mx}" y="${my + 3}" text-anchor="middle" fill="#e6edf3" font-size="9" font-family="monospace">${n}</text>`;
    })
    .join("");

  const nodes = Object.entries(pos)
    .map(([id, [x, y]]) => `
      <g>
        <rect x="${x - 56}" y="${y - 20}" width="112" height="40" rx="6" fill="#162231" stroke="#38bdf8"/>
        <text x="${x}" y="${y + 4}" text-anchor="middle" fill="#e6edf3" font-size="10.5" font-weight="600">${esc(id.replace("_agent", "").toUpperCase())}</text>
      </g>`)
    .join("");

  el("comm-network").innerHTML = `<svg viewBox="0 0 360 300">${edges}${nodes}</svg>`;
}

function renderExplanation(st: ReplayState): void {
  const panel = el("explanation-panel");
  const c = st.conclusion;
  if (!c) {
    panel.innerHTML = `<p class="muted">Run a scenario replay to inspect the step-by-step diagnostic explanation.</p>`;
    return;
  }
  const cands = c.candidate_hypotheses
    .map(
      (h, i) => `
      <div class="hyp-box">
        <strong>#${i + 1} ${esc(h.component_id)}.${esc(h.fault_mode)}</strong>
        (support=<span class="mono">${h.support_score.toFixed(2)}</span>, proposed by <span class="mono">${esc(h.proposed_by || c.strategy)}</span>)<br/>
        <p>${esc(h.explanation)}</p>
        <div class="kv-mini"><span class="muted">Supporting:</span> ${esc(h.supporting_evidence.join(", ") || "none")}</div>
        <div class="kv-mini"><span class="muted">Contradicting:</span> ${esc(h.contradictory_evidence.join(", ") || "none")}</div>
        <div class="kv-mini"><span class="muted">Unavailable (not assumed normal):</span> ${esc(h.unavailable_evidence.join(", ") || "none")}</div>
      </div>`
    )
    .join("");

  panel.innerHTML = `
    <h2>Diagnostic Explanation — ${esc(c.scenario_id)} (${esc(c.strategy)})</h2>
    <h3>1. Detection &amp; Timing</h3>
    <p>Fault Detected: <strong>${c.fault_detected ? "YES" : "NO"}</strong> |
       First Detection: <span class="mono">${c.detection_time_s ?? "N/A"}s</span> |
       Isolation Onset: <span class="mono">${c.isolation_time_s ?? "N/A"}s</span> |
       Wall-Clock Latency: <span class="mono">${c.wall_time_ms.toFixed(1)} ms</span></p>
    <h3>2. Selected Conclusion &amp; Uncertainty</h3>
    <p>Status: <strong>${esc(c.status)}</strong> | Abort Recommendation: <strong>${esc(c.abort_recommendation)}</strong></p>
    <p>${esc(c.explanation)}</p>
    ${c.uncertainty_reason ? `<p class="pill pill-warn">${esc(c.uncertainty_reason)}</p>` : ""}
    ${c.downstream_symptoms.length ? `<p><strong>Suppressed Downstream Symptoms:</strong> ${esc(c.downstream_symptoms.join(", "))}</p>` : ""}
    <h3>3. Evaluated Candidate Hypotheses &amp; Evidence Provenance</h3>
    ${cands || "<p class='muted'>No fault hypotheses generated (system nominal).</p>"}
  `;
}

function renderLabOutput(st: ReplayState): void {
  const out = el("lab-output");
  out.innerHTML = `
    <p><strong>Active Run:</strong> <span class="mono">${esc(st.scenario_id)}</span> (${esc(st.strategy)})</p>
    <p><strong>Data Provenance:</strong> ${esc(st.data_category)}</p>
    <p><strong>Progress:</strong> <span class="mono">${st.sim_time_s.toFixed(1)}s</span> | Messages: <span class="mono">${st.total_messages}</span></p>
    <p><strong>Conclusion:</strong> ${
      st.conclusion?.primary_hypothesis
        ? `<span class="mono">${esc(st.conclusion.primary_hypothesis.component_id)}.${esc(st.conclusion.primary_hypothesis.fault_mode)} (${st.conclusion.primary_hypothesis.support_score.toFixed(2)})</span> — ${esc(st.conclusion.status)}`
        : esc(st.conclusion?.status ?? "Running…")
    }</p>
  `;
}

async function loadAndRenderEvaluationDashboard(): Promise<void> {
  const container = el("eval-dashboard");
  const data = await fetchJson<Record<string, unknown>>("/api/experiments/summary");
  if (!data.available) {
    container.innerHTML = `<div class="card"><h2>Benchmark Results Not Yet Generated</h2><p class="muted">${esc(data.message)}</p></div>`;
    return;
  }
  const comparison = (data.e4_comparison ?? {}) as Record<string, Record<string, unknown>>;
  const rows = Object.entries(comparison)
    .map(
      ([strat, m]) => `
      <tr>
        <td><strong>${esc(strat)}</strong></td>
        <td class="mono">${((Number(m.fault_detection_rate ?? 0)) * 100).toFixed(1)}%</td>
        <td class="mono">${((Number(m.false_positive_rate ?? 0)) * 100).toFixed(1)}%</td>
        <td class="mono">${((Number(m.exact_component_isolation_accuracy ?? 0)) * 100).toFixed(1)}%</td>
        <td class="mono">${((Number(m.exact_mode_accuracy ?? 0)) * 100).toFixed(1)}%</td>
        <td class="mono">${Number(m.mean_messages ?? 0).toFixed(1)}</td>
        <td class="mono">${Number(m.mean_wall_time_ms ?? 0).toFixed(1)} ms</td>
        <td class="mono">${Number(m.total_dxc10_cost ?? 0).toFixed(0)}</td>
      </tr>`
    )
    .join("");

  const stress = (data.stress_tests ?? []) as Array<Record<string, unknown>>;
  const stressRows = stress
    .map(
      (s) => `
      <tr>
        <td>${esc(s.experiment)}</td>
        <td>${esc(s.condition)}</td>
        <td class="mono">${esc(s.n_runs)}</td>
        <td class="mono">${((Number(s.component_acc ?? 0)) * 100).toFixed(1)}%</td>
        <td class="mono">${((Number(s.unresolved_rate ?? 0)) * 100).toFixed(1)}%</td>
        <td class="mono">${Number(s.mean_messages ?? 0).toFixed(1)}</td>
      </tr>`
    )
    .join("");

  container.innerHTML = `
    <div class="card" style="grid-column: 1 / -1;">
      <div class="card-header"><h2>E1–E4 Architecture Comparison (39 Real NASA ADAPT-Lite Scenarios)</h2></div>
      <table class="data-table">
        <thead><tr><th>Strategy</th><th>Detection Rate</th><th>FPR (Nominal)</th><th>Component Acc</th><th>Mode Acc</th><th>Mean XMPP Msgs</th><th>Mean Wall Time</th><th>DXC'10 Cost</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
    <div class="card" style="grid-column: 1 / -1;">
      <div class="card-header"><h2>E5–E7 Stress Tests &amp; Cooperation Ablations (Measured Results)</h2></div>
      <table class="data-table">
        <thead><tr><th>Experiment</th><th>Condition</th><th>Runs</th><th>Component Acc</th><th>Unresolved Rate</th><th>Mean Messages</th></tr></thead>
        <tbody>${stressRows}</tbody>
      </table>
    </div>
  `;
}

async function init(): Promise<void> {
  setupTabs();
  setupControls();
  topology = await fetchJson<TopologyResponse>("/api/topology");
  scenarios = await fetchJson<ScenarioItem[]>("/api/scenarios");

  el("unmodelled-systems").innerHTML = topology.unmodelled_systems
    .map((u) => `<div class="unmodelled-chip"><strong>${esc(u.name)}</strong><span>NOT MODELLED — ${esc(u.note)}</span></div>`)
    .join("");

  const opts = scenarios
    .map((s) => `<option value="${esc(s.scenario_id)}">${esc(s.scenario_id)}</option>`)
    .join("");
  el<HTMLSelectElement>("quick-scenario").innerHTML = opts;
  el<HTMLSelectElement>("lab-scenario").innerHTML = opts;
  el<HTMLSelectElement>("quick-scenario").value = "Exp_1187_pb_ADAPT-Lite";
  el<HTMLSelectElement>("lab-scenario").value = "Exp_1127_023f_pb_ADAPT-Lite";

  const sensorIds = Object.keys(topology.sensors);
  el<HTMLSelectElement>("sensor-select").innerHTML = sensorIds
    .map((sid) => `<option value="${esc(sid)}">${esc(sid)}</option>`)
    .join("");
  el<HTMLSelectElement>("sensor-select").value = selectedSensorId;

  el("lab-mask-sensors").innerHTML = sensorIds
    .map((sid) => `<label><input type="checkbox" name="mask_sensor" value="${esc(sid)}" /> ${esc(sid)}</label>`)
    .join("");

  currentState = await fetchJson<ReplayState>("/api/replay/state");
  renderAll();
  connectWebSocket();
  void loadAndRenderSeries("Exp_1187_pb_ADAPT-Lite");
}

void init();
