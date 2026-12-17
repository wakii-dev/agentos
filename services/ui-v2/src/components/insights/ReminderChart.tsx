/**
 * Khối "Nhắc ticket im lặng" (spec insights-ticket-dashboard §Design 2, 3, 5b, 7; R-13): đường số ticket được nhắc
 * theo ngày (kỳ "Hôm nay" theo giờ — cùng hình `points[]`), có hàng riêng rộng hết trang. Phần vẽ (trục, đường,
 * cột bấm của từng điểm) ở `ReminderPlot.tsx`; ở đây là dòng tóm tắt và khung thẻ. Điểm `tickets: null` (không có
 * lượt quét) để TRỐNG: đường ngắt, không vẽ 0, không có nút.
 *
 * Dòng đầu theo mockup: "✓ Hôm nay 08:00 · 45 ticket · 0 lỗi · hôm qua 49" — mốc có quét gần nhất (giờ = lượt quét
 * gần nhất, vì mốc có quét gần nhất chứa chính lượt đó), mỗi số một nút mở danh sách của nó. Điểm đầu, điểm cao
 * nhất và điểm cuối có nhãn số nhìn thấy được. "Hôm nay" = ngày cuối của kỳ (`period.to`: mọi kỳ gồm hôm nay, R-2).
 */
import type { ReactNode } from "react";
import { fmtDateTime, fmtNumber, intlLocale } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { HoverTip } from "@/components/insights/HoverTip";
import { EmptyLine, OverviewCard } from "@/components/insights/OverviewCard";
import { openAria } from "@/components/insights/OverviewPanel.messages";
import { ReminderPlot } from "@/components/insights/ReminderPlot";
import { pointLabel } from "@/components/insights/reminderGeometry";
import { FAILED_SUFFIX, type ReminderPoint, type TicketListTarget, type RemindersBlock } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  title: { id: "misc.insights.tickets.reminders.title", defaultMessage: "Nhắc ticket im lặng", description: "Tiêu đề khối đường nhắc ticket" },
  pointTip: { id: "misc.insights.tickets.reminders.point-tip", defaultMessage: "{label} · {n} ticket đã nhắc · {f} lần ghi lỗi", description: "Tooltip một điểm của đường nhắc; {label} = ngày hoặc giờ" },
  latest: { id: "misc.insights.tickets.reminders.latest", defaultMessage: "{n} ticket", description: "Số ticket nhắc ở mốc gần nhất" },
  latestTip: { id: "misc.insights.tickets.reminders.latest-tip", defaultMessage: "{label} · {n} ticket đã nhắc", description: "Tooltip số ticket nhắc của một mốc" },
  failed: { id: "misc.insights.tickets.reminders.failed", defaultMessage: "{n} lỗi", description: "Số lần ghi nhắc lỗi ở mốc gần nhất" },
  failedTip: { id: "misc.insights.tickets.reminders.failed-tip", defaultMessage: "{label} · {n} lần ghi nhắc bị lỗi", description: "Tooltip số lần ghi nhắc lỗi" },
  before: { id: "misc.insights.tickets.reminders.before", defaultMessage: "{label} {n}", description: "Số ticket nhắc ở mốc liền trước; {label} = ngày hoặc giờ" },
  beforeYesterday: { id: "misc.insights.tickets.reminders.before-yesterday", defaultMessage: "hôm qua {n}", description: "Số ticket nhắc ở mốc liền trước khi mốc đó là hôm qua (giữa câu, viết thường)" },
  today: { id: "misc.insights.tickets.reminders.today", defaultMessage: "Hôm nay", description: "Đầu dòng tóm tắt: mốc gần nhất là hôm nay" },
  yesterday: { id: "misc.insights.tickets.reminders.yesterday", defaultMessage: "Hôm qua", description: "Đầu dòng tóm tắt: mốc gần nhất là hôm qua" },
  when: { id: "misc.insights.tickets.reminders.when", defaultMessage: "{day} {time}", description: "Mốc gần nhất ở đầu dòng tóm tắt; {day} = Hôm nay/Hôm qua/ngày, {time} = giờ quét" },
  okIcon: { id: "misc.insights.tickets.reminders.ok", defaultMessage: "Không có lần ghi nhắc lỗi", description: "Nhãn a11y dấu ✓ đầu dòng tóm tắt" },
  errIcon: { id: "misc.insights.tickets.reminders.err", defaultMessage: "Có lần ghi nhắc lỗi", description: "Nhãn a11y dấu ! đầu dòng tóm tắt" },
  lastRun: { id: "misc.insights.tickets.reminders.last-run", defaultMessage: "Lượt quét gần nhất: {time}", description: "Thời điểm lượt quét nhắc gần nhất" },
  empty: { id: "misc.insights.tickets.reminders.empty", defaultMessage: "Chưa có lượt quét nào trong kỳ này.", description: "Đường nhắc khi không có lượt quét" },
  chart: { id: "misc.insights.tickets.reminders.chart", defaultMessage: "Số ticket được nhắc theo thời gian", description: "Nhãn nhóm các điểm của đường nhắc" },
});

