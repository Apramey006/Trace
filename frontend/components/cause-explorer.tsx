"use client";

import { useState } from "react";

export interface ExplorerEvidence {
  title: string;
  detail: string;
  source: string;
  strength: "Strong" | "Moderate" | "Weak";
  eventIds: string[];
  narrative: string;
  direction: "supports" | "refutes";
}

export interface ExplorerCause {
  id: string;
  name: string;
  score: number;
  label: string;
  evidence: ExplorerEvidence[];
}

export interface MiniEvent {
  id: string;
  x: number;
  source: string;
  title: string;
  time: string;
}

/* Ranked causes + evidence grid with the mini timeline, as in the prototype's
   RootCause screen: pick a cause to see its evidence, pick evidence to light up
   the cited events on the timeline. */
export function CauseExplorer({
  causes,
  events,
  lanes,
  windowLabels,
}: {
  causes: ExplorerCause[];
  events: MiniEvent[];
  lanes: string[];
  windowLabels?: [string, string];
}) {
  const [causeIdx, setCauseIdx] = useState(0);
  const [evIdx, setEvIdx] = useState(0);
  const cause = causes[causeIdx];
  const ev = cause.evidence[evIdx] as ExplorerEvidence | undefined;

  // Likelihood ramp: most likely cause in dark red, least likely in yellow.
  const scores = causes.map((c) => c.score);
  const hi = Math.max(...scores);
  const lo = Math.min(...scores);
  const stops: [number, number, number][] = [
    [122, 31, 20], // dark red
    [204, 106, 71], // brand terracotta
    [226, 166, 20], // yellow
  ];
  const rampColor = (score: number) => {
    const p = hi === lo ? 0 : 1 - (score - lo) / (hi - lo); // 0 = most likely
    const seg = p <= 0.5 ? 0 : 1;
    const t = (p - seg * 0.5) / 0.5;
    const [a, b] = [stops[seg], stops[seg + 1]];
    const mix = a.map((v, i) => Math.round(v + (b[i] - v) * t));
    return `rgb(${mix[0]}, ${mix[1]}, ${mix[2]})`;
  };
  const rampWidth = (score: number) =>
    hi === lo ? 100 : Math.max(8, ((score - lo) / (hi - lo)) * 100);

  const lit = new Set(ev?.eventIds ?? []);
  const xs = events.filter((e) => lit.has(e.id)).map((e) => e.x);
  const span = xs.length > 1 ? [Math.min(...xs), Math.max(...xs)] : null;

  return (
    <>
      <section className="panel rc-rank">
        <div className="section-heading padded">
          <div>
            <h2>Ranked root causes</h2>
            <p className="muted">Select a cause to review its evidence. Scores come from the deterministic scorer.</p>
          </div>
        </div>
        {causes.map((c, i) => (
          <button
            key={c.id}
            className={"rc-rank-row" + (i === causeIdx ? " on" : "")}
            onClick={() => {
              setCauseIdx(i);
              setEvIdx(0);
            }}
            aria-pressed={i === causeIdx}
          >
            <span className="rank-number">{i + 1}</span>
            <span className="rc-name">{c.name}</span>
            <span className="bar-track">
              <span style={{ width: `${rampWidth(c.score)}%`, background: rampColor(c.score) }} />
            </span>
            <b>{c.score.toFixed(1)}</b>
          </button>
        ))}
      </section>

      <section className="panel rc-evidence">
        <div className="section-heading padded">
          <div>
            <h2>
              Evidence <span className="count">{cause.evidence.length}</span>
            </h2>
            <p className="muted">
              For {cause.name}. Select a row to see where it shows up in the timeline.
            </p>
          </div>
        </div>
        <div className="rc-ev-grid">
          <div className="rc-ev-list">
            {cause.evidence.map((e, i) => (
              <button
                key={i}
                className={"rc-ev-row" + (i === evIdx ? " on" : "")}
                onClick={() => setEvIdx(i)}
                aria-pressed={i === evIdx}
              >
                <span className="rank-number">{String(i + 1).padStart(2, "0")}</span>
                <span className="rc-ev-text">
                  <b>{e.title}</b>
                  <small>{e.detail}</small>
                  <em>{e.source}</em>
                </span>
                <span className={"badge rc-" + e.strength.toLowerCase()}>{e.strength}</span>
              </button>
            ))}
            {cause.evidence.length === 0 && (
              <div className="empty-small">No evidence was submitted for this hypothesis; it was not tested.</div>
            )}
          </div>
          <div className="rc-ev-view">
            <div className="eyebrow">Where this appears in the timeline</div>
            <div className="rc-mini">
              {lanes.map((s) => (
                <div className="rc-lane" key={s}>
                  <span>{s}</span>
                  <div className="rc-track">
                    {events
                      .filter((e) => e.source === s)
                      .map((e) => (
                        <i
                          key={e.id}
                          title={`${e.time} · ${e.title}`}
                          className={lit.has(e.id) ? "lit" : lit.size ? "dim" : ""}
                          style={{ left: `${e.x}%` }}
                        />
                      ))}
                  </div>
                </div>
              ))}
              {span && (
                <div
                  className="rc-span"
                  style={{
                    left: `calc(84px + (100% - 84px) * ${span[0] / 100})`,
                    width: `calc((100% - 84px) * ${(span[1] - span[0]) / 100})`,
                  }}
                />
              )}
            </div>
            {windowLabels && (
              <div style={{ display: "flex", justifyContent: "space-between", paddingLeft: 84, fontSize: 9, color: "var(--muted)" }}>
                <span>{windowLabels[0]}</span>
                <span>{windowLabels[1]}</span>
              </div>
            )}
            {ev && ev.eventIds.length > 0 ? (
              <div className="rc-chips">
                {ev.eventIds.slice(0, 8).map((id) => (
                  <span key={id} className="mono">
                    {id}
                  </span>
                ))}
                {ev.eventIds.length > 8 && <span>+{ev.eventIds.length - 8} more</span>}
                <span style={{ background: "transparent", border: 0, color: "var(--muted)" }}>cited raw log records</span>
              </div>
            ) : (
              <p className="muted">No cited events for this row.</p>
            )}
            {ev && (
              <div className="rc-narr">
                <div className="eyebrow">What this means</div>
                <h3>{ev.title}</h3>
                <p>{ev.narrative}</p>
              </div>
            )}
          </div>
        </div>
      </section>
    </>
  );
}
