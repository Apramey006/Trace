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
      if (f.name === "faults.json") {
        form.append("truth", f);
        hasTruth = true;
      } else {
        form.append("files", f);
      }
    }
    if (!hasTruth && !model) {
      throw new Error(
        "Uploads without a truth/faults.json need a live model id, since the scripted demo investigator only knows the sample faults."
      );
    }
    const up = await fetch(`${API}/upload`, { method: "POST", body: form });
    if (!up.ok) throw new Error((await up.json()).detail ?? `HTTP ${up.status}`);
    await investigate((await up.json()).episode);
  }

  return (
    <div>
      <div className="card px-6 py-5">
        <h2 className="font-semibold">Bring your logs together</h2>
        <p className="mt-1 text-sm" style={{ color: "var(--ink-2)" }}>
          Add JSONL stream exports from one or more source systems. Include <code className="mono">faults.json</code>{" "}
          to score against ground truth, or a model id to investigate blind.
        </p>
        <div
          className="mt-4 flex cursor-pointer flex-col items-center justify-center rounded-xl px-6 py-10 text-center"
          style={{ border: "2px dashed var(--baseline)", background: "var(--page)" }}
          onClick={() => inputRef.current?.click()}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            setFiles((f) => [...f, ...Array.from(e.dataTransfer.files)]);
          }}
        >
          <div className="text-2xl" aria-hidden>
            {"↑"}
          </div>
          <div className="mt-1 text-sm font-medium">Drop log files here</div>
          <div className="mt-0.5 text-xs" style={{ color: "var(--muted)" }}>
            .jsonl streams from your warehouse systems, or click to browse
          </div>
          <input
            ref={inputRef}
            type="file"
            multiple
            hidden
            onChange={(e) => setFiles((f) => [...f, ...Array.from(e.target.files ?? [])])}
          />
        </div>
        {files.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {files.map((f, i) => (
              <span
                key={i}
                className="mono inline-flex items-center gap-2 rounded px-2 py-0.5 text-xs"
                style={{ background: "var(--page)", border: "1px solid var(--border)", color: "var(--ink-2)" }}
              >
                {f.name}
                <button
                  className="font-semibold"
                  style={{ color: "var(--muted)" }}
                  onClick={() => setFiles(files.filter((_, j) => j !== i))}
                  aria-label={`remove ${f.name}`}
                >
                  {"×"}
                </button>
              </span>
            ))}
          </div>
        )}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <input
            value={model}
            onChange={(e) => setModel(e.target.value)}
            placeholder="LiteLLM model id (optional, e.g. bedrock/us.anthropic.claude-sonnet-5-5)"
            className="mono min-w-0 flex-1 rounded-lg px-3 py-2 text-xs"
            style={{ background: "var(--page)", border: "1px solid var(--border)", color: "var(--ink)" }}
          />
          <button
            onClick={() => run(analyzeUpload, "upload")}
            disabled={busy !== null || files.length === 0}
            className="rounded-lg px-4 py-2 text-sm font-semibold disabled:opacity-50"
            style={{ background: "var(--accent)", color: "#ffffff" }}
          >
            {busy === "upload" ? "Analyzing…" : "Analyze logs →"}
          </button>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3 text-sm">
        <span style={{ color: "var(--ink-2)" }}>Just exploring? Investigate a sample episode:</span>
        {["deadlock", "vacuum_leak", "combined"].map((ep) => (
          <button
            key={ep}
            onClick={() => run(() => investigate(ep), ep)}
            disabled={busy !== null}
            className="mono rounded-lg px-3 py-1.5 text-xs font-semibold disabled:opacity-50"
            style={{ border: "1px solid var(--border)", background: "var(--surface)", color: "var(--accent)" }}
          >
            {busy === ep ? "running…" : ep}
          </button>
        ))}
      </div>

      {error && (
        <div className="card mt-6 px-5 py-4" style={{ borderLeft: "3px solid var(--critical)" }}>
          <p className="text-sm" style={{ color: "var(--critical)" }}>
            {error}
          </p>
        </div>
      )}

      {runs && runs.length > 0 && (
        <div className="mt-8">
          <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider" style={{ color: "var(--muted)" }}>
            Results
          </h2>
          <div className="flex flex-col gap-4">
            {runs.map((r) => {
              const top = r.report.ranking[0];
              return (
                <div key={r.incident.incident_id} className="card px-6 py-4" style={{ borderLeft: "3px solid var(--accent-fill)" }}>
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <span className="mono text-sm font-semibold">{r.incident.incident_id}</span>
                    {top && (
                      <span className="text-sm">
                        <strong>{modeNames[top.id] ?? top.id}</strong>{" "}
                        <span style={{ color: "var(--accent)" }} className="font-semibold tabular-nums">
                          {top.score.toFixed(1)}
                        </span>{" "}
                        <span style={{ color: "var(--muted)" }}>{top.label}</span>
                      </span>
                    )}
                  </div>
                  <p className="mt-2 text-sm leading-relaxed" style={{ color: "var(--ink-2)" }}>
                    {r.report.findings.operator_summary}
                  </p>
                  <div className="mt-2 flex flex-wrap items-center gap-x-4 text-xs" style={{ color: "var(--muted)" }}>
                    {r.truth_cause && (
                      <span style={{ color: top?.id === r.truth_cause ? "var(--good-text)" : "var(--critical)" }}>
                        {top?.id === r.truth_cause ? "✓ matches ground truth" : `truth: ${r.truth_cause}`}
                      </span>
                    )}
                    <span>{r.report.verifier_log.length} claims stripped by verifier</span>
                    {knownIds.includes(r.incident.incident_id) && (
                      <Link href={`/incident/${r.incident.incident_id}`} style={{ color: "var(--accent)" }} className="font-semibold">
                        Full report {"→"}
                      </Link>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
