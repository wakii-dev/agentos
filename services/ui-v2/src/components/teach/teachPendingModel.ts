/**
 * Node CHỜ + chạy khô của phiên dạy v2 (spec `teach-compose-v2` R-5 · R-6 · R-9; D-6 · D-7) —
 * **thuần**, không I/O. Chủ sở hữu DUY NHẤT của chữ tiếng Việt cho lý do chờ.
 *
 * Luật:
 *   • Bước chưa dựng được KHÔNG biến mất: server giữ nó đúng chỗ trong `current_graph` dưới
 *     dạng node `pending` (không có thao tác). Portal hiện nó như một bước "đang chờ bạn trả
 *     lời", kèm lý do + câu hỏi gắn đúng phần tử đó (`element_id` = id node).
 *   • Node chờ LUÔN là câu hỏi mở ⇒ khoá kích hoạt — cùng định nghĩa với cổng server
 *     `_teams_contract.open_rule_questions` (D-6, như REV3-7).
 *   • Trả lời đi qua HỘI THOẠI có sẵn — không có trình sửa thao tác (INV-2, ADR no-opchain).
 *   • Chạy khô: số dòng trước/sau trên file mẫu; `unverified_no_rows` nói thẳng "chưa kiểm
 *     được", KHÔNG hiện như đạt (rules §0 fail-loud).
 */
import type { TeachDraft, TeachGraphNode, TeachRuleQuestion } from "@/lib/teachApi";
import { fmtNumber } from "@/lib/format";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { copyTable } from "@/components/teach/teachLessonModel.messages";

/**
 * Chữ cho từng lý do chờ. Khoá = vốn từ `ProcessIrPendingReason` của hợp đồng
 * (`contracts/schemas/process-ir.schema.json`); test so với client TS sinh ra để không lệch.
 */
const REASON_MSG = defineMessages({
  rule_not_expressible: { id: "teach.pending-model.reason.rule-not-expressible", defaultMessage: "Hệ thống chưa chuyển được quy tắc này thành bước chạy được.", description: "Lý do bước đang chờ: quy tắc chưa biểu diễn được" },
  rule_needs_values: { id: "teach.pending-model.reason.rule-needs-values", defaultMessage: "Quy tắc cần thêm giá trị cụ thể (ngưỡng, danh sách…) mới chạy được.", description: "Lý do bước chờ: quy tắc thiếu giá trị cụ thể" },
  schema_invalid: { id: "teach.pending-model.reason.schema-invalid", defaultMessage: "Mô tả của bước này chưa đủ rõ để dựng.", description: "Lý do bước chờ: mô tả chưa đủ rõ" },
  evidence_missing: { id: "teach.pending-model.reason.evidence-missing", defaultMessage: "Chưa tìm thấy chỗ bạn nói điều này trong hội thoại hay file mẫu.", description: "Lý do bước chờ: thiếu căn cứ" },
  rule_no_effect: { id: "teach.pending-model.reason.rule-no-effect", defaultMessage: "Chạy thử trên file mẫu, quy tắc không làm thay đổi dòng nào.", description: "Lý do bước chờ: quy tắc không tác động dòng nào" },
  column_missing: { id: "teach.pending-model.reason.column-missing", defaultMessage: "Bước này dùng một cột không có trong file mẫu.", description: "Lý do bước chờ: thiếu cột" },
  business_check_failed: { id: "teach.pending-model.reason.business-check-failed", defaultMessage: "Bước này chưa khớp với cách bạn mô tả (khoá đối soát, dung sai hoặc cách ghép bảng).", description: "Lý do bước chờ: chưa khớp mô tả nghiệp vụ" },
  nothing_extracted: { id: "teach.pending-model.reason.nothing-extracted", defaultMessage: "Chưa nhận ra bước xử lý nào trong mô tả — hãy kể lần lượt từng bước để dựng quy trình.", description: "Lý do bước chờ: chưa nhận ra bước nào" },
  sample_unbound: { id: "teach.pending-model.reason.sample-unbound", defaultMessage: "Chưa rõ nguồn này dùng file mẫu nào trong các file bạn đã tải lên.", description: "Lý do bước chờ: chưa rõ file mẫu của nguồn" },
  ir_field_ungrounded: { id: "teach.pending-model.reason.ir-field-ungrounded", defaultMessage: "Có một giá trị trong bước này chưa thấy bạn nói hay có trong file mẫu — cần bạn xác nhận.", description: "Lý do bước chờ: giá trị chưa có căn cứ" },
  executor_error: { id: "teach.pending-model.reason.executor-error", defaultMessage: "Chạy thử trên file mẫu, bước này báo lỗi — xem câu hỏi để biết lỗi gì.", description: "Lý do bước chờ: chạy thử báo lỗi" },
});

