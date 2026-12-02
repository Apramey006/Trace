import { dataset } from "@/lib/data";
import { UploadClient } from "@/components/upload-client";

export const metadata = { title: "Upload logs · TRACE" };

export default function UploadPage() {
  const modeNames = Object.fromEntries(dataset.library.map((m) => [m.id, m.name]));
  return (
    <>
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            Root cause analysis <span>/</span> 01 {"·"} Ingest
          </div>
          <h1>Upload logs</h1>
          <p>Start with your logs. Find the story behind a stoppage.</p>
        </div>
        <span className="page-tag">
          <span /> No live connections
        </span>
      </div>

      <div className="steps">
        <div className="current">
          <span>1</span> Upload logs
        </div>
        <div className="step-line" />
        <div>
          <span>2</span> Standardize & align
        </div>
        <div className="step-line" />
        <div>
          <span>3</span> Investigate
        </div>
      </div>

      <UploadClient knownIds={dataset.runs.map((r) => r.incident.incident_id)} modeNames={modeNames} />

      <section className="how-it-works">
        <div className="eyebrow">What happens next</div>
        <div className="how-grid">
          {[
            ["01", "Standardize", "Different log formats become one consistent event structure with stable event IDs."],
            ["02", "Align", "Streams land on one reference clock; raw records stay untouched."],
            ["03", "Explain", "The agent investigates with tools, and every claim is checked against the raw streams."],
          ].map(([n, t, p]) => (
            <div key={n}>
              <span>{n}</span>
              <div>
                <h3>{t}</h3>
                <p>{p}</p>
              </div>
            </div>
          ))}
        </div>
      </section>
    </>
  );
}
