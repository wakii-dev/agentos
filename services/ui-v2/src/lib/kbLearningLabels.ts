/**
 * Nhãn tiếng Việt cho từ vựng ĐÓNG của vòng tự học KB (spec kb-learning-loop). Nhãn NHÓM
 * nguyên nhân dựng sẵn dịch theo `code` ở đây; nhóm ngoài bảng lấy nhãn của bộ luật
 * (`GET /kb/unanswered/groups` → `groups[].label`) — màn tra qua `groupLabel`. Mã lạ ⇒ hiện nguyên mã (không bịa nhãn).
 * `kbLearningLabels.test.ts` so các bảng enum với `contracts/generated/ts/openapi.ts`.
 */
import { ApiError } from "@/lib/http";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import type {
  KbComponentStatus, KbRegressionExpectedKind, KbRegressionRunStatus, KbUnansweredGroupDef,
} from "@/lib/kbLearningTypes";
import { translatedTable } from "@/lib/kbI18n";
import { fmtNumber } from "@/lib/format";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  undiagnosed: { id: "kb.learning-labels.undiagnosed", defaultMessage: "Chưa chẩn đoán", description: "Nhóm chưa chẩn đoán" },
  groupConflictBlock: { id: "kb.learning-labels.group-conflict-block", defaultMessage: "Cờ mâu thuẫn chặn nhầm", description: "Nhóm nguyên nhân `conflict_block`" },
  groupConflictReal: { id: "kb.learning-labels.group-conflict-real", defaultMessage: "Mâu thuẫn thật giữa tài liệu", description: "Nhóm nguyên nhân `conflict_real`" },
  groupRetrievalRanking: { id: "kb.learning-labels.group-retrieval-ranking", defaultMessage: "Truy hồi / xếp hạng", description: "Nhóm nguyên nhân `retrieval_ranking`" },
  groupNoDiacritics: { id: "kb.learning-labels.group-no-diacritics", defaultMessage: "Câu hỏi không dấu", description: "Nhóm nguyên nhân `no_diacritics`" },
  groupFollowupGate: { id: "kb.learning-labels.group-followup-gate", defaultMessage: "Cổng câu nối tiếp", description: "Nhóm nguyên nhân `followup_gate`" },
  groupRedactionMaskedTerm: { id: "kb.learning-labels.group-redaction-masked-term", defaultMessage: "Ẩn thông tin che mất từ khoá", description: "Nhóm nguyên nhân `redaction_masked_term`" },
  groupVerifierReject: { id: "kb.learning-labels.group-verifier-reject", defaultMessage: "Bộ kiểm chứng bác câu trả lời", description: "Nhóm nguyên nhân `verifier_reject`" },
  groupComposerDeclined: { id: "kb.learning-labels.group-composer-declined", defaultMessage: "Có căn cứ nhưng không soạn được", description: "Nhóm nguyên nhân `composer_declined`" },
  groupContentGap: { id: "kb.learning-labels.group-content-gap", defaultMessage: "Thiếu nội dung", description: "Nhóm nguyên nhân `content_gap`" },
  groupVague: { id: "kb.learning-labels.group-vague", defaultMessage: "Câu hỏi mơ hồ", description: "Nhóm nguyên nhân `vague`" },
  groupRerankDown: { id: "kb.learning-labels.group-rerank-down", defaultMessage: "Bộ xếp hạng lại không hoạt động", description: "Nhóm nguyên nhân `rerank_down`" },
  groupOther: { id: "kb.learning-labels.group-other", defaultMessage: "Khác", description: "Nhóm nguyên nhân `other`" },
  rerankApplied: { id: "kb.learning-labels.rerank-applied", defaultMessage: "Đã xếp hạng lại", description: "Trạng thái xếp hạng lại trong vết `applied`" },
  rerankNotApplied: { id: "kb.learning-labels.rerank-not-applied", defaultMessage: "Không xếp hạng lại (tắt hoặc lỗi)", description: "Trạng thái xếp hạng lại trong vết `not_applied`" },
  rerankSkipped: { id: "kb.learning-labels.rerank-skipped", defaultMessage: "Bỏ qua (ít kết quả)", description: "Trạng thái xếp hạng lại trong vết `skipped`" },
  rerankOff: { id: "kb.learning-labels.rerank-off", defaultMessage: "Đang tắt", description: "Trạng thái xếp hạng lại trong vết `off`" },
  rerankDegraded: { id: "kb.learning-labels.rerank-degraded", defaultMessage: "Đang lỗi tạm thời", description: "Trạng thái xếp hạng lại trong vết `degraded`" },
  rerankMisconfigured: { id: "kb.learning-labels.rerank-misconfigured", defaultMessage: "Cấu hình sai", description: "Trạng thái xếp hạng lại trong vết `misconfigured`" },
  expectedAnswerFromDocument: { id: "kb.learning-labels.expected-answer-from-document", defaultMessage: "Trả lời từ văn bản", description: "Kết cục kỳ vọng của ca kiểm `answer_from_document`" },
  expectedAskBack: { id: "kb.learning-labels.expected-ask-back", defaultMessage: "Hỏi lại", description: "Kết cục kỳ vọng của ca kiểm `ask_back`" },
  expectedRefuseCorrectly: { id: "kb.learning-labels.expected-refuse-correctly", defaultMessage: "Từ chối đúng", description: "Kết cục kỳ vọng của ca kiểm `refuse_correctly`" },
  runStatusQueued: { id: "kb.learning-labels.run-status-queued", defaultMessage: "Đang chờ", description: "Trạng thái lần chạy kiểm hồi quy `queued`" },
  runStatusRunning: { id: "kb.learning-labels.run-status-running", defaultMessage: "Đang chạy", description: "Trạng thái lần chạy kiểm hồi quy `running`" },
  runStatusCompleted: { id: "kb.learning-labels.run-status-completed", defaultMessage: "Hoàn tất", description: "Trạng thái lần chạy kiểm hồi quy `completed`" },
  runStatusStopped: { id: "kb.learning-labels.run-status-stopped", defaultMessage: "Đã dừng", description: "Trạng thái lần chạy kiểm hồi quy `stopped`" },
  runStatusFailed: { id: "kb.learning-labels.run-status-failed", defaultMessage: "Lỗi", description: "Trạng thái lần chạy kiểm hồi quy `failed`" },
  triggerNightly: { id: "kb.learning-labels.trigger-nightly", defaultMessage: "Hằng đêm", description: "Nguồn kích hoạt lần chạy kiểm `nightly`" },
  triggerManual: { id: "kb.learning-labels.trigger-manual", defaultMessage: "Chạy ngay", description: "Nguồn kích hoạt lần chạy kiểm `manual`" },
  stopKillSwitch: { id: "kb.learning-labels.stop-kill-switch", defaultMessage: "Chatbot đang tắt (kill switch)", description: "Lý do dừng lần chạy kiểm `kill_switch`" },
  stopTimeBudget: { id: "kb.learning-labels.stop-time-budget", defaultMessage: "Hết thời gian cho phép", description: "Lý do dừng lần chạy kiểm `time_budget`" },
  stopDispatchFailed: { id: "kb.learning-labels.stop-dispatch-failed", defaultMessage: "Không gửi được việc vào hàng đợi", description: "Lý do dừng lần chạy kiểm `dispatch_failed`" },
  stopReplayidentityunavailable: { id: "kb.learning-labels.stop-replayidentityunavailable", defaultMessage: "Chưa cấp danh tính chạy lại cho pháp nhân", description: "Lý do dừng lần chạy kiểm `ReplayIdentityUnavailable`" },
  outcomePass: { id: "kb.learning-labels.outcome-pass", defaultMessage: "Đạt", description: "Kết quả một ca kiểm `pass`" },
  outcomeFail: { id: "kb.learning-labels.outcome-fail", defaultMessage: "Không đạt", description: "Kết quả một ca kiểm `fail`" },
  outcomeError: { id: "kb.learning-labels.outcome-error", defaultMessage: "Lỗi", description: "Kết quả một ca kiểm `error`" },
  reasonAnswered: { id: "kb.learning-labels.reason-answered", defaultMessage: "Đã trả lời đúng văn bản", description: "Lý do kết quả ca kiểm `answered`" },
  reasonAnsweredWithoutExpectedDocument: { id: "kb.learning-labels.reason-answered-without-expected-document", defaultMessage: "Trả lời nhưng không trích văn bản kỳ vọng", description: "Lý do kết quả ca kiểm `answered_without_expected_document`" },
  reasonAskedBack: { id: "kb.learning-labels.reason-asked-back", defaultMessage: "Đã hỏi lại", description: "Lý do kết quả ca kiểm `asked_back`" },
  reasonRefused: { id: "kb.learning-labels.reason-refused", defaultMessage: "Đã từ chối", description: "Lý do kết quả ca kiểm `refused`" },
  reasonInfraError: { id: "kb.learning-labels.reason-infra-error", defaultMessage: "Lỗi hạ tầng", description: "Lý do kết quả ca kiểm `infra_error`" },
  prefAnswer: { id: "kb.learning-labels.pref-answer", defaultMessage: "Kỳ vọng trả lời, nhận", description: "Tiền tố lý do ca kiểm (sau đó là mã)" },
  prefAskBack: { id: "kb.learning-labels.pref-ask-back", defaultMessage: "Kỳ vọng hỏi lại, nhận", description: "Tiền tố lý do ca kiểm (sau đó là mã)" },
  prefRefusal: { id: "kb.learning-labels.pref-refusal", defaultMessage: "Kỳ vọng từ chối, nhận", description: "Tiền tố lý do ca kiểm (sau đó là mã)" },
  prefTransport: { id: "kb.learning-labels.pref-transport", defaultMessage: "Lỗi kết nối", description: "Tiền tố lý do ca kiểm (sau đó là mã)" },
  fakeJunkAttribute: { id: "kb.learning-labels.fake-junk-attribute", defaultMessage: "Thuộc tính rác", description: "Lý do cờ mâu thuẫn giả `junk_attribute`" },
  fakeUnmappedAttribute: { id: "kb.learning-labels.fake-unmapped-attribute", defaultMessage: "Thuộc tính chưa có trong danh mục", description: "Lý do cờ mâu thuẫn giả `unmapped_attribute`" },
  fakeDifferentSubject: { id: "kb.learning-labels.fake-different-subject", defaultMessage: "Khác đối tượng", description: "Lý do cờ mâu thuẫn giả `different_subject`" },
  fakeSameValueNormalised: { id: "kb.learning-labels.fake-same-value-normalised", defaultMessage: "Cùng giá trị sau chuẩn hoá", description: "Lý do cờ mâu thuẫn giả `same_value_normalised`" },
  reconcileClosed: { id: "kb.learning-labels.reconcile-closed", defaultMessage: "Đóng cờ", description: "Kết quả xét lại cờ mâu thuẫn `closed`" },
  reconcileRolledBackNewKeyedConflict: { id: "kb.learning-labels.reconcile-rolled-back-new-keyed-conflict", defaultMessage: "Hoàn tác (sẽ tạo mâu thuẫn mới)", description: "Kết quả xét lại cờ mâu thuẫn `rolled_back_new_keyed_conflict`" },
  reconcileConflictNotOpen: { id: "kb.learning-labels.reconcile-conflict-not-open", defaultMessage: "Cờ đã được đóng trước đó", description: "Kết quả xét lại cờ mâu thuẫn `conflict_not_open`" },
  reconcileNoLongerFake: { id: "kb.learning-labels.reconcile-no-longer-fake", defaultMessage: "Nay là mâu thuẫn thật", description: "Kết quả xét lại cờ mâu thuẫn `no_longer_fake`" },
  reconcileFailed: { id: "kb.learning-labels.reconcile-failed", defaultMessage: "Lỗi", description: "Kết quả xét lại cờ mâu thuẫn `failed`" },
  skipDocumentNotLive: { id: "kb.learning-labels.skip-document-not-live", defaultMessage: "Văn bản không còn hiệu lực", description: "Lý do bỏ qua khi xét lại cờ `document_not_live`" },
  skipSectionRetired: { id: "kb.learning-labels.skip-section-retired", defaultMessage: "Mục đã gỡ", description: "Lý do bỏ qua khi xét lại cờ `section_retired`" },
  skipOtherOpenConflict: { id: "kb.learning-labels.skip-other-open-conflict", defaultMessage: "Còn mâu thuẫn khác đang mở", description: "Lý do bỏ qua khi xét lại cờ `other_open_conflict`" },
  skipNoScope: { id: "kb.learning-labels.skip-no-scope", defaultMessage: "Không xác định phạm vi", description: "Lý do bỏ qua khi xét lại cờ `no_scope`" },
  skipWouldConflictWithPublished: { id: "kb.learning-labels.skip-would-conflict-with-published", defaultMessage: "Sẽ mâu thuẫn với dữ kiện đã xuất bản", description: "Lý do bỏ qua khi xét lại cờ `would_conflict_with_published`" },
  skipSidesReallyConflict: { id: "kb.learning-labels.skip-sides-really-conflict", defaultMessage: "Hai bên mâu thuẫn thật", description: "Lý do bỏ qua khi xét lại cờ `sides_really_conflict`" },
  skipAlreadyPublished: { id: "kb.learning-labels.skip-already-published", defaultMessage: "Đã xuất bản", description: "Lý do bỏ qua khi xét lại cờ `already_published`" },
  skipRivalFactMissing: { id: "kb.learning-labels.skip-rival-fact-missing", defaultMessage: "Thiếu dữ kiện đối chiếu", description: "Lý do bỏ qua khi xét lại cờ `rival_fact_missing`" },
  skipRivalNotRetractedByGate: { id: "kb.learning-labels.skip-rival-not-retracted-by-gate", defaultMessage: "Dữ kiện đối chiếu không do cổng gỡ", description: "Lý do bỏ qua khi xét lại cờ `rival_not_retracted_by_gate`" },
  skipNewFactNotRejectedByGate: { id: "kb.learning-labels.skip-new-fact-not-rejected-by-gate", defaultMessage: "Dữ kiện mới không do cổng từ chối", description: "Lý do bỏ qua khi xét lại cờ `new_fact_not_rejected_by_gate`" },
  skipUnresolvableSubject: { id: "kb.learning-labels.skip-unresolvable-subject", defaultMessage: "Không xác định được đối tượng", description: "Lý do bỏ qua khi xét lại cờ `unresolvable_subject`" },
  componentRerank: { id: "kb.learning-labels.component-rerank", defaultMessage: "Bộ xếp hạng lại", description: "Tên thành phần truy xuất `rerank`" },
  componentEmbedding: { id: "kb.learning-labels.component-embedding", defaultMessage: "Mô hình nhúng (embedding)", description: "Tên thành phần truy xuất `embedding`" },
  componentStatusOk: { id: "kb.learning-labels.component-status-ok", defaultMessage: "Hoạt động", description: "Trạng thái thành phần `ok`" },
  componentStatusDegraded: { id: "kb.learning-labels.component-status-degraded", defaultMessage: "Lỗi tạm thời", description: "Trạng thái thành phần `degraded`" },
  componentStatusMisconfigured: { id: "kb.learning-labels.component-status-misconfigured", defaultMessage: "Cấu hình sai", description: "Trạng thái thành phần `misconfigured`" },
  componentStatusOff: { id: "kb.learning-labels.component-status-off", defaultMessage: "Đang tắt", description: "Trạng thái thành phần `off`" },
  componentStatusUnknown: { id: "kb.learning-labels.component-status-unknown", defaultMessage: "Chưa có quan sát", description: "Trạng thái thành phần `unknown`" },
  healthOk: { id: "kb.learning-labels.health-ok", defaultMessage: "Bình thường", description: "Lý do sức khoẻ thành phần `ok`" },
  healthConfig: { id: "kb.learning-labels.health-config", defaultMessage: "Cấu hình máy chủ xếp hạng sai (thiếu URL hoặc URL có /rerank)", description: "Lý do sức khoẻ thành phần `config`" },
  healthHttp404: { id: "kb.learning-labels.health-http404", defaultMessage: "Sai đường dẫn hoặc model", description: "Lý do sức khoẻ thành phần `http_404`" },
  healthHttp400: { id: "kb.learning-labels.health-http400", defaultMessage: "Thiếu model", description: "Lý do sức khoẻ thành phần `http_400`" },
  healthHttp422: { id: "kb.learning-labels.health-http422", defaultMessage: "Sai kiểu máy chủ (tei/vllm)", description: "Lý do sức khoẻ thành phần `http_422`" },
  healthShape: { id: "kb.learning-labels.health-shape", defaultMessage: "Máy chủ trả dữ liệu sai dạng", description: "Lý do sức khoẻ thành phần `shape`" },
  healthDimension: { id: "kb.learning-labels.health-dimension", defaultMessage: "Số chiều vector không khớp", description: "Lý do sức khoẻ thành phần `dimension`" },
  healthTimeout: { id: "kb.learning-labels.health-timeout", defaultMessage: "Quá thời gian chờ", description: "Lý do sức khoẻ thành phần `timeout`" },
  healthConnection: { id: "kb.learning-labels.health-connection", defaultMessage: "Không kết nối được máy chủ", description: "Lý do sức khoẻ thành phần `connection`" },
  healthStatus: { id: "kb.learning-labels.health-status", defaultMessage: "Máy chủ trả mã lỗi", description: "Lý do sức khoẻ thành phần `status`" },
  healthBlocked: { id: "kb.learning-labels.health-blocked", defaultMessage: "Lời gọi bị chặn bởi cổng mạng", description: "Lý do sức khoẻ thành phần `blocked`" },
  healthBody: { id: "kb.learning-labels.health-body", defaultMessage: "Phản hồi không đọc được", description: "Lý do sức khoẻ thành phần `body`" },
  healthError: { id: "kb.learning-labels.health-error", defaultMessage: "Lỗi không xác định", description: "Lý do sức khoẻ thành phần `error`" },
  healthBackendOff: { id: "kb.learning-labels.health-backend-off", defaultMessage: "Đã tắt trong cấu hình", description: "Lý do sức khoẻ thành phần `backend_off`" },
  healthNotProbedLocal: { id: "kb.learning-labels.health-not-probed-local", defaultMessage: "Chưa kiểm trên máy này", description: "Lý do sức khoẻ thành phần `not_probed_local`" },
  healthNotObserved: { id: "kb.learning-labels.health-not-observed", defaultMessage: "Chưa có lượt nào dùng tới", description: "Lý do sức khoẻ thành phần `not_observed`" },
  healthProbeError: { id: "kb.learning-labels.health-probe-error", defaultMessage: "Kiểm thử lỗi", description: "Lý do sức khoẻ thành phần `probe_error`" },
  httpN: { id: "kb.learning-labels.http-n", defaultMessage: "Máy chủ trả lỗi {code}", description: "Mã HTTP lạ" },
  errorRegressionCaseExists: { id: "kb.learning-labels.error-regression-case-exists", defaultMessage: "Câu này đã là ca kiểm.", description: "Câu lỗi theo mã của vòng học `REGRESSION_CASE_EXISTS`" },
  errorRedactionFailed: { id: "kb.learning-labels.error-redaction-failed", defaultMessage: "Không che được dữ liệu cá nhân của câu hỏi — chưa lưu ca kiểm. Thử lại sau.", description: "Câu lỗi theo mã của vòng học `REDACTION_FAILED`" },
  errorRegressionRunActive: { id: "kb.learning-labels.error-regression-run-active", defaultMessage: "Đang có một lần chạy chờ hoặc đang chạy — đợi lần đó xong.", description: "Câu lỗi theo mã của vòng học `REGRESSION_RUN_ACTIVE`" },
  errorRegressionQueueUnavailable: { id: "kb.learning-labels.error-regression-queue-unavailable", defaultMessage: "Không gửi được việc chạy vào hàng đợi — lần chạy được ghi là lỗi.", description: "Câu lỗi theo mã của vòng học `REGRESSION_QUEUE_UNAVAILABLE`" },
  errorReconcilePlanStale: { id: "kb.learning-labels.error-reconcile-plan-stale", defaultMessage: "Kế hoạch đã cũ (luật hoặc dữ liệu đã đổi) — hãy lập kế hoạch lại.", description: "Câu lỗi theo mã của vòng học `RECONCILE_PLAN_STALE`" },
  errorReconcilePlanNotFound: { id: "kb.learning-labels.error-reconcile-plan-not-found", defaultMessage: "Không tìm thấy kế hoạch — hãy lập kế hoạch lại.", description: "Câu lỗi theo mã của vòng học `RECONCILE_PLAN_NOT_FOUND`" },
});

