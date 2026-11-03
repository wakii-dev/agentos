/**
 * Mẫu cố định của ô tệp trong quy trình — typed client (spec `hr-12-bhxh-decrease-resigned`
 * R-11 · R-12, T-16; BE `services/api/routes_workflow_templates.py` +
 * `services/runtime/report_delivery/template_store.py`).
 *
 * Ô tệp khai `"stored": true` được chủ quy trình tải mẫu lên MỘT lần; mỗi lần thay là một
 * phiên bản mới (bản cũ giữ lại). Lượt chạy không chọn tệp dùng phiên bản mới nhất; tệp tải
 * lên ở form chạy chỉ dùng cho riêng lượt đó. Mọi request qua `lib/http.ts::call` (rules §3.7).
 * Xem trước / tải về một phiên bản (spec `hr-bhxh-worker-consolidation` R-10): `downloadUrl` xin
 * link ký sẵn (kiểm quyền như danh sách, audit `workflow_template.downloaded`);
 * `storedTemplateSource` nối nó vào nguồn chung của hộp thoại xem trước + nút tải.
 */
import type { PreviewSource } from "@/lib/artifactPreview/source";
import { call } from "@/lib/http";
import type { WorkflowInput } from "@/lib/types";

export interface StoredTemplateVersion {
  template_id: string;
  /** Quy trình của phiên bản — server luôn gửi (R-10); thiếu (dữ liệu cũ/fixture) ⇒ không có nút xem/tải. */
  workflow_id?: string;
  input_name: string;
  version: number;
  filename: string;
  size_bytes: number;
  uploaded_by: string;
  uploaded_at: string | null;
  content_sha256: string;
  /** Sheet có dòng đánh dấu — khối tiêu đề phía trên được ghi làm dấu vân tay (R-12). */
  header_sheets: string[];
}

export interface StoredTemplateInput {
  input_name: string;
  label: string;
  required: boolean;
  /** Phiên bản mới nhất đang dùng; `null` = chưa lưu mẫu. */
  latest: StoredTemplateVersion | null;
  /** Lịch sử, mới nhất trước. */
  versions: StoredTemplateVersion[];
}

export interface StoredTemplatesView {
  workflow_id: string;
  inputs: StoredTemplateInput[];
}

/** Ô tệp đơn khai `"stored": true` — cùng luật với `template_store.is_stored_input` (BE). */
export function isStoredInput(input: WorkflowInput): boolean {
  return input.stored === true && (input.type ?? "").toLowerCase() === "file";
}

export function storedTemplatesQueryKey(workflowId: string): readonly unknown[] {
  return ["workflow-stored-templates", workflowId];
}

export const workflowTemplatesApi = {
  list(workflowId: string): Promise<StoredTemplatesView> {
    return call(`/workflows/${encodeURIComponent(workflowId)}/stored-templates`);
  },
  upload(workflowId: string, inputName: string, file: File): Promise<StoredTemplateVersion> {
    const form = new FormData();
    form.append("file", file);
    return call(
      `/workflows/${encodeURIComponent(workflowId)}/stored-templates/${encodeURIComponent(inputName)}`,
      { method: "POST", body: form },
    );
  },
  /** Link ký sẵn của MỘT phiên bản đã lưu (`{url, filename}` như `/artifacts/{id}/download-url`). */
  async downloadUrl(workflowId: string, inputName: string, version: number): Promise<string> {
    const response = await call<{ url?: string }>(
      `/workflows/${encodeURIComponent(workflowId)}/stored-templates/${encodeURIComponent(inputName)}`
        + `/versions/${encodeURIComponent(String(version))}/download-url`,
    );
    if (!response.url) throw new Error("download_url_missing");
    return response.url;
  },
};

const XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

/** Phiên bản mẫu đã lưu → nguồn xem trước / tải về (cùng hộp thoại + nút với file kết quả). */
export function storedTemplateSource(workflowId: string, version: StoredTemplateVersion): PreviewSource {
  return {
    key: `stored-template:${workflowId}:${version.input_name}:${version.version}`,
    name: version.filename,
    contentType: XLSX_TYPE,
    getUrl: () => workflowTemplatesApi.downloadUrl(workflowId, version.input_name, version.version),
  };
}
