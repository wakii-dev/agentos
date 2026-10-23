/**
 * Người nhận tin FPT Chat của một quy trình — `GET/PUT /workflows/{wf}/notify-recipients`
 * (spec `teach-recorded-workflow-e2e` R-15 · D-12; hợp đồng `NotifyRecipient*`; BE
 * `services/api/routes_notify_recipients.py`).
 *
 * Người nhận mặc định = chủ lượt chạy (ngầm, server tự ghi dòng `owner`). PUT gửi DANH
 * SÁCH ĐẦY ĐỦ người nhận THÊM của một bước `notify`; gửi cho người khác chủ là ghi L3 ra
 * ngoài ⇒ cổng duyệt khi chốt phiên bản (`requires_activation_approval`).
 *
 * Mọi request qua `lib/http.ts::call` (rules §3.7).
 */
import { call } from "@/lib/http";

export interface NotifyRecipient {
  step_id: string;
  email: string;
  role: "owner" | "extra";
  status: "active" | "removed";
  added_by?: string | null;
  added_at?: string | null;
}

export interface NotifyRecipientList {
  workflow_id: string;
  items: NotifyRecipient[];
  /** Có bước notify gửi cho người khác chủ ⇒ cần bước duyệt trước khi gửi. */
  requires_activation_approval: boolean;
}

/** Hình dạng email tối thiểu — server vẫn là nơi kiểm cuối (422). */
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function isEmail(value: string): boolean {
  return EMAIL.test(value.trim());
}

/** Chuẩn hoá danh sách người nhận thêm: chữ thường, bỏ rỗng/trùng (server cũng làm vậy). */
export function normaliseEmails(emails: string[]): string[] {
  const out: string[] = [];
  for (const raw of emails) {
    const email = raw.trim().toLowerCase();
    if (email && !out.includes(email)) out.push(email);
  }
  return out;
}

/** Các bước notify của quy trình — suy từ dòng `owner` server trả về (mỗi bước một dòng). */
export function notifyStepIds(list: NotifyRecipientList): string[] {
  return [...new Set(list.items.map((item) => item.step_id))];
}

export const notifyRecipientsApi = {
  get(workflowId: string): Promise<NotifyRecipientList> {
    return call(`/workflows/${encodeURIComponent(workflowId)}/notify-recipients`);
  },

  /** Thay TOÀN BỘ người nhận thêm của một bước notify. */
  put(workflowId: string, stepId: string, emails: string[]): Promise<NotifyRecipientList> {
    return call(`/workflows/${encodeURIComponent(workflowId)}/notify-recipients`, {
      method: "PUT",
      body: { step_id: stepId, emails: normaliseEmails(emails) },
    });
  },
};