const lookup = (table: Readonly<Record<string, string>>, v: string | null | undefined): string =>
  (v ? table[v] ?? v : "—");

// ── R-2 ──────────────────────────────────────────────────────────────────────

export const UNDIAGNOSED = "undiagnosed";
/** Nhóm "thiếu nội dung" (R-5) — mã của bộ luật `kb_unanswered_groups.fixture.json`. */
export const CONTENT_GAP_GROUP = "content_gap";

/**
 * Nhóm nguyên nhân dựng sẵn của bộ luật (`kb_unanswered_groups.fixture.json`): API chỉ trả
 * `label_vi` cố định ⇒ dịch theo `code` ở FE (#1673).
 */
const GROUP_LABELS: Readonly<Record<string, string>> = translatedTable({
  conflict_block: MSG.groupConflictBlock,
  conflict_real: MSG.groupConflictReal,
  retrieval_ranking: MSG.groupRetrievalRanking,
  no_diacritics: MSG.groupNoDiacritics,
  followup_gate: MSG.groupFollowupGate,
  redaction_masked_term: MSG.groupRedactionMaskedTerm,
  verifier_reject: MSG.groupVerifierReject,
  composer_declined: MSG.groupComposerDeclined,
  content_gap: MSG.groupContentGap,
  vague: MSG.groupVague,
  rerank_down: MSG.groupRerankDown,
  other: MSG.groupOther,
});