/** Ngày liền trước của `YYYY-MM-DD` (tính theo UTC trên chính chuỗi ngày — không lệch múi giờ); hỏng ⇒ `""`. */
export function dayBefore(ymd: string): string {
  const d = new Date(`${ymd.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return "";
  d.setUTCDate(d.getUTCDate() - 1);
  return d.toISOString().slice(0, 10);
}

/** Giờ:phút của một thời điểm ISO theo ngôn ngữ đang chọn (24 giờ). */
function clock(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleTimeString(intlLocale(), { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
}

const Sep = () => <span aria-hidden="true" className="text-muted">·</span>;

/** Dấu "·" đi liền với mục đứng SAU nó và không xuống dòng giữa hai thứ: dòng gãy ở màn hẹp thì dấu mở đầu dòng mới,
 * không bao giờ bị bỏ lại cuối dòng trên. */
function AfterSep({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex items-baseline gap-x-2 whitespace-nowrap">
      <Sep />
      {children}
    </span>
  );
}

export function ReminderChart({ block, today, onOpen }: {
  block: RemindersBlock | null;
  /** Ngày cuối của kỳ (`period.to`) = hôm nay. */
  today: string;
  onOpen: (target: TicketListTarget) => void;
}) {
  const points = block?.points ?? [];
  const known = points.filter((p) => p.tickets != null);
  const granularity = block?.granularity ?? "day";
  const label = (at: string) => pointLabel(at, granularity);
  const open = (value: string) => onOpen({ metric: "reminder", value, period: "current" });
  const latest = known[known.length - 1];
  const before = known[known.length - 2];
  const todayYmd = today.slice(0, 10);
  const yesterdayYmd = dayBefore(todayYmd);

  const dayWord = (at: string) => {
    const ymd = at.slice(0, 10);
    if (ymd === todayYmd) return t(MSG.today);
    if (ymd === yesterdayYmd) return t(MSG.yesterday);
    return pointLabel(ymd, "day");
  };
  const when = (p: ReminderPoint) => {
    const time = granularity === "hour" ? label(p.at) : block?.last_run_at ? clock(block.last_run_at) : "";
    return time ? t(MSG.when, { day: dayWord(p.at), time }) : dayWord(p.at);
  };
  const beforeText = (p: ReminderPoint) =>
    granularity === "day" && p.at.slice(0, 10) === yesterdayYmd
      ? t(MSG.beforeYesterday, { n: fmtNumber(p.tickets) })
      : t(MSG.before, { label: label(p.at), n: fmtNumber(p.tickets) });

  return (
    <OverviewCard title={t(MSG.title)} configured={block !== null} testId="block-reminders">
      {known.length === 0 ? (
        <EmptyLine text={t(MSG.empty)} />
      ) : (
        <>
          <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-sm" data-testid="reminder-header">
            <span
              role="img"
              aria-label={t(latest.failed > 0 ? MSG.errIcon : MSG.okIcon)}
              className={`font-semibold ${latest.failed > 0 ? "text-status-err" : "text-status-ok"}`}
            >
              {latest.failed > 0 ? "!" : "✓"}
            </span>
            <span className="font-semibold text-ink" data-testid="reminder-when">{when(latest)}</span>
            <AfterSep>
              <HoverTip
                tip={t(MSG.latestTip, { label: label(latest.at), n: fmtNumber(latest.tickets) })}
                label={openAria(t(MSG.latestTip, { label: label(latest.at), n: fmtNumber(latest.tickets) }))}
                onClick={() => open(latest.at)}
                testId="reminder-latest"
                className="rounded-lg px-1 text-xl font-semibold text-ink hover:text-accent"
              >
                {t(MSG.latest, { n: fmtNumber(latest.tickets) })}
              </HoverTip>
            </AfterSep>
            <AfterSep>
              <HoverTip
                tip={t(MSG.failedTip, { label: label(latest.at), n: fmtNumber(latest.failed) })}
                label={openAria(t(MSG.failedTip, { label: label(latest.at), n: fmtNumber(latest.failed) }))}
                onClick={() => open(`${latest.at}${FAILED_SUFFIX}`)}
                testId="reminder-failed"
                className={`rounded-lg px-1 font-semibold ${latest.failed > 0 ? "text-status-err" : "text-muted"} hover:text-accent`}
              >
                {t(MSG.failed, { n: fmtNumber(latest.failed) })}
              </HoverTip>
            </AfterSep>
            {before && (
              <AfterSep>
                <HoverTip
                  tip={t(MSG.latestTip, { label: label(before.at), n: fmtNumber(before.tickets) })}
                  label={openAria(t(MSG.latestTip, { label: label(before.at), n: fmtNumber(before.tickets) }))}
                  onClick={() => open(before.at)}
                  testId="reminder-before"
                  className="rounded-lg px-1 text-muted hover:text-accent"
                >
                  {beforeText(before)}
                </HoverTip>
              </AfterSep>
            )}
          </div>
          <ReminderPlot
            points={points}
            granularity={granularity}
            groupLabel={t(MSG.chart)}
            tipOf={(p) => t(MSG.pointTip, { label: label(p.at), n: fmtNumber(p.tickets), f: fmtNumber(p.failed) })}
            onOpen={open}
          />
        </>
      )}
      {block && known.length === 0 && (
        <p className="text-xs text-muted">
          {t(MSG.lastRun, { time: block.last_run_at ? fmtDateTime(block.last_run_at) : "—" })}
        </p>
      )}
    </OverviewCard>
  );
}
