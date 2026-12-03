import { useMutation } from "@tanstack/react-query";
import { artifactSource, type PreviewSource } from "@/lib/artifactPreview/source";
import type { ArtifactRef } from "@/lib/teachRunResultApi";

/**
 * Tải link về NGAY trên trang hiện tại, không mở tab: một thẻ `<a download>` ẩn được bấm rồi gỡ.
 * Link ký sẵn của kho file trả `Content-Disposition: attachment` (file kết quả, mẫu đã lưu, file
 * mẫu) và blob URL của nguồn cùng gốc (`blobSource`) có thuộc tính `download` ⇒ trình duyệt tải
 * file, trang không rời đi. Tải file không phải popup nên không cần "user activation": gọi sau
 * lượt chờ API vẫn tải được (trước đây mở sẵn tab `about:blank` để né chặn popup — tab đó ở lại
 * trắng sau khi tải, BU báo lỗi).
 */
export function saveFromUrl(url: string, filename: string) {
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.rel = "noopener";
  link.style.display = "none";
  document.body.appendChild(link);
  try {
    link.click();
  } finally {
    link.remove();
  }
}

/**
 * Tải một file qua link ký sẵn của nguồn (`PreviewSource.getUrl` — API có kiểm quyền + audit:
 * file kết quả `/artifacts/{id}/download-url`, mẫu đã lưu `/workflows/…/download-url`) — một chỗ
 * cho mọi bề mặt có nút tải (thẻ kết quả trong hội thoại, trang kết quả lượt chạy, hộp thoại xem
 * trước, mẫu cố định của quy trình). Lỗi xin link ⇒ trả lỗi cho nơi gọi hiện.
 */
export function useFileDownload() {
  const download = useMutation({
    mutationFn: async (source: PreviewSource) => saveFromUrl(await source.getUrl(), source.name),
  });
  const start = (source: PreviewSource) => download.mutate(source);
  return { start, pending: download.isPending, error: download.isError ? download.error : null };
}

/** File kết quả của lượt chạy — cùng `useFileDownload`, nhận thẳng `ArtifactRef`. */
export function useArtifactDownload() {
  const download = useFileDownload();
  return { ...download, start: (artifact: ArtifactRef) => download.start(artifactSource(artifact)) };
}
