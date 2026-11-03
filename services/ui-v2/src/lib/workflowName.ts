/**
 * Tên hiển thị của một quy trình (#1778): backend có thể trả `name` rỗng (seed/dữ liệu cũ). Tiêu đề rỗng làm thẻ và
 * trang chi tiết không nhận ra được là quy trình nào, nên dùng tên dự phòng có nghĩa kèm mã ngắn. MỘT chỗ cho
 * thẻ danh sách, trang chi tiết, trang chạy và trang chi tiết đã kích hoạt.
 */
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  unnamed: { id: "work.workflows.unnamed", defaultMessage: "Quy trình chưa đặt tên ({id})", description: "Tên hiển thị của quy trình không có tên; {id} = mã quy trình (rút gọn nếu dài)" },
});

const MAX_ID = 24;

/** Mã ngắn để nhận ra quy trình: giữ nguyên nếu ≤ 24 ký tự, dài hơn thì "…" + 12 ký tự cuối. */
export function shortWorkflowId(id: string): string {
  return id.length > MAX_ID ? `…${id.slice(-12)}` : id;
}

export interface WorkflowDisplayName {
  text: string;
  /** `true` = tên người dùng đặt (nội dung người dùng, không dịch); `false` = tên dự phòng do hệ thống soạn. */
  isUserContent: boolean;
}

/**
 * MỘT đường duy nhất cho chữ "tên quy trình" ở mọi màn (#1778, #1781): có tên ⇒ tên đó; rỗng ⇒ tên dự phòng
 * kèm mã; rỗng và cũng không có mã ⇒ "—". Mọi nơi hiển thị / xuất CSV / lọc theo tên quy trình đi qua đây.
 */
export function workflowDisplayName(name: string | null | undefined, id?: string | null): WorkflowDisplayName {
  const trimmed = (name ?? "").trim();
  if (trimmed) return { text: trimmed, isUserContent: true };
  const code = (id ?? "").trim();
  if (!code) return { text: "—", isUserContent: false };
  return { text: t(MSG.unnamed, { id: shortWorkflowId(code) }), isUserContent: false };
}
