/**
 * Bản phát hành RAI Cowork (spec `cowork-appcenter-distribution` R-6, hợp đồng §Design 3).
 *
 * Nguồn DUY NHẤT là App Center, đọc qua core (`services/api/routes_cowork_releases.py`) bằng
 * proxy `/bff/api/*` như mọi route khác — `call()` scope `core` mặc định, không raw fetch:
 *   • `GET /cowork/releases/latest?platform=…` ⇒ bản mới nhất (version_id `null` = chưa có bản);
 *   • `GET /cowork/releases/{version_id}/download-link?platform=…` ⇒ `{url}` — chỉ gọi lúc người
 *     dùng bấm tải, KHÔNG cache (link ký sẵn có hạn). Chỉ cấp cho bản mới nhất hiện tại; bản cũ
 *     hơn ⇒ 409 `cowork_release_version_not_latest` (thẻ đọc lại bản mới nhất).
 * Không có `useQuery` ở đây — component tự gọi qua TanStack Query.
 *
 * Lỗi: `{"detail":{"code","message"}}` ⇒ mã máy đọc bằng `coworkReleaseErrorCode`, câu cho người
 * dùng bằng `coworkReleaseErrorMessage` (theo mã, không chép nguyên văn chữ của server).
 */
import { ApiError, call, isPermissionDenied, noPermissionMessage, qs } from "@/lib/http";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  platformMac: { id: "work.cowork.platform.macos", defaultMessage: "macOS", description: "Nhãn nền tảng tải RAI Cowork: macOS" },
  platformWindows: { id: "work.cowork.platform.windows", defaultMessage: "Windows", description: "Nhãn nền tảng tải RAI Cowork: Windows" },
  platformIos: { id: "work.cowork.platform.ios", defaultMessage: "iPhone / iPad", description: "Nhãn nền tảng tải RAI Cowork: iOS (iPhone, iPad)" },
  notConfigured: { id: "work.cowork.error.not-configured", defaultMessage: "Môi trường này chưa cấu hình nguồn phát hành RAI Cowork — liên hệ quản trị.", description: "Lỗi 503 cowork_release_not_configured" },
  sourceFailed: { id: "work.cowork.error.source-failed", defaultMessage: "Chưa đọc được thông tin bản phát hành lúc này — thử lại sau ít phút.", description: "Lỗi 503 cowork_release_source_failed (nguồn phát hành không trả lời / trả sai)" },
  linkRejected: { id: "work.cowork.error.link-rejected", defaultMessage: "Link tải không nằm trong danh sách cho phép nên đã bị chặn — liên hệ quản trị.", description: "Lỗi 503 cowork_release_link_rejected, hoặc link có scheme lạ" },
  versionNotLatest: { id: "work.cowork.error.version-not-latest", defaultMessage: "Vừa có bản mới hơn — thông tin bản đã được tải lại, bấm tải lần nữa.", description: "Lỗi 409 cowork_release_version_not_latest: bản người dùng bấm không còn là bản mới nhất" },
  badRequest: { id: "work.cowork.error.bad-request", defaultMessage: "Yêu cầu tải không hợp lệ — tải lại trang rồi thử lại.", description: "Lỗi 400 (nền tảng / mã bản không hợp lệ)" },
  generic: { id: "work.cowork.error.generic", defaultMessage: "Không lấy được thông tin RAI Cowork — thử lại sau.", description: "Lỗi khác khi đọc bản phát hành / link tải" },
});

export type CoworkPlatform = "macos" | "windows" | "ios";

/** Thứ tự hiển thị trên thẻ tải. */
export const COWORK_PLATFORMS: readonly CoworkPlatform[] = ["macos", "windows", "ios"];

export const COWORK_PLATFORM_LABEL: Record<CoworkPlatform, MessageDescriptor> = {
  macos: MSG.platformMac,
  windows: MSG.platformWindows,
  ios: MSG.platformIos,
};

