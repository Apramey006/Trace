import { dataset } from "@/lib/data";

export const metadata = { title: "Failure library · TRACE" };

export default function LibraryPage() {
  return (
    <>
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            Root cause analysis <span>/</span> Failure library
          </div>
          <h1>Failure-mode library</h1>
          <p>
            The agent only ranks causes from this library, and every piece of evidence must match one of a mode&apos;s
            declared signals (a signal is a specific, checkable pattern in the logs). New failure modes are added as
            library entries, never as prompt edits.
          </p>
        </div>
        <span className="page-tag">
          <span /> {dataset.library.length} modes
        </span>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(340px, 1fr))", gap: 19 }}>
        {dataset.library.map((m) => (
          <section key={m.id} className="panel" style={{ padding: "21px 23px" }}>
            <div className="section-heading">
              <h2>{m.name}</h2>
              <span className="badge mono">{m.id}</span>
            </div>
            <p className="muted" style={{ marginTop: 8 }}>
              {m.description}
            </p>
            <div className="rc-chips" style={{ marginTop: 12 }}>
              {m.symptoms.map((s) => (
                <span key={s}>{s.replace(/_/g, " ")}</span>
              ))}
            </div>
            <div className="panel-foot" style={{ margin: "14px -23px 0" }}>
              {m.support.length} supporting signals, {m.refute.length} refuting. Playbooks: {m.playbooks.join(", ")}
            </div>
          </section>
        ))}
      </div>
    </>
  );
}