const MSG = defineMessages({
  fallback: { id: "teach.pending-model.reason.fallback", defaultMessage: "Bước này chưa dựng được.", description: "Lý do bước chờ khi server trả lý do lạ" },
  dryNoRows: { id: "teach.pending-model.dry-run.no-rows", defaultMessage: "Chưa kiểm được trên file mẫu — file không có dòng dữ liệu.", description: "Chạy khô: file mẫu không có dòng" },
  drySkipped: { id: "teach.pending-model.dry-run.skipped", defaultMessage: "Chưa chạy thử trên file mẫu — bước phía trước còn chờ bạn trả lời.", description: "Chạy khô: bỏ qua vì bước trước đang chờ" },
  dryUnreadable: { id: "teach.pending-model.dry-run.unreadable", defaultMessage: "Chưa đọc được kết quả chạy trên file mẫu.", description: "Chạy khô: không đọc được kết quả" },
  dryCounts: { id: "teach.pending-model.dry-run.counts", defaultMessage: "{before} → {after} dòng", description: "Số dòng trước → sau trên file mẫu; số đã định dạng" },
  dryFail: { id: "teach.pending-model.dry-run.fail", defaultMessage: "Chạy trên file mẫu lỗi ({counts}).", description: "Chạy khô lỗi; {counts} = số dòng trước → sau" },
  dryPass: { id: "teach.pending-model.dry-run.pass", defaultMessage: "Chạy trên file mẫu: {counts}.", description: "Chạy khô đạt; {counts} = số dòng trước → sau" },
  dryUnknown: { id: "teach.pending-model.dry-run.unknown", defaultMessage: "Chạy trên file mẫu: {counts} — chưa rõ kết quả.", description: "Chạy khô trạng thái lạ; {counts} = số dòng" },
});

export const PENDING_REASON_COPY: Readonly<Record<string, string>> = copyTable(REASON_MSG);

/** Lý do lạ (server mới hơn Portal) ⇒ vẫn nói bước đang chờ, không giấu, không hiện chuỗi máy. */
export const PENDING_REASON_FALLBACK: MessageDescriptor = MSG.fallback;

export function pendingReasonLabel(reason: string | undefined): string {
  return (reason && PENDING_REASON_COPY[reason]) || t(PENDING_REASON_FALLBACK);
}

export function isPendingNode(node: TeachGraphNode | undefined | null): boolean {
  return Boolean(node) && (node!.kind === "pending" || node!.status === "pending");
}

function graphNodes(draft: TeachDraft | null): TeachGraphNode[] {
  const nodes = draft?.current_graph?.nodes;
  return Array.isArray(nodes) ? nodes.filter((node) => node && typeof node.id === "string") : [];
}

export function pendingNodes(draft: TeachDraft | null): TeachGraphNode[] {
  return graphNodes(draft).filter(isPendingNode);
}

function nodeQuestionText(node: TeachGraphNode): string {
  const raw = node.question;
  return (typeof raw === "string" ? raw : raw?.text ?? "").trim();
}

