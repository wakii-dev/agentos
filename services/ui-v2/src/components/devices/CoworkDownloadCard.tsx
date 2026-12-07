/**
 * Thẻ "Tải RAI Cowork" trên trang Thiết bị (spec `cowork-appcenter-distribution` R-6 ·
 * IA §Design 9: KHÔNG thêm mục nav; ai thấy `/devices` (`devices.link`) thì thấy thẻ này).
 *
 * Mỗi nền tảng (macOS, Windows, iPhone/iPad) một dòng, đọc bản mới nhất từ core qua BFF
 * (`lib/coworkReleasesApi.ts`, nguồn App Center) — không code cứng URL/version ở FE.
 * Không còn khối SHA-256 (OQ-8): tính toàn vẹn dựa trên chữ ký của hệ điều hành.
 */
import { Card } from "@/components/ui";
import { CoworkReleaseRow } from "@/components/devices/CoworkReleaseRow";
import { COWORK_PLATFORMS } from "@/lib/coworkReleasesApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "work.cowork.card.title", defaultMessage: "Tải RAI Cowork", description: "Tiêu đề thẻ tải Cowork trên trang Thiết bị" },
  intro: { id: "work.cowork.card.intro", defaultMessage: "Cài app RAI Cowork trên máy cần liên kết trước, rồi bấm “Liên kết máy mới”.", description: "Mô tả thẻ tải Cowork; “Liên kết máy mới” là tên nút trên trang" },
});

export function CoworkDownloadCard() {
  return (
    <section aria-labelledby="cowork-download-heading" className="mb-6">
      <Card>
        <h2 id="cowork-download-heading" className="text-base font-semibold text-ink">{t(MSG.title)}</h2>
        <p className="mt-1 text-sm text-muted">{t(MSG.intro)}</p>
        <ul className="mt-3 grid gap-3 md:grid-cols-3">
          {COWORK_PLATFORMS.map((platform) => (
            <CoworkReleaseRow key={platform} platform={platform} />
          ))}
        </ul>
      </Card>
    </section>
  );
}
