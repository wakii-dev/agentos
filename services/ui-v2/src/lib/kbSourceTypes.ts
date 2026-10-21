/**
 * Kiểu dữ liệu cho màn "Nguồn đồng bộ" (spec kb-policy-chatbot R-19 · T-15, T-16).
 *
 * Tách khỏi `lib/kbTypes.ts` (tài liệu / hội thoại / phạm vi) và `kbFaqTypes.ts`
 * (tri thức tự sinh) để các nhánh làm việc song song không tranh một module.
 *
 * Mọi tên trường ở đây PHẢI khớp `snake_case` của backend
 * (`services/api/routes_kb_sources.py` + `services/runtime/knowledge/source_store.py`);
 * FE không tự đổi sang camelCase.
 */

/** `kb_source.kind` — `connector` là nguồn khai báo (REST/JSON) của T-16. */
export type KbSourceKind = "upload" | "url" | "connector";

/** `kb_source.status` — `archived` = ngừng dùng (soft delete). */
export type KbSourceStatus = "active" | "paused" | "archived";

/** `kb_sync_run.status`: `partial` = chạy xong nhưng có bản ghi lỗi. */
export type KbSyncRunStatus = "running" | "ok" | "partial" | "failed";

export type KbSyncTrigger = "manual" | "schedule" | "webhook";

/** `auth.kind` của cấu hình connector (JSON Schema `AUTH_KINDS`). */
export type KbConnectorAuthKind = "none" | "bearer" | "basic" | "api_key_header";

/** Đếm theo kết cục của một lần đồng bộ (`SYNC_OUTCOMES` + phần còn lại). */
export interface KbSyncCounts {
  new?: number;
  updated?: number;
  unchanged?: number;
  archived?: number;
  failed?: number;
  /** Số bản ghi đã đổi nhưng vượt trần mỗi lần chạy — lần sau sẽ lấy tiếp. */
  pending_remaining?: number;
}

export interface KbSyncError {
  external_id?: string;
  reason?: string;
  message?: string;
}

/** Một dòng trong nhật ký đồng bộ (`kb_sync_run`) — báo cáo mỗi lần sync. */
export interface KbSyncRun {
  id: number;
  source_id: number;
  /** Hàng dùng chung (không thuộc chuỗi nào, chỉ đọc). R-21: API không trả `tenant_id`. */
  shared: boolean;
  status: KbSyncRunStatus;
  trigger: KbSyncTrigger;
  workflow_id: string;
  since_cursor: string | null;
  next_cursor: string | null;
  counts: KbSyncCounts;
  errors: KbSyncError[];
  error_code: string | null;
  started_by: string;
  started_at: string;
  finished_at: string | null;
}

/**
 * Cấu hình connector khai báo. Giữ nguyên dạng `unknown`-ish (index signature) vì
 * người dùng sửa trực tiếp bằng JSON — backend mới là nơi validate bằng JSON Schema
 * (một cổng duy nhất, FE không nhân bản luật).
 *
 * `auth.credential_ref` là KHOÁ trong vault, KHÔNG BAO GIỜ là giá trị bí mật.
 */
export interface KbConnectorConfig {
  base_url?: string;
  auth?: { kind?: KbConnectorAuthKind; credential_ref?: string; header_name?: string; username?: string };
  list?: { path?: string; method?: string; items_path?: string; params?: Record<string, unknown> };
  pagination?: Record<string, unknown>;
  updated_since?: { param?: string; format?: string };
  mapping?: Record<string, unknown>;
  defaults?: { scope_ids?: number[]; audience?: { kind: string; value?: string }[]; collection_name?: string; owner_contact?: string };
  schedule_interval_minutes?: number;
  [key: string]: unknown;
}

export interface KbSource {
  id: number;
  /** Hàng dùng chung (không thuộc chuỗi nào, chỉ đọc). R-21: API không trả `tenant_id`. */
  shared: boolean;
  name: string;
  kind: KbSourceKind;
  config: KbConnectorConfig;
  /** Khoá vault của bí mật (nếu có) — giá trị bí mật không bao giờ được trả về. */
  credential_ref: string | null;
  schedule: string | null;
  status: KbSourceStatus;
  collection_name: string;
  created_by: string;
  /** Mốc tiếp tục của lần đồng bộ sau (cursor hoặc `updated_since`). */
  sync_cursor: string | null;
  last_synced_at: string | null;
  created_at: string;
  updated_at: string;
  /** Báo cáo lần chạy gần nhất — màn danh sách render trực tiếp từ đây. */
  last_run?: KbSyncRun | null;
}

export interface KbSourceListResponse {
  sources: KbSource[];
  /** `env` ⇒ có allowlist host nội bộ cho connector; `default` ⇒ chỉ HTTPS công khai. */
  trusted_hosts_source: "env" | "default";
}

export interface KbSourceCreateInput {
  name: string;
  kind: KbSourceKind;
  config: KbConnectorConfig;
  collection_name?: string;
  schedule?: string | null;
}

export interface KbSourcePatchInput {
  name?: string;
  config?: KbConnectorConfig;
  collection_name?: string;
  schedule?: string | null;
  status?: KbSourceStatus;
  /** Bỏ mốc tiếp tục ⇒ lần sau liệt kê lại toàn bộ và so theo nội dung. */
  reset_cursor?: boolean;
}

export interface KbSyncStarted {
  run_id: number;
  workflow_id: string;
  status: "running";
  source_id: number;
}

/**
 * Chỉ phần của `KbScope` (lib/kbTypes.ts) mà biểu mẫu nguồn cần, để module nguồn
 * không phụ thuộc vào kiểu của nhánh tài liệu (hai nhánh sửa song song).
 */
export interface KbScopeOption {
  id: number;
  label: string;
}
