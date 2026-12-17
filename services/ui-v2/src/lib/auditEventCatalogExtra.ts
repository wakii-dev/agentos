/**
 * Nhãn bổ sung cho các loại sự kiện nhật ký (#1769) mà bản quét hợp đồng cũ bỏ sót: ghi qua
 * `audit_admin_write(…)` / `_audit_schedule(…)`, `store.audit(event_type="awaiting_login")`, công cụ vận
 * hành `scripts/kb_reset.py`, và các trạng thái vòng đời sinh qua f-string (`step.{status}`,
 * `edge.job.{status}`, `run.{status}`). Cùng mẫu với `auditEventCatalog.ts` (tách file để giữ ≤ 500 dòng);
 * `auditEventCatalog.ts` trải `EXTRA_EVENT_META` vào `CATALOG_EVENT_META`. Hợp đồng: `auditEventCatalog.test.ts`.
 * Bản dịch EN: `src/i18n/en/admin.json`.
 */
import { defineMessages } from "@/lib/i18n";
import type { CatalogSeverity } from "@/lib/auditEventCatalog";
import { TICKET_EVENT_META } from "@/lib/auditEventCatalogTicket";
import { WORK_INTAKE_EVENT_META } from "@/lib/auditEventCatalogWorkIntake";

const M = defineMessages({
  approvalSelfDecided: { id: "admin.audit.event.approval-self-decided", defaultMessage: "Người khởi tự quyết phiếu của mình", description: "Nhãn loại sự kiện nhật ký `approval.self_decided`" },
  adminApprovalSelfDecisionSet: { id: "admin.audit.event.admin-approval-self-decision-set", defaultMessage: "Đặt cho người khởi tự quyết phiếu", description: "Nhãn loại sự kiện nhật ký `admin.approval_self_decision.set`" },
  approvalStepPolicyChanged: { id: "admin.audit.event.approval-step-policy-changed", defaultMessage: "Đổi chế độ tự duyệt của bước", description: "Nhãn loại sự kiện nhật ký `approval.step_policy.changed` (#2285)" },
  approvalStepPolicyNeedsReview: { id: "admin.audit.event.approval-step-policy-needs-review", defaultMessage: "Luật tự duyệt cần xem lại", description: "Nhãn loại sự kiện nhật ký `approval.step_policy.needs_review` (#2285)" },
  approvalStepPolicyNeedsAttention: { id: "admin.audit.event.approval-step-policy-needs-attention", defaultMessage: "Luật tự duyệt cần chú ý", description: "Nhãn loại sự kiện nhật ký `approval.step_policy.needs_attention` (#2285)" },
  approvalStepPolicySkipped: { id: "admin.audit.event.approval-step-policy-skipped", defaultMessage: "Không tự duyệt theo luật, chờ người duyệt", description: "Nhãn loại sự kiện nhật ký `approval.step_policy.skipped` (#2285)" },
  approvalAutoRuleRetired: { id: "admin.audit.event.approval-auto-rule-retired", defaultMessage: "Tắt luật tự duyệt cũ", description: "Nhãn loại sự kiện nhật ký `approval.auto_rule.retired` (#2285)" },
  approvalApproverMissing: { id: "admin.audit.event.approval-approver-missing", defaultMessage: "Không tạo phiếu: người duyệt được giao không hợp lệ", description: "Nhãn loại sự kiện nhật ký `approval.approver_missing` (#1845): bước duyệt giao cho một người (vd Monitor của ticket) nhưng người đó không có tài khoản hoặc thiếu quyền duyệt" },
  approvalFilePreviewed: { id: "admin.audit.event.approval-file-previewed", defaultMessage: "Xem trước tệp sẽ đính kèm của phiếu duyệt", description: "Nhãn loại sự kiện nhật ký `approval.file_previewed` (spec run-form-inputs-image-preview R-6): người duyệt mở xem một tệp (vd ảnh bằng chứng) mà việc duyệt sẽ đính kèm" },
  approvalMailBodyViewed: { id: "admin.audit.event.approval-mail-body-viewed", defaultMessage: "Đọc nội dung mail của phiếu duyệt gửi thư", description: "Nhãn loại sự kiện nhật ký `approval.mail_body_viewed` (spec approval-mail-row-reject-note R-10): người duyệt mở đọc phần nội dung thư sẽ gửi; nhật ký chỉ ghi mã phiếu" },
  pageShotCapture: { id: "admin.audit.event.page-shot-capture", defaultMessage: "Chụp ảnh trang web", description: "Nhãn loại sự kiện nhật ký `page_shot.capture`" },
  awaitingLogin: { id: "admin.audit.event.awaiting-login", defaultMessage: "Chờ đăng nhập trên máy", description: "Nhãn loại sự kiện nhật ký `awaiting_login`" },
  kbCategoryWrite: { id: "admin.audit.event.kb-category-write", defaultMessage: "Lưu danh mục văn bản", description: "Nhãn loại sự kiện nhật ký `kb.category.write`" },
  kbCollectionCreate: { id: "admin.audit.event.kb-collection-create", defaultMessage: "Tạo bộ sưu tập văn bản", description: "Nhãn loại sự kiện nhật ký `kb.collection.create`" },
  kbDocumentLink: { id: "admin.audit.event.kb-document-link", defaultMessage: "Thêm văn bản từ đường dẫn", description: "Nhãn loại sự kiện nhật ký `kb.document.link`" },
  kbDocumentOcrTextRead: { id: "admin.audit.event.kb-document-ocr-text-read", defaultMessage: "Xem chữ đọc từ ảnh của văn bản", description: "Nhãn loại sự kiện nhật ký `kb.document.ocr_text.read`" },
  kbDocumentPatch: { id: "admin.audit.event.kb-document-patch", defaultMessage: "Sửa thông tin văn bản", description: "Nhãn loại sự kiện nhật ký `kb.document.patch`" },
  kbResetApply: { id: "admin.audit.event.kb-reset-apply", defaultMessage: "Xóa sạch kho văn bản (công cụ vận hành)", description: "Nhãn loại sự kiện nhật ký `kb.reset.apply`" },
  kbScopeWrite: { id: "admin.audit.event.kb-scope-write", defaultMessage: "Lưu phạm vi áp dụng của văn bản", description: "Nhãn loại sự kiện nhật ký `kb.scope.write`" },
  scheduleCreated: { id: "admin.audit.event.schedule-created", defaultMessage: "Tạo lịch chạy", description: "Nhãn loại sự kiện nhật ký `schedule.created`" },
  scheduleUpdated: { id: "admin.audit.event.schedule-updated", defaultMessage: "Sửa lịch chạy", description: "Nhãn loại sự kiện nhật ký `schedule.updated`" },
  scheduleDeleted: { id: "admin.audit.event.schedule-deleted", defaultMessage: "Xóa lịch chạy", description: "Nhãn loại sự kiện nhật ký `schedule.deleted`" },
  runRerunRequested: { id: "admin.audit.event.run-rerun-requested", defaultMessage: "Chạy lại ca làm", description: "Nhãn loại sự kiện nhật ký `run.rerun_requested` (spec run-rerun R-8): người dùng chạy lại một ca đã kết thúc" },
  runPending: { id: "admin.audit.event.run-pending", defaultMessage: "Ca làm chờ chạy", description: "Nhãn loại sự kiện nhật ký `run.pending`" },
  stepRunning: { id: "admin.audit.event.step-running", defaultMessage: "Bước đang chạy", description: "Nhãn loại sự kiện nhật ký `step.running`" },
  stepSkipped: { id: "admin.audit.event.step-skipped", defaultMessage: "Bước bị bỏ qua", description: "Nhãn loại sự kiện nhật ký `step.skipped`" },
  stepDegraded: { id: "admin.audit.event.step-degraded", defaultMessage: "Bước dừng có lý do", description: "Nhãn loại sự kiện nhật ký `step.degraded`" },
  edgeJobRunning: { id: "admin.audit.event.edge-job-running", defaultMessage: "Thiết bị đang làm việc", description: "Nhãn loại sự kiện nhật ký `edge.job.running`" },
  edgeJobDegraded: { id: "admin.audit.event.edge-job-degraded", defaultMessage: "Thiết bị dừng việc có lý do", description: "Nhãn loại sự kiện nhật ký `edge.job.degraded`" },
  // spec cross-tenant-staff R-8 / R-12 — "Nhân sự của phòng".
  peopleCrossTenantGranted: { id: "admin.audit.event.people-cross-tenant-granted", defaultMessage: "Cấp quyền làm việc ở đơn vị khác", description: "Nhãn loại sự kiện nhật ký `people.cross_tenant.granted`" },
  peopleCrossTenantRevoked: { id: "admin.audit.event.people-cross-tenant-revoked", defaultMessage: "Gỡ quyền làm việc ở đơn vị khác", description: "Nhãn loại sự kiện nhật ký `people.cross_tenant.revoked`" },
  peopleCrossTenantUsed: { id: "admin.audit.event.people-cross-tenant-used", defaultMessage: "Dùng mã truy cập/phiên của đơn vị gốc ở đơn vị khác", description: "Nhãn loại sự kiện nhật ký `people.cross_tenant.used`" },
  peopleCrossTenantNotified: { id: "admin.audit.event.people-cross-tenant-notified", defaultMessage: "Gửi tin FPT Chat báo cấp/gỡ quyền làm việc ở đơn vị khác", description: "Nhãn loại sự kiện nhật ký `people.cross_tenant.notified`" },
  // spec platform-feedback 1c/1d (R-21, R-22) — lead mảng xem báo cáo; team AI xuất Excel/CSV.
  feedbackViewedByDomainLead: { id: "admin.audit.event.feedback-viewed-by-domain-lead", defaultMessage: "Lead mảng xem báo lỗi & góp ý của người cùng mảng", description: "Nhãn loại sự kiện nhật ký `feedback.viewed_by_domain_lead` (spec platform-feedback R-21): lead mở chi tiết hoặc tải tệp của báo cáo không phải của mình" },
  feedbackExported: { id: "admin.audit.event.feedback-exported", defaultMessage: "Xuất danh sách báo lỗi & góp ý", description: "Nhãn loại sự kiện nhật ký `feedback.exported` (spec platform-feedback R-22): team AI tải tệp Excel/CSV" },
  // Loại sự kiện BE ghi nhưng thiếu nhãn (phát hiện khi chạy RUN_CI, #2436).
  adminMcpToolApprove: { id: "admin.audit.event.admin-mcp-tool-approve", defaultMessage: "Duyệt công cụ bị giữ lại", description: "Nhãn loại sự kiện nhật ký `admin.mcp.tool_approve` (#3140): quản trị duyệt định nghĩa công cụ đã xem" },
  mcpFileOutbound: { id: "admin.audit.event.mcp-file-outbound", defaultMessage: "Gửi tệp sang hệ thống ngoài", description: "Nhãn loại sự kiện nhật ký `mcp.file.outbound` (tools/mcp_file_input.py): nền tảng gửi một tệp (theo tham chiếu) cho công cụ ghi của hệ thống ngoài" },
  objectRefWritten: { id: "admin.audit.event.object-ref-written", defaultMessage: "Ghi tham chiếu đối tượng", description: "Nhãn loại sự kiện nhật ký `object.ref.written`" },
  notifyBotSet: { id: "admin.audit.event.notify-bot-set", defaultMessage: "Đổi cấu hình bot thông báo", description: "Nhãn loại sự kiện nhật ký `notify.bot.set`" },
  notifyRunFailedAlert: { id: "admin.audit.event.notify-run-failed-alert", defaultMessage: "Báo chủ ca làm khi ca chạy theo lịch thất bại", description: "Nhãn loại sự kiện nhật ký `notify.run_failed_alert` (run_failure_alert.py): báo qua FPT Chat cho chủ ca làm một lần khi ca do lịch khởi chạy kết thúc lỗi" },
  packCatalogReseed: { id: "admin.audit.event.pack-catalog-reseed", defaultMessage: "Cập nhật khai báo công cụ của gói theo hợp đồng nền tảng", description: "Nhãn loại sự kiện nhật ký `pack.catalog.reseed` (workforce_seed/pack_tools.py): dòng công cụ được seed từ hợp đồng được ghi lại theo hợp đồng hiện tại" },
  scheduleSkipped: { id: "admin.audit.event.schedule-skipped", defaultMessage: "Bỏ qua lần chạy theo lịch", description: "Nhãn loại sự kiện nhật ký `schedule.skipped` (schedule_skip.py): lịch không khởi chạy vì trong ngày đã có ca chạy tay thành công" },
  sessionRefreshed: { id: "admin.audit.event.session-refreshed", defaultMessage: "Làm mới phiên đăng nhập", description: "Nhãn loại sự kiện nhật ký `session.refreshed` (routes_runtime_sessions.py): máy chạy ghi lại phiên đăng nhập đã làm mới" },
  sessionApiRead: { id: "admin.audit.event.session-api-read", defaultMessage: "Đọc dữ liệu cổng bằng phiên đăng nhập của người chạy", description: "Nhãn loại sự kiện nhật ký `session_api.read` (activities/portal_session_api.py): đọc API JSON của cổng bằng phiên đăng nhập của chính người chạy" },
  workflowPriorTableReused: { id: "admin.audit.event.workflow-prior-table-reused", defaultMessage: "Dùng lại bảng kết quả của ca làm trước", description: "Nhãn loại sự kiện nhật ký `workflow.prior_table_reused` (activities/prior_run_table.py): dùng bảng kết quả của ca trước cùng quy trình, cùng mã tra cứu" },
  workflowTextEdited: { id: "admin.audit.event.workflow-text-edited", defaultMessage: "Sửa câu chữ quy trình", description: "Nhãn loại sự kiện nhật ký `workflow.text_edited` (api/_workflows_text_edit.py): sửa câu chữ hiển thị, xuất bản thành version mới" },
  workflowSourceEdited: { id: "admin.audit.event.workflow-source-edited", defaultMessage: "Sửa bước quy trình từ bản nguồn", description: "Nhãn loại sự kiện nhật ký `workflow.source_edited` (api/_workflows_source_edit.py): sửa bước từ bản nguồn dạng pack, xuất bản thành version mới" },
});