/**
 * Nhãn nhóm: mã dựng sẵn ⇒ bản dịch FE; mã tenant thêm vào bộ luật ⇒ nhãn API trả kèm; mã lạ ⇒
 * chính mã. `null` = dòng cũ chưa chẩn đoán.
 */
export function groupLabel(code: string | null | undefined, vocab: readonly KbUnansweredGroupDef[]): string {
  if (!code || code === UNDIAGNOSED) return t(MSG.undiagnosed);
  if (Object.prototype.hasOwnProperty.call(GROUP_LABELS, code)) return GROUP_LABELS[code];
  return vocab.find((g) => g.code === code)?.label ?? code;
}

/** Trạng thái bộ xếp hạng lại ghi trong trace (`backends.rerank` / `rerank_status`). */
export const TRACE_RERANK_LABELS: Readonly<Record<string, string>> = translatedTable({
  applied: MSG.rerankApplied,
  not_applied: MSG.rerankNotApplied,
  skipped: MSG.rerankSkipped,
  off: MSG.rerankOff,
  degraded: MSG.rerankDegraded,
  misconfigured: MSG.rerankMisconfigured,
});
export const traceRerankLabel = (v: string | null | undefined) => lookup(TRACE_RERANK_LABELS, v);

// ── R-3 ──────────────────────────────────────────────────────────────────────

