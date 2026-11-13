/**
 * Tải RAI Cowork từ trang Thiết bị (spec `cowork-windows` R-13 · T-15).
 *
 * Nguồn DUY NHẤT của version + file cài là feed cập nhật của chính môi trường,
 * phục vụ cùng origin bởi service `cowork-updates`
 * (`infra/k8s/local/cowork-updates.yaml`): `GET /cowork/updates/<target>-<arch>/latest.json`
 * — JSON updater tĩnh của Tauri mà `scripts/cowork-release.sh` ghi, mỗi nền tảng
 * thêm `download_url` (bộ cài người dùng tải: `-setup.exe` NSIS / `.dmg`) và
 * `sha256` (hex của đúng file đó). Không code cứng URL/version ở FE.
 *
 * Fail-loud: feed thiếu (404), không phải JSON (CI hôm nay trả trang Portal
 * `text/html` cho path này), thiếu nền tảng, hay thiếu `download_url`/`sha256`
 * (feed cũ) ⇒ `CoworkFeedError` — giao diện nói rõ và KHÔNG hiện nút. Không bao
 * giờ rơi về `url`: trên macOS đó là gói `.tar.gz` của updater, không phải bộ cài.
 */
import { ApiError, call } from "@/lib/http";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  targetWindows: { id: "work.cowork.target.windows", defaultMessage: "Windows (64-bit)", description: "Nhãn nền tảng tải Cowork: Windows 64-bit" },
  targetMac: { id: "work.cowork.target.mac", defaultMessage: "macOS (Mac chip Apple)", description: "Nhãn nền tảng tải Cowork: macOS chip Apple" },
  notObject: { id: "work.cowork.feed.not-object", defaultMessage: "feed không phải object JSON", description: "Chi tiết kỹ thuật lỗi feed Cowork: không phải object JSON" },
  noVersion: { id: "work.cowork.feed.no-version", defaultMessage: "feed thiếu trường version", description: "Chi tiết kỹ thuật lỗi feed: thiếu version" },
  noPlatforms: { id: "work.cowork.feed.no-platforms", defaultMessage: "feed thiếu trường platforms", description: "Chi tiết kỹ thuật lỗi feed: thiếu platforms" },
  noPlatform: { id: "work.cowork.feed.no-platform", defaultMessage: "feed không có nền tảng {target}", description: "Chi tiết kỹ thuật lỗi feed: thiếu nền tảng; {target} = mã nền tảng" },
  noInstaller: { id: "work.cowork.feed.no-installer", defaultMessage: "nền tảng {target} thiếu download_url/sha256 (feed cũ)", description: "Chi tiết kỹ thuật lỗi feed: thiếu download_url/sha256" },
  badUrl: { id: "work.cowork.feed.bad-url", defaultMessage: "download_url của {target} không phải https hay đường dẫn cùng origin", description: "Chi tiết kỹ thuật lỗi feed: URL không hợp lệ" },
  badSha: { id: "work.cowork.feed.bad-sha", defaultMessage: "sha256 của {target} không phải 64 ký tự hex", description: "Chi tiết kỹ thuật lỗi feed: sha256 sai hình" },
  noFile: { id: "work.cowork.feed.no-file", defaultMessage: "download_url của {target} không trỏ tới một file", description: "Chi tiết kỹ thuật lỗi feed: URL không trỏ tới file" },
  network: { id: "work.cowork.feed.network", defaultMessage: "{request} · lỗi mạng", description: "Chi tiết kỹ thuật lỗi feed: lỗi mạng; {request} = 'GET <path>'" },
  contentType: { id: "work.cowork.feed.content-type", defaultMessage: "{request} · content-type {type}", description: "Chi tiết kỹ thuật lỗi feed: không phải JSON; {request} = 'GET <path>', {type} = content-type" },
  unknownType: { id: "work.cowork.feed.unknown-type", defaultMessage: "không rõ", description: "Content-type vắng trong chi tiết kỹ thuật" },
});

export type CoworkTarget = "windows-x86_64" | "darwin-aarch64";

/** Thông tin trình duyệt cần để chọn nền tảng — tách ra để hàm chọn là hàm thuần. */
export interface ClientPlatformInfo {
  /** `navigator.userAgentData.platform` (Chromium) — "Windows", "macOS", … */
  uaDataPlatform?: string;
  /** `navigator.userAgent` — dự phòng cho trình duyệt không có `userAgentData`. */
  userAgent?: string;
}

