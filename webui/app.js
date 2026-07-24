/* KiCad Local Agent UI - vanilla JS, same-origin API. */
const API = "";
const $ = (sel) => document.querySelector(sel);
const main = $("#main");
let state = { view: "dashboard", design: null, model: localStorage.getItem("model") || "",
              polling: null };

const STATE_LABELS = {
  understanding_requirements: "Understanding requirements",
  waiting_for_clarification: "Waiting for clarification",
  resolving_components: "Resolving components",
  creating_schematic: "Creating schematic",
  running_erc: "Running ERC",
  creating_pcb: "Creating PCB",
  running_drc: "Running DRC",
  reviewing_design: "Reviewing design",
  applying_revision: "Applying revision",
  ready_for_user_review: "Ready for user review",
  blocked_missing_information: "Blocked: missing information",
};
const PIPELINE = ["understanding_requirements", "resolving_components", "creating_schematic",
                  "creating_pcb", "reviewing_design", "ready_for_user_review"];

document.querySelectorAll("nav button").forEach(btn =>
  btn.addEventListener("click", () => { if (!btn.disabled) show(btn.dataset.view); }));

function show(view) {
  state.view = view;
  document.querySelectorAll("nav button").forEach(b =>
    b.classList.toggle("active", b.dataset.view === view));
  render();
}

async function api(path, options) {
  const response = await fetch(API + path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || response.statusText);
  return data;
}

/* ---------------------------------------------------------------- views */

async function render() {
  if (state.polling) { clearInterval(state.polling); state.polling = null; }
  if (state.view === "dashboard") return renderDashboard();
  if (state.view === "new") return renderNew();
  if (state.view === "design") return renderDesign();
  if (state.view === "diagnostics") return renderDiagnostics();
  if (state.view === "settings") return renderSettings();
}

async function renderDashboard() {
  main.innerHTML = "<h2>Dashboard</h2><div class='muted'>Checking local tools…</div>";
  let d;
  try { d = await api("/api/diagnostics"); }
  catch (e) { main.innerHTML = `<h2>Dashboard</h2><div class="q">Backend unreachable: ${e.message}</div>`; return; }
  const pill = (ok, txtOk, txtBad, warn) =>
    `<span class="pill ${ok ? "ok" : warn ? "warn" : "err"}">${ok ? txtOk : txtBad}</span>`;
  main.innerHTML = `
  <h2>Dashboard</h2>
  <div class="muted" style="margin:-8px 0 14px">Local AI copilot for PCB design — describe any board, get native, editable KiCad files.</div>
  <div class="grid">
    <div class="card"><h3>Ollama (local AI)</h3>
      <div class="big">${pill(d.ollama.online, "online", "offline", true)}</div>
      <div class="muted">${d.ollama.online ? d.ollama.models.length + " model(s)" :
        "Optional - deterministic interpreter still works"}</div></div>
    <div class="card"><h3>KiCad CLI (ERC/DRC)</h3>
      <div class="big">${pill(d.kicad.available, "found", "not found", true)}</div>
      <div class="muted">${d.kicad.version || "Install KiCad to run ERC/DRC locally"}</div></div>
    <div class="card"><h3>Library evidence</h3>
      <div class="big">${pill(d.library_data.present, "vendored", "missing")}</div>
      <div class="muted">${d.library_data.symbol_libraries} symbol libs ·
        ${d.library_data.footprints} footprints</div></div>
    <div class="card"><h3>Current design</h3>
      <div class="big">${state.design ? STATE_LABELS[state.design.state] || state.design.state : "none"}</div>
      <div class="muted">${state.design ? state.design.prompt.slice(0, 80) : "Start one from “New design”"}</div></div>
  </div>
  <div class="spacer"></div>
  <button class="primary" onclick="show('new')">＋ New design</button>
  <div class="spacer"></div>
  <div class="card"><h3>How it works</h3>
    <ol class="muted">
      <li>Describe the circuit in plain language.</li>
      <li>Review the interpreted specification and answer clarifying questions.</li>
      <li>The agent resolves parts against official KiCad library data (with evidence records),
          composes functional blocks, and writes native schematic + PCB files.</li>
      <li>A bounded review loop runs structural checks and ERC/DRC (when KiCad is installed).</li>
      <li>Download the project, open it in KiCad, fill zones, route, and review every assumption.</li>
    </ol></div>`;
}