export const EXPECTED_KIND_LABELS: Readonly<Record<KbRegressionExpectedKind, string>> = translatedTable({
  answer_from_document: MSG.expectedAnswerFromDocument,
  ask_back: MSG.expectedAskBack,
  refuse_correctly: MSG.expectedRefuseCorrectly,
});
export const expectedKindLabel = (v: string) => lookup(EXPECTED_KIND_LABELS, v);

export const RUN_STATUS_LABELS: Readonly<Record<KbRegressionRunStatus, string>> = translatedTable({
  queued: MSG.runStatusQueued,
  running: MSG.runStatusRunning,
  completed: MSG.runStatusCompleted,
  stopped: MSG.runStatusStopped,
  failed: MSG.runStatusFailed,
});
export const runStatusLabel = (v: string) => lookup(RUN_STATUS_LABELS, v);

export const RUN_STATUS_TONE: Readonly<Record<string, string>> = {
  queued: "bg-card-2 text-muted",
  running: "bg-status-info-bg text-status-info",
  completed: "bg-status-ok-bg text-status-ok",
  stopped: "bg-status-warn-bg text-status-warn",
  failed: "bg-status-err-bg text-status-err",
};

export const RUN_TRIGGER_LABELS: Readonly<Record<string, string>> = translatedTable({
  nightly: MSG.triggerNightly,
  manual: MSG.triggerManual,
});
export const runTriggerLabel = (v: string) => lookup(RUN_TRIGGER_LABELS, v);

