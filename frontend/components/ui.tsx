import { ReactNode } from "react";

/* Confidence label badge: icon + label always together, never color alone. */
export function ConfidenceBadge({ label }: { label: "Strong" | "Moderate" | "Weak" }) {
  const styles: Record<string, { color: string; icon: string }> = {
    Strong: { color: "var(--good-text)", icon: "●" },
    Moderate: { color: "var(--ink-2)", icon: "◑" },
    Weak: { color: "var(--muted)", icon: "○" },
  };
  const s = styles[label];
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold"
      style={{ color: s.color, border: "1px solid var(--border)", background: "var(--surface)" }}
    >
      <span aria-hidden>{s.icon}</span>
      {label}
    </span>
  );
}

/* Single-value score meter: sequential accent fill on a hairline track. */
export function ScoreBar({ score, max }: { score: number; max: number }) {
  const pct = max > 0 ? Math.max(0, Math.min(100, (score / max) * 100)) : 0;
  return (
    <div className="h-2 w-full rounded-full" style={{ background: "var(--grid)" }}>
      <div
        className="h-2 rounded-full"
        style={{ width: `${pct}%`, background: "var(--accent-fill)", minWidth: score > 0 ? 8 : 0 }}
      />
    </div>
  );
}

export function Pill({ children, tone = "default" }: { children: ReactNode; tone?: "default" | "accent" | "good" | "critical" }) {
  const color =
    tone === "accent" ? "var(--accent)" : tone === "good" ? "var(--good-text)" : tone === "critical" ? "var(--critical)" : "var(--ink-2)";
  return (
    <span
      className="inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium"
      style={{ color, border: "1px solid var(--border)", background: "var(--surface)" }}
    >
      {children}
    </span>
  );
}

export function StatTile({ value, label, note }: { value: string; label: string; note?: string }) {
  return (
    <div className="card px-5 py-4">
      <div className="text-3xl font-semibold tracking-tight">{value}</div>
      <div className="mt-1 text-sm" style={{ color: "var(--ink-2)" }}>
        {label}
      </div>
      {note && (
        <div className="mt-0.5 text-xs" style={{ color: "var(--muted)" }}>
          {note}
        </div>
      )}
    </div>
  );
}

/* Solid terracotta signal-weight chip, as in the mockup's evidence screen. */
export function WeightChip({ weight }: { weight: string }) {
  return (
    <span
      className="inline-flex items-center rounded px-2 py-0.5 text-[11px] font-semibold capitalize"
      style={{ background: "var(--accent)", color: "#ffffff" }}
    >
      {weight}
    </span>
  );
}

export function SectionTitle({ children }: { children: ReactNode }) {
  return (
    <h2 className="mb-3 mt-10 text-sm font-semibold uppercase tracking-wider" style={{ color: "var(--muted)" }}>
      {children}
    </h2>
  );
}

export function EventIdChips({ ids, limit = 6 }: { ids: string[]; limit?: number }) {
  const shown = ids.slice(0, limit);
  const rest = ids.length - shown.length;
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      {shown.map((id) => (
        <code
          key={id}
          className="mono rounded px-1.5 py-0.5 text-[11px]"
          style={{ background: "var(--page)", border: "1px solid var(--border)", color: "var(--ink-2)" }}
        >
          {id}
        </code>
      ))}
      {rest > 0 && (
        <span className="text-[11px]" style={{ color: "var(--muted)" }}>
          +{rest} more
        </span>
      )}
    </span>
  );
}
