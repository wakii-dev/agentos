/**
 * Dòng thời gian của một báo cáo (spec platform-feedback R-9, R-10): gửi báo cáo, đổi trạng thái, trả
 * lời của team / của người báo, tệp tải được. Tệp gắn với sự kiện qua `event_id` (tệp gửi cùng báo cáo
 * thuộc sự kiện `created`, tệp của trả lời thuộc sự kiện `reply`); tệp không gắn sự kiện nào hiện cuối.
 */
import { Download } from "lucide-react";
import { fmtBytes, fmtDateTime } from "@/lib/format";
import { enumLabel } from "@/lib/enumLabel";
import { defineMessages, t } from "@/lib/i18n";
import { feedbackApi } from "@/lib/feedbackApi";
import type { FeedbackAttachment, FeedbackEvent } from "@/lib/feedbackTypes";
import { ACTOR_LABELS } from "@/components/feedback/feedbackMessages";
import { statusLabel } from "@/components/feedback/FeedbackStatusBadge";

const MSG = defineMessages({
  heading: { id: "feedback.timeline.heading", defaultMessage: "Dòng thời gian", description: "Tiêu đề khối dòng thời gian" },
  created: { id: "feedback.timeline.created", defaultMessage: "Đã gửi báo cáo", description: "Sự kiện tạo báo cáo" },
  statusChanged: { id: "feedback.timeline.status-changed", defaultMessage: "Đổi trạng thái: {from} → {to}", description: "Sự kiện đổi trạng thái; {from},{to} = nhãn trạng thái" },
  statusSet: { id: "feedback.timeline.status-set", defaultMessage: "Trạng thái: {to}", description: "Sự kiện đổi trạng thái khi không có trạng thái cũ" },
  reply: { id: "feedback.timeline.reply", defaultMessage: "Trả lời", description: "Sự kiện trả lời" },
  otherFiles: { id: "feedback.timeline.other-files", defaultMessage: "Tệp đính kèm khác", description: "Nhóm tệp không gắn với sự kiện nào" },
  download: { id: "feedback.timeline.download", defaultMessage: "Tải {name} ({size})", description: "aria-label link tải tệp; {name} = tên tệp, {size} = dung lượng" },
  files: { id: "feedback.timeline.files", defaultMessage: "Tệp đính kèm", description: "aria-label danh sách tệp của một sự kiện" },
  reporterOther: { id: "feedback.timeline.reporter-other", defaultMessage: "Người báo", description: "Người thực hiện trên dòng thời gian khi người xem KHÔNG phải người báo (lead xem báo cáo của mảng)" },
});

function eventTitle(event: FeedbackEvent): string {
  if (event.kind === "created") return t(MSG.created);
  if (event.kind === "reply") return t(MSG.reply);
  return event.from_status
    ? t(MSG.statusChanged, { from: statusLabel(event.from_status), to: statusLabel(event.to_status) })
    : t(MSG.statusSet, { to: statusLabel(event.to_status) });
}

function FileLinks({ feedbackId, files }: { feedbackId: string; files: FeedbackAttachment[] }) {
  if (files.length === 0) return null;
  return (
    <ul aria-label={t(MSG.files)} className="mt-2 flex flex-wrap gap-2">
      {files.map((file) => (
        <li key={file.attachment_id}>
          <a
            href={feedbackApi.attachmentUrl(feedbackId, file.attachment_id)}
            download={file.file_name}
            aria-label={t(MSG.download, { name: file.file_name, size: fmtBytes(file.size_bytes) })}
            className="inline-flex items-center gap-1.5 rounded-xl border border-line bg-card-2 px-2.5 py-1 text-xs text-ink hover:border-accent/35"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            <span data-i18n="user-content">{file.file_name}</span>
            <span className="text-muted">{fmtBytes(file.size_bytes)}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}

/**
 * `viewerIsReporter`: người xem là người báo (mặc định) ⇒ sự kiện của người báo ghi "Bạn"; lead xem báo cáo
 * của người khác trong mảng (1c, R-21) ⇒ "Người báo".
 */
export function FeedbackTimeline({
  feedbackId, events, attachments, viewerIsReporter = true,
}: { feedbackId: string; events: FeedbackEvent[]; attachments: FeedbackAttachment[]; viewerIsReporter?: boolean }) {
  const actor = (kind: FeedbackEvent["actor_kind"]): string =>
    kind === "reporter" && !viewerIsReporter ? t(MSG.reporterOther) : enumLabel(ACTOR_LABELS, kind, "feedback.actor");
  const eventIds = new Set(events.map((e) => e.event_id));
  const loose = attachments.filter((a) => a.event_id === null || !eventIds.has(a.event_id));
  return (
    <section aria-labelledby={`${feedbackId}-timeline`} className="flex flex-col gap-2">
      <h3 id={`${feedbackId}-timeline`} className="text-sm font-semibold text-ink">{t(MSG.heading)}</h3>
      <ol className="flex flex-col gap-3 border-l border-line pl-4">
        {events.map((event) => (
          <li key={event.event_id} data-kind={event.kind} className="relative">
            <span className="absolute -left-[1.3rem] top-1.5 h-2 w-2 rounded-full bg-accent" aria-hidden="true" />
            <div className="flex flex-wrap items-baseline gap-x-2 text-sm">
              <span className="font-medium text-ink">{actor(event.actor_kind)}</span>
              <span className="text-ink">{eventTitle(event)}</span>
              <time dateTime={event.created_at} className="text-xs text-muted">{fmtDateTime(event.created_at)}</time>
            </div>
            {event.body && (
              <p className="mt-1 whitespace-pre-wrap break-words rounded-xl bg-card-2 px-3 py-2 text-sm text-ink [overflow-wrap:anywhere]" data-i18n="user-content">
                {event.body}
              </p>
            )}
            <FileLinks feedbackId={feedbackId} files={attachments.filter((a) => a.event_id === event.event_id)} />
          </li>
        ))}
      </ol>
      {loose.length > 0 && (
        <div>
          <p className="text-sm font-medium text-ink">{t(MSG.otherFiles)}</p>
          <FileLinks feedbackId={feedbackId} files={loose} />
        </div>
      )}
    </section>
  );
}