export const STOP_REASON_LABELS: Readonly<Record<string, string>> = translatedTable({
  kill_switch: MSG.stopKillSwitch,
  time_budget: MSG.stopTimeBudget,
  dispatch_failed: MSG.stopDispatchFailed,
  ReplayIdentityUnavailable: MSG.stopReplayidentityunavailable,
});
export const stopReasonLabel = (v: string | null) => lookup(STOP_REASON_LABELS, v);

export const RESULT_OUTCOME_LABELS: Readonly<Record<string, string>> = translatedTable({
  pass: MSG.outcomePass,
  fail: MSG.outcomeFail,
  error: MSG.outcomeError,
});

/** `reason` của một kết quả — mã có hậu tố verdict (`expected_answer_got_<verdict>`). */
const RESULT_REASON_LABELS: Readonly<Record<string, string>> = translatedTable({
  answered: MSG.reasonAnswered,
  answered_without_expected_document: MSG.reasonAnsweredWithoutExpectedDocument,
  asked_back: MSG.reasonAskedBack,
  refused: MSG.reasonRefused,
  infra_error: MSG.reasonInfraError,
});
const RESULT_REASON_PREFIX: readonly [string, MessageDescriptor][] = [
  ["expected_answer_got_", MSG.prefAnswer],
  ["expected_ask_back_got_", MSG.prefAskBack],
  ["expected_refusal_got_", MSG.prefRefusal],
  ["transport_", MSG.prefTransport],
];
export function resultReasonLabel(v: string): string {
  if (RESULT_REASON_LABELS[v]) return RESULT_REASON_LABELS[v];
  for (const [prefix, label] of RESULT_REASON_PREFIX) {
    if (v.startsWith(prefix)) return `${t(label)} ${v.slice(prefix.length)}`;
  }
  return v;
}

