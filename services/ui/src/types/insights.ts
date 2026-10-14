// Types for the flow bottleneck-diagnosis + goals surfaces.
// Spec: docs/specs/flow-bottleneck-diagnosis-goals.html §4.5.

export interface BottleneckSignals {
  p95_wait_ms: number | null;
  p50_wait_ms: number | null;
  max_wait_ms: number | null;
  pending_n: number;
  oldest_pending_ms: number | null;
  escalation_density: number | null;
  retry_rate: number | null;
  blocked_blast_radius: number | null;
  handoff_failure_rate: number | null;
}

export interface EvidenceRef {
  run_id?: string;
  step_id?: string;
  approval_id?: string;
  invocation_id?: string;
}

export interface Bottleneck {
  kind: 'gate' | 'agent' | 'handoff' | 'step';
  ref: string;
  label: string;
  signals: BottleneckSignals;
  sample_n: number;
  low_confidence: boolean;
  composite: number;
  rank: number;
  top_reasons: string[];
  dominant_error_code: string | null;
  evidence: EvidenceRef[];
}

export interface DiagnosisResult {
  scope: {
    tenant_id: string | null;
    domain: string | null;
    window: { from: string; to: string };
  };
  run_count: number;
  weights: { wait: number; escalation: number; retry: number; blocked: number };
  pending_sla_hours: number;
  bottlenecks: Bottleneck[];
}

export interface EvidenceResult {
  ref: string;
  kind: string;
  label: string;
  evidence: EvidenceRef[];
  signals: BottleneckSignals;
}

// ── Goals ──────────────────────────────────────────────────────────────────
export type GoalStatus = 'on_track' | 'at_risk' | 'off_track';
export type GoalDirection = 'increase' | 'decrease';

export interface Objective {
  objective_id: string;
  workspace: string;
  domain: string;
  title: string;
  metric_key: string;
  direction: GoalDirection;
  baseline_value: number;
  baseline_at: string;
  target_value: number;
  horizon_date: string;
  bottleneck_ref: { ref: string; kind?: string } | null;
  created_by: string;
  created_at: string;
  updated_at: string;
  status: GoalStatus;
  // Enriched by the list/create endpoints.
  realized_value?: number | null;
  trackable?: boolean;
  progress_pct?: number | null;
  expected_value?: number | null;
}

export interface ObjectivesResult {
  workspace: string;
  domain: string | null;
  objectives: Objective[];
}

export interface ObjectivePoint {
  observed_at: string;
  realized_value: number;
  expected_value: number;
  status_at_point: GoalStatus;
}

export interface ObjectiveSeriesResult {
  objective: Objective;
  series: ObjectivePoint[];
}

export interface TrackableMetric {
  key: string;
  unit?: string;
  direction?: string;
  description?: string;
}

export interface TrackableMetricsResult {
  metrics: TrackableMetric[];
}

export interface CreateObjectiveBody {
  title: string;
  metric_key: string;
  direction: GoalDirection;
  baseline_value: number;
  baseline_at: string;
  target_value: number;
  horizon_date: string;
  domain?: string;
  bottleneck_ref?: { ref: string; kind?: string };
}