const EXTRA_OWN_META = {
  "approval.approver_missing": { label: M.approvalApproverMissing, severity: "err" },
  "approval.file_previewed": { label: M.approvalFilePreviewed, severity: "ok" },
  "approval.mail_body_viewed": { label: M.approvalMailBodyViewed, severity: "ok" },
  "awaiting_login": { label: M.awaitingLogin, severity: "warn" },
  "kb.category.write": { label: M.kbCategoryWrite, severity: "ok" },
  "kb.collection.create": { label: M.kbCollectionCreate, severity: "ok" },
  "kb.document.link": { label: M.kbDocumentLink, severity: "ok" },
  "kb.document.ocr_text.read": { label: M.kbDocumentOcrTextRead, severity: "ok" },
  "kb.document.patch": { label: M.kbDocumentPatch, severity: "ok" },
  "kb.reset.apply": { label: M.kbResetApply, severity: "warn" },
  "kb.scope.write": { label: M.kbScopeWrite, severity: "ok" },
  "object.ref.written": { label: M.objectRefWritten, severity: "ok" },
  "schedule.created": { label: M.scheduleCreated, severity: "ok" },
  "schedule.updated": { label: M.scheduleUpdated, severity: "ok" },
  "schedule.deleted": { label: M.scheduleDeleted, severity: "warn" },
  "run.pending": { label: M.runPending, severity: "ok" },
  "run.rerun_requested": { label: M.runRerunRequested, severity: "ok" },
  "step.running": { label: M.stepRunning, severity: "ok" },
  "step.skipped": { label: M.stepSkipped, severity: "warn" },
  "step.degraded": { label: M.stepDegraded, severity: "warn" },
  "edge.job.running": { label: M.edgeJobRunning, severity: "ok" },
  "edge.job.degraded": { label: M.edgeJobDegraded, severity: "warn" },
  "people.cross_tenant.granted": { label: M.peopleCrossTenantGranted, severity: "ok" },
  "people.cross_tenant.revoked": { label: M.peopleCrossTenantRevoked, severity: "warn" },
  "people.cross_tenant.used": { label: M.peopleCrossTenantUsed, severity: "ok" },
  "people.cross_tenant.notified": { label: M.peopleCrossTenantNotified, severity: "ok" },
  "feedback.viewed_by_domain_lead": { label: M.feedbackViewedByDomainLead, severity: "ok" },
  "feedback.exported": { label: M.feedbackExported, severity: "ok" },
  "approval.step_policy.changed": { label: M.approvalStepPolicyChanged, severity: "ok" },
  "approval.step_policy.needs_review": { label: M.approvalStepPolicyNeedsReview, severity: "warn" },
  "approval.step_policy.needs_attention": { label: M.approvalStepPolicyNeedsAttention, severity: "warn" },
  "approval.step_policy.skipped": { label: M.approvalStepPolicySkipped, severity: "warn" },
  "approval.self_decided": { label: M.approvalSelfDecided, severity: "warn" },
  "admin.approval_self_decision.set": { label: M.adminApprovalSelfDecisionSet, severity: "warn" },
  "approval.auto_rule.retired": { label: M.approvalAutoRuleRetired, severity: "ok" },
  "admin.mcp.tool_approve": { label: M.adminMcpToolApprove, severity: "ok" },
  "mcp.file.outbound": { label: M.mcpFileOutbound, severity: "ok" },
  "notify.bot.set": { label: M.notifyBotSet, severity: "ok" },
  "notify.run_failed_alert": { label: M.notifyRunFailedAlert, severity: "warn" },
  "page_shot.capture": { label: M.pageShotCapture, severity: "ok" },
  "pack.catalog.reseed": { label: M.packCatalogReseed, severity: "ok" },
  "schedule.skipped": { label: M.scheduleSkipped, severity: "warn" },
  "session.refreshed": { label: M.sessionRefreshed, severity: "ok" },
  "session_api.read": { label: M.sessionApiRead, severity: "ok" },
  "workflow.prior_table_reused": { label: M.workflowPriorTableReused, severity: "ok" },
  "workflow.source_edited": { label: M.workflowSourceEdited, severity: "ok" },
  "workflow.text_edited": { label: M.workflowTextEdited, severity: "ok" },
} satisfies Record<string, { label: (typeof M)[keyof typeof M]; severity: CatalogSeverity }>;

// #2352: the ticket (and D32 work-intake) labels are typed by their own messages, so they merge after the check.
export const EXTRA_EVENT_META = { ...EXTRA_OWN_META, ...TICKET_EVENT_META, ...WORK_INTAKE_EVENT_META };
