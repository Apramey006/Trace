import Link from "next/link";
import { notFound } from "next/navigation";
import { dataset, fmtTime, getMode, getRun, modeName, signalWeight, TrajectoryRecord } from "@/lib/data";
import { ConfidenceBadge, EventIdChips, Pill, ScoreBar, SectionTitle } from "@/components/ui";

export const dynamicParams = false;

export function generateStaticParams() {
  return dataset.runs.map((r) => ({ id: r.incident.incident_id }));
}

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return { title: `${id} · TRACE` };
}

const STATUS_LABEL: Record<string, string> = {
  supported: "Supported",
  refuted: "Refuted",
  untested: "Not tested",
  inconclusive: "Inconclusive",
};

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
  const maxScore = Math.max(3, ...report.ranking.map((r) => r.score));
  const topMode = report.ranking[0] ? getMode(report.ranking[0].id) : undefined;

  return (
    <div>
      <Link href="/" className="text-sm" style={{ color: "var(--accent)" }}>
        {"←"} All incidents
      </Link>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <h1 className="mono text-xl font-semibold">{incident.incident_id}</h1>
        <Pill tone="accent">{incident.symptom.replace(/_/g, " ")}</Pill>
        <Pill>episode: {run.episode}</Pill>
        {report.close_call && <Pill tone="critical">close call</Pill>}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-sm" style={{ color: "var(--ink-2)" }}>
        <span>entity {incident.primary_entity}</span>
        {incident.zone && <span>zone {incident.zone}</span>}
        <span>
          {fmtTime(incident.window_start)} {"→"} {fmtTime(incident.window_end)}
        </span>
        {incident.detector_hits.length > 0 && <span>detector: {incident.detector_hits.join(", ")}</span>}
      </div>

      {report.findings.operator_summary && (
        <div className="card mt-6 px-5 py-4" style={{ borderLeft: "3px solid var(--accent-fill)" }}>
          <div className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--muted)" }}>
            Operator summary
          </div>
          <p className="mt-1 text-sm leading-relaxed">{report.findings.operator_summary}</p>
        </div>
      )}

      <SectionTitle>Ranked causes</SectionTitle>
      <div className="card divide-y px-5" style={{ borderColor: "var(--border)" }}>
        {report.ranking.map((r, i) => (
          <div key={r.id} className="flex items-center gap-4 py-3" style={{ borderColor: "var(--grid)" }}>
            <span className="w-5 text-sm" style={{ color: "var(--muted)" }}>
              {i + 1}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm font-semibold">{modeName(r.id)}</span>
                <code className="mono text-xs" style={{ color: "var(--muted)" }}>
                  {r.id}
                </code>
                {r.id === run.truth_cause && <Pill tone="good">{"✓"} matches ground truth</Pill>}
              </div>
              <div className="mt-2 max-w-sm">
                <ScoreBar score={r.score} max={maxScore} />
              </div>
            </div>
            <div className="text-right">
              <div className="text-sm font-semibold tabular-nums">{r.score.toFixed(1)}</div>
              <ConfidenceBadge label={r.label} />
            </div>
          </div>
        ))}
      </div>
      {topMode && (
        <p className="mt-3 max-w-2xl text-sm leading-relaxed" style={{ color: "var(--ink-2)" }}>
          {topMode.description}
        </p>
      )}

      <SectionTitle>Evidence</SectionTitle>
      <div className="flex flex-col gap-4">
        {report.findings.hypotheses.map((h) => (
          <div key={h.id} className="card px-5 py-4">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold">{modeName(h.id)}</span>
              <Pill tone={h.status === "supported" ? "good" : h.status === "refuted" ? "critical" : "default"}>
                {STATUS_LABEL[h.status] ?? h.status}
              </Pill>
            </div>
            {h.explanation && (
              <p className="mt-2 text-sm leading-relaxed" style={{ color: "var(--ink-2)" }}>
                {h.explanation}
              </p>
            )}
            {h.evidence.map((e, j) => (
              <div
                key={j}
                className="mt-3 rounded-lg px-4 py-3"
                style={{ background: "var(--page)", border: "1px solid var(--border)" }}
              >
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span
                    className="font-semibold"
                    style={{ color: e.direction === "supports" ? "var(--good-text)" : "var(--critical)" }}
                  >
                    {e.direction === "supports" ? "+ supports" : "− refutes"}
                  </span>
                  <code className="mono" style={{ color: "var(--muted)" }}>
                    {e.signal_id}
                  </code>
                  {signalWeight(h.id, e.signal_id) && <Pill>{signalWeight(h.id, e.signal_id)} signal</Pill>}
                </div>
                <p className="mt-1.5 text-sm">{e.claim}</p>
                <div className="mt-2">
                  <EventIdChips ids={e.event_ids} />
                </div>
              </div>
            ))}
          </div>
        ))}
      </div>

      {report.findings.recommended_actions.length > 0 && (
        <>
          <SectionTitle>Recommended actions</SectionTitle>
          <div className="flex flex-col gap-3">
            {report.findings.recommended_actions.map((a) => (
              <div key={a.playbook_id} className="card px-5 py-3">
                <code className="mono text-sm font-semibold" style={{ color: "var(--accent)" }}>
                  {a.playbook_id}
                </code>
                <p className="mt-1 text-sm" style={{ color: "var(--ink-2)" }}>
                  {a.why}
                </p>
              </div>
            ))}
          </div>
        </>
      )}

      <SectionTitle>Verification</SectionTitle>
      <div className="card px-5 py-4">
        {report.verifier_log.length === 0 ? (
          <p className="text-sm" style={{ color: "var(--good-text)" }}>
            {"✓"} Every cited event ID was checked against the store: nothing stripped.
          </p>
        ) : (
          <ul className="list-disc pl-5 text-sm" style={{ color: "var(--critical)" }}>
            {report.verifier_log.map((l, i) => (
              <li key={i}>{l}</li>
            ))}
          </ul>
        )}
        <p className="mt-2 text-xs" style={{ color: "var(--muted)" }}>
          The verifier re-queries every claim&apos;s event IDs and signal against the raw streams. Claims that fail are
          stripped before scoring, so the ranking only ever rests on checkable evidence.
        </p>
      </div>

      {report.judge && (
        <>
          <SectionTitle>Judge review</SectionTitle>
          <div className="card px-5 py-4">
            <div className="flex flex-wrap gap-2">
              {Object.entries(report.judge.verdicts).map(([mode, v]) => (
                <Pill key={mode} tone={v === "well_supported" ? "good" : v === "unsupported" ? "critical" : "default"}>
                  {modeName(mode)}: {v.replace(/_/g, " ")}
                </Pill>
              ))}
            </div>
            {report.judge.reason && (
              <p className="mt-2 text-sm" style={{ color: "var(--ink-2)" }}>
                {report.judge.reason}
              </p>
            )}
          </div>
        </>
      )}

      <SectionTitle>Investigation trace</SectionTitle>
      <div className="card px-5 py-2">
        {trajectory.map((rec, i) => (
          <details key={i} className="py-2" style={{ borderBottom: i < trajectory.length - 1 ? "1px solid var(--grid)" : "none" }}>
            <summary className="flex items-baseline gap-3 text-sm">
              <span className="chev" />
              <span className="mono text-xs tabular-nums" style={{ color: "var(--muted)" }}>
                {String(i).padStart(2, "0")}
              </span>
              <span>{recordSummary(rec)}</span>
            </summary>
            <pre
              className="mono mt-2 max-h-80 overflow-auto rounded-lg p-3 text-xs leading-relaxed"
              style={{ background: "var(--page)", border: "1px solid var(--border)", color: "var(--ink-2)" }}
            >
              {JSON.stringify(rec, null, 2)}
            </pre>
          </details>
        ))}
      </div>
    </div>
  );
}
