"use client";

import { useRef, useState } from "react";
import Link from "next/link";

const API = process.env.NEXT_PUBLIC_TRACE_API ?? "http://localhost:8000";

interface RunResult {
  episode: string;
  incident: { incident_id: string; symptom: string; primary_entity: string };
  truth_cause: string | null;
  report: {
    ranking: { id: string; score: number; label: string }[];
    findings: { operator_summary: string };
    verifier_log: string[];
  };
}

export function UploadClient({ knownIds, modeNames }: { knownIds: string[]; modeNames: Record<string, string> }) {
  const [files, setFiles] = useState<File[]>([]);
  const [model, setModel] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [runs, setRuns] = useState<RunResult[] | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  async function investigate(episode: string) {
    const res = await fetch(`${API}/investigate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ episode, model: model || null }),
    });
    if (!res.ok) throw new Error((await res.json()).detail ?? `HTTP ${res.status}`);
    const data = await res.json();
    setRuns(data.runs);
    if (data.runs.length === 0) setError(data.note ?? "No incidents found in this episode.");
  }

  async function run(action: () => Promise<void>, label: string) {
    setBusy(label);
    setError(null);
    setRuns(null);
    try {
      await action();
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setError(
        msg === "Failed to fetch"
          ? `Backend not reachable at ${API}. Start it with: cd agent && uvicorn trace_agent.api:app --port 8000`
          : msg
      );
    } finally {
      setBusy(null);
    }
  }

  async function analyzeUpload() {
    const form = new FormData();
    let hasTruth = false;
    for (const f of files) {
      if (f.size === 0) continue; // empty streams add nothing and can break hosted multipart relays
      if (f.name === "faults.json") {
        form.append("truth", f);
        hasTruth = true;
      } else {
        form.append("files", f);
      }
    }
    if (!hasTruth && !model) {
      throw new Error(
        "This demo needs either the episode's faults.json (so the free demo investigator knows what to verify) or an AI model id for a live investigation. Add one of the two and retry."
      );
    }
    const qs = model ? `?model=${encodeURIComponent(model)}` : "";
    const res = await fetch(`${API}/investigate_files${qs}`, { method: "POST", body: form });
    if (!res.ok) throw new Error((await res.json()).detail ?? `HTTP ${res.status}`);
    const data = await res.json();
    setRuns(data.runs);
    if (data.runs.length === 0) setError(data.note ?? "No incidents found in this upload.");
  }

  return (
    <>
      <section className="panel upload-panel">
        <div className="section-heading">
          <h2>Bring your logs together</h2>
          <span className="badge">JSONL</span>
        </div>
        <p className="muted">
          Add JSONL stream exports from one or more source systems. On this demo, include the episode&apos;s
          faults.json so the result can be checked against the known injected fault, or enter an AI model below to run
          a live investigation with no answer key.
        </p>
        <div
          className="dropzone"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            setFiles((f) => [...f, ...Array.from(e.dataTransfer.files)]);
          }}
        >
          <div className="upload-icon">
            <svg width="27" height="27" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              <path d="M12 16V3m-5 5 5-5 5 5" />
              <path d="M4 14v6h16v-6" />
            </svg>
          </div>
          <h3>Drop log files here</h3>
          <p>JSONL streams from your warehouse systems</p>
          <button onClick={() => inputRef.current?.click()}>Browse Files</button>
          <small>Files are sent to the TRACE analysis backend at {API.replace(/^https?:\/\//, "")} and are only used for this investigation.</small>
          <input
            ref={inputRef}
            type="file"
            multiple
            hidden
            onChange={(e) => setFiles((f) => [...f, ...Array.from(e.target.files ?? [])])}
          />
        </div>
        {files.length > 0 && (
          <div className="files-panel" style={{ border: 0, marginTop: 6, padding: "6px 0 0" }}>
            {files.map((f, i) => (
              <div className="file-row" key={i}>
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
                  <path d="M14 2H5v20h14V7zM14 2v6h5M8 13h8M8 17h6" />
                </svg>
                <div className="file-name">
                  <b>{f.name}</b>
                </div>
                <span className="badge">Ready</span>
                <button className="remove" aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))}>
                  {"×"}
                </button>
              </div>
            ))}
          </div>
        )}
        <div className="sample-row">
          <div>
            <b>Just exploring?</b>
            <p>Investigate a complete sample episode.</p>
          </div>
          <span className="actions">
            {["deadlock", "vacuum_leak", "combined"].map((ep) => (
              <button key={ep} onClick={() => run(() => investigate(ep), ep)} disabled={busy !== null}>
                {busy === ep ? "Running…" : ep}
              </button>
            ))}
          </span>
        </div>
      </section>
      <div className="analyze-row">
        <input
          value={model}
          onChange={(e) => setModel(e.target.value)}
          placeholder="AI model, e.g. openai/gpt-4.1-mini (optional; without one the demo investigator covers the sample faults)"
          className="mono"
          style={{ flex: 1, minWidth: 0, border: "1px solid var(--border)", borderRadius: 4, padding: "9px 12px", fontSize: 10, background: "var(--surface)" }}
        />
        <button className="primary" disabled={busy !== null || files.length === 0} onClick={() => run(analyzeUpload, "upload")}>
          {busy === "upload" ? "Analyzing…" : "Analyze Logs →"}
        </button>
      </div>

      {error && (
        <div className="info-box wide" style={{ marginTop: 20 }}>
          <div>
            <b>Could not run the investigation</b>
            <p>{error}</p>
          </div>
        </div>
      )}

      {runs && runs.length > 0 && (
        <section className="panel" style={{ marginTop: 22 }}>
          <div className="section-heading padded">
            <h2>
              Results <span className="count">{runs.length}</span>
            </h2>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Incident</th>
                  <th>Likely cause</th>
                  <th>Score</th>
                  <th>Verifier</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => {
                  const top = r.report.ranking[0];
                  return (
                    <tr key={r.incident.incident_id}>
                      <td>
                        <b>{r.incident.incident_id}</b>
                        <small>
                          {r.incident.symptom.replace(/_/g, " ")} {"·"} {r.incident.primary_entity}
                        </small>
                      </td>
                      <td>
                        {top ? (modeNames[top.id] ?? top.id) : "none"}
                        {r.truth_cause && (
                          <small>{top?.id === r.truth_cause ? "✓ matches ground truth" : `truth: ${r.truth_cause}`}</small>
                        )}
                      </td>
                      <td>
                        <b>{top?.score.toFixed(1)}</b>
                        <small>{top?.label}</small>
                      </td>
                      <td>{r.report.verifier_log.length} stripped</td>
                      <td>
                        {knownIds.includes(r.incident.incident_id) && (
                          <Link className="text-button" href={`/incident/${r.incident.incident_id}`}>
                            Full report {"↗"}
                          </Link>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}
