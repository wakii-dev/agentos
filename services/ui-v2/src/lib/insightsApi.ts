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
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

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
  /** Mã cảnh báo ỔN ĐỊNH (vd `assumptions_not_configured`) — FE khoá nhãn theo mã này (#1700). Backend còn gửi `warnings` (câu EN) nhưng FE không đọc. */
  warning_codes: string[];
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

// ── Tổng quan (routes_insights_overview.py) ──────────────────────────────────
/** Hình `GET /insights/overview?days=N` — chỉ SỐ + tên/mã, mọi số theo đúng quyền xem của người gọi. */
export interface OverviewDaily {
  day: string;
  succeeded: number;
  failed: number;
}
export interface InsightsOverview {
  window_days: number;
  /** Ngày đầu cửa sổ (yyyy-mm-dd, giờ tenant) — `?from=` của các tab phiếu đã quyết để số = danh sách. */
  window_start: string;
  attention: {
    approvals_pending: number;
    approvals_pending_over_24h: number;
    needs_review: number;
    system_errors: number;
    /** `null` = người xem không có quyền mở "Việc chờ tôi" ⇒ ẩn ô. */
    my_tasks: number | null;
  };
  runs: {
    succeeded: number;
    failed: number;
    waiting: number;
    success_rate: number | null;
    daily: OverviewDaily[];
  };
  approvals: {
    approved: number;
    rejected: number;
    cancelled: number;
    avg_decide_seconds: number | null;
  };
  top_failing_workflows: { workflow_id: string; name: string | null; failed: number }[];
  top_failure_reasons: { code: string; count: number }[];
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

const MSG = defineMessages({
  automationRate: { id: "misc.insights.metric.automation-rate", defaultMessage: "Tỷ lệ tự động", description: "Tên chỉ số: tỷ lệ ca làm tự động hoàn toàn" },
  escalationRate: { id: "misc.insights.metric.escalation-rate", defaultMessage: "Tỷ lệ phải xin duyệt", description: "Tên chỉ số: tỷ lệ phải chuyển người duyệt" },
  cycleP50: { id: "misc.insights.metric.cycle-p50", defaultMessage: "Thời gian một ca (p50)", description: "Tên chỉ số: thời gian một ca làm, trung vị" },
  cycleP90: { id: "misc.insights.metric.cycle-p90", defaultMessage: "Thời gian một ca (p90)", description: "Tên chỉ số: thời gian một ca làm, p90" },
  cycleP95: { id: "misc.insights.metric.cycle-p95", defaultMessage: "Thời gian một ca (p95)", description: "Tên chỉ số: thời gian một ca làm, p95" },
  cycleMean: { id: "misc.insights.metric.cycle-mean", defaultMessage: "Thời gian một ca (trung bình)", description: "Tên chỉ số: thời gian một ca làm, trung bình" },
  cycleReduction: { id: "misc.insights.metric.cycle-reduction", defaultMessage: "Mức giảm thời gian", description: "Tên chỉ số: mức giảm thời gian xử lý" },
  cost: { id: "misc.insights.metric.cost", defaultMessage: "Chi phí", description: "Tên chỉ số: chi phí" },
  value: { id: "misc.insights.metric.value", defaultMessage: "Giá trị tạo ra", description: "Tên chỉ số: giá trị tạo ra" },
  netValue: { id: "misc.insights.metric.net-value", defaultMessage: "Giá trị ròng", description: "Tên chỉ số: giá trị ròng (giá trị trừ chi phí)" },
  roi: { id: "misc.insights.metric.roi", defaultMessage: "Tỷ suất ROI", description: "Tên chỉ số: tỷ suất ROI" },
  hoursSaved: { id: "misc.insights.metric.hours-saved", defaultMessage: "Giờ tiết kiệm", description: "Tên chỉ số: số giờ tiết kiệm" },
  bucketDay: { id: "misc.insights.bucket.day", defaultMessage: "Theo ngày", description: "Gom xu hướng theo ngày" },
  bucketWeek: { id: "misc.insights.bucket.week", defaultMessage: "Theo tuần", description: "Gom xu hướng theo tuần" },
  bucketMonth: { id: "misc.insights.bucket.month", defaultMessage: "Theo tháng", description: "Gom xu hướng theo tháng" },
  groupWorkflow: { id: "misc.insights.group-by.workflow", defaultMessage: "Theo quy trình", description: "Chia nhỏ số đo theo quy trình" },
  groupDomain: { id: "misc.insights.group-by.domain", defaultMessage: "Theo nghiệp vụ", description: "Chia nhỏ số đo theo nghiệp vụ" },
  kindGate: { id: "misc.insights.bottleneck-kind.gate", defaultMessage: "Cổng duyệt", description: "Loại điểm nghẽn: cổng duyệt" },
  kindWorker: { id: "misc.insights.bottleneck-kind.worker", defaultMessage: "Nhân viên số", description: "Loại điểm nghẽn: nhân viên số" },
  kindHandoff: { id: "misc.insights.bottleneck-kind.handoff", defaultMessage: "Bàn giao", description: "Loại điểm nghẽn: bàn giao giữa các bước" },
  kindStep: { id: "misc.insights.bottleneck-kind.step", defaultMessage: "Bước xử lý", description: "Loại điểm nghẽn: một bước xử lý" },
  goalOnTrack: { id: "misc.insights.goal-status.on-track", defaultMessage: "Đúng lộ trình", description: "Trạng thái mục tiêu: đúng lộ trình" },
  goalAtRisk: { id: "misc.insights.goal-status.at-risk", defaultMessage: "Có rủi ro", description: "Trạng thái mục tiêu: có rủi ro" },
  goalOffTrack: { id: "misc.insights.goal-status.off-track", defaultMessage: "Chệch mục tiêu", description: "Trạng thái mục tiêu: chệch mục tiêu" },
  tierExplicit: { id: "misc.insights.baseline.explicit", defaultMessage: "mốc so sánh do pháp nhân khai", description: "Loại mốc so sánh: do pháp nhân khai báo (chữ thường, ghép vào câu)" },
  tierColdStart: { id: "misc.insights.baseline.cold-start", defaultMessage: "mốc so sánh tạm (chưa đủ ca làm)", description: "Loại mốc so sánh: tạm, chưa đủ ca làm (chữ thường, ghép vào câu)" },
  tierNone: { id: "misc.insights.baseline.none", defaultMessage: "chưa có mốc so sánh", description: "Không có mốc so sánh (chữ thường, ghép vào câu)" },
  invalidValue: { id: "misc.insights.error.invalid-value", defaultMessage: "Giá trị không hợp lệ.", description: "Lỗi validate chung của một trường mục tiêu" },
  forbidden: { id: "misc.insights.error.forbidden", defaultMessage: "Bạn chưa được cấp quyền {permission} — số liệu này do backend chặn, không phải màn hình trống.", description: "Lỗi 403; {permission} = mã quyền (vd metrics.read)" },
  loadError: { id: "misc.insights.error.load", defaultMessage: "Không tải được số liệu — vui lòng thử lại.", description: "Lỗi chung khi tải số liệu" },
});

/** Nhãn theo `MetricKey` của catalog (`services/runtime/metrics/catalog.py:40`) — giữ descriptor, dịch lúc gọi. */
export const METRIC_LABELS: Record<string, MessageDescriptor> = {
  automation_rate: MSG.automationRate,
  escalation_rate: MSG.escalationRate,
  cycle_time_p50_seconds: MSG.cycleP50,
  cycle_time_p90_seconds: MSG.cycleP90,
  cycle_time_p95_seconds: MSG.cycleP95,
  cycle_time_mean_seconds: MSG.cycleMean,
  cycle_time_reduction: MSG.cycleReduction,
  cost_usd: MSG.cost,
  value_usd: MSG.value,
  net_value_usd: MSG.netValue,
  roi_ratio: MSG.roi,
  hours_saved: MSG.hoursSaved,
};
export const BUCKET_LABELS: Record<string, MessageDescriptor> = { day: MSG.bucketDay, week: MSG.bucketWeek, month: MSG.bucketMonth };
export const GROUP_BY_LABELS: Record<string, MessageDescriptor> = { workflow_id: MSG.groupWorkflow, domain: MSG.groupDomain };
export const BOTTLENECK_KIND_LABELS: Record<string, MessageDescriptor> = {
  gate: MSG.kindGate,
  worker: MSG.kindWorker, // bottleneck_scorer.py emits kind="worker" (v3 name)
  handoff: MSG.kindHandoff,
  step: MSG.kindStep,
};
export const GOAL_STATUS_LABELS: Record<GoalStatus, { text: MessageDescriptor; cls: string }> = {
  on_track: { text: MSG.goalOnTrack, cls: "bg-status-ok-bg text-status-ok" },
  at_risk: { text: MSG.goalAtRisk, cls: "bg-status-warn-bg text-status-warn" },
  off_track: { text: MSG.goalOffTrack, cls: "bg-status-err-bg text-status-err" },
};
export const BASELINE_TIER_LABELS: Record<string, MessageDescriptor> = {
  explicit: MSG.tierExplicit,
  cold_start: MSG.tierColdStart,
  none: MSG.tierNone,
};

/** Dịch một mục trong bảng nhãn; khoá lạ ⇒ in nguyên khoá, rỗng ⇒ "—". */
function lookup(table: Record<string, MessageDescriptor>, key: string | null | undefined): string {
  if (!key) return "—";
  const msg = table[key];
  return msg ? t(msg) : key;
}

export function metricLabel(key: string | null | undefined): string {
  return lookup(METRIC_LABELS, key);
}
export function bottleneckKindLabel(kind: string | null | undefined): string {
  return lookup(BOTTLENECK_KIND_LABELS, kind);
}
export function baselineTierLabel(tier: string | null | undefined): string {
  return lookup(BASELINE_TIER_LABELS, tier);
}
export function groupByLabel(group: string | null | undefined): string {
  return lookup(GROUP_BY_LABELS, group);
}
export function goalStatusLabel(status: string): { text: string; cls: string } {
  const hit = (GOAL_STATUS_LABELS as Record<string, { text: MessageDescriptor; cls: string }>)[status];
  return hit ? { text: t(hit.text), cls: hit.cls } : { text: status, cls: "bg-line-soft text-muted" };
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
    if (d?.error === "VALIDATION" && d.field) return { field: d.field, message: d.message ?? t(MSG.invalidValue) };
  } catch {
    return null;
  }
  return null;
}

export function insightsErrorMessage(error: unknown, permission: string): string {
  if (error instanceof ApiError && error.status === 403) {
    return t(MSG.forbidden, { permission });
  }
  if (error instanceof ApiError && error.status === 400) {
    try {
      const body = JSON.parse(error.body) as { detail?: { message?: string } };
      if (body.detail?.message) return body.detail.message;
    } catch {
      /* dùng thông điệp chung bên dưới */
    }
  }
  return t(MSG.loadError);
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

  // Tổng quan: các con số của người đang mở (không chia theo ai khác)
  overview(days: number): Promise<InsightsOverview> {
    return call(`/insights/overview${qs({ days })}`);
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