/** Tỉ lệ 0..1 → "87,5 %"; `null` ⇒ "—" (chưa có ca nào được chấm). */
export function passRateText(rate: number | null | undefined): string {
  if (rate === null || rate === undefined) return "—";
  return `${fmtNumber(Math.round(rate * 1000) / 10)} %`;
}

// ── R-4 ──────────────────────────────────────────────────────────────────────

export const FAKE_REASON_LABELS: Readonly<Record<string, string>> = translatedTable({
  junk_attribute: MSG.fakeJunkAttribute,
  unmapped_attribute: MSG.fakeUnmappedAttribute,
  different_subject: MSG.fakeDifferentSubject,
  same_value_normalised: MSG.fakeSameValueNormalised,
});
export const fakeReasonLabel = (v: string) => lookup(FAKE_REASON_LABELS, v);

export const RECONCILE_OUTCOME_LABELS: Readonly<Record<string, string>> = translatedTable({
  closed: MSG.reconcileClosed,
  rolled_back_new_keyed_conflict: MSG.reconcileRolledBackNewKeyedConflict,
  conflict_not_open: MSG.reconcileConflictNotOpen,
  no_longer_fake: MSG.reconcileNoLongerFake,
  failed: MSG.reconcileFailed,
});
export const reconcileOutcomeLabel = (v: string) => lookup(RECONCILE_OUTCOME_LABELS, v);

