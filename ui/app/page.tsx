"use client";

import { useEffect, useState } from "react";

type Status = {
  ollama: { online: boolean; models: string[] };
  kicad: { available: boolean; version?: string };
  template: boolean;
};

type Job = {
  id: string;
  status: "queued" | "running" | "complete" | "failed";
  step: number;
  log: Array<{ step: number; tool: string; ok: boolean }>;
  error?: string;
  final?: { summary?: string; limitations?: string[]; validation?: string };
  validation?: { status: string };
  download?: string;
};

const API = "http://127.0.0.1:8765";

export default function Home() {
  const [status, setStatus] = useState<Status | null>(null);
  const [model, setModel] = useState("");
  const [prompt, setPrompt] = useState(
    "Create a review copy of the ESP32 flight controller. Do not change connectivity. Add a DESIGN_NOTES.md file summarizing the USB/battery power isolation, ESC connector, Qwiic connector, debug interface, and first-article qualification requirements."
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
    if (!job || job.status === "complete" || job.status === "failed") return;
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
      body: JSON.stringify({ model, prompt }),
    });
    const data = await response.json();
    if (!response.ok) {
      setMessage(data.error ?? "Unable to start the job");
      return;
    }
    setJob(data);
    setMessage("Ollama is inspecting the KiCad project");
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
        <h1>Describe the revision.<br /><span>Get the project files.</span></h1>
        <p className="lede">A local coding agent copies your validated flight-controller design, makes a bounded change, runs ERC and DRC, then packages the review artifact. No API key. No subscription.</p>
      </section>

      <section className="workspace">
        <div className="composer panel">
          <div className="panel-title"><span>Design request</span><small>Be specific; small revisions are safer</small></div>
          <textarea value={prompt} onChange={(event) => setPrompt(event.target.value)} aria-label="KiCad design request" />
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
          <p className="status-line">{message}</p>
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
          {!job.log?.length && <p>Preparing the isolated workspace…</p>}
        </div>
        {job.error && <p className="error">{job.error}</p>}
        {job.final?.summary && <div className="summary"><strong>Agent summary</strong><p>{job.final.summary}</p><p>Final KiCad validation: <b>{job.validation?.status ?? "not run"}</b></p></div>}
        {job.download && <a className="download" href={`${API}${job.download}`}>Download KiCad project ZIP</a>}
      </section>}
    </main>
  );
}

function Check({ label, value, ok }: { label: string; value: string; ok?: boolean }) {
  return <div className="check"><span className={ok ? "dot ok" : "dot"} /><strong>{label}</strong><small>{value}</small></div>;
}

