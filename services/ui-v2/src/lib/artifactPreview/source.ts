/**
 * Nguồn của một file xem trước / tải về — MỘT trừu tượng cho mọi loại file mà hộp thoại xem
 * trước (`PreviewDialog`), bộ tải byte (`fetchPreviewBytes`) và nút tải (`useFileDownload`)
 * dùng chung: file kết quả của lượt chạy (issue #1727) và mẫu cố định đã lưu của quy trình
 * (spec `hr-bhxh-worker-consolidation` R-10). Mỗi loại chỉ khai cách xin link ký sẵn qua API có
 * kiểm quyền + audit của nó; phần đọc, giới hạn và giao diện không tách đôi.
 */
import { teachRunResultApi, type ArtifactRef } from "@/lib/teachRunResultApi";

export interface PreviewSource {
  /** Khoá ổn định của file (khoá TanStack Query) — không phải link, không chứa bí mật. */
  key: string;
  /** Tên hiển thị + quyết định loại xem trước theo đuôi. */
  name: string;
  /** Chỉ dùng khi tên không có đuôi (`previewKind`). */
  contentType?: string | null;
  /** Xin link ký sẵn MỚI mỗi lần gọi (link hết hạn — không giữ lại). */
  getUrl: () => Promise<string>;
  /**
   * Nguồn trả THẲNG nội dung qua API (cookie phiên, typed client — vd tệp của phiếu duyệt
   * `/approvals/{id}/files/{file_id}`, spec run-form-inputs-image-preview R-6). Có khoá này ⇒ bộ
   * tải byte đọc nó thay cho `getUrl`; `getUrl` của nguồn đó trả blob URL (xem `blobSource`).
   */
  getBlob?: (signal?: AbortSignal) => Promise<Blob>;
}

/** File kết quả của lượt chạy → nguồn (`/artifacts/{id}/download-url`, kiểm chủ lượt chạy). */
export function artifactSource(artifact: ArtifactRef, contentType?: string | null): PreviewSource {
  return {
    key: `artifact:${String(artifact.artifact_id)}`,
    name: artifact.name ?? String(artifact.artifact_id),
    contentType,
    getUrl: () => teachRunResultApi.downloadUrl(artifact),
  };
}

/** Thời gian giữ blob URL của nút "Tải về" trước khi thu hồi (trình duyệt đã kịp tải). */
const BLOB_URL_TTL_MS = 60_000;

/**
 * Nguồn trả thẳng nội dung qua typed client (R-6) → `PreviewSource`: xem trước đọc `getBlob`;
 * "Tải về" tải blob URL tạo từ cùng nội dung, thu hồi sau `BLOB_URL_TTL_MS`.
 */
export function blobSource(
  key: string, name: string, contentType: string | null | undefined,
  getBlob: (signal?: AbortSignal) => Promise<Blob>,
): PreviewSource {
  return {
    key, name, contentType, getBlob,
    getUrl: async () => {
      const url = URL.createObjectURL(await getBlob());
      setTimeout(() => URL.revokeObjectURL(url), BLOB_URL_TTL_MS);
      return url;
    },
  };
}
