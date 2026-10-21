/**
 * Sessions view-model helpers cho UI-V2 — thuần hoá SessionItem/PortalCatalogItem
 * (contract /v2/*) thành nhãn + token màu. Không gọi API, không state; chỉ derive.
 * Bám logic phân loại trạng thái + hạn dùng của v1 (SessionsModel/sessionStatus).
 */
import type { PortalCatalogItem, ProbeOutcome, SessionItem } from "@/lib/types";
import { v2TicketedWebSocketUrl } from "@/lib/v2ResourceUrl";

export type SessionStatusTone = "ok" | "warn" | "neutral";

/** captured/active → ok; expired/revoked → warn; còn lại → neutral. */
export function sessionStatusTone(status?: string): SessionStatusTone {
  if (status === "captured" || status === "active") return "ok";
  if (status === "expired" || status === "revoked") return "warn";
  return "neutral";
}

/** Class token cho badge trạng thái (chỉ semantic token — cấm raw palette). */
export function sessionStatusCls(status?: string): string {
  const tone = sessionStatusTone(status);
  if (tone === "ok") return "bg-status-ok-bg text-status-ok";
  if (tone === "warn") return "bg-status-warn-bg text-status-warn";
  return "bg-line-soft text-muted";
}

const STATUS_LABELS: Record<string, string> = {
  captured: "Đã lưu",
  active: "Đang hoạt động",
  expired: "Hết hạn",
  revoked: "Đã thu hồi",
};

export function sessionStatusLabel(status?: string): string {
  if (!status) return "—";
  return STATUS_LABELS[status] ?? status;
}

/** Hết hạn (không dùng lại được) — theo status hoặc số ngày còn lại ≤ 0. */
export function isSessionExpired(s: SessionItem): boolean {
  if (s.status === "expired") return true;
  return s.expires_in_days != null && s.expires_in_days <= 0;
}

/** Chuỗi mô tả hạn dùng — ưu tiên số ngày (server-derived) → ttl → mốc hết hạn. */
export function sessionExpiryText(s: SessionItem): string | null {
  if (s.expiry_unknown) return "Chưa rõ hạn dùng";
  if (s.expires_in_days != null) {
    return s.expires_in_days <= 0 ? "Đã hết hạn" : `Còn ${s.expires_in_days} ngày`;
  }
  if (s.ttl_remaining) return `Còn ${s.ttl_remaining}`;
  return null;
}

/** Nhãn cổng hiển thị — display_name từ catalog nếu khớp source_system, else slug. */
export function portalDisplayName(
  sourceSystem: string | undefined,
  catalog: PortalCatalogItem[],
): string {
  if (!sourceSystem) return "—";
  const hit = catalog.find((c) => c.source_system === sourceSystem);
  return hit?.display_name ?? sourceSystem;
}

/** Nhãn kết quả probe (three-valued: alive/dead/unknown) + lỗi mạng. */
export function probeStatusText(status: string): string {
  if (status === "alive") return "Còn đăng nhập";
  if (status === "dead") return "Đã đăng xuất";
  if (status === "error") return "Lỗi kiểm tra";
  return "Chưa xác định";
}

export function probeStatusCls(status: string): string {
  if (status === "alive") return "bg-status-ok-bg text-status-ok";
  if (status === "dead" || status === "error") return "bg-status-err-bg text-status-err";
  return "bg-status-warn-bg text-status-warn";
}

/** Chuẩn hoá kết quả probe thô ({ok?, data?}) → ProbeOutcome hiển thị được. */
export function normalizeProbe(res: { ok?: boolean; data?: ProbeOutcome }): ProbeOutcome {
  if (res.data && typeof res.data.status === "string") return res.data;
  return { status: res.ok ? "alive" : "unknown" };
}

/**
 * WS URL cho màn chụp browser. Chỉ chấp nhận path /v2 từ BFF, rồi dựng URL
 * theo wsBase của môi trường; URL tuyệt đối từ response bị từ chối. Xác thực
 * bằng vé ngắn hạn của phiên (TD-0148) — không bao giờ bằng token trên URL.
 */
export function resolveBrowserWsUrl(browserWsUrl: string, ticket: string): string {
  return v2TicketedWebSocketUrl(browserWsUrl, ticket);
}
