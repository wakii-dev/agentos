/**
 * Kiểu của vòng tự học KB (spec kb-learning-loop R-1..R-6) — bản tay của hợp đồng
 * (ui-v2 không import `contracts/generated/ts`; `kbLearningLabels.test.ts` so từ vựng enum
 * với `contracts/generated/ts/openapi.ts`). Tên field ĐÚNG snake_case của backend:
 *  - `routes_kb_unanswered.py` (`/kb/unanswered/groups`, `/kb/unanswered/{id}/diagnosis`)
 *  - `routes_kb_regression.py` (`/kb/regression/*`)
 *  - `routes_kb_conflict_reconcile.py` (`/kb/conflicts/reconcile*`)
 *  - `routes_kb_quality.py` (`/kb/quality/health`)
 */

// ── R-2 nhóm nguyên nhân ─────────────────────────────────────────────────────

/** Một nhóm của bộ luật (code + nhãn tiếng Việt do backend gửi — từ vựng là DỮ LIỆU). */
export interface KbUnansweredGroupDef {
  code: string;
  label: string;
}

/** `GET /kb/unanswered/groups?days=` — đếm theo ngày × nhóm; `group: null` = chưa chẩn đoán. */
export interface KbUnansweredGroups {
  days: number;
  since: string;
  until: string;
  version: string;
  groups: KbUnansweredGroupDef[];
  counts: { day: string; group: string | null; count: number }[];
  /** Khoá `undiagnosed` = dòng chưa có chẩn đoán. */
  totals: Record<string, number>;
}

/** `GET /kb/unanswered/{id}/diagnosis` — trace v1 (chỉ id/điểm/mã, không có chữ). */
export interface KbUnansweredDiagnosis {
  id: number;
  reason: string;
  stopped_at_tier: string | null;
  created_at: string;
  diagnosis: KbTurnDiagnosis | null;
  diagnosis_group: string | null;
  diagnosis_version: string | null;
}

/** Một hit truy xuất trong trace (`kb_turn_trace` docstring). */
export interface KbTraceHit {
  chunk_id?: number | null;
  document_id?: number | null;
  section_id?: number | null;
  score?: number | null;
  vector_score?: number | null;
  lexical?: boolean | null;
  semantic?: boolean | null;
  reranked?: boolean | null;
  rerank_score?: number | null;
  faq_pinned?: boolean | null;
}

/**
 * Trace v1 (`services/runtime/ai/kb_turn_trace.py`). Mọi mục có thể `null` khi stage đó
 * không chạy; màn chỉ ĐỌC các mục dưới, mục lạ bỏ qua (thêm khoá không làm vỡ màn).
 */
export interface KbTurnDiagnosis {
  v?: number;
  stages?: string[];
  timings_ms?: Record<string, number>;
  query?: { chars?: number; words?: number; rewritten?: boolean; unaccented?: boolean } | null;
  faq?: { hit_id?: number | null; score?: number | null; served?: boolean;
    pinned_ids?: number[]; nearest?: { id: number; sim: number }[] | null } | null;
  retrieval?: { top_n?: number; count?: number; hits?: KbTraceHit[] } | null;
  admission?: { admitted?: number; admitted_chunk_ids?: number[]; reason?: string | null } | null;
  coverage?: Record<string, number | boolean | null> | null;
  evidence_gate?: { top_score?: number; threshold?: number; weak?: boolean; path?: string } | null;
  clarify?: { kind?: string; options?: number; may_ask?: boolean } | null;
  conflicts?: number[];
  conflict_documents?: number[];
  compose?: { outcome?: string; reason?: string | null } | null;
  backends?: { embedding?: string | null; rerank?: string; rerank_status?: string } | null;
  redaction?: { placeholders?: number; kinds?: string[] } | null;
  stop?: { stage?: string; reason?: string | null; tier?: string | null; verdict?: string | null } | null;
}

// ── R-3 ca hồi quy ───────────────────────────────────────────────────────────

export const REGRESSION_EXPECTED_KINDS = ["answer_from_document", "ask_back", "refuse_correctly"] as const;
export type KbRegressionExpectedKind = (typeof REGRESSION_EXPECTED_KINDS)[number];

