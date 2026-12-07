/**
 * Một nền tảng trên thẻ "Tải RAI Cowork" (spec `cowork-appcenter-distribution` R-5, R-6):
 * version + ghi chú phát hành + nút tải; loading / chưa có bản / lỗi theo mã.
 *
 * Link tải ký sẵn được lấy LÚC BẤM (`useMutation`, không cache) rồi mở ở tab mới. Tab được mở
 * NGAY trong handler, trước `await`, để trình duyệt không chặn popup (cùng cách
 * `components/kb/CitationList.tsx`); lỗi ⇒ đóng tab, nói lý do, không mở gì.
 * Ghi chú phát hành là chữ thuần từ App Center — React escape, không render HTML.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { Button, Spinner } from "@/components/ui";
import {
  COWORK_PLATFORM_LABEL, type CoworkPlatform, coworkReleaseErrorCode, coworkReleaseErrorDetail,
  coworkReleaseErrorMessage, coworkReleasesApi,
} from "@/lib/coworkReleasesApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  checking: { id: "work.cowork.row.checking", defaultMessage: "Đang kiểm bản mới nhất cho {platform}…", description: "Spinner khi đọc bản phát hành; {platform} = nhãn nền tảng" },
  noRelease: { id: "work.cowork.row.no-release", defaultMessage: "Chưa có bản phát hành cho {platform}.", description: "Nền tảng chưa có bản nào trên nguồn phát hành" },
  version: { id: "work.cowork.row.version", defaultMessage: "Bản {version}", description: "Số bản mới nhất; {version} = vd 1.0.3" },
  notesLabel: { id: "work.cowork.row.notes-label", defaultMessage: "Ghi chú phát hành", description: "Nhãn phần ghi chú phát hành" },
  downloadButton: { id: "work.cowork.row.download-button", defaultMessage: "Tải bản {version}", description: "Nút tải RAI Cowork; {version} = số bản" },
  downloadAria: { id: "work.cowork.row.download-aria", defaultMessage: "Tải RAI Cowork {version} cho {platform}", description: "aria-label nút tải; {version} = số bản, {platform} = nhãn nền tảng" },
  opening: { id: "work.cowork.row.opening", defaultMessage: "Đang lấy link tải…", description: "Nút tải khi đang lấy link" },
  techSummary: { id: "work.cowork.row.tech-summary", defaultMessage: "Chi tiết kỹ thuật", description: "Tiêu đề phần thu gọn chứa mã lỗi (dành cho quản trị)" },
});

/** Descriptor để test so `t(...)`. */
export const COWORK_ROW_MSG = MSG;

function ErrorBox({ error }: { error: unknown }) {
  return (
    <div className="mt-2 rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="alert">
      <p className="font-semibold">{coworkReleaseErrorMessage(error)}</p>
      <details className="mt-1">
        <summary className="cursor-pointer rounded text-xs focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">{t(MSG.techSummary)}</summary>
        <p className="mt-1 break-words font-mono text-xs [overflow-wrap:anywhere]">{coworkReleaseErrorDetail(error)}</p>
      </details>
    </div>
  );
}

export function CoworkReleaseRow({ platform }: { platform: CoworkPlatform }) {
  const label = t(COWORK_PLATFORM_LABEL[platform]);
  const headingId = `cowork-release-${platform}`;
  const queryClient = useQueryClient();
  const queryKey = ["cowork-release", platform];
  const release = useQuery({
    queryKey,
    queryFn: () => coworkReleasesApi.latest(platform),
    retry: false,
    staleTime: 60_000,
  });
  const link = useMutation({
    mutationFn: (versionId: string) => coworkReleasesApi.downloadLink(versionId, platform),
  });

  const download = (versionId: string) => {
    // Mở tab trong chính lượt bấm (trước await) — trình duyệt không chặn popup.
    const tab = typeof window !== "undefined" ? window.open("about:blank", "_blank") : null;
    if (tab) tab.opener = null;
    link.mutate(versionId, {
      onSuccess: ({ url }) => {
        if (tab) tab.location.replace(url);
        else window.open(url, "_blank", "noopener,noreferrer");
      },
      onError: (error) => {
        tab?.close();
        // A newer release replaced the one shown: re-read it so the next press gets that one.
        if (coworkReleaseErrorCode(error) === "cowork_release_version_not_latest") {
          void queryClient.invalidateQueries({ queryKey });
        }
      },
    });
  };

  const data = release.data;
  return (
    <li className="rounded-xl border border-line-soft p-4">
      <h3 id={headingId} className="text-sm font-semibold text-ink">{label}</h3>

      {release.isLoading && <div className="mt-2"><Spinner label={t(MSG.checking, { platform: label })} /></div>}
      {release.isError && <ErrorBox error={release.error} />}
      {data && data.version_id === null && (
        <p className="mt-2 text-sm text-muted">{t(MSG.noRelease, { platform: label })}</p>
      )}

      {data && data.version_id !== null && (
        <div className="mt-2 flex flex-col gap-3">
          <p className="text-sm text-ink">{t(MSG.version, { version: data.version ?? "" })}</p>
          {data.release_notes && (
            <div>
              <p className="text-xs font-medium text-muted">{t(MSG.notesLabel)}</p>
              <p className="mt-1 whitespace-pre-line break-words text-sm text-ink" data-i18n="user-content">
                {data.release_notes}
              </p>
            </div>
          )}
          <div>
            <Button
              type="button"
              onClick={() => download(data.version_id as string)}
              disabled={link.isPending}
              aria-label={t(MSG.downloadAria, { version: data.version ?? "", platform: label })}
            >
              <Download className="h-4 w-4" aria-hidden="true" />
              {link.isPending ? t(MSG.opening) : t(MSG.downloadButton, { version: data.version ?? "" })}
            </Button>
          </div>
          {link.isError && <ErrorBox error={link.error} />}
        </div>
      )}
    </li>
  );
}
