"use client";

import { useEffect, useState } from "react";

type Status = {
  ollama: { online: boolean; models: string[] };
  kicad: { available: boolean; version?: string };
  template: boolean;
};

type Job = {
  id: string;
  status: "queued" | "running" | "complete" | "failed" | "needs_input";
  step: number;
  phase?: string;
  log: Array<{ step: number; tool: string; ok: boolean }>;
  error?: string;
  final?: { summary?: string; limitations?: string[]; validation?: string };
  validation?: { status: string };
  download?: string;
  questions?: string[];
};

const API = "http://127.0.0.1:8765";

export default function Home() {
  const [status, setStatus] = useState<Status | null>(null);
  const [model, setModel] = useState("");
  const [mode, setMode] = useState<"prototype" | "new" | "reference">("prototype");
  const [projectName, setProjectName] = useState("My_KiCad_Project");
  const [layers, setLayers] = useState("2");
  const [width, setWidth] = useState("50");
  const [height, setHeight] = useState("50");
  const [referenceUrls, setReferenceUrls] = useState("");
  const [schematicImage, setSchematicImage] = useState<{ name: string; data: string } | null>(null);
  const [prompt, setPrompt] = useState(
    "Create a microcontroller sensor board. Document the supply voltage, required connectors, programming interface, component questions, and unresolved pin assignments. Do not invent footprints or pinouts."
  );
  const [job, setJob] = useState<Job | null>(null);
  const [message, setMessage] = useState("Connecting to local tools…");

  async function refreshStatus() {
    try {
      const response = await fetch(`${API}/api/status`);
      const data: Status = await response.json();
      setStatus(data);
      if (!model && data.ollama.models.length) setModel(data.ollama.models[0]);
      setMessage(data.ollama.online ? "Local tools ready" : "Start Ollama, then refresh");
    } catch {
      setMessage("Start the local backend with ./start-local.command");
    }
  }

  useEffect(() => { void refreshStatus(); }, []);

  useEffect(() => {
    if (!job || job.status === "complete" || job.status === "failed" || job.status === "needs_input") return;
    const timer = window.setInterval(async () => {
      const response = await fetch(`${API}/api/jobs/${job.id}`);
      setJob(await response.json());
    }, 1500);
    return () => window.clearInterval(timer);
  }, [job?.id, job?.status]);

  async function generate() {
    setMessage("Creating an isolated project copy…");
    const response = await fetch(`${API}/api/jobs`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        model, prompt, mode, project_name: projectName, layers: Number(layers),
        width: Number(width), height: Number(height), web_research: true,
        reference_urls: referenceUrls.split(/\s+/).filter(Boolean),
        schematic_image: schematicImage,
      }),
    });
    const data = await response.json();
    if (!response.ok) {
      setMessage(data.error ?? "Unable to start the job");
      return;
    }
    setJob(data);
    setMessage(mode === "prototype" ? "Preparing the populated ESP32 prototype" : mode === "new" ? "Creating a structured design brief" : "Ollama is inspecting the reference project");
  }

  const busy = job?.status === "queued" || job?.status === "running";
  const ready = Boolean(status?.ollama.online && status?.kicad.available && status?.template && model);

  return (
    <main>
      <header className="topbar">
        <div className="brand"><span className="mark">K</span><span>KiCad Local Agent</span></div>
        <span className="local-pill"><i /> Private · runs on this Mac</span>
      </header>

      <section className="hero">
        <p className="eyebrow">OLLAMA + KICAD 10</p>
        <h1>Describe the board.<br /><span>Get native KiCad files.</span></h1>
        <p className="lede">The local agent creates a structured design brief, writes native KiCad schematic, PCB and project files, proves they parse with KiCad, then packages the artifact. No API key. No subscription.</p>
      </section>

      <section className="workspace">
        <div className="composer panel">
          <div className="panel-title"><span>Design request</span><small>Be specific; small revisions are safer</small></div>
          <div className="design-grid">
            <label>Project mode
              <select value={mode} onChange={(event) => setMode(event.target.value as "prototype" | "new" | "reference")}>
                <option value="prototype">Populated ESP32 prototype</option>
                <option value="new">Empty native structure</option>
                <option value="reference">Revise ESP32 reference</option>
              </select>
            </label>
            <label>Project name<input value={projectName} onChange={(event) => setProjectName(event.target.value)} /></label>
            <label>Layers<select value={layers} onChange={(event) => setLayers(event.target.value)}><option value="2">2 layers</option><option value="4">4 layers</option></select></label>
            <label>Board width (mm)<input type="number" min="10" max="300" value={width} onChange={(event) => setWidth(event.target.value)} /></label>
            <label>Board height (mm)<input type="number" min="10" max="300" value={height} onChange={(event) => setHeight(event.target.value)} /></label>
          </div>
          <textarea value={prompt} onChange={(event) => setPrompt(event.target.value)} aria-label="KiCad design request" />
          <div className="evidence-grid">
            <label>Reference URLs (one per line)
              <textarea className="source-input" value={referenceUrls} onChange={(event) => setReferenceUrls(event.target.value)} placeholder="https://manufacturer.example/datasheet" />
            </label>
            <label>Schematic PNG/JPEG
              <input type="file" accept="image/png,image/jpeg" onChange={(event) => {
                const file = event.target.files?.[0];
                if (!file) return setSchematicImage(null);
                if (file.size > 5_000_000) return setMessage("Schematic image must be smaller than 5 MB");
                const reader = new FileReader();
                reader.onload = () => setSchematicImage({ name: file.name, data: String(reader.result) });
                reader.readAsDataURL(file);
              }} />
              <small>{schematicImage ? `${schematicImage.name} ready for local vision analysis` : "Use a clear, high-resolution schematic export"}</small>
            </label>
          </div>
          <div className="controls">
            <label>Local model
              <select value={model} onChange={(event) => setModel(event.target.value)}>
                {status?.ollama.models.map((name) => <option key={name}>{name}</option>)}
              </select>
            </label>
            <button onClick={generate} disabled={!ready || busy || prompt.trim().length < 12}>
              {busy ? "Agent working…" : "Generate review project"}
            </button>
          </div>
          <p className="status-line">{message}. Web sources are fetched locally; images stay on this Mac and are sent only to Ollama.</p>
        </div>

        <aside className="panel health">
          <div className="panel-title"><span>Local system</span><button className="text-button" onClick={refreshStatus}>Refresh</button></div>
          <Check label="Ollama" value={status?.ollama.online ? "Connected" : "Offline"} ok={status?.ollama.online} />
          <Check label="KiCad CLI" value={status?.kicad.available ? `v${status.kicad.version}` : "Not found"} ok={status?.kicad.available} />
          <Check label="Reference design" value={status?.template ? "Available" : "Missing"} ok={status?.template} />
          <div className="boundary"><strong>Engineering boundary</strong><p>Clean ERC/DRC means the CAD is internally consistent. It does not qualify components, power integrity, EMI, mechanics, or flight safety.</p></div>
        </aside>
      </section>

      {job && <section className="result panel">
        <div className="panel-title"><span>Run {job.id.slice(0, 8)}</span><em className={`state ${job.status}`}>{job.status}</em></div>
        <div className="progress"><span style={{ width: job.status === "complete" ? "100%" : `${Math.min(92, 8 + job.step * 3)}%` }} /></div>
        <div className="timeline">
          {job.log?.slice(-8).map((entry) => <div key={`${entry.step}-${entry.tool}`}><b>{entry.ok ? "✓" : "!"}</b><span>Step {entry.step}</span><strong>{entry.tool.replaceAll("_", " ")}</strong></div>)}
          {!job.log?.length && <p>{job.phase ?? "Preparing the isolated workspace…"}</p>}
        </div>
        {job.error && <p className="error">{job.error}</p>}
        {job.questions?.length ? <div className="summary"><strong>Information required</strong>{job.questions.map((question) => <p key={question}>• {question}</p>)}</div> : null}
        {job.final?.summary && <div className="summary"><strong>Agent summary</strong><p>{job.final.summary}</p><p>Final KiCad validation: <b>{job.validation?.status ?? "not run"}</b></p>{job.final.limitations?.map((item) => <p key={item}>• {item}</p>)}</div>}
        {job.download && <a className="download" href={`${API}${job.download}`}>Download KiCad project ZIP</a>}
      </section>}
    </main>
  );
}

function Check({ label, value, ok }: { label: string; value: string; ok?: boolean }) {
  return <div className="check"><span className={ok ? "dot ok" : "dot"} /><strong>{label}</strong><small>{value}</small></div>;
}
