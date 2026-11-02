/**
 * Sessions view-model helpers cho UI-V2 — thuần hoá SessionItem/PortalCatalogItem
 * (contract /v2/*) thành nhãn + token màu. Không gọi API, không state; chỉ derive.
 * Bám logic phân loại trạng thái + hạn dùng của v1 (SessionsModel/sessionStatus).
 */
import type { PortalCatalogItem, ProbeOutcome, SessionItem } from "@/lib/types";
import { fmtDateTime } from "@/lib/format";
import { v2TicketedWebSocketUrl } from "@/lib/v2ResourceUrl";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  captured: { id: "work.sessions.status.captured", defaultMessage: "Đã lưu", description: "Trạng thái phiên đăng nhập: đã chụp và lưu" },
  active: { id: "work.sessions.status.active", defaultMessage: "Đang hoạt động", description: "Trạng thái phiên đăng nhập: đang hoạt động" },
  expired: { id: "work.sessions.status.expired", defaultMessage: "Hết hạn", description: "Trạng thái phiên đăng nhập: hết hạn" },
  revoked: { id: "work.sessions.status.revoked", defaultMessage: "Đã thu hồi", description: "Trạng thái phiên đăng nhập: đã thu hồi" },
  expiryUnknown: { id: "work.sessions.expiry.unknown", defaultMessage: "Chưa rõ hạn dùng", description: "Hạn dùng của phiên chưa biết" },
  expiryPast: { id: "work.sessions.expiry.past", defaultMessage: "Đã hết hạn", description: "Phiên đã quá hạn dùng" },
  expiryDays: { id: "work.sessions.expiry.days", defaultMessage: "Còn {days, plural, other {{days} ngày}}", description: "Số ngày còn lại của phiên; {days} là số ngày" },
  expiryTtl: { id: "work.sessions.expiry.ttl", defaultMessage: "Còn {ttl}", description: "Thời gian còn lại của phiên; {ttl} là chuỗi thời lượng từ máy chủ" },
  machineCredential: { id: "work.sessions.title.machine-credential", defaultMessage: "Khoá truy cập tự động", description: "Tên phiên không có tên riêng và là khoá máy (api_cred:/social_token:), không phải phiên đăng nhập của người" },
  codeSuffix: { id: "work.sessions.title.code-suffix", defaultMessage: "mã …{code}", description: "Đuôi tiêu đề phiên khi trùng tiêu đề với phiên khác; {code} là vài ký tự cuối mã phiên" },
  probeAlive: { id: "work.sessions.probe.alive", defaultMessage: "Còn đăng nhập", description: "Kết quả kiểm tra phiên: vẫn còn đăng nhập" },
  probeDead: { id: "work.sessions.probe.dead", defaultMessage: "Đã đăng xuất", description: "Kết quả kiểm tra phiên: đã bị đăng xuất" },
  probeError: { id: "work.sessions.probe.error", defaultMessage: "Lỗi kiểm tra", description: "Kết quả kiểm tra phiên: lỗi khi kiểm tra" },
  probeUnknown: { id: "work.sessions.probe.unknown", defaultMessage: "Chưa xác định", description: "Kết quả kiểm tra phiên: chưa xác định" },
});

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

const STATUS_LABELS: Record<string, MessageDescriptor> = {
  captured: MSG.captured,
  active: MSG.active,
  expired: MSG.expired,
  revoked: MSG.revoked,
};

export function sessionStatusLabel(status?: string): string {
  if (!status) return "—";
  const label = STATUS_LABELS[status];
  return label ? t(label) : status;
}

/** Hết hạn (không dùng lại được) — theo status hoặc số ngày còn lại ≤ 0. */
export function isSessionExpired(s: SessionItem): boolean {
  if (s.status === "expired") return true;
  return s.expires_in_days != null && s.expires_in_days <= 0;
}

