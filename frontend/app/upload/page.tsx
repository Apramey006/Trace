import { dataset } from "@/lib/data";
import { UploadClient } from "@/components/upload-client";

export const metadata = { title: "Upload logs · TRACE" };

const STEPS = ["Upload logs", "Standardize & align", "Investigate"];

export default function UploadPage() {
  const modeNames = Object.fromEntries(dataset.library.map((m) => [m.id, m.name]));
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">Upload logs</h1>
        <span className="text-[11px] font-semibold uppercase tracking-[0.15em]" style={{ color: "var(--muted)" }}>
          Root cause analysis {"·"} Ingest
        </span>
      </div>
      <p className="mt-2 max-w-2xl text-sm leading-relaxed" style={{ color: "var(--ink-2)" }}>
        Start with your logs. Find the story behind a stoppage. Streams are aligned into one event timeline, the
        detector opens incidents, and the agent investigates each one with cited evidence.
      </p>

      <div className="mt-6 flex items-center gap-2">
        {STEPS.map((s, i) => (
          <div key={s} className="flex flex-1 items-center gap-2">
            <span
              className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold"
              style={
                i === 0
                  ? { background: "var(--accent)", color: "#ffffff" }
                  : { border: "1px solid var(--baseline)", color: "var(--muted)" }
              }
            >
              {i + 1}
            </span>
            <span className="text-xs font-medium" style={{ color: i === 0 ? "var(--ink)" : "var(--muted)" }}>
              {s}
            </span>
            {i < STEPS.length - 1 && <span className="h-px flex-1" style={{ background: "var(--baseline)" }} />}
          </div>
        ))}
      </div>

      <div className="mt-6">
        <UploadClient knownIds={dataset.runs.map((r) => r.incident.incident_id)} modeNames={modeNames} />
      </div>

      <p className="mt-8 text-xs" style={{ color: "var(--muted)" }}>
        Uploads run against the local TRACE backend (set NEXT_PUBLIC_TRACE_API to point elsewhere). Original records
        never leave your machine in this demo.
      </p>
    </div>
  );
}
