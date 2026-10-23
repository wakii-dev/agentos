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

/**
 * Chữ cho từng lý do chờ. Khoá = vốn từ `ProcessIrPendingReason` của hợp đồng
 * (`contracts/schemas/process-ir.schema.json`); test so với client TS sinh ra để không lệch.
 */
export const PENDING_REASON_COPY: Record<string, string> = {
  rule_not_expressible: "Hệ thống chưa chuyển được quy tắc này thành bước chạy được.",
  rule_needs_values: "Quy tắc cần thêm giá trị cụ thể (ngưỡng, danh sách…) mới chạy được.",
  schema_invalid: "Mô tả của bước này chưa đủ rõ để dựng.",
  evidence_missing: "Chưa tìm thấy chỗ bạn nói điều này trong hội thoại hay file mẫu.",
  rule_no_effect: "Chạy thử trên file mẫu, quy tắc không làm thay đổi dòng nào.",
  column_missing: "Bước này dùng một cột không có trong file mẫu.",
  business_check_failed: "Bước này chưa khớp với cách bạn mô tả (khoá đối soát, dung sai hoặc cách ghép bảng).",
  nothing_extracted: "Chưa nhận ra bước xử lý nào trong mô tả — hãy kể lần lượt từng bước để dựng quy trình.",
  sample_unbound: "Chưa rõ nguồn này dùng file mẫu nào trong các file bạn đã tải lên.",
  ir_field_ungrounded: "Có một giá trị trong bước này chưa thấy bạn nói hay có trong file mẫu — cần bạn xác nhận.",
  executor_error: "Chạy thử trên file mẫu, bước này báo lỗi — xem câu hỏi để biết lỗi gì.",
};

/** Lý do lạ (server mới hơn Portal) ⇒ vẫn nói bước đang chờ, không giấu, không hiện chuỗi máy. */
export const PENDING_REASON_FALLBACK = "Bước này chưa dựng được.";

export function pendingReasonLabel(reason: string | undefined): string {
  return (reason && PENDING_REASON_COPY[reason]) || PENDING_REASON_FALLBACK;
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
    return { status: "no_rows", label: "Chưa kiểm được trên file mẫu — file không có dòng dữ liệu." };
  }
  if (status === "skipped_upstream_pending") {
    return { status: "skipped", label: "Chưa chạy thử trên file mẫu — bước phía trước còn chờ bạn trả lời." };
  }
  const before = rowCount(node.rows_before);
  const after = rowCount(node.rows_after);
  if (before === null || after === null) {
    return status ? { status: "unknown", label: "Chưa đọc được kết quả chạy trên file mẫu." } : null;
  }
  const counts = `${before.toLocaleString("vi-VN")} → ${after.toLocaleString("vi-VN")} dòng`;
  if (status === "fail") return { status: "fail", label: `Chạy trên file mẫu lỗi (${counts}).` };
  if (status === "pass") return { status: "pass", label: `Chạy trên file mẫu: ${counts}.` };
  return { status: "unknown", label: `Chạy trên file mẫu: ${counts} — chưa rõ kết quả.` };
}

export function graphNode(draft: TeachDraft | null, id: string): TeachGraphNode | undefined {
  return graphNodes(draft).find((node) => node.id === id);
}
