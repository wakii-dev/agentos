import { useMutation } from "@tanstack/react-query";
import { artifactSource, type PreviewSource } from "@/lib/artifactPreview/source";
import type { ArtifactRef } from "@/lib/teachRunResultApi";

/**
 * Tải một file qua link ký sẵn của nguồn (`PreviewSource.getUrl` — API có kiểm quyền + audit:
 * file kết quả `/artifacts/{id}/download-url`, mẫu đã lưu `/workflows/…/download-url`) — một chỗ
 * cho mọi bề mặt có nút tải (thẻ kết quả trong hội thoại, trang kết quả lượt chạy, hộp thoại xem
 * trước, mẫu cố định của quy trình).
 *
 * Link ký sẵn của kho file (bên ngoài app) — tab mới, không phải điều hướng trong app (§3.7).
 * Tab mở NGAY trong cú bấm (còn "user activation"), link gán khi có: mở sau hai lần chờ API
 * thì trình chặn popup chặn im lặng (review UI-10). Lỗi ⇒ đóng tab, trả lỗi cho nơi gọi hiện.
 */
export function useFileDownload() {
  const download = useMutation({
    mutationFn: async ({ source, tab }: { source: PreviewSource; tab: Window | null }) => {
      try {
        const url = await source.getUrl();
        if (tab) tab.location.href = url;
        else if (!window.open(url, "_blank", "noopener")) throw new Error("popup_blocked");
      } catch (error) {
        tab?.close();
        throw error;
      }
    },
  });
  const start = (source: PreviewSource) => {
    const tab = window.open("about:blank", "_blank");
    if (tab) tab.opener = null;
    download.mutate({ source, tab });
  };
  return { start, pending: download.isPending, error: download.isError ? download.error : null };
}

/** File kết quả của lượt chạy — cùng `useFileDownload`, nhận thẳng `ArtifactRef`. */
export function useArtifactDownload() {
  const download = useFileDownload();
  return { ...download, start: (artifact: ArtifactRef) => download.start(artifactSource(artifact)) };
}
