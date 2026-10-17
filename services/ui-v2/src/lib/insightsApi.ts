/**
 * Typed API + nhãn tiếng Việt cho màn "Giá trị & điểm nghẽn" (parity v2 `/value`,
 * `/insights/bottlenecks`, `/insights/goals`).
 *
 * Ba họ route của core, đều đăng ký TRẦN (ingress strip `/api` — rules §5.6) nên FE
 * gọi `<BASE=/bff/api>` + path:
 *   • `/metrics/value/*`  — `services/api/routes_metrics.py`   (quyền `metrics.read|write`)
 *   • `/diagnosis/*`      — `services/api/routes_diagnosis.py` (quyền `diagnosis.read|write`)
 *   • `/goals*`           — `services/api/routes_goals.py`     (quyền `goals.read|write`)
 *
 * Lưu ý `/metrics/value/*` KHÔNG bị denylist của BFF chặn: `DENIED_CORE_PATHS` so khớp
 * **chính xác** `/metrics` (endpoint Prometheus), không phải so tiền tố (`proxy.ts`).
 *
 * Tenant luôn do backend suy từ danh tính đã xác thực — FE không bao giờ gửi tenant.
 */
import { ApiError, call, qs } from "@/lib/http";

// ── Giá trị / ROI (routes_metrics.py) ────────────────────────────────────────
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
  baseline_tier: "explicit" | "cold_start" | "none";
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
export interface ValueTrend {
  metric: string;
  bucket: string;
  tenant_id: string;
  workflow_id: string | null;
  series: { bucket: string; value: number | null }[];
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
  group_by: string;
  groups: ValueBreakdownGroup[];
}
export interface MetricDefinition {
  key: string;
  unit: string;
  direction: "up" | "down" | "neutral";
  description: string;
}
export interface ValueDefinitions {
  metrics: MetricDefinition[];
  baseline_tiers: string[];
  cold_start_n: number;
}
/** Body `PUT /metrics/value/assumptions` — phải có ≥1 field, nếu rỗng backend trả 400 NO_FIELDS. */
export interface AssumptionsBody {
  manual_minutes_per_step?: number;
  loaded_labor_rate_usd?: number;
  token_price_per_1k?: number;
  manual_cycle_time_ms?: number;
  workflow_id?: string;
}

// ── Điểm nghẽn (routes_diagnosis.py) ─────────────────────────────────────────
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
  kind: string;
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
  scope: { tenant_id: string | null; domain: string | null; window: { from: string; to: string } };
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

