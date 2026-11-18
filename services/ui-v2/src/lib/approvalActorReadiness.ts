/**
 * Đọc `actor_readiness` của một phiếu duyệt (#2156, spec ams-w1-02-aegis D-6.4).
 *
 * Server (`services/api/_approval_actor_ready.py::with_actor_readiness`) gắn khoá này vào dòng
 * `GET /approvals` của phiếu `pending` có lần ghi đứng tên từng mục (vd Monitor của ticket):
 * `{ready, missing: [{actor, system, system_label}]}`, tính lại mỗi lần đọc. Khoá vắng ⇒ phiếu
 * không có gì để kiểm (quy trình khác, phiếu cũ) ⇒ UI như cũ. Tách khỏi `approvalsApi.ts` để
 * giữ ngân sách kích thước file.
 */
import { isPlainObject, type Approval } from "@/lib/approvalsApi";

/** Một người đứng tên chưa có PAT dùng được cho một hệ thống. */
export interface ActorGap {
  /** Tên hiển thị (vd `anhhh30 (AnhHH30@fpt.com)`). */
  actor: string;
  /** Khoá hệ thống (`?system=` của «Kết nối của tôi»). */
  system: string;
  /** Tên hệ thống do server đặt (vd `Jira`). */
  system_label: string;
}

export interface ActorReadiness {
  ready: boolean;
  missing: ActorGap[];
  /**
   * Server đã quyết «Từ chối» có bị chặn không (#2259 P2-4: chỉ khi bước từ chối của phiếu ghi
   * đứng tên người này). FE khoá nút theo cờ này, KHÔNG tự suy từ `ready`.
   */
  reject_blocked: boolean;
}

/**
 * Đọc phòng thủ (cùng lối `ticketViewOf`): không phải object hoặc thiếu `ready` kiểu boolean
 * ⇒ `null`. Phần tử `missing` sai hình dạng bị bỏ; `ready=false` mà không còn phần tử nào vẫn
 * giữ `ready=false` (server là nguồn quyết định, FE không tự nới). `reject_blocked` chỉ `true`
 * khi server ghi đúng `true` (vắng ⇒ không khoá; lần quyết vẫn qua cổng 409 của server).
 */
export function actorReadinessOf(approval: Approval | null | undefined): ActorReadiness | null {
  const raw: unknown = (approval as (Approval & { actor_readiness?: unknown }) | null | undefined)
    ?.actor_readiness;
  if (!isPlainObject(raw)) return null;
  const ready: unknown = raw.ready;
  if (typeof ready !== "boolean") return null;
  const missing: ActorGap[] = [];
  for (const item of Array.isArray(raw.missing) ? raw.missing : []) {
    if (!isPlainObject(item)) continue;
    const actor = typeof item.actor === "string" ? item.actor.trim() : "";
    if (!actor) continue;
    const system = typeof item.system === "string" ? item.system : "";
    const label = typeof item.system_label === "string" && item.system_label.trim()
      ? item.system_label : system;
    missing.push({ actor, system, system_label: label });
  }
  return { ready, missing, reject_blocked: raw.reject_blocked === true };
}

/** Phiếu đang chờ Monitor đăng ký PAT (khung vàng, khoá «Đồng ý» khi chưa đổi Monitor). */
export function isWaitingForActor(approval: Approval | null | undefined): boolean {
  return actorReadinessOf(approval)?.ready === false;
}

/** «Từ chối» bị khoá — đúng quyết định server (`actor_readiness.reject_blocked`). */
export function isRejectBlocked(approval: Approval | null | undefined): boolean {
  return actorReadinessOf(approval)?.reject_blocked === true;
}

/** Đích «Kết nối của tôi» chọn sẵn hệ thống (cùng dạng `taskAction` của việc chờ PAT). */
export function connectionsPathFor(system: string): string {
  return system ? `/my-connections?system=${encodeURIComponent(system)}` : "/my-connections";
}
