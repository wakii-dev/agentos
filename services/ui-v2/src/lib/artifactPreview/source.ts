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
