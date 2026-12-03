/**
 * Thẻ "Tải RAI Cowork" trên trang Thiết bị (spec `cowork-windows` R-13 · T-15 ·
 * IA: KHÔNG thêm mục nav; ai thấy `/devices` (`devices.link`) thì thấy thẻ này).
 *
 * Version + file cài + SHA-256 đọc từ feed cập nhật cùng origin của môi trường
 * (`lib/coworkDownload.ts`), không code cứng. Feed thiếu/hỏng ⇒ nói rõ và KHÔNG
 * có nút (không link hỏng); hệ điều hành chưa hỗ trợ ⇒ câu riêng, không gọi feed.
 */
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { Card, Spinner } from "@/components/ui";
import {
  COWORK_TARGET_LABEL, type CoworkRelease, coworkDownloadApi, coworkFeedErrorDetail,
  detectCoworkTarget, readClientPlatform,
} from "@/lib/coworkDownload";
import { fmtDateTime } from "@/lib/format";
import { defineMessages, t, tNode } from "@/lib/i18n";
import { enumLabel, enumTitle } from "@/lib/enumLabel";

const MSG = defineMessages({
  unsupportedOs: { id: "work.cowork.card.unsupported-os", defaultMessage: "RAI Cowork chạy trên Windows và macOS. Hãy mở trang này trên máy Windows hoặc Mac để tải.", description: "Hệ điều hành của trình duyệt không được Cowork hỗ trợ" },
  feedMissing: { id: "work.cowork.card.feed-missing", defaultMessage: "Chưa có bản RAI Cowork cho môi trường này — liên hệ quản trị.", description: "Feed cập nhật Cowork thiếu/hỏng" },
  downloadAria: { id: "work.cowork.card.download-aria", defaultMessage: "Tải RAI Cowork {version} cho {platform}", description: "aria-label nút tải; {version} = số bản, {platform} = nhãn nền tảng" },
  downloadButton: { id: "work.cowork.card.download-button", defaultMessage: "Tải bản {version}", description: "Nút tải bộ cài Cowork; {version} = số bản" },
  released: { id: "work.cowork.card.released", defaultMessage: " · phát hành {date}", description: "Hậu tố ngày phát hành (giữ dấu cách + chấm giữa ở đầu); {date} đã định dạng" },
  shaLabel: { id: "work.cowork.card.sha-label", defaultMessage: "Mã kiểm SHA-256 của file cài", description: "Nhãn ô mã SHA-256 của bộ cài" },
  verifyWindows: { id: "work.cowork.card.verify-windows", defaultMessage: "Sau khi tải, chạy <code>{command}</code> trong PowerShell và so với mã trên — khác dù một ký tự thì đừng cài, báo quản trị.", description: "Hướng dẫn kiểm SHA-256 trên Windows; <code> bọc lệnh {command}" },
  verifyMac: { id: "work.cowork.card.verify-mac", defaultMessage: "Sau khi tải, chạy <code>{command}</code> trong Terminal và so với mã trên — khác dù một ký tự thì đừng cài, báo quản trị.", description: "Hướng dẫn kiểm SHA-256 trên macOS; <code> bọc lệnh {command}" },
  title: { id: "work.cowork.card.title", defaultMessage: "Tải RAI Cowork", description: "Tiêu đề thẻ tải Cowork trên trang Thiết bị" },
  intro: { id: "work.cowork.card.intro", defaultMessage: "Cài app RAI Cowork trên máy cần liên kết trước, rồi bấm “Liên kết máy mới”.", description: "Mô tả thẻ tải Cowork; “Liên kết máy mới” là tên nút trên trang" },
  checking: { id: "work.cowork.card.checking", defaultMessage: "Đang kiểm bản RAI Cowork mới nhất…", description: "Spinner khi đọc feed cập nhật" },
  techSummary: { id: "work.cowork.card.tech-summary", defaultMessage: "Chi tiết kỹ thuật", description: "Tiêu đề phần thu gọn chứa mã lỗi feed Cowork (dành cho quản trị)" },
});

const LINK_CLASS =
  "inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition duration-200 bg-gradient-ai text-on-ai glow-ai hover:-translate-y-px hover:glow-ai-strong focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

/** Descriptor (test so `t(...)`). */
export const COWORK_UNSUPPORTED_OS = MSG.unsupportedOs;
export const COWORK_FEED_MISSING = MSG.feedMissing;

function verifyCommand(release: CoworkRelease): string {
  return release.target === "windows-x86_64"
    ? `Get-FileHash ".\\${release.fileName}" -Algorithm SHA256`
    : `shasum -a 256 "${release.fileName}"`;
}

function ReleaseBody({ release }: { release: CoworkRelease }) {
  return (
    <div className="mt-3 flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <a
          className={LINK_CLASS}
          href={release.downloadUrl}
          download={release.fileName}
          aria-label={t(MSG.downloadAria, { version: release.version, platform: enumLabel(COWORK_TARGET_LABEL, release.target, "COWORK_TARGET_LABEL") })}
        >
          <Download className="h-4 w-4" aria-hidden="true" /> {t(MSG.downloadButton, { version: release.version })}
        </a>
        <span className="text-sm text-muted" title={enumTitle(release.target)}>
          {enumLabel(COWORK_TARGET_LABEL, release.target, "COWORK_TARGET_LABEL")}
          {release.pubDate ? t(MSG.released, { date: fmtDateTime(release.pubDate) }) : ""}
        </span>
      </div>
      <div>
        <p className="text-xs font-medium text-ink" id="cowork-sha-label">{t(MSG.shaLabel)}</p>
        <code
          aria-labelledby="cowork-sha-label"
          className="mt-1 block select-all break-all rounded-lg bg-card-2 px-3 py-2 font-mono text-xs text-ink"
        >
          {release.sha256}
        </code>
        <p className="mt-1 text-xs text-muted">
          {tNode(release.target === "windows-x86_64" ? MSG.verifyWindows : MSG.verifyMac, {
            command: verifyCommand(release),
            code: (chunks) => <code className="font-mono">{chunks}</code>,
          })}
        </p>
      </div>
    </div>
  );
}

export function CoworkDownloadCard() {
  const target = detectCoworkTarget(readClientPlatform());
  const release = useQuery({
    queryKey: ["cowork-download", target],
    queryFn: () => coworkDownloadApi.latest(target!),
    enabled: target !== null,
    retry: false,
    staleTime: 5 * 60_000,
  });

  return (
    <section aria-labelledby="cowork-download-heading" className="mb-6">
      <Card>
        <h2 id="cowork-download-heading" className="text-base font-semibold text-ink">{t(MSG.title)}</h2>
        <p className="mt-1 text-sm text-muted">
          {t(MSG.intro)}
        </p>

        {target === null && <p className="mt-3 text-sm text-ink">{t(COWORK_UNSUPPORTED_OS)}</p>}

        {target !== null && release.isLoading && (
          <div className="mt-3"><Spinner label={t(MSG.checking)} /></div>
        )}

        {target !== null && release.isError && (
          <div className="mt-3 rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="alert">
            <p className="font-semibold">{t(COWORK_FEED_MISSING)}</p>
            <details className="mt-1">
              <summary className="cursor-pointer rounded text-xs focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">{t(MSG.techSummary)}</summary>
              <p className="mt-1 break-words font-mono text-xs [overflow-wrap:anywhere]">
                {coworkFeedErrorDetail(release.error)}
              </p>
            </details>
          </div>
        )}

        {release.data && <ReleaseBody release={release.data} />}
      </Card>
    </section>
  );
}
