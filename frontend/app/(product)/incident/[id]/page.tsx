import Link from "next/link";
import { notFound } from "next/navigation";
import { dataset, displayDetector, displayId, fmtTime, getMode, getRun, modeName, prettyId, signalWeight, TrajectoryRecord } from "@/lib/data";
import { CauseExplorer, ExplorerCause, MiniEvent } from "@/components/cause-explorer";

export const dynamicParams = false;

export function generateStaticParams() {
  return dataset.runs.map((r) => ({ id: r.incident.incident_id }));
}

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return { title: `${id} · TRACE` };
}

const SOURCE_LABEL: Record<string, string> = {
  picker: "Picker",
  agv_fleet: "AGV Fleet",
  palletizer: "Palletizer",
  wms: "WMS",
  network: "Network",
  camera: "Camera",
  maintenance: "Maint.",
};
const SOURCE_ORDER = ["picker", "agv_fleet", "palletizer", "wms", "network", "camera", "maintenance"];

function recordSummary(rec: TrajectoryRecord): string {
  switch (rec.kind) {
    case "run_start":
      return `Run started (investigator: ${rec.investigator ?? "n/a"}${rec.judge ? `, judge: ${rec.judge}` : ""})`;
    case "briefing":
      return "Briefing built by code from the incident window";
    case "model_turn": {
      const calls = (rec.tool_calls as { name: string }[] | undefined) ?? [];
      return calls.length ? `Investigator called: ${calls.map((c) => c.name).join(", ")}` : "Investigator replied";
    }
    case "tool_result":
      return `Tool result: ${rec.tool}`;
    case "findings_submitted":
      return `Findings submitted after ${rec.tool_calls_used} tool call${rec.tool_calls_used === 1 ? "" : "s"}`;
    case "verified":
      return "Verifier checked every claim";
    case "judge":
      return rec.verdict ? "Judge reviewed the findings" : "Judge skipped (no judge model in this run)";
    case "report":
      return "Deterministic scorer produced the final ranking";
    case "ask_user":
      return `Agent asked the operator: ${rec.question}`;
    case "ask_user_answered":
      return "Operator answer received";
    default:
      return rec.kind.replace(/_/g, " ");
  }
}

