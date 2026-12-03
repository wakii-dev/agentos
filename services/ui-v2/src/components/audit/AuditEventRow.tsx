/**
 * Một dòng của dòng thời gian nhật ký (dùng chung `/audit` và `/runs/:id/audit`).
 * Chi tiết payload đi qua MỘT helper `lib/auditPayload.ts`: dòng đọc cho người dùng + mục
 * "Chi tiết kỹ thuật" mở rộng (id, vân tay, mã lỗi, dữ liệu gốc). Mã sự kiện gốc ở `title`.
 */
import { SEVERITY_DOT, auditEventLabel, auditEventSeverity, type AuditEvent } from "@/lib/auditApi";
import { describePayload } from "@/lib/auditPayload";
import { cn, fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { MSG } from "./AuditTimeline.messages";

export function AuditEventRow({ event }: { event: AuditEvent }) {
  const severity = auditEventSeverity(event.event_type);
  const label = auditEventLabel(event.event_type);
  const who = event.actor || t(MSG.system);
  const view = describePayload(event.payload, undefined, event.event_type);

  return (
    <li className="relative">
      <span
        aria-hidden="true"
        className={cn(
          "absolute top-1.5 -left-[25px] h-3 w-3 rounded-full border-2 border-card",
          SEVERITY_DOT[severity],
        )}
      />
      <p className="text-xs text-muted">{fmtDateTime(event.created_at)}</p>
      <p className="text-sm font-semibold text-ink" title={event.event_type}>{label}</p>
      <p className="text-xs text-muted" data-i18n="user-content">
        {who}
        {event.run_id ? t(MSG.runSuffix, { runId: event.run_id }) : ""}
      </p>
      {view.sentence && (
        <p
          className="mt-0.5 text-xs leading-5 text-ink"
          title={view.sentenceRaw || undefined}
          data-i18n="user-content"
        >
          {view.sentence}
        </p>
      )}
      {view.facts.length > 0 && (
        <p className="mt-0.5 text-xs leading-5 break-words text-muted" data-i18n="user-content">
          {view.facts.map((f, i) => (
            <span key={f.key} title={`${f.key}=${f.raw}`}>
              {i > 0 && " · "}
              {f.label}: {f.value}
            </span>
          ))}
        </p>
      )}
      {view.technical.length > 0 && (
        <details className="mt-1 text-xs text-muted">
          <summary className="w-fit cursor-pointer rounded text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
            {t(MSG.technicalDetails)}
          </summary>
          <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 font-mono" data-i18n="user-content">
            {view.technical.map((f, i) => (
              <div key={`${f.key}-${i}`} className="contents">
                <dt>{f.key}</dt>
                <dd className="break-all text-ink">{f.raw}</dd>
              </div>
            ))}
          </dl>
        </details>
      )}
    </li>
  );
}
