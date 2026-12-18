/**
 * Typed client cho màn "Bảng tra cứu" (`/admin/reference-tables`, factory S1e TD-1976).
 * Biên: `services/api/routes_admin_pack_tables.py` + `services/runtime/workforce_seed/
 * pack_tables_admin.py`. Quản trị có thể chọn chuỗi đích; người có vai trò sửa bảng dùng chuỗi của mình.
 *
 * Sửa bảng KHÔNG ghi đè: mỗi lần lưu là MỘT phiên bản mới (tăng patch), server kiểm kiểu cột
 * + không có tên/liên hệ cá nhân, ghi kiểm toán, và đánh dấu các quy trình đang dùng bản cũ cần
 * phát hành lại. `base_version` = phiên bản đang sửa (lưu trên bản cũ ⇒ 409).
 */
import { call, qs } from "@/lib/http";

export const PACK_TABLE_EDIT_CAPABILITY = "pack_tables.edit";

export type PackTableColumnType = "string" | "number" | "integer" | "boolean" | "array" | "account_list";
export type PackTableCell = string | number | boolean | string[] | null;
export type PackTableRow = Record<string, PackTableCell>;

export interface PackTableColumn { name: string; type: PackTableColumnType }

export interface PackTableSummary {
  name: string;
  version: string;
  pack_id: string;
  description: string;
  row_count: number;
}

export interface PackTableBound {
  workflow_id: string;
  workflow_name: string;
  workflow_status: string;
  bound_version: string;
  /** Quy trình đang dùng phiên bản cũ hơn bản mới nhất ⇒ cần phát hành lại. */
  stale: boolean;
}

export interface PackTableView {
  tenant_id: string;
  name: string;
  version: string;
  pack_id: string;
  description: string;
  columns: PackTableColumn[];
  rows: PackTableRow[];
  content_hash: string;
  versions: { version: string; content_hash: string; installed_at: string | null }[];
  bound_workflows: PackTableBound[];
  /** Chỉ có sau khi lưu: đề nghị nâng cấp đã tạo cho quy trình dùng bản cũ. */
  flagged?: { id: string; target_id: string; from_version: string; to_version: string }[];
}

/** Kết quả "Phát hành lại với bảng mới nhất" (`unchanged` = đã dùng bảng mới nhất, không tạo bản). */
export interface RepublishResult {
  workflow_id: string;
  status: "published" | "unchanged";
  changed: { name: string; from_version: string; to_version: string }[];
  version?: string;
  version_id?: string;
}

export const packTablesApi = {
  list(tenantId?: string): Promise<{ tenant_id: string; tables: PackTableSummary[] }> {
    return call(`/admin/pack-tables${qs({ tenant_id: tenantId })}`);
  },
  get(tenantId: string, name: string): Promise<PackTableView> {
    return call(`/admin/pack-tables/${encodeURIComponent(name)}${qs({ tenant_id: tenantId })}`);
  },
  saveVersion(tenantId: string, name: string, baseVersion: string, rows: PackTableRow[]): Promise<PackTableView> {
    return call(`/admin/pack-tables/${encodeURIComponent(name)}/versions`, {
      method: "POST",
      body: { tenant_id: tenantId, base_version: baseVersion, rows },
    });
  },
  /**
   * Tạo phiên bản quy trình mới gắn bảng mới nhất rồi phát hành qua cổng phát hành chung
   * (quyền như nút Phát hành: `workflow.publish`, chuỗi của chính người dùng). Cổng từ chối
   * (vd chưa gắn mã truy cập) ⇒ 409 nêu lý do, quy trình giữ nguyên.
   */
  republish(workflowId: string): Promise<RepublishResult> {
    return call(`/workflows/${encodeURIComponent(workflowId)}/republish-latest-tables`, { method: "POST" });
  },
};
