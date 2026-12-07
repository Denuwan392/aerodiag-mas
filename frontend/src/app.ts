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
  normal: "var(--normal)",
  anomaly_detected: "var(--anomaly)",
  suspected_root_cause: "var(--anomaly)",
  supported_diagnosis: "var(--fault)",
  downstream_symptom: "var(--symptom)",
  missing_data: "var(--missing)",
  agent_unavailable: "var(--offline)",
  not_modelled: "var(--unmodelled)",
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
        pill.textContent = "Connected · polling";
        pill.className = "connection-state is-connected";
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
    pill.textContent = "Connected";
    pill.className = "connection-state is-connected";
  };
  ws.onclose = () => {
    pill.textContent = "Reconnecting…";
    pill.className = "connection-state is-reconnecting";
    startPolling();
    setTimeout(connectWebSocket, 2000);
  };
  ws.onmessage = (ev) => {
    currentState = JSON.parse(ev.data) as ReplayState;
    renderAll();
  };
}


function setupTheme(): void {
  const toggle = el<HTMLButtonElement>("theme-toggle");
  const sync = () => {
    const dark = document.documentElement.dataset.theme === "dark";
    toggle.setAttribute("aria-pressed", String(dark));
    toggle.setAttribute("aria-label", `Switch to ${dark ? "light" : "dark"} theme`);
    toggle.title = `Switch to ${dark ? "light" : "dark"} theme`;
    el("theme-label").textContent = dark ? "Dark" : "Light";
  };
  sync();
  toggle.addEventListener("click", () => {
    const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("aerodiag-theme", theme); } catch { /* Theme still works when storage is unavailable. */ }
    sync();
  });
}

const SCHEMATIC_WIDTH = 850, SCHEMATIC_HEIGHT = 700;
let schematicZoom = 1;
let autoFitSchematic = true;
function moveSimulationControls(overview: boolean): void {
  document.body.classList.toggle("overview-mode", overview);
  const host = el(overview ? "overview-controls" : "shared-controls-host");
  document.querySelectorAll<HTMLElement>(".quick-controls, .status-strip").forEach(panel => host.append(panel));
  if (overview) requestAnimationFrame(() => { if (autoFitSchematic) fitSchematic(); });
}
function applySchematicZoom(scale: number): void {
  const viewport = el("schematic-viewport");
  const previous = schematicZoom;
  const centerX = (viewport.scrollLeft + viewport.clientWidth / 2) / previous;
  const centerY = (viewport.scrollTop + viewport.clientHeight / 2) / previous;
  schematicZoom = Math.max(0.25, Math.min(2.5, scale));
  el("power-canvas").style.transform = `scale(${schematicZoom})`;
  el("schematic-stage").style.width = `${SCHEMATIC_WIDTH * schematicZoom}px`;
  el("schematic-stage").style.height = `${SCHEMATIC_HEIGHT * schematicZoom}px`;
  el("view-scale").textContent = `${Math.round(schematicZoom * 100)}%`;
  viewport.scrollLeft = centerX * schematicZoom - viewport.clientWidth / 2;
  viewport.scrollTop = centerY * schematicZoom - viewport.clientHeight / 2;
}
function fitSchematic(): void {
  const viewport = el("schematic-viewport");
  if (!viewport.clientWidth || !viewport.clientHeight) return;
  applySchematicZoom(Math.min((viewport.clientWidth - 12) / SCHEMATIC_WIDTH, (viewport.clientHeight - 12) / SCHEMATIC_HEIGHT));
  viewport.scrollTo(0, 0);
}
function setupWorkstation(): void {
  // Move the original nodes, preserving their IDs and event handlers across tabs.
  const controls = document.querySelector(".quick-controls")!;
  el("overview-controls").prepend(controls);
  el("view-fit").addEventListener("click", () => { autoFitSchematic = true; fitSchematic(); });
  el("view-reset").addEventListener("click", () => { autoFitSchematic = false; applySchematicZoom(1); });
  el("view-in").addEventListener("click", () => { autoFitSchematic = false; applySchematicZoom(schematicZoom * 1.2); });
  el("view-out").addEventListener("click", () => { autoFitSchematic = false; applySchematicZoom(schematicZoom / 1.2); });
  const viewport = el("schematic-viewport");
  let drag: { x: number; y: number; left: number; top: number } | null = null;
  viewport.addEventListener("pointerdown", ev => {
    if (ev.button !== 0 || (ev.target as Element).closest("button")) return;
    drag = { x: ev.clientX, y: ev.clientY, left: viewport.scrollLeft, top: viewport.scrollTop };
    viewport.setPointerCapture(ev.pointerId);
    viewport.classList.add("panning");
    ev.preventDefault();
  });
  viewport.addEventListener("pointermove", ev => {
    if (!drag) return;
    viewport.scrollLeft = drag.left - (ev.clientX - drag.x);
    viewport.scrollTop = drag.top - (ev.clientY - drag.y);
  });
  const endDrag = () => { drag = null; viewport.classList.remove("panning"); };
  viewport.addEventListener("pointerup", endDrag);
  viewport.addEventListener("pointercancel", endDrag);
  viewport.addEventListener("lostpointercapture", endDrag);
  new ResizeObserver(() => { if (autoFitSchematic) fitSchematic(); }).observe(viewport);
}

