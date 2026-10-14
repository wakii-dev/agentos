// Value / ROI metrics API types (spec: value-tracking-roi-layer).
// Mirrors the response shapes from services/api/routes_metrics.py.

export interface ValueAutomation {
  auto_steps: number;
  decision_steps: number;
  rate: number | null;
}

export interface ValueEscalation {
  approvals_raised: number;
  decision_steps: number;
  rate: number | null;
  approved: number;
  rejected: number;
  pending: number;
  avg_time_to_decide_ms: number | null;
}

export interface ValueCycleTime {
  count: number;
  p50_seconds: number | null;
  p90_seconds: number | null;
  p95_seconds: number | null;
  mean_seconds: number | null;
  baseline_seconds: number | null;
  baseline_tier: 'explicit' | 'cold_start' | 'none';
  reduction: number | null;
}

export interface ValueCostValue {
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  hours_saved: number | null;
  value_usd: number | null;
  net_value_usd: number | null;
  roi_ratio: number | null;
}

export interface ValueAssumptions {
  manual_minutes_per_step: number;
  loaded_labor_rate_usd: number;
  token_price_per_1k_usd: number;
  configured: boolean;
  note: string;
}

export interface ValueSummary {
  tenant_id: string;
  window: { from: string; to: string };
  workflow_id: string | null;
  automation: ValueAutomation;
  escalation: ValueEscalation;
  cycle_time: ValueCycleTime;
  cost_value: ValueCostValue;
  assumptions: ValueAssumptions;
  warnings: string[];
}

export interface ValueTrendPoint {
  bucket: string;
  value: number | null;
}

export interface ValueTrend {
  metric: string;
  bucket: 'day' | 'week' | 'month';
  tenant_id: string;
  workflow_id: string | null;
  series: ValueTrendPoint[];
}

export interface ValueBreakdownGroup {
  group: string;
  automation_rate: number | null;
  escalation_rate: number | null;
  cycle_time_p50_seconds: number | null;
  net_value_usd: number | null;
  cost_usd: number;
}

export interface ValueBreakdown {
  tenant_id: string;
  group_by: 'workflow_id' | 'domain';
  groups: ValueBreakdownGroup[];
}

export interface MetricDefinition {
  key: string;
  unit: string;
  direction: 'up' | 'down' | 'neutral';
  description: string;
}

export interface ValueDefinitions {
  metrics: MetricDefinition[];
  baseline_tiers: string[];
  cold_start_n: number;
}

export interface AssumptionsUpdateBody {
  manual_minutes_per_step?: number;
  loaded_labor_rate_usd?: number;
  token_price_per_1k?: number;
  manual_cycle_time_ms?: number;
  workflow_id?: string;
}

export interface ValueWindowParams {
  from?: string;
  to?: string;
  workflow_id?: string;
}
