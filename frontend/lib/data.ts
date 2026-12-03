import raw from "../data/reports.json";

export interface Evidence {
  signal_id: string;
  event_ids: string[];
  claim: string;
  direction: "supports" | "refutes";
}

export interface Hypothesis {
  id: string;
  status: "supported" | "refuted" | "untested" | "inconclusive";
  evidence: Evidence[];
  explanation: string;
  missing_data: string[];
}

export interface Findings {
  incident_id: string;
  hypotheses: Hypothesis[];
  novel: boolean;
  recommended_actions: { playbook_id: string; params: Record<string, unknown>; why: string }[];
  unverified_actions: { action: string; why: string }[];
  operator_summary: string;
  data_gaps: string[];
}

export interface Report {
  incident_id: string;
  ranking: { id: string; score: number; label: "Strong" | "Moderate" | "Weak" }[];
  findings: Findings;
  judge: { verdicts: Record<string, string>; missed_alternative: string | null; reason: string } | null;
  verifier_log: string[];
  close_call: boolean;
}

export interface Incident {
  incident_id: string;
  symptom: string;
  primary_entity: string;
  zone: string | null;
  window_start: string;
  window_end: string;
  detector_hits: string[];
}

export interface TrajectoryRecord {
  run_id: string;
  incident_id: string;
  t: string;
  kind: string;
  [key: string]: unknown;
}

export interface TimelineEvent {
  event_id: string;
  ts: string;
  source: string;
  entity_id: string;
  event_type: string;
  cited: boolean;
}

export interface Run {
  episode: string;
  incident: Incident;
  truth_cause: string;
  report: Report;
  trajectory: TrajectoryRecord[];
  timeline: TimelineEvent[];
}

export interface Signal {
  id: string;
  desc: string;
  weight: "strong" | "moderate" | "weak";
}

export interface LibraryMode {
  id: string;
  name: string;
  description: string;
  applies_to: string[];
  symptoms: string[];
  playbooks: string[];
  support: Signal[];
  refute: Signal[];
}

export interface Dataset {
  generated_at: string;
  investigator: string;
  judge: string | null;
  runs: Run[];
  library: LibraryMode[];
}

export const dataset = raw as unknown as Dataset;

export function getRun(incidentId: string): Run | undefined {
  return dataset.runs.find((r) => r.incident.incident_id === incidentId);
}

export function modeName(id: string): string {
  return dataset.library.find((m) => m.id === id)?.name ?? id;
}

export function getMode(id: string): LibraryMode | undefined {
  return dataset.library.find((m) => m.id === id);
}

export function signalWeight(modeId: string, signalId: string): string | undefined {
  const m = getMode(modeId);
  return [...(m?.support ?? []), ...(m?.refute ?? [])].find((s) => s.id === signalId)?.weight;
}

/* Neutral display id: the raw incident ids name the injected fault, which would
   leak the diagnosis to the reader before the investigation. */
export function displayId(incidentId: string): string {
  const idx = dataset.runs.findIndex((r) => r.incident.incident_id === incidentId);
  return idx >= 0 ? `INC-${String(idx + 1).padStart(3, "0")}` : incidentId;
}

export function displayDetector(hits: string[]): string {
  const shown = hits.map((h) => (h.startsWith("truth_") ? "stoppage detector (demo)" : h.replace(/_/g, " ")));
  return [...new Set(shown)].join(", ");
}

export function prettyId(id: string): string {
  const s = id.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export function fmtTime(iso: string): string {
  return new Date(iso).toISOString().replace("T", " ").replace(/\.\d+Z$/, " UTC").replace("Z", " UTC");
}

export function fmtWindow(start: string, end: string): string {
  const s = new Date(start);
  const e = new Date(end);
  const dur = Math.round((e.getTime() - s.getTime()) / 1000);
  return `${fmtTime(start)} · ${dur}s window`;
}
