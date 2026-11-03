/**
 * Nút "Xem trước" đặt cạnh "Tải về" ở MỌI nơi liệt kê file kết quả (issue #1727) — bộ chuyển
 * `ArtifactRef` → nguồn chung `PreviewSource` của `FilePreviewButton` (cùng hộp thoại, cùng bộ
 * đọc với mẫu cố định đã lưu).
 */
import { artifactSource } from "@/lib/artifactPreview/source";
import type { ArtifactRef } from "@/lib/teachRunResultApi";
import { FilePreviewButton } from "./FilePreviewButton";

export function ArtifactPreviewButton({
  artifact, contentType,
}: { artifact: ArtifactRef; contentType?: string | null }) {
  return <FilePreviewButton source={artifactSource(artifact, contentType)} />;
}