const STARTERS = [
  { icon: "\u{1F50C}", title: "Voltage regulator", sub: "5 V \u2192 3.3 V power board",
    prompt: "Create a 5V to 3.3V regulator board with an LDO, input and output capacitors, a power LED, and screw-terminal input." },
  { icon: "\u{1F517}", title: "USB-to-UART adapter", sub: "USB-C serial bridge",
    prompt: "Create a USB-to-UART serial adapter over USB-C with a CH340 bridge and a 4-pin UART header." },
  { icon: "\u{1F4E1}", title: "IoT sensor board", sub: "ESP32 + I2C sensor",
    prompt: "Create an ESP32 IoT sensor board with a BME280 environment sensor over I2C, USB-C programming, and a status LED." },
  { icon: "\u{1F6F0}", title: "CAN node", sub: "STM32 CAN interface",
    prompt: "Create an STM32 CAN bus node with a CAN transceiver, an SWD debug header, and 12V input." },
  { icon: "\u{1F39B}", title: "MCU dev board", sub: "ESP32 minimum system",
    prompt: "Create an ESP32 minimum system development board with USB-C programming, reset and boot buttons, and breakout headers." },
  { icon: "\u{1F9ED}", title: "Motion sensor", sub: "IMU breakout",
    prompt: "Create an ESP32 board with an MPU-6050 IMU over I2C, USB-C programming, and a status LED." },
];

async function renderNew() {
  let models = [];
  try { const d = await api("/api/diagnostics"); models = d.ollama.models || []; } catch {}
  main.innerHTML = `
  <h2>Design a PCB</h2>
  <div class="muted" style="margin-bottom:14px">Describe any board in plain language, or start from a template.
    The agent interprets the request, resolves real components, and generates native KiCad files \u2014
    no predefined circuit list.</div>
  <div class="card">
    <textarea id="prompt" placeholder="Describe the board you want \u2014 e.g. \u201cA 24 V to 5 V buck converter at 3 A with input protection and a screw terminal\u201d, or \u201cAn STM32 board with CAN, I2C, and USB-C programming.\u201d"></textarea>
    <div class="row" style="margin-top:10px">
      <div><label>AI interpreter (optional)</label>
        <select id="model"><option value="">Built-in interpreter (no AI model needed)</option>
        ${models.map(m => `<option ${m === state.model ? "selected" : ""}>${m}</option>`).join("")}
        </select></div>
      <div style="align-self:end"><button class="primary" id="go">Design it \u2192</button></div>
    </div>
    <div class="muted" id="msg"></div>
  </div>
  <h4>Or start from a template</h4>
  <div class="grid" id="starters">
    ${STARTERS.map((s, i) => `
      <div class="card starter" data-i="${i}">
        <div style="font-size:22px">${s.icon}</div>
        <div style="font-weight:600;margin-top:4px">${s.title}</div>
        <div class="muted">${s.sub}</div>
      </div>`).join("")}
  </div>`;
  document.querySelectorAll(".starter").forEach(card =>
    card.addEventListener("click", () => {
      const starter = STARTERS[card.dataset.i];
      $("#prompt").value = starter.prompt;
      $("#prompt").focus();
      document.querySelectorAll(".starter").forEach(c => c.classList.remove("on-card"));
      card.classList.add("on-card");
    }));
  $("#go").onclick = async () => {
    const prompt = $("#prompt").value.trim();
    if (prompt.length < 8) { $("#msg").textContent = "Please describe the design."; return; }
    $("#go").disabled = true; $("#msg").textContent = "Interpreting…";
    try {
      state.model = $("#model").value; localStorage.setItem("model", state.model);
      state.design = await api("/api/interpret", { method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt, model: state.model }) });
      $("#nav-design").disabled = false;
      show("design");
    } catch (e) { $("#msg").textContent = e.message; $("#go").disabled = false; }
  };
}

