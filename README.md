# TRACE (CS4803)

Root cause analysis for warehouse robotics: ingest cross-vendor logs, detect anomalies, and investigate incidents with an evidence-citing agent.

One top-level folder per workstream:

| Folder | Workstream |
| --- | --- |
| `data_generation/` | State-based warehouse simulator: eight log streams per episode, fault injection (AGV deadlock, picker vacuum leak), batch generation and validation |
| `trace_anomaly_detection/` | Anomaly detection: windowed features, all-IF Isolation Forest detector, alert JSONL for the agent (`alerts/validation.jsonl`) |
| `agent/` | LLM root cause analysis: evidence tools, investigator loop, verifier, judge, scorer, evals. See `agent/CLAUDE.md` |
| `frontend/` | Next.js report viewer: incident dashboard, ranked causes, evidence with event IDs, verifier output, investigation trace. Deployed on Vercel |

The seams: `data_generation` episodes feed both other workstreams; `trace_anomaly_detection` alerts open incidents that `agent` investigates against the raw episode streams (`agent/trace_agent/episode.py` maps an alert's evidence_window, entity and top features onto an Incident); `frontend` renders the agent's reports from `frontend/data/reports.json`, regenerated with `python -m evals.export_frontend` (run from `agent/`).

Live backend: `uvicorn trace_agent.api:app --port 8000` (from `agent/`, extra `[api]`) accepts uploaded episode logs and detection alerts and runs the pipeline on demand; the frontend's Upload page is its client.