export interface KbRegressionCase {
  id: number;
  question_redacted: string;
  expected_kind: KbRegressionExpectedKind;
  expected_document_id: number | null;
  expected_document_title: string | null;
  source_unanswered_id: number | null;
  source_group: string | null;
  category_id: number | null;
  status: "active" | "retired";
  created_by: string;
  created_at: string;
  updated_at: string;
  retired_by: string | null;
  retired_at: string | null;
}

/** Thân POST (tạo) — PATCH dùng cùng hai trường kỳ vọng. */
export interface KbRegressionExpectation {
  expected_kind: KbRegressionExpectedKind;
  expected_document_id?: number | null;
}

export interface KbRegressionCasePage {
  cases: KbRegressionCase[];
  has_more: boolean;
  next_cursor: string | null;
}

export type KbRegressionRunStatus = "queued" | "running" | "completed" | "stopped" | "failed";

export interface KbRegressionRun {
  id: number;
  trigger: "nightly" | "manual";
  day: string | null;
  status: KbRegressionRunStatus;
  case_cap: number;
  case_count: number;
  passed: number;
  failed: number;
  errored: number;
  pass_rate?: number | null;
  stop_reason: string | null;
  requested_by: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface KbRegressionResult {
  case_id: number;
  question_redacted: string;
  expected_kind: KbRegressionExpectedKind;
  expected_document_id: number | null;
  outcome: "pass" | "fail" | "error";
  passed: boolean;
  verdict: string | null;
  tier: string | null;
  cited_document_ids: number[];
  reason: string;
  diagnosis_group: string | null;
  latency_ms: number | null;
}

export interface KbRegressionGroupStat {
  total: number;
  passed: number;
  pass_rate: number | null;
}

export interface KbRegressionDelta {
  pass_rate: number | null;
  previous_pass_rate: number | null;
  turned_green: number[];
  turned_red: number[];
  compared_cases: number;
  groups: Record<string, { pass_rate?: number | null; previous_pass_rate?: number | null }>;
}

export interface KbRegressionRunReport {
  run: KbRegressionRun;
  results: KbRegressionResult[];
  groups: Record<string, KbRegressionGroupStat>;
  pass_rate: number | null;
  previous_run_id: number | null;
  delta: KbRegressionDelta | null;
}

// ── R-4 xét lại cờ mâu thuẫn ─────────────────────────────────────────────────

export interface KbReconcileCounts {
  open_fact_conflicts: number;
  fake: number;
  real_left_open: number;
  closed: number;
  restored_facts: number;
  rolled_back: number;
  failed: number;
}

export interface KbReconcileItem {
  conflict_id: number;
  attribute: string;
  subject_a?: string | null;
  subject_b?: string | null;
  fake_reason: string;
  outcome: string;
  restored_fact_ids: number[];
}

export interface KbReconcileReport {
  mode: "dry_run" | "apply";
  rules_version: string;
  gate_version: string;
  counts: KbReconcileCounts;
  outcomes: Record<string, number>;
  by_fake_reason: Record<string, number>;
  skipped: Record<string, number>;
  conflict_ids: number[];
  real_conflict_ids: number[];
  items: KbReconcileItem[];
  items_truncated: boolean;
}

export interface KbReconcilePlan extends KbReconcileReport {
  plan_id: number;
  created_at: string;
  outcome: "ok" | "partial";
  trigger: "manual" | "schedule";
  actor: string;
  current_rules_version: string;
  /** Không phải bản mới nhất hoặc luật đã đổi ⇒ không áp dụng được (409). */
  stale: boolean;
  applied: { apply_id: number; applied_at: string; actor?: string | null;
    outcome: "ok" | "partial"; counts: KbReconcileCounts } | null;
}

export interface KbReconcileLatest {
  plan: KbReconcilePlan | null;
  current_rules_version: string;
}

export interface KbReconcileApplied {
  result: KbReconcileReport & { plan_id: number; apply_id: number; already_applied: boolean };
}

// ── R-6 sức khoẻ thành phần ──────────────────────────────────────────────────

export type KbComponentStatus = "ok" | "degraded" | "misconfigured" | "off" | "unknown";

export interface KbComponentHealth {
  component: string;
  status: KbComponentStatus;
  reason: string;
  http_status?: number | null;
  backend?: string | null;
  model?: string | null;
  source?: string | null;
  checked_at?: string | null;
  last_ok_at?: string | null;
  consecutive_failures?: number | null;
}

export interface KbQualityHealth {
  status: "ok" | "degraded" | "off" | "unknown";
  ttl_s: number;
  components: KbComponentHealth[];
}
