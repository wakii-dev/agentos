import { useMutation } from "@tanstack/react-query";
import { teachRunResultApi, type ArtifactRef } from "@/lib/teachRunResultApi";

/**
 * Tải một file kết quả của lượt chạy qua link ký sẵn (`/artifacts/{id}/download-url`, kiểm chủ
 * lượt chạy + audit) — một chỗ cho mọi bề mặt có nút tải (thẻ kết quả trong hội thoại, trang
 * kết quả lượt chạy).
 *
 * Link ký sẵn của kho file (bên ngoài app) — tab mới, không phải điều hướng trong app (§3.7).
 * Tab mở NGAY trong cú bấm (còn "user activation"), link gán khi có: mở sau hai lần chờ API
 * thì trình chặn popup chặn im lặng (review UI-10). Lỗi ⇒ đóng tab, trả lỗi cho nơi gọi hiện.
 */
export function useArtifactDownload() {
  const download = useMutation({
    mutationFn: async ({ artifact, tab }: { artifact: ArtifactRef; tab: Window | null }) => {
      try {
        const url = await teachRunResultApi.downloadUrl(artifact);
        if (tab) tab.location.href = url;
        else if (!window.open(url, "_blank", "noopener")) throw new Error("popup_blocked");
      } catch (error) {
        tab?.close();
        throw error;
      }
    },
  });
  const start = (artifact: ArtifactRef) => {
    const tab = window.open("about:blank", "_blank");
    if (tab) tab.opener = null;
    download.mutate({ artifact, tab });
  };
  return { start, pending: download.isPending, error: download.isError ? download.error : null };
}