function specEditor(spec, questions) {
  const iface = ["usb_power", "usb_uart", "can", "i2c_header", "spi_header", "uart_header"];
  const sensors = ["sensor.bme280", "sensor.mpu6050", "battery_monitor"];
  const chip = (group, value, on) =>
    `<span class="chip ${on ? "on" : ""}" data-group="${group}" data-value="${value}">${value.replace("sensor.", "")}</span>`;
  return `
  <div class="card">
    <h3>Interpreted specification <span class="muted">(${state.design.interpreter})</span></h3>
    ${questions.length ? "<h4>Clarifying questions</h4>" +
      questions.map(q => `<div class="q">${q.question}</div>`).join("") +
      "<div class='muted'>Adjust the fields below to answer; unanswered items use the documented conservative defaults.</div>" : ""}
    <label>Project name</label><input id="s-name" value="${spec.project_name}">
    <label>Purpose</label><textarea id="s-purpose">${spec.purpose}</textarea>
    <div class="row">
      <div><label>Input V min</label><input id="s-vmin" type="number" step="0.1" value="${spec.input_supply.vmin ?? ""}"></div>
      <div><label>Input V max</label><input id="s-vmax" type="number" step="0.1" value="${spec.input_supply.vmax ?? ""}"></div>
      <div><label>Supply kind</label><input id="s-kind" value="${spec.input_supply.kind ?? "dc"}"></div>
    </div>
    <label>Rails (voltage@amps, comma separated)</label>
    <input id="s-rails" value="${spec.rails.map(r => `${r.voltage}@${r.max_current_a ?? 0.5}`).join(", ")}">
    <label>MCU</label>
    <select id="s-mcu">
      <option value="">none</option>
      <option value="mcu.esp32_wroom32" ${spec.preferences.mcu === "mcu.esp32_wroom32" ? "selected" : ""}>ESP32-WROOM-32</option>
      <option value="mcu.stm32f103c8" ${spec.preferences.mcu === "mcu.stm32f103c8" ? "selected" : ""}>STM32F103C8</option>
    </select>
    <label>Interfaces</label><div class="chips" id="s-iface">
      ${iface.map(i => chip("iface", i, spec.interfaces.includes(i))).join("")}</div>
    <label>Sensors / monitoring</label><div class="chips" id="s-sensors">
      ${sensors.map(s => chip("sensors", s, spec.sensors.includes(s))).join("")}</div>
    <details><summary>Motor / servo / signal outputs (optional)</summary>
    <div class="row">
      <div><label>PWM / ESC / servo headers</label><input id="s-esc" type="number" min="0" max="8"
        value="${(spec.actuators.find(a => a.kind === "esc_outputs") || {}).count ?? 0}"></div>
      <div><label>Signal input header</label><select id="s-rc">
        <option value="0">no</option>
        <option value="1" ${spec.actuators.some(a => a.kind === "rc_input") ? "selected" : ""}>yes</option>
      </select></div>
    </div></details>
    <div class="row">
      <div><label>Board width mm</label><input id="s-w" type="number" value="${spec.board.width_mm}"></div>
      <div><label>Board height mm</label><input id="s-h" type="number" value="${spec.board.height_mm}"></div>
      <div><label>Layers</label><select id="s-l"><option ${spec.board.layers === 2 ? "selected" : ""}>2</option><option ${spec.board.layers === 4 ? "selected" : ""}>4</option></select></div>
      <div><label>Mount holes</label><input id="s-mh" type="number" value="${spec.board.mounting_holes}"></div>
    </div>
    <details><summary>Raw specification JSON</summary>
      <textarea id="s-raw" class="mono" style="min-height:160px">${JSON.stringify(spec, null, 2)}</textarea>
      <div class="muted">If edited, the raw JSON takes precedence.</div></details>
    <div class="spacer"></div>
    <button class="primary" id="generate">Generate design →</button>
    <span class="muted" id="genmsg"></span>
  </div>`;
}

function collectSpec(spec) {
  const raw = $("#s-raw").value;
  if (raw.trim() !== JSON.stringify(spec, null, 2).trim()) {
    try { return JSON.parse(raw); } catch { throw new Error("Raw JSON is invalid"); }
  }
  const edited = JSON.parse(JSON.stringify(spec));
  edited.project_name = $("#s-name").value.trim() || spec.project_name;
  edited.purpose = $("#s-purpose").value;
  const vmin = parseFloat($("#s-vmin").value), vmax = parseFloat($("#s-vmax").value);
  edited.input_supply = isNaN(vmin) ? {} : { vmin, vmax: isNaN(vmax) ? vmin : vmax,
    kind: $("#s-kind").value || "dc" };
  edited.rails = $("#s-rails").value.split(",").map(s => s.trim()).filter(Boolean).map(s => {
    const [v, a] = s.split("@"); return { voltage: parseFloat(v), max_current_a: parseFloat(a) || 0.5 };
  }).filter(r => !isNaN(r.voltage));
  edited.preferences.mcu = $("#s-mcu").value || undefined;
  if (!edited.preferences.mcu) delete edited.preferences.mcu;
  edited.interfaces = [...document.querySelectorAll("#s-iface .chip.on")].map(c => c.dataset.value);
  edited.sensors = [...document.querySelectorAll("#s-sensors .chip.on")].map(c => c.dataset.value);
  edited.actuators = [];
  const esc = parseInt($("#s-esc").value);
  if (esc > 0) edited.actuators.push({ kind: "esc_outputs", count: esc });
  if ($("#s-rc").value === "1") edited.actuators.push({ kind: "rc_input", count: 1 });
  edited.board = { width_mm: parseFloat($("#s-w").value), height_mm: parseFloat($("#s-h").value),
    layers: parseInt($("#s-l").value), mounting_holes: parseInt($("#s-mh").value) };
  edited.preferences.board_size_confirmed = true;
  return edited;
}