function setupTabs(): void {
  const buttons = document.querySelectorAll<HTMLButtonElement>(".tabbar .tab");
  buttons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      moveSimulationControls(target === "overview");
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
  el<HTMLProgressElement>("replay-progress").max = st.total_ticks || 1;
  el<HTMLProgressElement>("replay-progress").value = st.tick_index;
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
  provPill.className = st.data_category.startsWith("Category 4") ? "provenance-warning" : "";

  const conc = st.conclusion;
  const kpiConc = el("kpi-conclusion");
  const kpiUnc = el("kpi-uncertainty");
  kpiConc.title = "Full diagnostic evidence is available in the inspector and Diagnostic Explanation tab.";
  if (!conc) {
    kpiConc.style.color = "var(--text)";
    kpiConc.textContent = st.running ? "Monitoring telemetry…" : "Awaiting replay…";
    kpiUnc.textContent = "—";
  } else if (!conc.fault_detected) {
    kpiConc.textContent = "NOMINAL — No fault detected";
    kpiConc.style.color = "var(--normal)";
    kpiUnc.textContent = "Abort: None";
  } else if (conc.primary_hypothesis) {
    const h = conc.primary_hypothesis;
    const abortText = conc.abort_recommendation === "Abort" ? "Recommended" : conc.abort_recommendation;
    kpiConc.textContent = `${equipmentName(h.component_id)} — ${faultName(h.fault_mode)}. ${conc.status === "DIAGNOSIS_SUPPORTED" ? "Supported diagnosis" : "Under investigation"}.`;
    kpiConc.title = `${hypothesisLabel(h)} · support ${h.support_score.toFixed(2)} · ${conc.status}`;
    kpiConc.style.color = conc.status === "DIAGNOSIS_SUPPORTED" ? "var(--fault)" : "var(--anomaly)";
    kpiUnc.textContent = `Abort: ${abortText}${conc.ambiguity_group.length > 1 ? ` | Ambig: ${conc.ambiguity_group.length}` : ""}`;
  } else {
    const abortText = conc.abort_recommendation === "Abort" ? "Recommended" : conc.abort_recommendation;
    kpiConc.textContent = `${conc.status} (Anomalies unresolved)`;
    kpiConc.style.color = "var(--anomaly)";
    kpiUnc.textContent = `Abort: ${abortText}`;
  }

  el<HTMLButtonElement>("btn-pause").textContent = st.paused ? "Resume" : "Pause";
}