/** Response của `GET /cowork/releases/latest` (khớp `routes_cowork_releases.py`). */
export interface CoworkLatestRelease {
  platform: CoworkPlatform;
  /** `null` ⇒ nền tảng này chưa có bản phát hành nào. */
  version_id: string | null;
  version: string | null;
  version_code: number | null;
  release_notes: string | null;
  is_force: boolean;
  show_popup: boolean;
  update_available: boolean;
}

export interface CoworkDownloadLink {
  url: string;
}

/** Mã lỗi riêng của FE: link server trả có scheme không được phép mở (phòng thủ thêm lớp). */
export const COWORK_LINK_SCHEME_REJECTED = "cowork_release_link_scheme_rejected";

/** Lỗi khi link server trả không phải `https:` (hay `itms-services:` cho iOS). */
export class CoworkLinkSchemeError extends Error {
  readonly code = COWORK_LINK_SCHEME_REJECTED;
  constructor() {
    super(COWORK_LINK_SCHEME_REJECTED);
    this.name = "CoworkLinkSchemeError";
  }
}

/** Link mở được: `https:`; riêng iOS thêm `itms-services:` (cài app Enterprise). */
export function isOpenableDownloadUrl(url: string, platform: CoworkPlatform): boolean {
  let protocol: string;
  try {
    protocol = new URL(url).protocol;
  } catch {
    return false;
  }
  return protocol === "https:" || (platform === "ios" && protocol === "itms-services:");
}

/** Mã lỗi máy đọc (`detail.code`) của lỗi API bản phát hành; không có ⇒ `null`. */
export function coworkReleaseErrorCode(error: unknown): string | null {
  if (error instanceof CoworkLinkSchemeError) return error.code;
  if (!(error instanceof ApiError)) return null;
  try {
    const body = JSON.parse(error.body) as { detail?: { code?: unknown } };
    return typeof body.detail?.code === "string" ? body.detail.code : null;
  } catch {
    return null;
  }
}

const MESSAGE_BY_CODE: Record<string, MessageDescriptor> = {
  cowork_release_not_configured: MSG.notConfigured,
  cowork_release_source_failed: MSG.sourceFailed,
  cowork_release_link_rejected: MSG.linkRejected,
  [COWORK_LINK_SCHEME_REJECTED]: MSG.linkRejected,
  cowork_release_version_not_latest: MSG.versionNotLatest,
  cowork_release_bad_platform: MSG.badRequest,
  cowork_release_bad_version_id: MSG.badRequest,
};

/** Câu cho người dùng theo mã lỗi; 403 cổng quyền ⇒ câu "thiếu quyền" chung. */
export function coworkReleaseErrorMessage(error: unknown): string {
  if (isPermissionDenied(error)) return noPermissionMessage();
  const code = coworkReleaseErrorCode(error);
  const msg = code ? MESSAGE_BY_CODE[code] : undefined;
  return t(msg ?? MSG.generic);
}

/** Dòng "chi tiết kỹ thuật": mã ổn định + HTTP status (không bao giờ chép link hay chữ server). */
export function coworkReleaseErrorDetail(error: unknown): string {
  const code = coworkReleaseErrorCode(error) ?? "unknown";
  return error instanceof ApiError ? `${code} · HTTP ${error.status}` : code;
}

export const coworkReleasesApi = {
  latest(platform: CoworkPlatform): Promise<CoworkLatestRelease> {
    return call(`/cowork/releases/latest${qs({ platform })}`);
  },

  /** Link tải ký sẵn — gọi lúc bấm, không cache; scheme lạ ⇒ `CoworkLinkSchemeError` (fail-closed). */
  async downloadLink(versionId: string, platform: CoworkPlatform): Promise<CoworkDownloadLink> {
    const res = await call<CoworkDownloadLink>(
      `/cowork/releases/${encodeURIComponent(versionId)}/download-link${qs({ platform })}`,
      { cache: "no-store" },
    );
    if (typeof res?.url !== "string" || !isOpenableDownloadUrl(res.url, platform)) {
      throw new CoworkLinkSchemeError();
    }
    return { url: res.url };
  },
};
