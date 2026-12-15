/**
 * Khối chỉ-đọc của phiếu duyệt GỬI THƯ (spec approval-mail-card R-3, R-4): "Thư sẽ gửi nếu bạn đồng ý"
 * (Gửi tới / CC / Tiêu đề / Tệp đính kèm) và "Ghi chú từ quy trình". Thuần trình bày, mọi giá trị là
 * chữ (React escape), link trong ghi chú qua `Linkify` (chỉ http/https).
 *
 * Phiếu không có `payload.mail_view` hợp lệ ⇒ không render gì (phiếu khác không đổi, R-6).
 */
import type { ReactNode } from "react";
import { Mail, Paperclip } from "lucide-react";
import { Linkify } from "@/components/kb/Linkify";
import { Badge } from "@/components/ui";
import type { Approval } from "@/lib/approvalsApi";
import { mailViewOf } from "@/lib/approvalMailView";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  heading: { id: "work.approvals.mail-view.heading", defaultMessage: "Thư sẽ gửi nếu bạn đồng ý", description: "Tiêu đề khối thông tin thư trên phiếu duyệt gửi thư" },
  to: { id: "work.approvals.mail-view.to", defaultMessage: "Gửi tới", description: "Nhãn người nhận thư" },
  cc: { id: "work.approvals.mail-view.cc", defaultMessage: "CC", description: "Nhãn người nhận bản sao (CC)" },
  subject: { id: "work.approvals.mail-view.subject", defaultMessage: "Tiêu đề", description: "Nhãn tiêu đề thư" },
  attachments: { id: "work.approvals.mail-view.attachments", defaultMessage: "Tệp đính kèm", description: "Nhãn tệp đính kèm khi chưa có tệp nào" },
  attachmentsCount: { id: "work.approvals.mail-view.attachments-count", defaultMessage: "Tệp đính kèm ({count})", description: "Nhãn tệp đính kèm; {count} = số tệp" },
  none: { id: "work.approvals.mail-view.none", defaultMessage: "Không có", description: "Giá trị rỗng của CC / tệp đính kèm" },
  missing: { id: "work.approvals.mail-view.missing", defaultMessage: "chưa có", description: "Giá trị thư còn thiếu (người nhận / tiêu đề)" },
  noteHeading: { id: "work.approvals.mail-view.note-heading", defaultMessage: "Ghi chú từ quy trình", description: "Tiêu đề khối ghi chú do quy trình gọi gửi thư kèm vào phiếu" },
});

const CHIP = "border border-line bg-card font-medium text-ink";

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-2">
      <dt className="shrink-0 font-medium text-muted sm:w-36">{label}</dt>
      <dd className="min-w-0 text-ink">{children}</dd>
    </div>
  );
}

function Chips({ items, icon }: { items: string[]; icon?: ReactNode }) {
  return (
    <ul className="flex flex-wrap gap-1.5">
      {items.map((item, index) => (
        <li key={`${item}-${index}`} className="min-w-0 max-w-full">
          <Badge wrap className={CHIP} data-i18n="user-content">{icon}{item}</Badge>
        </li>
      ))}
    </ul>
  );
}

export function MailViewPanel({ approval }: { approval: Approval }) {
  const view = mailViewOf(approval);
  if (!view) return null;
  const none = <span className="text-muted">{t(MSG.none)}</span>;
  return (
    <>
      <section data-testid="mail-view" className="rounded-xl border border-line bg-card-2 px-4 py-3">
        <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-ink">
          <Mail className="h-4 w-4 text-accent" aria-hidden="true" />
          {t(MSG.heading)}
        </h3>
        <dl className="flex flex-col gap-2 text-sm leading-6">
          <Row label={t(MSG.to)}>
            {view.to.length > 0 ? <Chips items={view.to} /> : <span className="text-muted">{t(MSG.missing)}</span>}
          </Row>
          <Row label={t(MSG.cc)}>{view.cc.length > 0 ? <Chips items={view.cc} /> : none}</Row>
          <Row label={t(MSG.subject)}>
            {view.subject !== null
              ? <span className="break-words font-medium" data-i18n="user-content">{view.subject}</span>
              : <span className="text-muted">{t(MSG.missing)}</span>}
          </Row>
          <Row label={view.attachments.length > 0 ? t(MSG.attachmentsCount, { count: view.attachments.length }) : t(MSG.attachments)}>
            {view.attachments.length > 0
              ? <Chips items={view.attachments} icon={<Paperclip className="mr-1 inline h-3 w-3 text-muted" aria-hidden="true" />} />
              : none}
          </Row>
        </dl>
      </section>
      {view.note !== null && (
        <section data-testid="mail-note" className="rounded-xl border border-line bg-card-2 px-4 py-3">
          <h3 className="mb-1 text-sm font-semibold text-ink">{t(MSG.noteHeading)}</h3>
          <p className="whitespace-pre-line text-sm leading-6 text-ink" data-i18n="user-content">
            <Linkify text={view.note} />
          </p>
        </section>
      )}
    </>
  );
}
