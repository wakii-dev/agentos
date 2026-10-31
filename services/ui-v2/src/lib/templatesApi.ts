/**
 * Typed API + nhãn tiếng Việt cho màn "Mẫu quy trình" (parity v2 `/templates`).
 *
 * Path: core `routes_marketplace.py` đăng ký TRẦN `APIRouter(prefix="/marketplace")`
 * như mọi router khác (ingress/BFF strip `/api` — rules §5.6; TD-0561 đã bỏ tiền tố
 * `/api` thừa từng buộc FE gọi `/bff/api/api/...`). `lib/http.ts`: `BASE = "/bff/api"`
 * ⇒ `call("/marketplace/listings")` → `/bff/api/marketplace/listings` → core
 * `/marketplace/listings`. `MARKETPLACE_BASE` giữ prefix ở MỘT chỗ.
 */
import { ApiError, call, qs } from "@/lib/http";
import { fmtNumber } from "@/lib/format";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

/** Prefix của router marketplace trên core (đăng ký trần — xem ghi chú đầu file). */
export const MARKETPLACE_BASE = "/marketplace";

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

const MSG = defineMessages({
  finance: { id: "misc.templates.vertical.finance", defaultMessage: "Tài chính", description: "Lĩnh vực mẫu: tài chính" },
  tax: { id: "misc.templates.vertical.tax", defaultMessage: "Thuế", description: "Lĩnh vực mẫu: thuế" },
  retail: { id: "misc.templates.vertical.retail", defaultMessage: "Bán lẻ", description: "Lĩnh vực mẫu: bán lẻ" },
  pharma: { id: "misc.templates.vertical.pharma", defaultMessage: "Dược", description: "Lĩnh vực mẫu: dược" },
  hr: { id: "misc.templates.vertical.hr", defaultMessage: "Nhân sự", description: "Lĩnh vực mẫu: nhân sự" },
  logistics: { id: "misc.templates.vertical.logistics", defaultMessage: "Vận hành / kho", description: "Lĩnh vực mẫu: vận hành / kho" },
  general: { id: "misc.templates.vertical.general", defaultMessage: "Dùng chung", description: "Lĩnh vực mẫu: dùng chung" },
  free: { id: "misc.templates.pricing.free", defaultMessage: "Miễn phí", description: "Hình thức giá: miễn phí" },
  paid: { id: "misc.templates.pricing.paid", defaultMessage: "Trả phí", description: "Hình thức giá: trả phí" },
  subscription: { id: "misc.templates.pricing.subscription", defaultMessage: "Thuê theo kỳ", description: "Hình thức giá: thuê theo kỳ" },
  withPrice: { id: "misc.templates.pricing.with-price", defaultMessage: "{base} · {price} đ", description: "Hình thức giá kèm số tiền; {base} = hình thức, {price} = số tiền đã định dạng (VND)" },
  published: { id: "misc.templates.status.published", defaultMessage: "Đang phát hành", description: "Trạng thái mẫu: đang phát hành" },
  pendingReview: { id: "misc.templates.status.pending-review", defaultMessage: "Chờ kiểm duyệt", description: "Trạng thái mẫu: chờ kiểm duyệt" },
  rejected: { id: "misc.templates.status.rejected", defaultMessage: "Bị từ chối", description: "Trạng thái mẫu: bị từ chối" },
  archived: { id: "misc.templates.status.archived", defaultMessage: "Đã lưu trữ", description: "Trạng thái mẫu: đã lưu trữ" },
  errFallback: { id: "misc.templates.error.fallback", defaultMessage: "Không thực hiện được — vui lòng thử lại.", description: "Lỗi chung khi thao tác với mẫu" },
  err400: { id: "misc.templates.error.not-published", defaultMessage: "Mẫu này chưa được phát hành nên chưa cài được.", description: "Lỗi 400: mẫu chưa phát hành" },
  err403: { id: "misc.templates.error.install-first", defaultMessage: "Phải cài mẫu cho pháp nhân trước khi đánh giá.", description: "Lỗi 403: phải cài mẫu trước khi đánh giá" },
  err404: { id: "misc.templates.error.not-found", defaultMessage: "Không tìm thấy mẫu này — có thể đã bị thu hồi.", description: "Lỗi 404: không còn mẫu" },
  err409: { id: "misc.templates.error.already", defaultMessage: "Mẫu này đã được cài (hoặc bạn đã đánh giá) cho pháp nhân của bạn.", description: "Lỗi 409: đã cài hoặc đã đánh giá" },
});

/** Nhãn lĩnh vực (nguồn DUY NHẤT — danh sách lọc + thẻ mẫu cùng đọc). Giữ descriptor, dịch lúc render. */
export const VERTICAL_LABELS: Record<string, MessageDescriptor> = {
  finance: MSG.finance,
  tax: MSG.tax,
  retail: MSG.retail,
  pharma: MSG.pharma,
  hr: MSG.hr,
  logistics: MSG.logistics,
  general: MSG.general,
};

export const PRICING_LABELS: Record<string, MessageDescriptor> = {
  free: MSG.free,
  paid: MSG.paid,
  subscription: MSG.subscription,
};

export const LISTING_STATUS_LABELS: Record<string, MessageDescriptor> = {
  published: MSG.published,
  pending_review: MSG.pendingReview,
  rejected: MSG.rejected,
  archived: MSG.archived,
};

export function verticalLabel(key: string | null | undefined): string {
  if (!key) return "—";
  const msg = VERTICAL_LABELS[key];
  return msg ? t(msg) : key;
}

export function pricingLabel(listing: Pick<TemplateListing, "pricing_model" | "price">): string {
  const msg = PRICING_LABELS[listing.pricing_model];
  const base = msg ? t(msg) : listing.pricing_model;
  if (!listing.price) return base;
  return t(MSG.withPrice, { base, price: fmtNumber(listing.price) });
}

export function listingStatusLabel(status: string | null | undefined): string {
  if (!status) return "—";
  const msg = LISTING_STATUS_LABELS[status];
  return msg ? t(msg) : status;
}

/**
 * Thông điệp cho từng lỗi backend ĐÃ CÓ THẬT (fail-loud, không nuốt im lặng):
 * 400 chưa phát hành · 403 phải cài trước khi đánh giá · 404 không còn mẫu ·
 * 409 đã cài / đã đánh giá.
 */
export function templatesErrorMessage(error: unknown, fallback?: string): string {
  const fb = fallback ?? t(MSG.errFallback);
  if (!(error instanceof ApiError)) return fb;
  if (error.status === 400) return t(MSG.err400);
  if (error.status === 403) return t(MSG.err403);
  if (error.status === 404) return t(MSG.err404);
  if (error.status === 409) return t(MSG.err409);
  return fb;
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