export default async function IncidentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const run = getRun(id);
  if (!run) notFound();
  const { incident, report, trajectory } = run;
  const top = report.ranking[0];
  const topHyp = report.findings.hypotheses.find((h) => h.id === top?.id);

  const t0 = new Date(incident.window_start).getTime();
  const t1 = new Date(incident.window_end).getTime();
  const span = Math.max(t1 - t0, 1);
  const events: MiniEvent[] = run.timeline.map((e) => ({
    id: e.event_id,
    x: Math.max(1, Math.min(99, ((new Date(e.ts).getTime() - t0) / span) * 100)),
    source: SOURCE_LABEL[e.source] ?? e.source,
    title: `${e.event_type} · ${e.entity_id}`,
    time: new Date(e.ts).toISOString().slice(11, 19),
  }));
  const lanes = SOURCE_ORDER.filter((s) => run.timeline.some((e) => e.source === s)).map((s) => SOURCE_LABEL[s]);

  const causes: ExplorerCause[] = report.ranking.map((r) => {
    const hyp = report.findings.hypotheses.find((h) => h.id === r.id);
    return {
      id: r.id,
      name: modeName(r.id),
      score: r.score,
      label: r.label,
      evidence: (hyp?.evidence ?? []).map((e) => {
        const weight = signalWeight(r.id, e.signal_id);
        const mode = getMode(r.id);
        const sig = [...(mode?.support ?? []), ...(mode?.refute ?? [])].find((s) => s.id === e.signal_id);
        return {
          title: e.claim,
          detail: sig?.desc ?? "",
          source: `${e.signal_id} · ${e.event_ids.length} cited events · ${e.direction}`,
          strength: ((weight ?? "moderate").charAt(0).toUpperCase() + (weight ?? "moderate").slice(1)) as
            | "Strong"
            | "Moderate"
            | "Weak",
          eventIds: e.event_ids,
          narrative: hyp?.explanation ?? "",
          direction: e.direction,
        };
      }),
    };
  });

  return (
    <>
      <Link className="back" href="/dashboard">
        {"←"} Back to Dashboard
      </Link>
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            Root cause analysis <span>/</span> Incident report
          </div>
          <h1>Root cause analysis</h1>
          <p>
            {displayId(incident.incident_id)} {"·"} {incident.symptom.replace(/_/g, " ")} {"·"} entity{" "}
            {incident.primary_entity} {"·"} {fmtTime(incident.window_start)} {"→"}{" "}
            {fmtTime(incident.window_end)}
          </p>
        </div>
        <span className="page-tag">
          <span /> Episode {run.episode}
        </span>
      </div>

      <div className="rc">
        {top && (
          <section className="panel rc-top">
            <div className="eyebrow">
              Top root cause {"·"} {displayId(incident.incident_id)}
              {incident.detector_hits.length > 0 && ` · opened by: ${displayDetector(incident.detector_hits)}`}
            </div>
            <div className="rc-top-row">
              <div>
                <h2>{modeName(top.id)}</h2>
                <p>{report.findings.operator_summary || topHyp?.explanation || getMode(top.id)?.description}</p>
              </div>
              <div className="rc-big">
                <strong>{top.score.toFixed(1)}</strong>
                <small>evidence score {"·"} {top.label}</small>
              </div>
            </div>
            <div className="rc-note">
              The evidence score sums the weights of verified evidence (strong 3, moderate 2, weak 1; 4+ reads
              Strong). It is computed by code, never by the model.
              {report.close_call && " Close call: the runner-up is within the review margin."}
              {top.id === run.truth_cause && " Demo validation: this diagnosis matches the fault injected into the sample episode."}
            </div>
          </section>
        )}

        <CauseExplorer
          causes={causes}
          events={events}
          lanes={lanes}
          windowLabels={[
            new Date(incident.window_start).toISOString().slice(11, 19) + " UTC",
            new Date(incident.window_end).toISOString().slice(11, 19) + " UTC",
          ]}
        />

        {report.findings.recommended_actions.length > 0 && (
          <section className="panel rc-nba">
            <div className="section-heading">
              <div>
                <h2>Next best action</h2>
                <p className="muted">
                  Playbook actions matched to {top ? modeName(top.id).toLowerCase() : "the diagnosis"}; free-text
                  suggestions are never used.
                </p>
              </div>
            </div>
            {report.findings.recommended_actions.map((a) => (
              <div className="rc-out" key={a.playbook_id}>
                <div className="rc-out-head">
                  <span>Prescription {"·"} {prettyId(a.playbook_id)}</span>
                  <span>
                    library playbook <span className="mono">{a.playbook_id}</span>
                  </span>
                </div>
                <pre className="rc-text">{a.why}</pre>
              </div>
            ))}
          </section>
        )}

        <section className="panel rc-nba">
          <div className="section-heading">
            <div>
              <h2>Verification</h2>
              <p className="muted">
                Deterministic code re-checks every cited event ID and signal against the raw streams; claims whose
                cited events fail re-checking are stripped before scoring, so the ranking rests only on checkable
                evidence.
              </p>
            </div>
            <span className="badge">{report.verifier_log.length === 0 ? "0 claims stripped" : `${report.verifier_log.length} stripped`}</span>
          </div>
          {report.verifier_log.length > 0 && (
            <div className="rc-out">
              <div className="rc-out-head">
                <span>Verifier log</span>
              </div>
              <pre className="rc-text">{report.verifier_log.join("\n")}</pre>
            </div>
          )}
        </section>

        {report.judge && (
          <section className="panel rc-nba">
            <div className="section-heading">
              <div>
                <h2>Judge review</h2>
                <p className="muted">A second model from a different family reviews the findings.</p>
              </div>
            </div>
            <div className="rc-chips" style={{ marginTop: 14 }}>
              {Object.entries(report.judge.verdicts).map(([mode, v]) => (
                <span key={mode}>
                  {modeName(mode)}: {v.replace(/_/g, " ")}
                </span>
              ))}
            </div>
            {report.judge.reason && (
              <p className="muted" style={{ marginTop: 10 }}>
                {report.judge.reason}
              </p>
            )}
          </section>
        )}

        <section className="panel rc-nba">
          <div className="section-heading">
            <div>
              <h2>Investigation trace</h2>
              <p className="muted">Every pipeline run logs a trajectory. Expand a step for the raw record.</p>
            </div>
            <span className="badge">{trajectory.length} steps</span>
          </div>
          <div style={{ marginTop: 10 }}>
            {trajectory.map((rec, i) => (
              <details key={i} style={{ borderTop: i > 0 ? "1px solid var(--border)" : "none", padding: "8px 0" }}>
                <summary style={{ display: "flex", alignItems: "baseline", gap: 12, fontSize: 12 }}>
                  <span className="chev" />
                  <span className="rank-number mono">{String(i).padStart(2, "0")}</span>
                  <span>{recordSummary(rec)}</span>
                </summary>
                <pre style={{ marginTop: 8, maxHeight: 320 }}>{JSON.stringify(rec, null, 2)}</pre>
              </details>
            ))}
          </div>
        </section>
      </div>
    </>
  );
}