/**
 * Nền tảng feed cho máy đang mở Portal; `null` ⇒ hệ điều hành chưa hỗ trợ.
 *
 * macOS luôn ra `darwin-aarch64` (chip Apple): kiến trúc CPU chỉ đọc được bất
 * đồng bộ và chỉ trên Chromium (`getHighEntropyValues`), Safari không có, và bản
 * Intel chưa được phát hành — giao diện ghi rõ "Mac chip Apple".
 * iPhone/iPad (UA chứa "Mac OS X" kèm "iPhone"/"iPad") KHÔNG phải macOS.
 */
export function detectCoworkTarget(info: ClientPlatformInfo): CoworkTarget | null {
  const p = (info.uaDataPlatform ?? "").trim().toLowerCase();
  if (p === "windows") return "windows-x86_64";
  if (p === "macos") return "darwin-aarch64";
  if (p) return null;
  const ua = info.userAgent ?? "";
  if (/iphone|ipad|ipod|android/i.test(ua)) return null;
  if (/windows nt/i.test(ua)) return "windows-x86_64";
  if (/macintosh|mac os x/i.test(ua)) return "darwin-aarch64";
  return null;
}

/** Đọc thông tin nền tảng từ `navigator` (chỗ duy nhất chạm biến toàn cục). */
export function readClientPlatform(): ClientPlatformInfo {
  if (typeof navigator === "undefined") return {};
  const uaData = (navigator as Navigator & { userAgentData?: { platform?: string } }).userAgentData;
  return { uaDataPlatform: uaData?.platform, userAgent: navigator.userAgent };
}

/** Nhãn hiển thị cho nền tảng. */
export const COWORK_TARGET_LABEL: Record<CoworkTarget, MessageDescriptor> = {
  "windows-x86_64": MSG.targetWindows,
  "darwin-aarch64": MSG.targetMac,
};

/** Bản phát hành đã kiểm hợp lệ cho đúng một nền tảng. */
export interface CoworkRelease {
  target: CoworkTarget;
  version: string;
  pubDate: string | null;
  downloadUrl: string;
  /** SHA-256 hex chữ thường, 64 ký tự. */
  sha256: string;
  /** Tên file (đoạn cuối của `downloadUrl`) — dùng trong lệnh kiểm SHA-256. */
  fileName: string;
}

export type CoworkFeedErrorKind =
  | "missing" // 404 — môi trường chưa có feed cho nền tảng này
  | "not_json" // 200 nhưng không phải JSON (vd trang Portal text/html)
  | "invalid" // JSON sai hình (thiếu version / platforms / URL hỏng)
  | "no_platform" // feed không có mục cho nền tảng này
  | "no_installer" // mục nền tảng thiếu download_url / sha256 (feed cũ)
  | "unavailable"; // lỗi HTTP khác / mạng

/**
 * Lỗi feed có CẤU TRÚC: `kind` (→ mã ổn định `code`), HTTP `status` nếu có, và
 * `detail` do chính module này dựng (path, content-type, trường thiếu) — không bao
 * giờ chép nguyên văn thông điệp của lỗi gốc ra giao diện.
 */
export class CoworkFeedError extends Error {
  readonly kind: CoworkFeedErrorKind;
  readonly status: number | null;
  readonly detail: string;
  constructor(kind: CoworkFeedErrorKind, detail: string, status: number | null = null) {
    super(`${coworkFeedErrorCode(kind)}: ${detail}`);
    this.name = "CoworkFeedError";
    this.kind = kind;
    this.status = status;
    this.detail = detail;
  }

  /** Mã ổn định, vd `COWORK_FEED_NOT_JSON`. */
  get code(): string {
    return coworkFeedErrorCode(this.kind);
  }
}

function coworkFeedErrorCode(kind: CoworkFeedErrorKind): string {
  return `COWORK_FEED_${kind.toUpperCase()}`;
}

/**
 * Dòng "chi tiết kỹ thuật" cho giao diện: mã ổn định + HTTP status + chi tiết do
 * module dựng. Lỗi lạ (không phải `CoworkFeedError`) ⇒ chỉ mã `COWORK_FEED_UNKNOWN`.
 */
