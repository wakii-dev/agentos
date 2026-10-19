/**
 * Typed API + nhãn tiếng Việt cho màn "Mẫu quy trình" (parity v2 `/templates`).
 *
 * ⚠ **Vì sao path có HAI lần `/api`** — đây là chỗ duy nhất trong ui-v2 như vậy:
 *   • core: `routes_marketplace.py` khai `APIRouter(prefix="/api/marketplace")` — tự
 *     mang `/api` (khác mọi router cùng nhóm: `/metrics/value`, `/diagnosis`, `/goals`,
 *     `/skills` đều đăng ký trần vì ingress đã strip `/api` — rules §5.6);
 *   • BFF: `coreTargetPath()` (`services/bff/src/proxy.ts`) bỏ **đúng một** `/api` ở đầu;
 *   • `lib/http.ts`: `BASE = "/bff/api"`.
 *   ⇒ gọi `call("/api/marketplace/listings")` → `/bff/api/api/marketplace/listings`
 *     → BFF strip 1 → core `/api/marketplace/listings`. Bỏ một `/api` là 404.
 * `MARKETPLACE_BASE` giữ hằng số đó ở MỘT chỗ (test chốt lại để không ai "sửa cho gọn").
 */
import { ApiError, call, qs } from "@/lib/http";

/** Prefix của router marketplace trên core — xem ghi chú hai `/api` ở đầu file. */
export const MARKETPLACE_BASE = "/api/marketplace";

/** Hàng `marketplace_listing` (store `SELECT *` → `_serialize`). */
export interface TemplateListing {
  id: string;
  publisher_id: string;
  pack_id: string;
  version: string;
  name: string;
  description: string;
  vertical: string;
  region_code: string;
  pricing_model: string;
  price: number;
  status: string;
  ratings_avg: number;
  ratings_count: number;
  install_count: number;
  fpt_verified: boolean;
  created_at: string;
  updated_at: string;
  /** Chỉ có trong nhánh `trending` của /discovery. */
  recent_installs?: number;
}

export interface TemplateReview {
  id: string;
  listing_id: string;
  tenant_id: string;
  rating: number;
  comment: string;
  created_at: string;
}

export type TemplateDetail = TemplateListing & { reviews?: TemplateReview[] };

export interface TemplateInstall {
  id: string;
  tenant_id: string;
  listing_id: string;
  version: string;
  installed_at: string;
  config_overrides: Record<string, unknown>;
  auto_update: boolean;
}

export interface TemplateDiscovery {
  featured: TemplateListing[];
  top_rated: TemplateListing[];
  trending: TemplateListing[];
}

export interface TemplateListFilters {
  vertical?: string;
  pricing_model?: string;
  min_rating?: number;
  search?: string;
  status?: string;
  limit?: number;
  offset?: number;
}

/**
 * `count` của backend là số phần tử CỦA TRANG (`len(results)`), không phải tổng số
 * mẫu — nên màn không hiện "x/y", chỉ bật/tắt nút trang sau theo `limit`.
 */
export interface TemplateListResponse {
  listings: TemplateListing[];
  count: number;
}

/** Nhãn lĩnh vực (nguồn DUY NHẤT — danh sách lọc + thẻ mẫu cùng đọc). */
export const VERTICAL_LABELS: Record<string, string> = {
  finance: "Tài chính",
  tax: "Thuế",
  retail: "Bán lẻ",
  pharma: "Dược",
  hr: "Nhân sự",
  logistics: "Vận hành / kho",
  general: "Dùng chung",
};

export const PRICING_LABELS: Record<string, string> = {
  free: "Miễn phí",
  paid: "Trả phí",
  subscription: "Thuê theo kỳ",
};

export const LISTING_STATUS_LABELS: Record<string, string> = {
  published: "Đang phát hành",
  pending_review: "Chờ kiểm duyệt",
  rejected: "Bị từ chối",
  archived: "Đã lưu trữ",
};

export function verticalLabel(key: string | null | undefined): string {
  if (!key) return "—";
  return VERTICAL_LABELS[key] ?? key;
}

export function pricingLabel(listing: Pick<TemplateListing, "pricing_model" | "price">): string {
  const base = PRICING_LABELS[listing.pricing_model] ?? listing.pricing_model;
  if (!listing.price) return base;
  return `${base} · ${listing.price.toLocaleString("vi-VN")} đ`;
}

export function listingStatusLabel(status: string | null | undefined): string {
  if (!status) return "—";
  return LISTING_STATUS_LABELS[status] ?? status;
}

/**
 * Thông điệp cho từng lỗi backend ĐÃ CÓ THẬT (fail-loud, không nuốt im lặng):
 * 400 chưa phát hành · 403 phải cài trước khi đánh giá · 404 không còn mẫu ·
 * 409 đã cài / đã đánh giá.
 */
export function templatesErrorMessage(error: unknown, fallback = "Không thực hiện được — vui lòng thử lại."): string {
  if (!(error instanceof ApiError)) return fallback;
  if (error.status === 400) return "Mẫu này chưa được phát hành nên chưa cài được.";
  if (error.status === 403) return "Phải cài mẫu vào đơn vị trước khi đánh giá.";
  if (error.status === 404) return "Không tìm thấy mẫu này — có thể đã bị thu hồi.";
  if (error.status === 409) return "Mẫu này đã được cài (hoặc bạn đã đánh giá) cho đơn vị của bạn.";
  return fallback;
}

export const templatesApi = {
  list(filters: TemplateListFilters = {}): Promise<TemplateListResponse> {
    return call(`${MARKETPLACE_BASE}/listings${qs({ ...filters })}`);
  },

  get(listingId: string): Promise<TemplateDetail> {
    return call(`${MARKETPLACE_BASE}/listings/${encodeURIComponent(listingId)}`);
  },

  discovery(): Promise<TemplateDiscovery> {
    return call(`${MARKETPLACE_BASE}/discovery`);
  },

  install(listingId: string, body: { version?: string; config_overrides?: Record<string, unknown> } = {}): Promise<TemplateInstall> {
    return call(`${MARKETPLACE_BASE}/listings/${encodeURIComponent(listingId)}/install`, { method: "POST", body });
  },

  review(listingId: string, body: { rating: number; comment?: string }): Promise<TemplateReview> {
    return call(`${MARKETPLACE_BASE}/listings/${encodeURIComponent(listingId)}/review`, { method: "POST", body });
  },
};
