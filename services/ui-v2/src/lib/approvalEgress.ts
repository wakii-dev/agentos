/**
 * Đọc `payload.egress_bindings` của phiếu duyệt (spec mcp-external-gateway R-6/R-7) + nhãn của
 * lần ghi ra hãng ngoài. Tách khỏi `approvalsApi.ts` để giữ ngân sách kích thước file;
 * `approvalsApi.ts` re-export mọi tên ở đây nên nơi gọi không đổi import.
 */
import type { Approval } from "@/lib/approvalsApi";
import type { MessageDescriptor } from "@/lib/i18n";
import { APPROVALS_API_MSG as M } from "@/lib/approvalsApi.messages";

/** Ai đọc được nội dung sắp gửi (do gateway suy từ tool; vắng ở phiếu cũ). */
export type EgressAudience = "public" | "direct" | "none";

/**
 * Một lần ghi ra hãng ngoài mà phiếu duyệt gắn với — khớp
 * `services/runtime/tools/mcp_egress_guard.py::approval_binding`. Phiếu cũ chỉ có
 * `{step_id, server, tool, content_hash, external_content}`; phiếu mới có thêm
 * `audience`, `arguments` (đúng nội dung sẽ gửi) và `arguments_truncated`.
 */
export interface EgressBinding {
  step_id: string;
  server: string;
  tool: string;
  content_hash: string;
  external_content: boolean;
  audience?: EgressAudience;
  arguments?: Record<string, unknown>;
  arguments_truncated?: boolean;
}

export function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * Đọc `payload.egress_bindings` một cách phòng thủ: payload là JSON tự do từ DB nên
 * phần tử sai hình dạng bị BỎ QUA thay vì làm vỡ thẻ duyệt. `external_content`
 * chỉ coi là "không" khi đúng giá trị `false` — mọi giá trị lạ đều hiện cờ cảnh báo
 * (fail-closed: thà cảnh báo thừa còn hơn giấu nguồn không tin cậy).
 */
export function egressBindingsOf(approval: Approval | null | undefined): EgressBinding[] {
  const raw = approval?.payload?.egress_bindings;
  if (!Array.isArray(raw)) return [];
  const out: EgressBinding[] = [];
  for (const item of raw) {
    if (!isPlainObject(item)) continue;
    const { step_id, server, tool, content_hash, audience, arguments: args } = item;
    if (typeof server !== "string" || typeof tool !== "string") continue;
    out.push({
      step_id: typeof step_id === "string" ? step_id : String(step_id ?? ""),
      server,
      tool,
      content_hash: typeof content_hash === "string" ? content_hash : "",
      external_content: item.external_content !== false,
      audience: audience === "public" || audience === "direct" || audience === "none" ? audience : undefined,
      arguments: isPlainObject(args) ? args : undefined,
      arguments_truncated: item.arguments_truncated === true,
    });
  }
  return out;
}

/** Nhãn người đọc của lần gửi; `none` ⇒ không hiện (không ai ngoài hệ thống đọc). */
export const EGRESS_AUDIENCE_LABELS: Record<Exclude<EgressAudience, "none">, MessageDescriptor> = {
  public: M.audiencePublic,
  direct: M.audienceDirect,
};

/** Descriptor — dịch bằng `t()` lúc render. */
export const EXTERNAL_CONTENT_LABEL = M.externalLabel;
export const EXTERNAL_CONTENT_HINT = M.externalHint;

/** 12 ký tự đầu của mã nội dung — đủ để đối chiếu với nhật ký mà không dài dòng. */
export function shortContentHash(hash: string): string {
  return hash.slice(0, 12);
}
