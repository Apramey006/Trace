import { TimelineEvent } from "@/lib/data";

const SOURCE_ORDER = ["picker", "agv_fleet", "palletizer", "wms", "network", "camera", "maintenance"];
const SOURCE_LABEL: Record<string, string> = {
  picker: "Picker",
  agv_fleet: "AGV Fleet",
  palletizer: "Palletizer",
  wms: "WMS",
  network: "Network",
  camera: "Camera",
  maintenance: "Maint.",
};

function clock(iso: string): string {
  return new Date(iso).toISOString().slice(11, 19);
}

/* Swimlane event timeline, one lane per source system (mockup screen 02).
   Muted dots are window events; terracotta dots are the events the report cites. */
export function Timeline({
  events,
  windowStart,
  windowEnd,
}: {
  events: TimelineEvent[];
  windowStart: string;
  windowEnd: string;
}) {
  const t0 = new Date(windowStart).getTime();
  const t1 = new Date(windowEnd).getTime();
  const span = Math.max(t1 - t0, 1);
  const sources = SOURCE_ORDER.filter((s) => events.some((e) => e.source === s));
  const mid = new Date((t0 + t1) / 2).toISOString();

  return (
    <div className="card px-5 py-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-sm" style={{ color: "var(--ink-2)" }}>
          One aligned view of events across the warehouse systems in the incident window.
        </p>
        <div className="flex items-center gap-4 text-xs" style={{ color: "var(--muted)" }}>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-1.5 w-1.5 rounded-full" style={{ background: "var(--baseline)" }} />
            event
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span
              className="inline-block h-2.5 w-2.5 rounded-full"
              style={{ background: "var(--accent-fill)", border: "1.5px solid var(--surface)" }}
            />
            cited as evidence
          </span>
        </div>
      </div>

      <div className="mt-3">
        {sources.map((s) => (
          <div
            key={s}
            className="flex items-center gap-3 py-1"
            style={{ borderTop: "1px solid var(--grid)" }}
          >
            <span className="w-20 shrink-0 text-[11px] font-medium uppercase tracking-wider" style={{ color: "var(--muted)" }}>
              {SOURCE_LABEL[s] ?? s}
            </span>
            <div className="relative h-6 flex-1">
              {[25, 50, 75].map((p) => (
                <span
                  key={p}
                  className="absolute bottom-0 top-0 w-px"
                  style={{ left: `${p}%`, background: "var(--grid)" }}
                />
              ))}
              {events
                .filter((e) => e.source === s)
                .map((e) => {
                  const pct = Math.max(0, Math.min(100, ((new Date(e.ts).getTime() - t0) / span) * 100));
                  return (
                    <span
                      key={e.event_id}
                      title={`${e.event_type} · ${e.entity_id} · ${clock(e.ts)} UTC · ${e.event_id}`}
                      className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full"
                      style={
                        e.cited
                          ? {
                              left: `${pct}%`,
                              width: 11,
                              height: 11,
                              background: "var(--accent-fill)",
                              border: "2px solid var(--surface)",
                              zIndex: 2,
                            }
                          : { left: `${pct}%`, width: 5, height: 5, background: "var(--baseline)", opacity: 0.85 }
                      }
                    />
                  );
                })}
            </div>
          </div>
        ))}
      </div>

      <div className="mt-2 flex justify-between pl-[92px] text-[11px] tabular-nums" style={{ color: "var(--muted)" }}>
        <span>{clock(windowStart)} UTC</span>
        <span>{clock(mid)}</span>
        <span>{clock(windowEnd)} UTC</span>
      </div>
    </div>
  );
}