// Presentation names verified against models/topology.py; identifiers remain unchanged.
const EQUIPMENT: Record<string, [string, string]> = {
  BAT2: ["Main Battery", "battery"], CB236: ["Main Circuit Breaker", "circuit-breaker"],
  EY244: ["Main Power Relay", "relay"], EY260: ["Load Bank Relay", "relay"],
  CB262: ["Inverter Input Breaker", "circuit-breaker"], INV2: ["DC-to-AC Power Inverter", "inverter"],
  CB266: ["AC Load Circuit Breaker", "circuit-breaker"], CB280: ["DC Load Circuit Breaker", "circuit-breaker"],
  EY272: ["AC Resistive Load Relay", "relay"], EY275: ["Fan Supply Relay", "relay"],
  EY284: ["DC Resistive Load Relay", "relay"], AC483: ["AC Resistive Load", "ac-load"],
  DC485: ["DC Resistive Load", "dc-load"], FAN416: ["Electrical Fan", "fan"],
  TE228: ["Battery Temperature Sensor", "temperature-sensor"], ISH236: ["Main Breaker Position Sensor", "position-sensor"],
  E240: ["Battery Bus Voltage Sensor", "voltage-sensor"], IT240: ["Source Current Sensor", "current-sensor"],
  ESH244A: ["Main Relay Position Sensor", "position-sensor"], E242: ["Distribution Bus Voltage Sensor", "voltage-sensor"],
  E265: ["Inverter Output Voltage Sensor", "voltage-sensor"], E281: ["DC Load Voltage Sensor", "voltage-sensor"],
  IT267: ["AC Current Sensor", "current-sensor"], IT281: ["DC Load Current Sensor", "current-sensor"],
  ST516: ["Fan Rotational Speed Sensor", "speed-sensor"],
};
const FAULT_NAMES: Record<string, string> = {
  FailedOpen: "Circuit opened unexpectedly", StuckOpen: "Switch cannot close", StuckClosed: "Switch cannot open",
  FailedOff: "Equipment stopped operating", AbruptParasiticLoad: "Unexpected extra battery load",
  ResistanceOffset: "Resistance differs from normal", ResistanceDrift: "Resistance gradually changing",
  IntermittentResistanceOffset: "Resistance changes intermittently", OverSpeed: "Fan running too fast",
  UnderSpeed: "Fan running too slowly", Offset: "Sensor reading shifted", Drift: "Sensor reading gradually drifting",
  Stuck: "Sensor reading frozen", IntermittentOffset: "Sensor reading shifts intermittently",
};
function equipmentName(id: string): string { return EQUIPMENT[id]?.[0] ?? id; }
function faultName(code: string): string { return FAULT_NAMES[code] ?? code.replace(/([a-z])([A-Z])/g, "$1 $2"); }
function hypothesisLabel(h: DiagnosticHypothesis): string {
  return `${equipmentName(h.component_id)} — ${faultName(h.fault_mode)} (${h.component_id}.${h.fault_mode})`;
}
function reading(id: string, value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "No data";
  const unit = topology?.sensors[id]?.units;
  if (unit === "bool") return value >= 0.5 ? "Closed" : "Open";
  return `${value.toFixed(unit === "RPM" ? 0 : 2)} ${unit === "DegF" ? "°F" : unit === "Amps" ? "A" : unit ?? ""}`;
}
function statusName(status: string): string {
  const names: Record<string, string> = { normal: "Normal", supported_diagnosis: "Supported fault", downstream_symptom: "Downstream symptom", suspected_root_cause: "Suspected cause", anomaly_detected: "Anomaly detected", missing_data: "No data", agent_unavailable: "Agent offline" };
  return names[status] ?? status.replaceAll("_", " ");
}
function renderSchematic(st: ReplayState): void {
  if (!topology) return;
  const wrap = el("schematic-container");
  const positions: Record<string, [number, number]> = {
    BAT2: [10, 50], CB236: [10, 215], EY244: [180, 215], EY260: [350, 215],
    CB262: [180, 50], INV2: [350, 50], CB266: [520, 50],
    EY272: [520, 215], EY275: [520, 380], CB280: [350, 545], EY284: [520, 545],
    AC483: [690, 215], FAN416: [690, 380], DC485: [690, 545],
  };
  // All 13 original edges, routed through reserved gutters between 150 × 145 cards.
  const routes: Record<string, string> = {
    "BAT2:CB236": "85,195 85,215", "CB236:EY244": "160,287 180,287",
    "EY244:EY260": "330,287 350,287", "EY260:CB262": "425,215 425,205 255,205 255,195",
    "CB262:INV2": "330,122 350,122", "INV2:CB266": "500,122 520,122",
    "CB266:EY272": "595,195 595,215", "CB266:EY275": "595,195 595,205 510,205 510,452 520,452",
    "EY260:CB280": "425,360 425,545", "CB280:EY284": "500,617 520,617",
    "EY272:AC483": "670,287 690,287", "EY275:FAN416": "670,452 690,452",
    "EY284:DC485": "670,617 690,617",
  };
  const links = Object.values(topology.components).flatMap(c => c.downstream.map(id => {
    const sourceStatus = st.component_health[c.component_id];
    const targetStatus = st.component_health[id];
    const status = targetStatus && targetStatus !== "normal" ? targetStatus : sourceStatus ?? "missing_data";
    const color = status === "normal" ? "var(--wire)" : HEALTH_COLORS[status] ?? "var(--wire)";
    return `<polyline data-edge="${c.component_id}:${id}" points="${routes[`${c.component_id}:${id}`]}" stroke="${color}" stroke-width="3" fill="none"><title>${c.component_id} → ${id}: ${statusName(status)}</title></polyline>`;
  })).join("");
  const cards = Object.entries(positions).map(([id, [x, y]]) => {
    const c = topology!.components[id];
    const status = st.component_health[id] ?? "missing_data";
    const color = HEALTH_COLORS[status] ?? "var(--missing)";
    return `<button class="equipment-card ${selectedComponentId === id ? "selected" : ""}" data-comp="${id}" data-health="${status}" style="left:${x}px;top:${y}px;--health:${color}" aria-label="${equipmentName(id)}, ${id}, ${statusName(status)}" aria-pressed="${selectedComponentId === id}">
      <div class="equipment-visual"><img src="assets/equipment/${EQUIPMENT[id][1]}.webp" alt="Illustrative ${equipmentName(id)}" /></div>
      <strong>${equipmentName(id)}</strong><span class="equipment-id"><span class="mono">${id}</span> · Agent ${c.owner_agent === "source_agent" ? "A" : c.owner_agent === "distribution_agent" ? "B" : "C"}</span>
      <span class="equipment-status">${statusName(status)}</span>
      <span class="equipment-readings">${c.sensors.map(sid => `<span title="${equipmentName(sid)}">${sid} ${reading(sid, st.sensor_residuals[sid]?.value)}</span>`).join("") || "No direct sensor"}</span>
    </button>`;
  }).join("");
  const sensorGroups = ["source_agent", "distribution_agent", "load_agent"].map(owner => `<section class="sensor-group"><h3>${esc(topology!.agent_scopes[owner].name)} · sensors</h3><div class="sensor-grid">${Object.values(topology!.sensors).filter(s => s.owner_agent === owner).map(s => {
    const sr = st.sensor_residuals[s.sensor_id];
    const sensorHypothesis = st.conclusion?.primary_hypothesis?.component_id === s.sensor_id;
    const health = sensorHypothesis ? (st.conclusion?.status === "DIAGNOSIS_SUPPORTED" ? "supported_diagnosis" : "suspected_root_cause") : sr?.value == null ? "missing_data" : sr.anomaly_active ? "anomaly_detected" : "normal";
    return `<button class="sensor-tile" data-sensor="${s.sensor_id}" data-health="${health}" style="--health:${HEALTH_COLORS[health]}"><img src="assets/equipment/${EQUIPMENT[s.sensor_id][1]}.webp" alt="Illustrative ${equipmentName(s.sensor_id)}"/><span><strong>${equipmentName(s.sensor_id)}</strong><small>${s.sensor_id} · ${s.attached_to}</small><b>${reading(s.sensor_id, sr?.value)}</b><small>${statusName(health)}</small></span></button>`;
  }).join("")}</div></section>`).join("");
  el("power-canvas").innerHTML = `
    <div class="agent-region source-region"><h3>AGENT A <span>Power source</span></h3></div>
    <div class="agent-region distribution-region"><h3>AGENT B <span>Power distribution</span></h3></div>
    <div class="agent-region load-region"><h3>AGENT C <span>Electrical loads</span></h3></div>
    <svg class="power-connections" width="850" height="700" aria-label="Original ADAPT-Lite electrical connections">${links}</svg>${cards}`;
  el("sensor-monitoring").innerHTML = sensorGroups;
  wrap.querySelectorAll<HTMLButtonElement>("[data-comp]").forEach(node => node.addEventListener("click", () => {
    selectedComponentId = node.dataset.comp ?? null;
    wrap.querySelectorAll<HTMLButtonElement>("[data-comp]").forEach(card => {
      card.classList.toggle("selected", card === node);
      card.setAttribute("aria-pressed", String(card === node));
    });
    renderInspector(currentState ?? st);
    document.querySelector(".inspector-scroll")?.scrollTo(0, 0);
  }));
  el("sensor-monitoring").querySelectorAll<HTMLButtonElement>("[data-sensor]").forEach(node => node.addEventListener("click", () => {
    selectedSensorId = node.dataset.sensor!;
    el<HTMLSelectElement>("sensor-select").value = selectedSensorId;
    document.querySelector<HTMLButtonElement>('[data-tab="sensors"]')?.click();
  }));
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
      return `<li><span>${esc(equipmentName(sid))} <span class="mono">(${sid})</span></span>: ${reading(sid, sr?.value)} (deviation ${sr?.residual?.toFixed(2) ?? "—"} ${u}, ${esc(sr?.anomaly_kind ?? "nominal")})</li>`;
    })
    .join("");

  box.innerHTML = `
    <div class="inspector-equipment"><img src="assets/equipment/${EQUIPMENT[comp.component_id][1]}.webp" alt="Illustrative ${esc(equipmentName(comp.component_id))}"/><strong>${esc(equipmentName(comp.component_id))}<small>${esc(comp.component_id)}</small></strong></div>
    <dl class="inspector-kv">
      <dt>Component</dt><dd>${esc(equipmentName(comp.component_id))}<br/><small>${esc(comp.component_id)} · ${esc(comp.component_type)}</small></dd>
      <dt>Status</dt><dd style="color:${HEALTH_COLORS[health] ?? "var(--text)"}">${esc(statusName(health))}</dd>
      <dt>Owner Agent</dt><dd>${esc(topology.agent_scopes[comp.owner_agent]?.name ?? comp.owner_agent)}</dd>
      <dt>Upstream</dt><dd>${esc(comp.upstream.map(id => `${equipmentName(id)} (${id})`).join(", ") || "Source Root")}</dd>
      <dt>Downstream</dt><dd>${esc(comp.downstream.map(id => `${equipmentName(id)} (${id})`).join(", ") || "Terminal Load")}</dd>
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
          <strong>${esc(hypothesisLabel(h))}</strong> — score <span class="mono">${h.support_score.toFixed(2)}</span><br/>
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
        .map((h) => `<li>${esc(hypothesisLabel(h))} (${h.support_score.toFixed(2)})</li>`)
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
    <div class="chart-box">${drawLineSvg("Observed vs Expected Baseline", s.t, s.observed, s.expected, cursorT, meta?.units ?? "", "var(--accent)", "var(--normal)")}</div>
    <div class="chart-box">${drawLineSvg("Residual (Observed - Expected)", s.t, s.residual, s.t.map(() => 0), cursorT, meta?.units ?? "", "var(--anomaly)", "var(--wire)")}</div>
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
      <text x="${padL}" y="15" fill="var(--text)" font-size="11.5" font-weight="600">${esc(title)} (${esc(unit)})</text>
      <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${H - padB}" stroke="var(--border)"/>
      <line x1="${padL}" y1="${H - padB}" x2="${W - padR}" y2="${H - padB}" stroke="var(--border)"/>
      <text x="6" y="${padT + 6}" fill="var(--muted)" font-size="10" font-family="monospace">${maxY.toFixed(2)}</text>
      <text x="6" y="${H - padB}" fill="var(--muted)" font-size="10" font-family="monospace">${minY.toFixed(2)}</text>
      <text x="${padL}" y="${H - 8}" fill="var(--muted)" font-size="10" font-family="monospace">${minT.toFixed(0)}s</text>
      <text x="${W - 42}" y="${H - 8}" fill="var(--muted)" font-size="10" font-family="monospace">${maxT.toFixed(0)}s</text>
      <polyline fill="none" stroke="${c2}" stroke-width="1.4" stroke-dasharray="4 3" points="${pts(y2)}"/>
      <polyline fill="none" stroke="${c1}" stroke-width="1.8" points="${pts(y1)}"/>
      <line x1="${cx}" y1="${padT}" x2="${cx}" y2="${H - padB}" stroke="var(--fault)" stroke-width="1.2" stroke-dasharray="3 3"/>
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
        <line x1="${p1[0]}" y1="${p1[1]}" x2="${p2[0]}" y2="${p2[1]}" stroke="var(--accent)" stroke-width="${Math.min(4, 1 + n * 0.2)}" opacity="0.65"/>
        <circle cx="${mx}" cy="${my}" r="9" fill="var(--bg)" stroke="var(--accent)"/>
        <text x="${mx}" y="${my + 3}" text-anchor="middle" fill="var(--text)" font-size="9" font-family="monospace">${n}</text>`;
    })
    .join("");

  const nodes = Object.entries(pos)
    .map(([id, [x, y]]) => `
      <g>
        <rect x="${x - 56}" y="${y - 20}" width="112" height="40" rx="6" fill="var(--surface-2)" stroke="var(--accent)"/>
        <text x="${x}" y="${y + 4}" text-anchor="middle" fill="var(--text)" font-size="10.5" font-weight="600">${esc(id.replace("_agent", "").toUpperCase())}</text>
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
        <strong>#${i + 1} ${esc(hypothesisLabel(h))}</strong>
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
        ? `<span class="mono">${esc(hypothesisLabel(st.conclusion.primary_hypothesis))} (${st.conclusion.primary_hypothesis.support_score.toFixed(2)})</span> — ${esc(st.conclusion.status)}`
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
  setupTheme();
  setupWorkstation();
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
    .map((sid) => `<option value="${esc(sid)}">${esc(equipmentName(sid))} — ${esc(sid)}</option>`)
    .join("");
  el<HTMLSelectElement>("sensor-select").value = selectedSensorId;

  el("lab-mask-sensors").innerHTML = sensorIds
    .map((sid) => `<label><input type="checkbox" name="mask_sensor" value="${esc(sid)}" /> ${esc(equipmentName(sid))} (${esc(sid)})</label>`)
    .join("");

  currentState = await fetchJson<ReplayState>("/api/replay/state");
  el<HTMLSelectElement>("quick-scenario").value = currentState.scenario_id;
  renderAll();
  connectWebSocket();
  void loadAndRenderSeries("Exp_1187_pb_ADAPT-Lite");
}

void init();
