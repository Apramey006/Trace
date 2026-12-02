import Link from "next/link";
import { notFound } from "next/navigation";
import { dataset, fmtTime, getMode, getRun, modeName, signalWeight, TrajectoryRecord } from "@/lib/data";
import { Timeline } from "@/components/timeline";
import { ConfidenceBadge, EventIdChips, Pill, SectionTitle, WeightChip } from "@/components/ui";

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
  const top = report.ranking[0];
  const topMode = top ? getMode(top.id) : undefined;
  let evidenceNo = 0;

  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <Link href="/" className="text-sm" style={{ color: "var(--accent)" }}>
          {"←"} All incidents
        </Link>
        <span className="text-[11px] font-semibold uppercase tracking-[0.15em]" style={{ color: "var(--muted)" }}>
          Root cause analysis {"·"} Investigate
        </span>
      </div>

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

      {top && (
        <div className="card mt-6 px-6 py-5" style={{ borderLeft: "3px solid var(--accent-fill)" }}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0 flex-1">
              <div className="text-[11px] font-semibold uppercase tracking-[0.15em]" style={{ color: "var(--muted)" }}>
                Top root cause {"·"} {incident.incident_id}
              </div>
              <div className="mt-1.5 flex flex-wrap items-center gap-2">
                <h2 className="text-2xl font-semibold tracking-tight">{modeName(top.id)}</h2>
                {top.id === run.truth_cause && <Pill tone="good">{"✓"} matches ground truth</Pill>}
              </div>
              {report.findings.operator_summary && (
                <p className="mt-2 max-w-2xl text-sm leading-relaxed" style={{ color: "var(--ink-2)" }}>
                  {report.findings.operator_summary}
                </p>
              )}
              {topMode && (
                <p className="mt-2 max-w-2xl text-xs leading-relaxed" style={{ color: "var(--muted)" }}>
                  {topMode.description}
                </p>
              )}
            </div>
            <div className="text-right">
              <div className="text-4xl font-semibold tabular-nums" style={{ color: "var(--accent)" }}>
                {top.score.toFixed(1)}
              </div>
              <div className="mt-0.5 text-[11px] font-semibold uppercase tracking-[0.15em]" style={{ color: "var(--muted)" }}>
                evidence score
              </div>
              <div className="mt-2">
                <ConfidenceBadge label={top.label} />
              </div>
            </div>
          </div>
        </div>
      )}

      <SectionTitle>Ranked root causes</SectionTitle>
      <div className="card px-6 py-2">
        {report.ranking.map((r, i) => (
          <div
            key={r.id}
            className="grid items-center gap-4 py-3"
            style={{
              gridTemplateColumns: "1.25rem minmax(11rem, 16rem) 1fr 3.5rem",
              borderTop: i > 0 ? "1px solid var(--grid)" : "none",
            }}
          >
            <span className="text-xs tabular-nums" style={{ color: "var(--muted)" }}>
              {i + 1}
            </span>
            <div className="min-w-0">
              <div className="truncate text-sm font-semibold">{modeName(r.id)}</div>
              <code className="mono text-[11px]" style={{ color: "var(--muted)" }}>
                {r.id}
              </code>
            </div>
            <div className="h-1.5 rounded-full" style={{ background: "var(--grid)" }}>
              <div
                className="h-1.5 rounded-full"
                style={{
                  width: `${(r.score / maxScore) * 100}%`,
                  background: "var(--accent-fill)",
                  minWidth: r.score > 0 ? 6 : 0,
                }}
              />
            </div>
            <div className="text-right">
              <span className="text-sm font-semibold tabular-nums">{r.score.toFixed(1)}</span>
              <div className="text-[10px] uppercase tracking-wider" style={{ color: "var(--muted)" }}>
                {r.label}
              </div>
            </div>
          </div>
        ))}
      </div>

      <SectionTitle>Shared event timeline</SectionTitle>
      <Timeline events={run.timeline} windowStart={incident.window_start} windowEnd={incident.window_end} />

      <SectionTitle>Evidence</SectionTitle>
      <div className="flex flex-col gap-4">
        {report.findings.hypotheses.map((h) => (
          <div key={h.id} className="card px-6 py-4">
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
            {h.evidence.map((e, j) => {
              evidenceNo += 1;
              const weight = signalWeight(h.id, e.signal_id);
              return (
                <div
                  key={j}
                  className="mt-3 flex gap-4 rounded-lg px-4 py-3"
                  style={{
                    background: "var(--page)",
                    border: "1px solid var(--border)",
                    borderLeft: `3px solid ${e.direction === "supports" ? "var(--accent-fill)" : "var(--critical)"}`,
                  }}
                >
                  <span className="mono pt-0.5 text-xs tabular-nums" style={{ color: "var(--muted)" }}>
                    {String(evidenceNo).padStart(2, "0")}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-medium">{e.claim}</p>
                      {weight && <WeightChip weight={weight} />}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
                      <span
                        className="font-semibold"
                        style={{ color: e.direction === "supports" ? "var(--good-text)" : "var(--critical)" }}
                      >
                        {e.direction === "supports" ? "+ supports" : "− refutes"}
                      </span>
                      <code className="mono" style={{ color: "var(--muted)" }}>
                        {e.signal_id}
                      </code>
                    </div>
                    <div className="mt-2">
                      <EventIdChips ids={e.event_ids} />
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        ))}
      </div>

      {report.findings.recommended_actions.length > 0 && (
        <>
          <SectionTitle>Next best action</SectionTitle>
          {report.findings.recommended_actions.map((a) => (
            <div key={a.playbook_id} className="card mb-3 flex flex-wrap items-center justify-between gap-4 px-6 py-4">
              <p className="min-w-0 flex-1 text-sm" style={{ color: "var(--ink-2)" }}>
                {a.why}
              </p>
              <span
                className="mono inline-flex items-center rounded-lg px-4 py-2 text-sm font-semibold"
                style={{ background: "var(--accent)", color: "#ffffff" }}
              >
                {a.playbook_id}
              </span>
            </div>
          ))}
          <p className="text-xs" style={{ color: "var(--muted)" }}>
            Actions come from library playbooks, so the agent cannot invent a procedure.
          </p>
        </>
      )}

      <SectionTitle>Verification</SectionTitle>
      <div className="card px-6 py-4">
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
          <div className="card px-6 py-4">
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
      <div className="card px-6 py-2">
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