export function coworkFeedErrorDetail(failure: unknown): string {
  if (!(failure instanceof CoworkFeedError)) return "COWORK_FEED_UNKNOWN";
  const status = failure.status === null ? "" : ` · HTTP ${failure.status}`;
  return `${failure.code}${status} · ${failure.detail}`;
}

/** Path feed cùng origin cho một nền tảng. */
export function coworkFeedPath(target: CoworkTarget): string {
  return `/cowork/updates/${target}/latest.json`;
}

const SHA256_RE = /^[0-9a-f]{64}$/i;

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function isBlobLike(v: unknown): v is { type: string } {
  return isRecord(v) && typeof v.type === "string" && typeof v.arrayBuffer === "function";
}

/** Chỉ nhận `https://…` hoặc đường dẫn tuyệt đối cùng origin (`/…`, không `//…`). */
function isAcceptableUrl(u: string): boolean {
  if (u.startsWith("/")) return !u.startsWith("//");
  try {
    return new URL(u).protocol === "https:";
  } catch {
    return false;
  }
}

function fileNameOf(u: string): string {
  const path = u.split(/[?#]/, 1)[0] ?? u;
  const last = path.split("/").pop() ?? "";
  try {
    return decodeURIComponent(last);
  } catch {
    return last;
  }
}

/** Kiểm hình feed và rút bản phát hành của `target`; sai ⇒ `CoworkFeedError`. */
export function parseCoworkFeed(raw: unknown, target: CoworkTarget): CoworkRelease {
  if (!isRecord(raw)) throw new CoworkFeedError("invalid", t(MSG.notObject));
  const version = raw.version;
  if (typeof version !== "string" || !version.trim()) {
    throw new CoworkFeedError("invalid", t(MSG.noVersion));
  }
  if (!isRecord(raw.platforms)) throw new CoworkFeedError("invalid", t(MSG.noPlatforms));
  const entry = raw.platforms[target];
  if (!isRecord(entry)) throw new CoworkFeedError("no_platform", t(MSG.noPlatform, { target }));
  const { download_url: downloadUrl, sha256 } = entry;
  if (downloadUrl === undefined || sha256 === undefined) {
    throw new CoworkFeedError("no_installer", t(MSG.noInstaller, { target }));
  }
  if (typeof downloadUrl !== "string" || !isAcceptableUrl(downloadUrl)) {
    throw new CoworkFeedError("invalid", t(MSG.badUrl, { target }));
  }
  if (typeof sha256 !== "string" || !SHA256_RE.test(sha256)) {
    throw new CoworkFeedError("invalid", t(MSG.badSha, { target }));
  }
  const fileName = fileNameOf(downloadUrl);
  if (!fileName) throw new CoworkFeedError("invalid", t(MSG.noFile, { target }));
  const pubDate = typeof raw.pub_date === "string" && raw.pub_date ? raw.pub_date : null;
  return {
    target,
    version: version.trim(),
    pubDate,
    downloadUrl,
    sha256: sha256.toLowerCase(),
    fileName,
  };
}

export const coworkDownloadApi = {
  /** Bản mới nhất cho `target` — qua `call` (scope `origin`), không raw fetch. */
  async latest(target: CoworkTarget): Promise<CoworkRelease> {
    const path = coworkFeedPath(target);
    let raw: unknown;
    try {
      // `noAuthRedirect`: feed là tài nguyên công khai; 401 ở đây là lỗi của feed,
      // không phải phiên Portal hết hạn ⇒ không đá người dùng về /login.
      raw = await call<unknown>(path, { scope: "origin", noAuthRedirect: true });
    } catch (failure) {
      if (failure instanceof ApiError) {
        const kind = failure.status === 404 ? "missing" : "unavailable";
        throw new CoworkFeedError(kind, `GET ${path}`, failure.status);
      }
      // Lỗi mạng (fetch reject) — không có HTTP status.
      throw new CoworkFeedError("unavailable", t(MSG.network, { request: `GET ${path}` }));
    }
    // `call` trả Blob khi content-type không phải JSON (vd trang Portal text/html).
    // Duck-typing thay `instanceof Blob`: Blob của fetch có thể đến từ realm khác.
    if (isBlobLike(raw)) {
      throw new CoworkFeedError("not_json", t(MSG.contentType, { request: `GET ${path}`, type: raw.type || t(MSG.unknownType) }), 200);
    }
    return parseCoworkFeed(raw, target);
  },
};