async function renderDesign() {
  const d = state.design;
  if (!d) { show("dashboard"); return; }
  let lastPayload = "";
  const refresh = async () => {
    let fresh;
    try { fresh = await api(`/api/designs/${d.id}`); } catch { return; }
    const payload = JSON.stringify(fresh);
    if (payload === lastPayload) return;   // nothing changed - don't clobber user input
    lastPayload = payload;
    state.design = fresh;
    if (state.view === "design") paint();
  };
  const paint = () => {
    const design = state.design;
    const active = PIPELINE.indexOf(design.state);
    const steps = PIPELINE.map((s, i) =>
      `<span class="step ${i < active ? "done" : i === active ? "now" : ""}">${STATE_LABELS[s]}</span>`).join("");
    const pct = Math.round((design.progress || 0) * 100);
    const busy = ["resolving_components", "creating_schematic", "running_erc", "creating_pcb",
                  "running_drc", "reviewing_design", "applying_revision"].includes(design.state);
    if (!busy && state.polling) { clearInterval(state.polling); state.polling = null; }
    let body = `<h2>${design.spec.project_name || "Design"}</h2>
      <div class="muted">“${design.prompt}”</div><div class="steps">${steps}</div>`;
    if (busy || (design.progress && design.progress < 1)) {
      body += `<div class="bar" style="height:10px"><i style="width:${pct}%"></i></div>
        <div class="muted" style="margin:-6px 0 10px">${pct}% ·
        <b>${STATE_LABELS[design.state] || design.state}</b>${design.detail ? " — " + design.detail : ""}</div>`;
    }
    if (design.error) body += `<div class="q">⚠ ${design.error}</div>`;
    if (design.state === "waiting_for_clarification" || (!design.revisions.length &&
        design.state === "understanding_requirements")) {
      body += specEditor(design.spec, design.questions);
    }
    if (busy && (design.activity || []).length) {
      const feed = design.activity.slice().reverse().map(a =>
        `<div class="act"><span class="dot"></span>${a.message}</div>`).join("");
      body += `<div class="card"><h3>What the agent is doing</h3>${feed}</div>`;
    }
    if (design.revisions.length) body += revisionPanel(design);
    main.innerHTML = body;
    document.querySelectorAll(".chip").forEach(c =>
      c.addEventListener("click", () => c.classList.toggle("on")));
    const gen = $("#generate");
    if (gen) gen.onclick = async () => {
      let spec;
      try { spec = collectSpec(design.spec); }
      catch (e) { $("#genmsg").textContent = e.message; return; }
      gen.disabled = true; $("#genmsg").textContent = "Generating…";
      await api(`/api/designs/${design.id}/confirm`, { method: "POST",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ spec }) });
      state.polling = setInterval(refresh, 1200);
    };
    const rev = $("#revise-go");
    if (rev) rev.onclick = async () => {
      const instruction = $("#revise-text").value.trim();
      if (!instruction) return;
      rev.disabled = true;
      await api(`/api/designs/${design.id}/revise`, { method: "POST",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ instruction }) });
      state.polling = setInterval(refresh, 1200);
    };
    if (["resolving_components", "creating_schematic", "creating_pcb", "reviewing_design",
         "applying_revision"].includes(design.state) && !state.polling)
      state.polling = setInterval(refresh, 1200);
  };
  paint();
}