export const RECONCILE_SKIP_LABELS: Readonly<Record<string, string>> = translatedTable({
  document_not_live: MSG.skipDocumentNotLive,
  section_retired: MSG.skipSectionRetired,
  other_open_conflict: MSG.skipOtherOpenConflict,
  no_scope: MSG.skipNoScope,
  would_conflict_with_published: MSG.skipWouldConflictWithPublished,
  sides_really_conflict: MSG.skipSidesReallyConflict,
  already_published: MSG.skipAlreadyPublished,
  rival_fact_missing: MSG.skipRivalFactMissing,
  rival_not_retracted_by_gate: MSG.skipRivalNotRetractedByGate,
  new_fact_not_rejected_by_gate: MSG.skipNewFactNotRejectedByGate,
  unresolvable_subject: MSG.skipUnresolvableSubject,
});
export const reconcileSkipLabel = (v: string) => lookup(RECONCILE_SKIP_LABELS, v);

// ── R-6 ──────────────────────────────────────────────────────────────────────

export const COMPONENT_LABELS: Readonly<Record<string, string>> = translatedTable({
  rerank: MSG.componentRerank,
  embedding: MSG.componentEmbedding,
});
export const componentLabel = (v: string) => lookup(COMPONENT_LABELS, v);

export const COMPONENT_STATUS_LABELS: Readonly<Record<KbComponentStatus, string>> = translatedTable({
  ok: MSG.componentStatusOk,
  degraded: MSG.componentStatusDegraded,
  misconfigured: MSG.componentStatusMisconfigured,
  off: MSG.componentStatusOff,
  unknown: MSG.componentStatusUnknown,
});
export const componentStatusLabel = (v: string) => lookup(COMPONENT_STATUS_LABELS, v);

