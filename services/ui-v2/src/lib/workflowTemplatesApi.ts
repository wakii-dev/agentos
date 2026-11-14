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
 *
 * File mẫu cho người chạy tải về (spec `run-input-sample-file` R-2 · R-4, AD-3): ô tệp khai
 * `"sample": true` đi qua CÙNG 3 route với `?role=sample`. File mẫu không bao giờ là dữ liệu của
 * lượt chạy (R-3) — form chạy vẫn đòi tệp. Vai trò mặc định `stored` ⇒ không gửi query (client cũ).
 */
import type { PreviewSource } from "@/lib/artifactPreview/source";
import { call } from "@/lib/http";
import type { WorkflowInput } from "@/lib/types";

/** Vai trò của tệp lưu: `stored` = mẫu cố định lượt chạy dùng; `sample` = file mẫu chỉ để tải về. */
export type TemplateRole = "stored" | "sample";

export interface StoredTemplateVersion {
  template_id: string;
  /** Server gửi từ spec `run-input-sample-file`; vắng (dữ liệu cũ/fixture) ⇒ `stored`. */
  role?: TemplateRole;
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
  role?: TemplateRole;
  inputs: StoredTemplateInput[];
}

/** Ô tệp đơn khai `"stored": true` — cùng luật với `template_store.is_stored_input` (BE). */
export function isStoredInput(input: WorkflowInput): boolean {
  return input.stored === true && (input.type ?? "").toLowerCase() === "file";
}

/**
 * Ô tệp ĐƠN khai `"sample": true`, không `stored` — cùng luật với `template_sample.is_sample_input`
 * (BE). Ô vừa stored vừa sample bị pack lint từ chối (R-1); FE vẫn coi là stored.
 */
export function isSampleInput(input: WorkflowInput): boolean {
  return input.sample === true && input.stored !== true && (input.type ?? "").toLowerCase() === "file";
}

export function storedTemplatesQueryKey(workflowId: string): readonly unknown[] {
  return ["workflow-stored-templates", workflowId];
}

/** Khoá cache danh sách file mẫu — tách khỏi mẫu cố định (cùng route, khác `role`). */
export function sampleTemplatesQueryKey(workflowId: string): readonly unknown[] {
  return ["workflow-stored-templates", workflowId, "sample"];
}

/** Khoá cache theo vai trò — một chỗ cho trang cấu hình + form chạy. */
export function templatesQueryKey(workflowId: string, role: TemplateRole = "stored"): readonly unknown[] {
  return role === "sample" ? sampleTemplatesQueryKey(workflowId) : storedTemplatesQueryKey(workflowId);
}

/** `?role=sample` chỉ khi là file mẫu; `stored` (mặc định server) ⇒ không thêm query. */
function roleQuery(role: TemplateRole | undefined): string {
  return role === "sample" ? "?role=sample" : "";
}

function templatesPath(workflowId: string): string {
  return `/workflows/${encodeURIComponent(workflowId)}/stored-templates`;
}

export const workflowTemplatesApi = {
  list(workflowId: string, role?: TemplateRole): Promise<StoredTemplatesView> {
    return call(`${templatesPath(workflowId)}${roleQuery(role)}`);
  },
  upload(workflowId: string, inputName: string, file: File, role?: TemplateRole): Promise<StoredTemplateVersion> {
    const form = new FormData();
    form.append("file", file);
    return call(
      `${templatesPath(workflowId)}/${encodeURIComponent(inputName)}${roleQuery(role)}`,
      { method: "POST", body: form },
    );
  },
  /** Link ký sẵn của MỘT phiên bản đã lưu (`{url, filename}` như `/artifacts/{id}/download-url`). */
  async downloadUrl(workflowId: string, inputName: string, version: number, role?: TemplateRole): Promise<string> {
    const response = await call<{ url?: string }>(
      `${templatesPath(workflowId)}/${encodeURIComponent(inputName)}`
        + `/versions/${encodeURIComponent(String(version))}/download-url${roleQuery(role)}`,
    );
    if (!response.url) throw new Error("download_url_missing");
    return response.url;
  },
};

const XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";

/** Loại nội dung theo đuôi tên tệp (server chỉ nhận .xlsx / .docx); không rõ ⇒ xlsx như cũ. */
function contentTypeOf(filename: string): string {
  return filename.toLowerCase().endsWith(".docx") ? DOCX_TYPE : XLSX_TYPE;
}

/**
 * Phiên bản đã lưu → nguồn xem trước / tải về (cùng hộp thoại + nút với file kết quả). Vai trò lấy
 * từ tham số, rồi từ phiên bản (server gửi), mặc định `stored` — file mẫu xin link ở route sample.
 * Chỉ cần 4 khoá định danh (thẻ form chat chỉ mang `{workflow_id, input_name, version, filename}`).
 */
export type TemplateVersionRef = Pick<StoredTemplateVersion, "input_name" | "version" | "filename" | "role">;

export function storedTemplateSource(
  workflowId: string, version: TemplateVersionRef, role?: TemplateRole,
): PreviewSource {
  const effective: TemplateRole = role ?? version.role ?? "stored";
  return {
    key: `${effective === "sample" ? "sample-template" : "stored-template"}:${workflowId}:${version.input_name}:${version.version}`,
    name: version.filename,
    contentType: contentTypeOf(version.filename),
    getUrl: () => workflowTemplatesApi.downloadUrl(workflowId, version.input_name, version.version, effective),
  };
}