/** Chuỗi mô tả hạn dùng — ưu tiên số ngày (server-derived) → ttl → mốc hết hạn. */
export function sessionExpiryText(s: SessionItem): string | null {
  if (s.expiry_unknown) return t(MSG.expiryUnknown);
  if (s.expires_in_days != null) {
    return s.expires_in_days <= 0 ? t(MSG.expiryPast) : t(MSG.expiryDays, { days: s.expires_in_days });
  }
  if (s.ttl_remaining) return t(MSG.expiryTtl, { ttl: s.ttl_remaining });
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
  if (status === "alive") return t(MSG.probeAlive);
  if (status === "dead") return t(MSG.probeDead);
  if (status === "error") return t(MSG.probeError);
  return t(MSG.probeUnknown);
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

/** Tiền tố khoá kho phiên của khoá MÁY (mirror `session_vault._MACHINE_CREDENTIAL_PREFIXES`). */
const MACHINE_KEY_PREFIXES = ["api_cred:", "social_token:"];

/**
 * Tên hiển thị của một thẻ phiên. Có `name` ⇒ dùng nguyên. Không có (phiên do hệ thống tạo) ⇒ ghép phần
 * PHÂN BIỆT được: cổng (hoặc "Khoá truy cập tự động" nếu là khoá máy) · chủ phiên · thời điểm tạo — để nhiều
 * phiên cùng cổng không thành nhiều thẻ giống hệt nhau (#1709). Thiếu mọi thứ ⇒ lùi về `session_id`.
 */
export function sessionTitle(s: SessionItem, portal: string, code?: string): string {
  const base = baseTitle(s, portal);
  return code ? `${base} · ${t(MSG.codeSuffix, { code })}` : base;
}

function baseTitle(s: SessionItem, portal: string): string {
  if (s.name) return s.name;
  const machine = MACHINE_KEY_PREFIXES.some((p) => (s.key ?? "").startsWith(p));
  const parts = [
    machine ? t(MSG.machineCredential) : portal && portal !== "—" ? portal : "",
    s.actor ?? "",
    s.created_at ? fmtDateTime(s.created_at) : "",
  ].filter(Boolean);
  return parts.length > 0 ? parts.join(" · ") : s.session_id;
}

const MIN_CODE_LEN = 4;

/** Độ dài hậu tố chung dài nhất của mọi id trong nhóm (0 nếu có id bị nuốt trọn — luôn chừa ≥1 ký tự riêng). */
function commonSuffixLen(ids: string[]): number {
  const shortest = Math.min(...ids.map((id) => id.length));
  let n = 0;
  while (n < shortest - 1 && ids.every((id) => id[id.length - 1 - n] === ids[0][ids[0].length - 1 - n])) n++;
  return n;
}

/**
 * Đuôi phân biệt cho các thẻ TRÙNG tiêu đề (#1750): nhiều khoá `api_cred:*` do tác vụ máy sinh trong
 * cùng một phút cho cùng người dùng ⇒ cùng cổng · chủ phiên · giờ. Thẻ có tiêu đề duy nhất không có
 * đuôi (không thêm nhiễu); thẻ trùng nhận vài ký tự cuối của PHẦN RIÊNG của `session_id` — bỏ hậu tố mà
 * cả nhóm dùng chung (vd `:access_token:principal`, chuỗi kỹ thuật không được lộ ra, #1765) rồi lấy
 * đuôi, kéo dài đến khi mọi thẻ trong nhóm khác nhau. Trả `Map<session_id, code>` — chỉ chứa thẻ cần đuôi.
 */
export function sessionTitleCodes(sessions: SessionItem[], catalog: PortalCatalogItem[]): Map<string, string> {
  const groups = new Map<string, SessionItem[]>();
  for (const s of sessions) {
    const title = baseTitle(s, portalDisplayName(s.source_system, catalog));
    groups.set(title, [...(groups.get(title) ?? []), s]);
  }
  const codes = new Map<string, string>();
  for (const group of groups.values()) {
    if (group.length < 2) continue;
    const cut = commonSuffixLen(group.map((s) => s.session_id));
    const own = new Map(group.map((s) => [s.session_id, s.session_id.slice(0, s.session_id.length - cut)] as const));
    const longest = Math.max(...[...own.values()].map((v) => v.length));
    let len = Math.min(MIN_CODE_LEN, longest);
    while (len < longest && new Set([...own.values()].map((v) => v.slice(-len))).size < group.length) len++;
    for (const [id, v] of own) codes.set(id, v.slice(-len));
  }
  return codes;
}
