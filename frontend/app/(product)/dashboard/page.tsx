import Link from "next/link";
import { dataset, displayId, modeName } from "@/lib/data";

export const metadata = { title: "Root cause dashboard · TRACE" };

function durationS(start: string, end: string): number {
  return Math.round((new Date(end).getTime() - new Date(start).getTime()) / 1000);
}

export default function Dashboard() {
  const runs = dataset.runs;
  const citations = runs.reduce(
    (n, r) => n + r.report.findings.hypotheses.reduce((m, h) => m + h.evidence.reduce((k, e) => k + e.event_ids.length, 0), 0),
    0
  );
  const correct = runs.filter((r) => r.report.ranking[0]?.id === r.truth_cause).length;
  const strips = runs.reduce((n, r) => n + r.report.verifier_log.length, 0);

  const causeIds = [...new Set(runs.map((r) => r.report.ranking[0]?.id).filter(Boolean))] as string[];
  const byCause = causeIds
    .map((id) => {
      const matches = runs.filter((r) => r.report.ranking[0]?.id === id);
      return { id, count: matches.length, best: Math.max(...matches.map((r) => r.report.ranking[0].score)) };
    })
    .sort((a, b) => b.count - a.count);
  const maxCount = Math.max(...byCause.map((c) => c.count), 1);

  return (
    <>
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            Root cause analysis <span>/</span> Dashboard
          </div>
          <h1>Root cause dashboard</h1>
          <p>See what is slowing the line down, and where to investigate next.</p>
        </div>
        <span className="page-tag">
          <span /> Investigated episodes only
        </span>
      </div>

      <div className="metrics">
        {[
          ["Incidents investigated", String(runs.length), "Across the sample warehouse episodes"],
          ["Verified event citations", String(citations), "Every cited log record re-checked by code"],
          ["Claims stripped by the verifier", String(strips), "Claims whose cited events fail re-checking are removed before scoring"],
        ].map(([label, value, sub]) => (
          <section className="panel metric" key={label}>
            <div>{label}</div>
            <strong>{value}</strong>
            <small>{sub}</small>
          </section>
        ))}
      </div>

      <section className="panel causes">
        <div className="section-heading">
          <div>
            <h2>Recurring causes</h2>
            <p className="muted">Diagnosed causes across the investigated incidents.</p>
          </div>
        </div>
        <div className="cause-columns">
          <span>Likely cause</span>
          <span>Best evidence score</span>
          <span>Incidents</span>
          <span>Score</span>
        </div>
        {[...byCause]
          .sort((a, b) => b.best - a.best)
          .map((c, n) => (
            <div className="cause-row" key={c.id}>
              <span>
                <span className="rank-number">{n + 1}</span>
                {modeName(c.id)}
              </span>
              <span className="bar-track">
                <span style={{ width: `${Math.min(100, (c.best / 6) * 100)}%` }} />
              </span>
              <span>{c.count}</span>
              <b>{c.best.toFixed(1)}</b>
            </div>
          ))}
        <div className="panel-foot">
          The evidence score sums the weights of verified evidence (strong 3, moderate 2, weak 1); 4+ reads Strong,
          2+ Moderate. It is computed by code, never by the model.
        </div>
      </section>

      <section className="panel">
        <div className="section-heading padded">
          <h2>
            Incidents <span className="count">{runs.length}</span>
          </h2>
          <span className="muted">Sample warehouse episodes</span>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Incident / window</th>
                <th>Affected entity</th>
                <th>Duration</th>
                <th>Likely cause</th>
                <th>Evidence strength</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => {
                const top = r.report.ranking[0];
                return (
                  <tr key={r.incident.incident_id}>
                    <td>
                      <b>{displayId(r.incident.incident_id)}</b>
                      <small>
                        {new Date(r.incident.window_start).toISOString().slice(11, 19)} UTC {"·"} episode{" "}
                        {r.episode}
                      </small>
                    </td>
                    <td>
                      {r.incident.primary_entity}
                      <small>{r.incident.symptom.replace(/_/g, " ")}</small>
                    </td>
                    <td>{durationS(r.incident.window_start, r.incident.window_end)} s</td>
                    <td>{top ? modeName(top.id) : "none"}</td>
                    <td>
                      <span className="badge">{top?.label ?? "n/a"}</span>
                    </td>
                    <td>
                      <Link className="text-button" href={`/incident/${r.incident.incident_id}`}>
                        View Incident {"↗"}
                      </Link>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel" style={{ marginTop: 23, padding: "18px 23px" }}>
        <div className="eyebrow">About this demo and how it was validated</div>
        <p className="muted" style={{ marginTop: 8 }}>
          The incidents above come from simulated warehouse episodes with known injected faults, so the results can be
          checked: the diagnosed top cause matched the injected fault in {correct} of {runs.length} incidents.
          {dataset.investigator === "scripted-demo"
            ? " These sample runs use a scripted investigator so the demo is free and deterministic; every tool call, verification and score is the real pipeline."
            : ` These sample reports are real recorded investigations by a live AI model (${dataset.investigator}); every tool call, verification and score comes from the actual pipeline run.`}{" "}
          Run your own investigation on the Upload Logs page.
        </p>
      </section>
    </>
  );
}
