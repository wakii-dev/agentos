/**
 * Typed API của vòng tự học KB (spec kb-learning-loop R-1..R-6). Route KB không có prefix
 * `/api` (ingress strip — rules.md §5.6); mọi lời gọi qua `lib/http.call` (rules.md §3.7).
 * Tất cả cần `kb.admin` (OQ-1); tenant + phòng ban do server chốt theo token.
 */
import { call, qs } from "@/lib/http";
import type {
  KbQualityHealth, KbReconcileApplied, KbReconcileLatest, KbReconcilePlan, KbRegressionCase,
  KbRegressionCasePage, KbRegressionExpectation, KbRegressionRun, KbRegressionRunReport,
  KbUnansweredDiagnosis, KbUnansweredGroups,
} from "@/lib/kbLearningTypes";

/** Cửa sổ mặc định của bảng "nhóm theo ngày" (backend nhận 1..90). */
export const GROUP_DAYS_DEFAULT = 14;

const id = (n: number) => encodeURIComponent(String(n));

export const kbLearningApi = {
  // ── R-1 / R-2 ─────────────────────────────────────────────────────────────
  unansweredGroups(days = GROUP_DAYS_DEFAULT): Promise<KbUnansweredGroups> {
    return call(`/kb/unanswered/groups${qs({ days })}`);
  },
  unansweredDiagnosis(rowId: number): Promise<KbUnansweredDiagnosis> {
    return call(`/kb/unanswered/${id(rowId)}/diagnosis`);
  },

  // ── R-3 ca hồi quy ────────────────────────────────────────────────────────
  markCase(unansweredId: number, exp: KbRegressionExpectation): Promise<{ case: KbRegressionCase }> {
    return call(`/kb/regression/cases`, {
      method: "POST",
      body: { unanswered_id: unansweredId, ...normalise(exp) },
    });
  },
  listCases(status: "active" | "retired" | "all" = "active", cursor?: string): Promise<KbRegressionCasePage> {
    return call(`/kb/regression/cases${qs({ status, cursor })}`);
  },
  updateCase(caseId: number, exp: KbRegressionExpectation): Promise<{ case: KbRegressionCase }> {
    return call(`/kb/regression/cases/${id(caseId)}`, { method: "PATCH", body: normalise(exp) });
  },
  retireCase(caseId: number): Promise<{ case: KbRegressionCase }> {
    return call(`/kb/regression/cases/${id(caseId)}`, { method: "DELETE" });
  },
  listRuns(limit = 20): Promise<{ runs: KbRegressionRun[] }> {
    return call(`/kb/regression/runs${qs({ limit })}`);
  },
  runReport(runId: number): Promise<KbRegressionRunReport> {
    return call(`/kb/regression/runs/${id(runId)}`);
  },
  runNow(): Promise<{ run: KbRegressionRun; workflow_id: string }> {
    return call(`/kb/regression/runs`, { method: "POST" });
  },

  // ── R-4 xét lại cờ mâu thuẫn ──────────────────────────────────────────────
  latestReconcile(): Promise<KbReconcileLatest> {
    return call(`/kb/conflicts/reconcile`);
  },
  planReconcile(): Promise<{ plan: KbReconcilePlan }> {
    return call(`/kb/conflicts/reconcile/plan`, { method: "POST" });
  },
  applyReconcile(planId: number): Promise<KbReconcileApplied> {
    return call(`/kb/conflicts/reconcile/${id(planId)}/apply`, { method: "POST" });
  },

  // ── R-6 sức khoẻ ──────────────────────────────────────────────────────────
  health(refresh = false): Promise<KbQualityHealth> {
    return call(`/kb/quality/health${qs({ refresh: refresh || undefined })}`);
  },
};

/**
 * Backend từ chối `expected_document_id` với kỳ vọng khác "trả lời từ văn bản" (422) ⇒ chỉ
 * gửi văn bản khi kỳ vọng đó; với kỳ vọng khác gửi `null` để PATCH xoá văn bản cũ.
 */
function normalise(exp: KbRegressionExpectation): KbRegressionExpectation {
  return {
    expected_kind: exp.expected_kind,
    expected_document_id: exp.expected_kind === "answer_from_document" ? exp.expected_document_id ?? null : null,
  };
}