export const COMPONENT_STATUS_TONE: Readonly<Record<string, string>> = {
  ok: "bg-status-ok-bg text-status-ok",
  degraded: "bg-status-err-bg text-status-err",
  misconfigured: "bg-status-err-bg text-status-err",
  off: "bg-card-2 text-muted",
  unknown: "bg-card-2 text-muted",
};

/** Câu theo `reason` (handoff stage-1 rerank). Mã `http_<n>` khác ⇒ "Máy chủ trả lỗi n". */
const HEALTH_REASON_LABELS: Readonly<Record<string, string>> = translatedTable({
  ok: MSG.healthOk,
  config: MSG.healthConfig,
  http_404: MSG.healthHttp404,
  http_400: MSG.healthHttp400,
  http_422: MSG.healthHttp422,
  shape: MSG.healthShape,
  dimension: MSG.healthDimension,
  timeout: MSG.healthTimeout,
  connection: MSG.healthConnection,
  status: MSG.healthStatus,
  blocked: MSG.healthBlocked,
  body: MSG.healthBody,
  error: MSG.healthError,
  backend_off: MSG.healthBackendOff,
  not_probed_local: MSG.healthNotProbedLocal,
  not_observed: MSG.healthNotObserved,
  probe_error: MSG.healthProbeError,
});
export function healthReasonLabel(v: string): string {
  if (HEALTH_REASON_LABELS[v]) return HEALTH_REASON_LABELS[v];
  const http = /^http_(\d{3})$/.exec(v);
  return http ? t(MSG.httpN, { code: http[1] }) : v;
}

// ── Lỗi ──────────────────────────────────────────────────────────────────────

const ERROR_MESSAGES: Readonly<Record<string, string>> = translatedTable({
  REGRESSION_CASE_EXISTS: MSG.errorRegressionCaseExists,
  REDACTION_FAILED: MSG.errorRedactionFailed,
  REGRESSION_RUN_ACTIVE: MSG.errorRegressionRunActive,
  REGRESSION_QUEUE_UNAVAILABLE: MSG.errorRegressionQueueUnavailable,
  RECONCILE_PLAN_STALE: MSG.errorReconcilePlanStale,
  RECONCILE_PLAN_NOT_FOUND: MSG.errorReconcilePlanNotFound,
});

/**
 * Mã lỗi của các route này. FastAPI bọc `{detail:{error}}`; riêng 503 của "Chạy ngay" trả
 * thẳng `{error}` (JSONResponse) — đọc cả hai dạng, KHÔNG đọc câu chữ.
 */
export function learningErrorCode(err: unknown): string | null {
  if (!(err instanceof ApiError) || !err.body) return null;
  try {
    const parsed = JSON.parse(err.body) as { error?: unknown; detail?: { error?: unknown } };
    const code = typeof parsed.detail === "object" && parsed.detail ? parsed.detail.error : parsed.error;
    return typeof code === "string" ? code : null;
  } catch {
    return null;
  }
}

export function learningErrorMessage(err: unknown, fallback: string): string {
  const code = learningErrorCode(err);
  if (code && ERROR_MESSAGES[code]) return ERROR_MESSAGES[code];
  return faqErrorMessage(err, fallback);
}
