import Link from "next/link";
import { Mark } from "@/components/mark";

const features: [string, string][] = [
  ["Standardize logs", "Bring records from different systems into a consistent event structure while preserving the originals."],
  ["Align the timeline", "Review events together to reconstruct the sequence around a stoppage, aligned to one reference clock."],
  ["Investigate with evidence", "An agent tests possible causes against the data; a deterministic verifier checks every cited event."],
  ["Next Best Action", "Playbook actions matched to the diagnosed cause, so the suggested fix is never invented."],
];

const explore = (
  <Link className="landing-primary" href="/dashboard">
    Explore the product <span aria-hidden="true">{"↗"}</span>
  </Link>
);

export default function Landing() {
  return (
    <div className="landing" id="home">
      <header className="landing-header">
        <a href="#home" className="landing-logo" aria-label="TRACE home">
          <Mark />
          TRACE
        </a>
        <nav className="landing-nav" aria-label="Main navigation">
          <a href="#problem">Problem</a>
          <a href="#how-it-works">How It Works</a>
          <a href="#who-its-for">Who It{"’"}s For</a>
        </nav>
        {explore}
      </header>

      <main id="landing-main" className="landing-main">
        <section className="landing-hero" aria-labelledby="hero-heading">
          <div className="landing-kicker">
            <span /> Warehouse robotics incident investigation
          </div>
          <h1 id="hero-heading">
            When a robot stops, know why
            <br className="landing-desktop-break" /> <em>and what to do next.</em>
          </h1>
          <p className="landing-intro">
            Bring your warehouse robot logs together, get an evidence-backed root cause, and the exact playbook
            action that fixes it.
          </p>
          <div className="landing-actions">
            {explore}
            <a className="landing-secondary" href="#how-it-works">
              See how it works <span aria-hidden="true">{"↓"}</span>
            </a>
          </div>
          <p className="landing-small">Sample warehouse episodes {"·"} every claim verifier-checked</p>

          <figure className="landing-preview">
            <div className="landing-preview-bar">
              <span>
                <Mark /> TRACE <span className="landing-preview-divider">/</span> Incident investigation
              </span>
              <span className="landing-sample">Sample data</span>
            </div>
            <div className="landing-preview-content">
              <div className="landing-preview-heading">
                <div>
                  <span className="landing-kicker">02 / Investigate</span>
                  <h2>Shared event timeline</h2>
                </div>
                <span className="landing-incident">INC-014 {"·"} Zone B</span>
              </div>
              <div className="landing-preview-grid">
                <div
                  className="landing-chart"
                  role="img"
                  aria-label="Sample timeline: connectivity lost at 10:02, transport interrupted, palletizer waiting, connectivity restored at 10:09 and material arrives at 10:11."
                >
                  <div className="landing-axis">
                    <span>Source system</span>
                    <div>
                      <span>10:00</span>
                      <span>10:04</span>
                      <span>10:08</span>
                      <span>10:12</span>
                    </div>
                  </div>
                  {[
                    { name: "WMS", start: 8, width: 0, label: "" },
                    { name: "Picker", start: 13, width: 0, label: "" },
                    { name: "Network", start: 18, width: 58, label: "Connectivity interruption" },
                    { name: "AGV Fleet", start: 20, width: 70, label: "Delivery delayed" },
                    { name: "Palletizer", start: 27, width: 66, label: "Awaiting material" },
                  ].map((lane) => (
                    <div className="landing-chart-lane" key={lane.name}>
                      <span>{lane.name}</span>
                      <div className="landing-chart-track">
                        <i style={{ left: `${lane.start}%` }} />
                        {lane.width > 0 && (
                          <div
                            className={"landing-chart-block" + (lane.name === "Palletizer" ? " landing-block-dark" : "")}
                            style={{ left: `${lane.start}%`, width: `${lane.width}%` }}
                          >
                            {lane.label}
                          </div>
                        )}
                      </div>
                    </div>
                  ))}
                  <div className="landing-chart-caption">
                    <i />
                    Source event <span />
                    Aligned event sequence {"·"} one reference clock
                  </div>
                </div>
                <aside className="landing-preview-evidence">
                  <span className="landing-kicker">Follow the evidence</span>
                  <h3>
                    A delayed delivery.
                    <br />A downstream stoppage.
                  </h3>
                  <ol>
                    <li>
                      <time>10:02:00</time>
                      <b>Connectivity lost</b>
                      <span>Network {"·"} AGV-03</span>
                    </li>
                    <li>
                      <time>10:02:10</time>
                      <b>Transport interrupted</b>
                      <span>AGV Fleet {"·"} DEL-204</span>
                    </li>
                    <li>
                      <time>10:03:00</time>
                      <b>Awaiting material</b>
                      <span>Palletizer-02 {"·"} Zone B</span>
                    </li>
                  </ol>
                  <p>Possible causes require investigation.</p>
                </aside>
              </div>
            </div>
            <figcaption>Illustrative example using sample data. Not a live system connection.</figcaption>
          </figure>
        </section>

        <section className="landing-section landing-problem" id="problem" aria-labelledby="problem-heading">
          <div>
            <span className="landing-kicker">01 / The problem</span>
            <h2 id="problem-heading">
              The robot stopped.
              <br />
              Understanding why takes more work.
            </h2>
          </div>
          <div className="landing-section-body">
            <p>
              When relevant events are spread across different systems, engineers must compare logs, reconcile
              timestamps, and piece together what happened. Finding a possible explanation is only part of the
              investigation; confirming it requires evidence.
            </p>
            <div className="landing-insight">
              <span className="landing-kicker">Customer discovery insight</span>
              <span className="landing-insight-context">Paraphrased interview takeaway</span>
              <p>
                One takeaway from our customer discovery: identifying a possible explanation can be easier than
                confirming it. Engineers still need evidence to determine whether that explanation holds.
              </p>
            </div>
          </div>
        </section>

        <section className="landing-section landing-workflow" id="how-it-works" aria-labelledby="workflow-heading">
          <span className="landing-kicker">02 / How it works</span>
          <div className="landing-section-lead">
            <h2 id="workflow-heading">
              Bring the evidence
              <br />
              into one workflow.
            </h2>
            <p>
              TRACE standardizes logs, aligns events, and links every explanation to the records that support it. An
              investigation agent does the digging; deterministic code does the checking and scoring.
            </p>
          </div>
          <div className="landing-features">
            {features.map(([title, description], index) => (
              <article key={title}>
                <div className="landing-feature-top">
                  <span>0{index + 1}</span>
                  <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.3" aria-hidden="true">
                    {index === 0 ? (
                      <path d="M4 4h10v13H4zM9 8h11v13H9M7 8h4M7 12h4M12 12h5M12 16h5" />
                    ) : index === 1 ? (
                      <>
                        <path d="M5 3v18M5 6h14M5 12h9M5 18h14" />
                        <circle cx="5" cy="6" r="2" />
                        <circle cx="5" cy="18" r="2" />
                      </>
                    ) : index === 2 ? (
                      <>
                        <circle cx="10" cy="10" r="6" />
                        <path d="m14.5 14.5 6 6M7 10l2 2 4-4" />
                      </>
                    ) : (
                      <path d="M5 5h14M5 12h9M5 19h7m5-5 4 4-4 4m-3-4h7" />
                    )}
                  </svg>
                </div>
                <h3>{title}</h3>
                <p>{description}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="landing-section landing-audience" id="who-its-for" aria-labelledby="audience-heading">
          <div>
            <span className="landing-kicker">03 / Who it{"’"}s for</span>
            <h2 id="audience-heading">For the engineers responsible for getting robots moving again.</h2>
          </div>
          <div className="landing-section-body">
            <p>
              Designed for robotics engineers and integration teams supporting warehouse AGVs, robotic pickers, and
              palletizers.
            </p>
            <p>
              For teams that already collect logs but still assemble incident context manually, and need findings they
              can verify and explain to operations.
            </p>
            <div className="landing-tags">
              <span>AGVs</span>
              <span>Robotic pickers</span>
              <span>Palletizers</span>
            </div>
          </div>
        </section>

        <section className="landing-cta" aria-labelledby="cta-heading">
          <span className="landing-kicker">From logs to investigation</span>
          <h2 id="cta-heading">Walk through a sample investigation.</h2>
          <p>Explore TRACE using simulated warehouse episodes, from ingestion to a verified, ranked root cause.</p>
          {explore}
        </section>
      </main>
      <footer className="landing-footer">
        <div>
          <a href="#home" className="landing-logo">
            <Mark />
            TRACE
          </a>
          <p>When a robot stops, know why and what to do next.</p>
        </div>
        <p>Student project {"·"} CS 4803 {"·"} Georgia Tech</p>
      </footer>
    </div>
  );
}
