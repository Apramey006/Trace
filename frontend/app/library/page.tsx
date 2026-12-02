import { dataset } from "@/lib/data";
import { Pill, SectionTitle } from "@/components/ui";

export const metadata = { title: "Failure-mode library · TRACE" };

export default function LibraryPage() {
  return (
    <div>
      <h1 className="text-2xl font-semibold tracking-tight">Failure-mode library</h1>
      <p className="mt-2 max-w-2xl text-sm leading-relaxed" style={{ color: "var(--ink-2)" }}>
        The agent only ranks causes from this library, and every piece of evidence must match one of a mode&apos;s
        declared signals. New failure modes are YAML entries, not prompt edits.
      </p>
      <SectionTitle>{dataset.library.length} modes</SectionTitle>
      <div className="grid gap-4 md:grid-cols-2">
        {dataset.library.map((m) => (
          <div key={m.id} className="card px-5 py-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-semibold">{m.name}</h2>
              <code className="mono text-xs" style={{ color: "var(--muted)" }}>
                {m.id}
              </code>
            </div>
            <p className="mt-2 text-sm leading-relaxed" style={{ color: "var(--ink-2)" }}>
              {m.description}
            </p>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {m.symptoms.map((s) => (
                <Pill key={s}>{s.replace(/_/g, " ")}</Pill>
              ))}
            </div>
            <div className="mt-3 text-xs" style={{ color: "var(--muted)" }}>
              {m.support.length} supporting signals, {m.refute.length} refuting. Playbooks:{" "}
              {m.playbooks.join(", ")}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
