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

const LINK_CLASS =
  "inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition duration-200 bg-gradient-ai text-on-ai glow-ai hover:-translate-y-px hover:glow-ai-strong focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export const COWORK_UNSUPPORTED_OS = "RAI Cowork chạy trên Windows và macOS. Hãy mở trang này trên máy Windows hoặc Mac để tải.";
export const COWORK_FEED_MISSING = "Chưa có bản RAI Cowork cho môi trường này — liên hệ quản trị.";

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
          aria-label={`Tải RAI Cowork ${release.version} cho ${COWORK_TARGET_LABEL[release.target]}`}
        >
          <Download className="h-4 w-4" aria-hidden="true" /> Tải bản {release.version}
        </a>
        <span className="text-sm text-muted">
          {COWORK_TARGET_LABEL[release.target]}
          {release.pubDate ? ` · phát hành ${fmtDateTime(release.pubDate)}` : ""}
        </span>
      </div>
      <div>
        <p className="text-xs font-medium text-ink" id="cowork-sha-label">Mã kiểm SHA-256 của file cài</p>
        <code
          aria-labelledby="cowork-sha-label"
          className="mt-1 block select-all break-all rounded-lg bg-card-2 px-3 py-2 font-mono text-xs text-ink"
        >
          {release.sha256}
        </code>
        <p className="mt-1 text-xs text-muted">
          Sau khi tải, chạy <code className="font-mono">{verifyCommand(release)}</code>{" "}
          {release.target === "windows-x86_64" ? "trong PowerShell" : "trong Terminal"} và so với mã trên —
          khác dù một ký tự thì đừng cài, báo quản trị.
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
        <h2 id="cowork-download-heading" className="text-base font-semibold text-ink">Tải RAI Cowork</h2>
        <p className="mt-1 text-sm text-muted">
          Cài app RAI Cowork trên máy cần liên kết trước, rồi bấm “Liên kết máy mới”.
        </p>

        {target === null && <p className="mt-3 text-sm text-ink">{COWORK_UNSUPPORTED_OS}</p>}

        {target !== null && release.isLoading && (
          <div className="mt-3"><Spinner label="Đang kiểm bản RAI Cowork mới nhất…" /></div>
        )}

        {target !== null && release.isError && (
          <div className="mt-3 rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="alert">
            <p className="font-semibold">{COWORK_FEED_MISSING}</p>
            <p className="mt-1 break-words font-mono text-xs [overflow-wrap:anywhere]">
              Chi tiết kỹ thuật: {coworkFeedErrorDetail(release.error)}
            </p>
          </div>
        )}

        {release.data && <ReleaseBody release={release.data} />}
      </Card>
    </section>
  );
}
