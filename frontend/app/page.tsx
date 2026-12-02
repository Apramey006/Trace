import Link from "next/link";
import { dataset, fmtWindow, modeName } from "@/lib/data";
import { ConfidenceBadge, Pill, SectionTitle, StatTile } from "@/components/ui";

export default function Dashboard() {
  const runs = dataset.runs;
  const citations = runs.reduce(
    (n, r) => n + r.report.findings.hypotheses.reduce((m, h) => m + h.evidence.reduce((k, e) => k + e.event_ids.length, 0), 0),
    0
  );
  const strips = runs.reduce((n, r) => n + r.report.verifier_log.length, 0);
  const correct = runs.filter((r) => r.report.ranking[0]?.id === r.truth_cause).length;

  return (
    <div>
      <div className="mb-10">
        <h1 className="text-2xl font-semibold tracking-tight">Incident investigations</h1>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed" style={{ color: "var(--ink-2)" }}>
          Each incident below was investigated by the TRACE agent against the raw episode streams. Every claim cites
          event IDs, a deterministic verifier checks each citation, and the score comes from code, never from the
          model.
        </p>
      </div>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatTile value={String(runs.length)} label="Incidents investigated" />
        <StatTile value={`${correct}/${runs.length}`} label="Top cause matches ground truth" />
        <StatTile value={String(citations)} label="Event citations" note="all verifier-checked" />
        <StatTile value={String(strips)} label="Claims stripped by verifier" />
      </div>

      <SectionTitle>Incidents</SectionTitle>
      <div className="flex flex-col gap-4">
        {runs.map((r) => {
          const top = r.report.ranking[0];
          return (
            <Link
              key={r.incident.incident_id}
              href={`/incident/${r.incident.incident_id}`}
              className="card block px-5 py-4 transition-transform hover:-translate-y-0.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <span className="mono text-sm font-semibold">{r.incident.incident_id}</span>
                  <Pill tone="accent">{r.incident.symptom.replace(/_/g, " ")}</Pill>
                  <Pill>episode: {r.episode}</Pill>
                </div>
                {top && <ConfidenceBadge label={top.label} />}
              </div>
              <div className="mt-3 flex flex-wrap items-center justify-between gap-x-6 gap-y-1 text-sm" style={{ color: "var(--ink-2)" }}>
                <span className="flex flex-wrap gap-x-6 gap-y-1">
                  <span>
                    Root cause: <strong style={{ color: "var(--ink)" }}>{top ? modeName(top.id) : "none"}</strong>
                  </span>
                  <span>entity {r.incident.primary_entity}</span>
                  <span>{fmtWindow(r.incident.window_start, r.incident.window_end)}</span>
                </span>
                <span className="text-sm font-semibold" style={{ color: "var(--accent)" }}>
                  View root cause {"→"}
                </span>
              </div>
            </Link>
          );
        })}
      </div>

      <div className="mt-12 text-xs" style={{ color: "var(--muted)" }}>
        Investigator: <code className="mono">{dataset.investigator}</code>
        {dataset.judge && (
          <>
            {" · "}judge: <code className="mono">{dataset.judge}</code>
          </>
        )}
        {" · "}generated {new Date(dataset.generated_at).toUTCString()}
      </div>
    </div>
  );
}
