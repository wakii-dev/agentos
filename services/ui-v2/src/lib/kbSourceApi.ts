/**
 * Typed API cho màn "Nguồn đồng bộ" (spec kb-policy-chatbot R-19 · T-15, T-16).
 *
 * Cùng quy ước với `lib/kbApi.ts`: route KB đăng ký THẲNG trên API app không có
 * prefix `/api` (ingress strip — rules.md §5.6), nên FE gọi `<BASE=/api>` + `/kb/...`.
 * Tách file để nhánh nguồn/connector không tranh module với nhánh FAQ và tài liệu.
 *
 * Mọi page/component gọi qua đây (rules.md §3.7: cấm raw fetch ngoài lib).
 */
import { ApiError, call, qs } from "@/lib/http";
import type {
  KbConnectorAuthKind, KbSource, KbSourceCreateInput, KbSourceListResponse,
  KbSourcePatchInput, KbSyncRun, KbSyncStarted,
} from "@/lib/kbSourceTypes";

/** Lỗi validate cấu hình: `{ "defaults.scope_ids": "…" }` — hiện ngay cạnh ô JSON. */
export interface KbSourceFieldErrors {
  [field: string]: string;
}

/**
 * Bóc `422 VALIDATION_ERROR` thành map field → thông điệp.
 *
 * Backend là CỔNG DUY NHẤT validate cấu hình (JSON Schema ở
 * `knowledge/connectors/config_schema.py`); FE không nhân bản luật, chỉ hiển thị
 * lại thông điệp. Trả `null` khi không phải lỗi validate để caller hiện lỗi chung.
 */
export function parseFieldErrors(error: unknown): KbSourceFieldErrors | null {
  if (!(error instanceof ApiError) || error.status !== 422) return null;
  try {
    const body = JSON.parse(error.body) as { detail?: { fields?: KbSourceFieldErrors; detail?: string } };
    const detail = body.detail;
    if (detail?.fields && Object.keys(detail.fields).length > 0) return detail.fields;
    if (detail?.detail) return { _: detail.detail };
  } catch {
    // Body không phải JSON (proxy lỗi, HTML) ⇒ để caller hiện thông báo chung.
    return null;
  }
  return null;
}

/** Thông điệp chung cho lỗi không phải 422 (409 trùng lần chạy, 503 hàng đợi…). */
export function syncErrorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return "Không thực hiện được — vui lòng thử lại.";
  try {
    const body = JSON.parse(error.body) as { detail?: { error?: string; detail?: string } };
    if (body.detail?.detail) return body.detail.detail;
    if (body.detail?.error === "SYNC_IN_PROGRESS") return "Nguồn này đang đồng bộ.";
  } catch {
    // Bỏ qua: dùng thông điệp theo mã trạng thái bên dưới.
  }
  if (error.status === 403) return "Bạn chưa được cấp quyền quản trị kho văn bản (kb.admin).";
  if (error.status === 409) return "Nguồn này đang đồng bộ hoặc không ở trạng thái 'Đang dùng'.";
  if (error.status === 503) return "Hàng đợi xử lý không khả dụng — thử lại sau.";
  return "Không thực hiện được — vui lòng thử lại.";
}

export const kbSourceApi = {
  async listSources(includeArchived = false): Promise<KbSourceListResponse> {
    const r = await call<KbSourceListResponse>(`/kb/sources${qs({ include_archived: includeArchived })}`);
    return { sources: r.sources ?? [], trusted_hosts_source: r.trusted_hosts_source ?? "default" };
  },

  getSource(sourceId: number): Promise<KbSource> {
    return call(`/kb/sources/${encodeURIComponent(String(sourceId))}`);
  },

  createSource(body: KbSourceCreateInput): Promise<KbSource> {
    return call(`/kb/sources`, { method: "POST", body });
  },

  patchSource(sourceId: number, body: KbSourcePatchInput): Promise<KbSource> {
    return call(`/kb/sources/${encodeURIComponent(String(sourceId))}`, { method: "PATCH", body });
  },

  /** Ngừng dùng nguồn = soft delete (vẫn xem được khi bật "gồm đã lưu trữ"). */
  archiveSource(sourceId: number): Promise<KbSource> {
    return kbSourceApi.patchSource(sourceId, { status: "archived" });
  },

  /**
   * Lưu bí mật của nguồn vào vault (mã hoá) — chỉ trả về KHOÁ, không bao giờ trả
   * lại giá trị. Giá trị bí mật chỉ đi qua đường này một lần.
   */
  setCredential(sourceId: number, authKind: KbConnectorAuthKind, secret: string): Promise<{ source_id: number; credential_ref: string }> {
    return call(`/kb/sources/${encodeURIComponent(String(sourceId))}/credential`, {
      method: "PUT", body: { auth_kind: authKind, secret },
    });
  },

  syncNow(sourceId: number): Promise<KbSyncStarted> {
    return call(`/kb/sources/${encodeURIComponent(String(sourceId))}/sync`, { method: "POST" });
  },

  async listRuns(sourceId: number, limit = 20): Promise<KbSyncRun[]> {
    const r = await call<{ runs?: KbSyncRun[] }>(`/kb/sources/${encodeURIComponent(String(sourceId))}/runs${qs({ limit })}`);
    return r.runs ?? [];
  },
};