// ── Mục tiêu (routes_goals.py) ───────────────────────────────────────────────
export type GoalStatus = "on_track" | "at_risk" | "off_track";
export type GoalDirection = "increase" | "decrease";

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
export interface ObjectiveSeriesResult {
  objective: Objective;
  series: { observed_at: string; realized_value: number; expected_value: number; status_at_point: GoalStatus }[];
}
export interface TrackableMetricsResult {
  metrics: { key: string; unit?: string; direction?: string; description?: string }[];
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

/** Khoảng thời gian dùng chung cho cả 3 tab (backend chỉ nhận preset ở `/diagnosis/refresh`). */
export const WINDOW_DAYS = [7, 30, 90] as const;

/** Chỉ số vẽ được đường xu hướng — **đúng tập** `_TREND_METRICS` của backend
 * (`services/runtime/metrics/value_service.py:456`); gửi key ngoài tập ⇒ 400 BAD_PARAM. */
export const TREND_METRICS = [
  "automation_rate",
  "escalation_rate",
  "cycle_time_p50_seconds",
  "net_value_usd",
  "value_usd",
  "cost_usd",
] as const;
export const TREND_BUCKETS = ["day", "week", "month"] as const;

/** Nhãn theo `MetricKey` của catalog (`services/runtime/metrics/catalog.py:40`). */
export const METRIC_LABELS: Record<string, string> = {
  automation_rate: "Tỷ lệ tự động",
  escalation_rate: "Tỷ lệ phải xin duyệt",
  cycle_time_p50_seconds: "Thời gian một ca (p50)",
  cycle_time_p90_seconds: "Thời gian một ca (p90)",
  cycle_time_p95_seconds: "Thời gian một ca (p95)",
  cycle_time_mean_seconds: "Thời gian một ca (trung bình)",
  cycle_time_reduction: "Mức giảm thời gian",
  cost_usd: "Chi phí",
  value_usd: "Giá trị tạo ra",
  net_value_usd: "Giá trị ròng",
  roi_ratio: "Tỷ suất ROI",
  hours_saved: "Giờ tiết kiệm",
};
export const BUCKET_LABELS: Record<string, string> = { day: "Theo ngày", week: "Theo tuần", month: "Theo tháng" };
export const GROUP_BY_LABELS: Record<string, string> = { workflow_id: "Theo quy trình", domain: "Theo nghiệp vụ" };
export const BOTTLENECK_KIND_LABELS: Record<string, string> = {
  gate: "Cổng duyệt",
  worker: "Nhân viên số", // bottleneck_scorer.py emits kind="worker" (v3 name)
  handoff: "Bàn giao",
  step: "Bước xử lý",
};
export const GOAL_STATUS_LABELS: Record<GoalStatus, { text: string; cls: string }> = {
  on_track: { text: "Đúng lộ trình", cls: "bg-status-ok-bg text-status-ok" },
  at_risk: { text: "Có rủi ro", cls: "bg-status-warn-bg text-status-warn" },
  off_track: { text: "Chệch mục tiêu", cls: "bg-status-err-bg text-status-err" },
};
export const BASELINE_TIER_LABELS: Record<string, string> = {
  explicit: "mốc so sánh do đơn vị khai",
  cold_start: "mốc so sánh tạm (chưa đủ ca làm)",
  none: "chưa có mốc so sánh",
};

export function metricLabel(key: string | null | undefined): string {
  if (!key) return "—";
  return METRIC_LABELS[key] ?? key;
}
export function bottleneckKindLabel(kind: string | null | undefined): string {
  if (!kind) return "—";
  return BOTTLENECK_KIND_LABELS[kind] ?? kind;
}

/** Lỗi validate theo TỪNG trường của `/goals*`: `{error:"VALIDATION", field, message}`. */
export interface GoalFieldError {
  field: string;
  message: string;
}

export function parseGoalFieldError(error: unknown): GoalFieldError | null {
  if (!(error instanceof ApiError) || error.status !== 400) return null;
  try {
    const body = JSON.parse(error.body) as { detail?: { error?: string; field?: string; message?: string } };
    const d = body.detail;
    if (d?.error === "VALIDATION" && d.field) return { field: d.field, message: d.message ?? "Giá trị không hợp lệ." };
  } catch {
    return null;
  }
  return null;
}

export function insightsErrorMessage(error: unknown, permission: string): string {
  if (error instanceof ApiError && error.status === 403) {
    return `Bạn chưa được cấp quyền ${permission} — số liệu này do backend chặn, không phải màn hình trống.`;
  }
  if (error instanceof ApiError && error.status === 400) {
    try {
      const body = JSON.parse(error.body) as { detail?: { message?: string } };
      if (body.detail?.message) return body.detail.message;
    } catch {
      /* dùng thông điệp chung bên dưới */
    }
  }
  return "Không tải được số liệu — vui lòng thử lại.";
}

/** ISO của mốc "N ngày trước" (cửa sổ trượt, khớp preset `WINDOW_DAYS`). */
export function isoDaysAgo(days: number): string {
  return new Date(Date.now() - days * 24 * 60 * 60 * 1000).toISOString();
}

export interface ValueWindow {
  from: string;
  to: string;
  workflow_id?: string;
}

export const insightsApi = {
  // Giá trị / ROI
  valueSummary(params: ValueWindow): Promise<ValueSummary> {
    return call(`/metrics/value/summary${qs({ ...params })}`);
  },
  valueTrend(params: ValueWindow & { metric: string; bucket: string }): Promise<ValueTrend> {
    return call(`/metrics/value/trend${qs({ ...params })}`);
  },
  valueBreakdown(params: ValueWindow & { group_by: string }): Promise<ValueBreakdown> {
    return call(`/metrics/value/breakdown${qs({ ...params })}`);
  },
  valueDefinitions(): Promise<ValueDefinitions> {
    return call(`/metrics/value/definitions`);
  },
  putAssumptions(body: AssumptionsBody): Promise<Record<string, unknown>> {
    return call(`/metrics/value/assumptions`, { method: "PUT", body });
  },

  // Điểm nghẽn
  bottlenecks(params: { window_days: number; domain?: string; limit?: number }): Promise<DiagnosisResult> {
    return call(`/diagnosis/bottlenecks${qs({ ...params })}`);
  },
  // `ref` đi trong path (`{ref:path}` ở backend) — encode để ref có `/` không phá route.
  bottleneckEvidence(ref: string, params: { window_days: number; domain?: string }): Promise<EvidenceResult> {
    return call(`/diagnosis/bottlenecks/${encodeURIComponent(ref)}/evidence${qs({ ...params })}`);
  },
  refreshDiagnosis(params: { window_days: number; domain?: string }): Promise<Record<string, unknown>> {
    return call(`/diagnosis/refresh${qs({ ...params })}`, { method: "POST" });
  },

  // Mục tiêu
  listGoals(params: { domain?: string } = {}): Promise<ObjectivesResult> {
    return call(`/goals${qs({ ...params })}`);
  },
  trackableMetrics(): Promise<TrackableMetricsResult> {
    return call(`/goals/metrics`);
  },
  goalSeries(objectiveId: string): Promise<ObjectiveSeriesResult> {
    return call(`/goals/${encodeURIComponent(objectiveId)}/series`);
  },
  createGoal(body: CreateObjectiveBody): Promise<Objective> {
    return call(`/goals`, { method: "POST", body });
  },
  updateGoal(objectiveId: string, body: Partial<CreateObjectiveBody>): Promise<Objective> {
    return call(`/goals/${encodeURIComponent(objectiveId)}`, { method: "PATCH", body });
  },
  createGoalFromBottleneck(body: CreateObjectiveBody & { bottleneck_ref: { ref: string; kind?: string } }): Promise<Objective> {
    return call(`/goals/from-bottleneck`, { method: "POST", body });
  },
};
