import Link from "next/link";
import { dataset, modeName } from "@/lib/data";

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
            Root cause analysis <span>/</span> 03 {"·"} Understand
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
          ["Top cause matches ground truth", `${correct}/${runs.length}`, "Scored against truth/faults.json"],
          ["Verified event citations", String(citations), `${strips} claims stripped by the verifier`],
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
          <span>Incident frequency</span>
          <span>Incidents</span>
          <span>Top score</span>
        </div>
        {byCause.map((c, n) => (
          <div className="cause-row" key={c.id}>
            <span>
              <span className="rank-number">{n + 1}</span>
              {modeName(c.id)}
            </span>
            <span className="bar-track">
              <span style={{ width: `${(c.count / maxCount) * 100}%` }} />
            </span>
            <span>{c.count}</span>
            <b>{c.best.toFixed(1)}</b>
          </div>
        ))}
        <div className="panel-foot">
          Scores are deterministic evidence scores computed by code from verified evidence. The model never assigns
          probabilities or confidence numbers.
        </div>
      </section>

      <section className="panel">
        <div className="section-heading padded">
          <h2>
            Incidents <span className="count">{runs.length}</span>
          </h2>
          <span className="muted">
            Investigator: <span className="mono">{dataset.investigator}</span>
          </span>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Incident / window</th>
                <th>Affected entity</th>
                <th>Duration</th>
                <th>Likely cause</th>
                <th>Confidence</th>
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
    </>
  );
}
