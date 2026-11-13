/**
 * Xem trước ngữ cảnh gửi kèm (spec platform-feedback R-6, AD-13): đúng đối tượng sẽ gửi trong trường
 * `context`, đã che token/email/SĐT ở client. Nhãn của `user_agent` là "Trình duyệt" (không hiện
 * tên kỹ thuật tiếng Anh của chuỗi trình duyệt — lint copy-jargon).
 */
import { defineMessages, t } from "@/lib/i18n";
import { fmtDateTime } from "@/lib/format";
import type { FeedbackContext } from "@/components/feedback/diagnostics";

const MSG = defineMessages({
  summary: { id: "feedback.context.summary", defaultMessage: "Thông tin gửi kèm (đã che dữ liệu nhạy cảm)", description: "Tiêu đề khối mở/đóng xem trước ngữ cảnh" },
  route: { id: "feedback.context.route", defaultMessage: "Trang", description: "Nhãn: đường dẫn trang trong Portal" },
  url: { id: "feedback.context.url", defaultMessage: "Địa chỉ", description: "Nhãn: URL đầy đủ (đã che tham số nhạy cảm)" },
  time: { id: "feedback.context.time", defaultMessage: "Thời điểm", description: "Nhãn: lúc mở panel" },
  browser: { id: "feedback.context.browser", defaultMessage: "Trình duyệt", description: "Nhãn: chuỗi nhận diện trình duyệt (UA) — không dịch theo tên kỹ thuật của trường" },
  viewport: { id: "feedback.context.viewport", defaultMessage: "Kích thước cửa sổ", description: "Nhãn: kích thước vùng hiển thị" },
  viewportValue: { id: "feedback.context.viewport-value", defaultMessage: "{w} × {h} px", description: "Giá trị kích thước cửa sổ; {w},{h} = số điểm ảnh" },
  locale: { id: "feedback.context.locale", defaultMessage: "Ngôn ngữ", description: "Nhãn: ngôn ngữ giao diện" },
  build: { id: "feedback.context.build", defaultMessage: "Phiên bản giao diện", description: "Nhãn: mã bản build của Portal" },
  console: { id: "feedback.context.console", defaultMessage: "Lỗi gần đây trên trang ({count})", description: "Nhãn: số dòng lỗi/cảnh báo gần nhất gửi kèm; {count} = số dòng" },
  noConsole: { id: "feedback.context.no-console", defaultMessage: "Không có lỗi nào được ghi lại.", description: "Khi chưa có dòng lỗi nào" },
});

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="grid grid-cols-[10rem_1fr] gap-2">
      <dt className="text-muted">{label}</dt>
      <dd className="min-w-0 break-words text-ink [overflow-wrap:anywhere]" data-i18n="user-content">{value}</dd>
    </div>
  );
}

export function FeedbackContextPreview({ context }: { context: FeedbackContext }) {
  return (
    <details className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm">
      <summary className="cursor-pointer font-medium text-ink">{t(MSG.summary)}</summary>
      <dl className="mt-2 flex flex-col gap-1 text-xs">
        <Row label={t(MSG.route)} value={context.route} />
        <Row label={t(MSG.url)} value={context.url} />
        <Row label={t(MSG.time)} value={fmtDateTime(context.timestamp)} />
        <Row label={t(MSG.browser)} value={context.user_agent} />
        <Row label={t(MSG.viewport)} value={t(MSG.viewportValue, { w: context.viewport.w, h: context.viewport.h })} />
        <Row label={t(MSG.locale)} value={context.locale} />
        <Row label={t(MSG.build)} value={context.app_build} />
      </dl>
      <p className="mt-2 text-xs font-medium text-ink">{t(MSG.console, { count: context.console.length })}</p>
      {context.console.length === 0 ? (
        <p className="text-xs text-muted">{t(MSG.noConsole)}</p>
      ) : (
        <ul className="mt-1 scrollbar-ui flex max-h-40 flex-col gap-1 overflow-auto font-mono text-xs">
          {context.console.map((entry, index) => (
            <li key={`${entry.at}-${index}`} className="break-words text-muted [overflow-wrap:anywhere]" data-i18n="user-content">
              {`[${entry.level}] ${entry.message}`}
            </li>
          ))}
        </ul>
      )}
    </details>
  );
}