/** Câu hỏi gắn với một phần tử (node): câu trên chính node + `rule_questions` cùng `element_id`. */
export function elementQuestions(draft: TeachDraft | null, nodeId: string): string[] {
  const node = graphNodes(draft).find((item) => item.id === nodeId);
  const attached = (draft?.team_proposal?.rule_questions ?? [])
    .filter((item) => item?.element_id === nodeId)
    .map((item) => (item.question ?? "").trim());
  return [...new Set([node ? nodeQuestionText(node) : "", ...attached].filter((text) => text !== ""))];
}

/** Id các node của bản nháp — câu hỏi có `element_id` trỏ tới đây được hiện TRÊN bước đó. */
export function graphNodeIds(draft: TeachDraft | null): Set<string> {
  return new Set(graphNodes(draft).map((node) => node.id));
}

/**
 * Node chờ dưới dạng câu hỏi mở (D-6: luôn chặn). Bỏ node đã có câu hỏi chặn cùng
 * `element_id` trong `rule_questions` — một bước, một câu hỏi được đếm.
 */
export function pendingQuestions(draft: TeachDraft | null, alreadyOpen: TeachRuleQuestion[]): TeachRuleQuestion[] {
  const covered = new Set(alreadyOpen.map((item) => item.element_id).filter(Boolean));
  return pendingNodes(draft)
    .filter((node) => !covered.has(node.id))
    .map((node) => ({
      kind: "pending",
      reason: node.reason,
      question: nodeQuestionText(node) || pendingReasonLabel(node.reason),
      element_id: node.id,
    }));
}

/** Một bước đang chờ, đã sẵn sàng để hiển thị. */
export interface TeachPendingView {
  reason: string;
  reasonLabel: string;
  /** Câu bạn đã nói làm căn cứ cho bước này (bằng chứng đầu tiên có trích dẫn). */
  quote: string;
}

export function pendingView(node: TeachGraphNode): TeachPendingView {
  const quote = (node.evidence ?? []).map((item) => (item?.quote ?? "").trim()).find((text) => text !== "") ?? "";
  return { reason: node.reason ?? "", reasonLabel: pendingReasonLabel(node.reason), quote };
}

/** Loại bước dự kiến của node chờ (kind IR) → loại kỹ năng để dùng chung nhãn. */
const IR_KIND_TO_SKILL: Record<string, string> = {
  clean: "transform", merge_concat: "transform", join: "transform", aggregate: "transform",
  reconcile: "reconcile", output: "report", notification: "notify", approval: "approval",
};

export function pendingSkillType(node: TeachGraphNode): string | undefined {
  const kind = node.expected_kind;
  return kind ? IR_KIND_TO_SKILL[kind] ?? kind : undefined;
}

/** Kết quả chạy khô của một bước trên file mẫu. */
export interface TeachDryRunView {
  /** `pass` | `fail` | `no_rows` | `skipped` | `unknown`. */
  status: string;
  label: string;
}

function rowCount(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : null;
}

/** Chạy khô của node; node không có kết quả chạy khô (phiên v1) ⇒ `null`. */
export function dryRunView(node: TeachGraphNode | undefined): TeachDryRunView | null {
  if (!node) return null;
  const status = node.dry_run_status;
  if (status === "unverified_no_rows") {
    return { status: "no_rows", label: t(MSG.dryNoRows) };
  }
  if (status === "skipped_upstream_pending") {
    return { status: "skipped", label: t(MSG.drySkipped) };
  }
  const before = rowCount(node.rows_before);
  const after = rowCount(node.rows_after);
  if (before === null || after === null) {
    return status ? { status: "unknown", label: t(MSG.dryUnreadable) } : null;
  }
  const counts = t(MSG.dryCounts, { before: fmtNumber(before), after: fmtNumber(after) });
  if (status === "fail") return { status: "fail", label: t(MSG.dryFail, { counts }) };
  if (status === "pass") return { status: "pass", label: t(MSG.dryPass, { counts }) };
  return { status: "unknown", label: t(MSG.dryUnknown, { counts }) };
}

export function graphNode(draft: TeachDraft | null, id: string): TeachGraphNode | undefined {
  return graphNodes(draft).find((node) => node.id === id);
}