function revisionPanel(design) {
  const rev = design.revisions[design.revisions.length - 1];
  const score = rev.score;
  const factors = Object.entries(score.factors).map(([k, f]) => `
    <div><span class="muted">${k.replaceAll("_", " ")} — ${f.detail}</span>
    <div class="bar"><i style="width:${Math.round(f.score * 100)}%"></i></div></div>`).join("");
  const findings = rev.review.findings.map(f =>
    `<div class="finding ${f.severity}"><b>${f.severity}</b> · ${f.check} — ${f.message}</div>`).join("")
    || "<div class='muted'>No findings.</div>";
  const history = design.revisions.map(r => `
    <tr><td>rev ${r.revision}</td><td>${r.components} comps · ${r.nets} nets</td>
    <td>${r.review.status}</td><td>${r.score.overall}</td>
    <td><a class="mono" href="/api/designs/${design.id}/download/${r.revision}">download ZIP</a></td></tr>`).join("");
  return `
  <div class="grid">
    <div class="card"><h3>Result — revision ${rev.revision}</h3>
      <div class="big">${rev.components} components · ${rev.nets} nets</div>
      <div class="muted">board ${rev.board.width_mm} × ${rev.board.height_mm} mm ·
        ${rev.board.layers} layers · blocks: ${rev.blocks.join(", ")}</div>
      <div class="spacer"></div>
      <a href="/api/designs/${design.id}/download/${rev.revision}"><button class="primary">⬇ Download KiCad project</button></a>
      <div class="muted spacer">Unzip and open the .kicad_pro in KiCad. Fill zones (B) and route signals, then re-run DRC.</div></div>
    <div class="card"><h3>Quality score: ${score.overall}</h3>
      <div class="muted">${score.statement}</div><div class="spacer"></div>${factors}</div>
  </div>
  <div class="card"><h3>Validation findings
    (${rev.review.kicad_validation.status || "structural only"})</h3>${findings}
    ${rev.open_questions.length ? "<h4>Open engineering questions</h4>" +
      rev.open_questions.map(q => `<div class="q">${q}</div>`).join("") : ""}
    ${rev.warnings.length ? "<h4>Warnings</h4>" + rev.warnings.map(w =>
      `<div class="finding warning">${w}</div>`).join("") : ""}</div>
  <div class="card"><h3>Revision history</h3>
    <table><tr><th>Rev</th><th>Contents</th><th>Review</th><th>Score</th><th></th></tr>${history}</table>
    <label>Ask for a revision</label>
    <textarea id="revise-text" placeholder="e.g. add CAN, use a 4-layer board, make it 80 x 60 mm"></textarea>
    <div class="spacer"></div><button class="ghost" id="revise-go">Apply revision</button></div>`;
}

async function renderDiagnostics() {
  main.innerHTML = "<h2>Diagnostics</h2><div class='muted'>Loading…</div>";
  try {
    const d = await api("/api/diagnostics");
    main.innerHTML = `<h2>Diagnostics</h2>
    <div class="card"><pre class="mono" style="white-space:pre-wrap">${JSON.stringify(d, null, 2)}</pre></div>
    <div class="card"><h3>Troubleshooting</h3><ul class="muted">
      <li><b>Ollama offline</b> — run <span class="mono">ollama serve</span>, then pull a model:
        <span class="mono">ollama pull qwen2.5-coder:7b</span>. The deterministic interpreter works without it.</li>
      <li><b>KiCad CLI not found</b> — install KiCad 7/8+; ERC/DRC then run automatically.
        Set <span class="mono">KICAD_CLI</span> env var for custom paths.</li>
      <li><b>Library data missing</b> — re-run the installer, or
        <span class="mono">python3 tools/vendor_library.py</span> with library checkouts.</li>
    </ul></div>`;
  } catch (e) { main.innerHTML = `<h2>Diagnostics</h2><div class="q">${e.message}</div>`; }
}

function renderSettings() {
  main.innerHTML = `<h2>Settings</h2>
  <div class="card">
    <label>Preferred Ollama model (stored in this browser)</label>
    <input id="set-model" value="${state.model}">
    <div class="spacer"></div><button class="primary" id="save">Save</button>
    <div class="muted spacer">Backend settings (ports, Ollama URL, KiCad path) come from environment
    variables — see the User Guide. Services bind to 127.0.0.1 only.</div>
  </div>`;
  $("#save").onclick = () => { state.model = $("#set-model").value.trim();
    localStorage.setItem("model", state.model); show("dashboard"); };
}

show("dashboard");
