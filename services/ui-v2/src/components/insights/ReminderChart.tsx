/**
 * Khối "Nhắc ticket im lặng" (spec insights-ticket-dashboard §Design 2, 3, 7): đường số ticket được nhắc theo
 * ngày (kỳ "Hôm nay" theo giờ — cùng hình `points[]`). SVG tự vẽ, không thư viện biểu đồ. Điểm `tickets: null`
 * (không có lượt quét) để TRỐNG: đường ngắt, không vẽ 0, không có nút. Mỗi điểm có dữ liệu là một `<button>` HTML
 * đặt đè lên SVG (SVG không có nút thật), bấm mở đúng danh sách ticket đã nhắc ở mốc đó.
 *
 * Dòng đầu theo mockup: "✓ Hôm nay 08:00 · 45 ticket · 0 lỗi · hôm qua 49" — mốc có quét gần nhất (giờ = lượt quét
 * gần nhất, vì mốc có quét gần nhất chứa chính lượt đó), mỗi số một nút mở danh sách của nó. Điểm đầu, điểm cao
 * nhất và điểm cuối có nhãn số nhìn thấy được. "Hôm nay" = ngày cuối của kỳ (`period.to`: mọi kỳ gồm hôm nay, R-2).
 */
import { Fragment } from "react";
import { fmtDateTime, fmtNumber, intlLocale } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { HoverTip } from "@/components/insights/HoverTip";
import { EmptyLine, OverviewCard } from "@/components/insights/OverviewCard";
import { openAria } from "@/components/insights/OverviewPanel.messages";
import { FAILED_SUFFIX, type ReminderPoint, type RemindersBlock, type TicketListTarget } from "@/lib/insightsTicketsApi";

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

const W = 460;
const H = 130;
const PAD_X = 16;
/** Chừa chỗ cho nhãn số của điểm cao nhất (nhãn nằm trên điểm). */
const PAD_TOP = 26;
const PAD_BOTTOM = 14;

/** Nhãn ngắn của một mốc: ngày `16/12`, giờ `08:00`. Đọc thẳng chuỗi (không qua `Date`) để khỏi lệch múi giờ. */
export function pointLabel(at: string, granularity: RemindersBlock["granularity"]): string {
  if (granularity === "hour") return at.slice(11, 16) || at;
  const [, m, d] = at.split("-");
  return d && m ? `${d.slice(0, 2)}/${m}` : at;
}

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

interface Placed {
  point: ReminderPoint;
  x: number;
  y: number | null;
}

function place(points: ReminderPoint[]): Placed[] {
  const max = Math.max(1, ...points.map((p) => p.tickets ?? 0));
  const step = points.length > 1 ? (W - PAD_X * 2) / (points.length - 1) : 0;
  return points.map((point, i) => ({
    point,
    x: points.length > 1 ? PAD_X + step * i : W / 2,
    y: point.tickets == null ? null : H - PAD_BOTTOM - (point.tickets / max) * (H - PAD_TOP - PAD_BOTTOM),
  }));
}

/** Đoạn đường liền mạch; `null` ngắt đoạn (nối thẳng qua là vẽ ra số không tồn tại). */
function paths(placed: Placed[]): string[] {
  const out: string[] = [];
  let cur: string[] = [];
  for (const p of placed) {
    if (p.y == null) {
      if (cur.length > 1) out.push(cur.join(" "));
      cur = [];
      continue;
    }
    cur.push(`${cur.length === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`);
  }
  if (cur.length > 1) out.push(cur.join(" "));
  return out;
}

/** Mốc có nhãn số nhìn thấy: điểm có quét đầu tiên, cao nhất (gặp trước nếu hoà) và cuối cùng. */
export function labelledPoints(points: ReminderPoint[]): Set<string> {
  const known = points.filter((p) => p.tickets != null);
  if (known.length === 0) return new Set();
  const top = known.reduce((best, p) => ((p.tickets ?? 0) > (best.tickets ?? 0) ? p : best), known[0]);
  return new Set([known[0].at, top.at, known[known.length - 1].at]);
}

const Sep = () => <span aria-hidden="true" className="text-muted">·</span>;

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
  const placed = place(points);
  const labelled = labelledPoints(points);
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
            <Sep />
            <HoverTip
              tip={t(MSG.latestTip, { label: label(latest.at), n: fmtNumber(latest.tickets) })}
              label={openAria(t(MSG.latestTip, { label: label(latest.at), n: fmtNumber(latest.tickets) }))}
              onClick={() => open(latest.at)}
              testId="reminder-latest"
              className="rounded-lg px-1 text-xl font-semibold text-ink hover:text-accent"
            >
              {t(MSG.latest, { n: fmtNumber(latest.tickets) })}
            </HoverTip>
            <Sep />
            <HoverTip
              tip={t(MSG.failedTip, { label: label(latest.at), n: fmtNumber(latest.failed) })}
              label={openAria(t(MSG.failedTip, { label: label(latest.at), n: fmtNumber(latest.failed) }))}
              onClick={() => open(`${latest.at}${FAILED_SUFFIX}`)}
              testId="reminder-failed"
              className={`rounded-lg px-1 font-semibold ${latest.failed > 0 ? "text-status-err" : "text-muted"} hover:text-accent`}
            >
              {t(MSG.failed, { n: fmtNumber(latest.failed) })}
            </HoverTip>
            {before && (
              <>
                <Sep />
                <HoverTip
                  tip={t(MSG.latestTip, { label: label(before.at), n: fmtNumber(before.tickets) })}
                  label={openAria(t(MSG.latestTip, { label: label(before.at), n: fmtNumber(before.tickets) }))}
                  onClick={() => open(before.at)}
                  testId="reminder-before"
                  className="rounded-lg px-1 text-muted hover:text-accent"
                >
                  {beforeText(before)}
                </HoverTip>
              </>
            )}
          </div>
          <div className="relative h-36 w-full" role="group" aria-label={t(MSG.chart)}>
            <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="h-full w-full text-accent" aria-hidden="true">
              {paths(placed).map((d, i) => (
                <path key={i} d={d} fill="none" stroke="currentColor" strokeWidth={2.5} strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
              ))}
            </svg>
            {placed.map(({ point, x, y }) => {
              if (y == null) return null;
              const tip = t(MSG.pointTip, { label: label(point.at), n: fmtNumber(point.tickets), f: fmtNumber(point.failed) });
              const pos = { left: `${(x / W) * 100}%`, top: `${(y / H) * 100}%` };
              return (
                <Fragment key={point.at}>
                  {labelled.has(point.at) && (
                    // Số đã nằm trong aria-label của nút ⇒ nhãn chỉ để nhìn.
                    <span
                      aria-hidden="true"
                      data-testid={`reminder-label-${point.at}`}
                      style={pos}
                      className="pointer-events-none absolute -translate-x-1/2 -translate-y-full pb-2 text-xs font-semibold text-ink"
                    >
                      {fmtNumber(point.tickets)}
                    </span>
                  )}
                  <HoverTip
                    tip={tip}
                    label={openAria(tip)}
                    onClick={() => open(point.at)}
                    testId={`reminder-point-${point.at}`}
                    style={pos}
                    className="absolute grid -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full"
                  >
                    <span aria-hidden="true" className="block h-2.5 w-2.5 rounded-full bg-accent ring-2 ring-card" />
                  </HoverTip>
                </Fragment>
              );
            })}
          </div>
          <div className="flex justify-between text-xs text-muted" aria-hidden="true">
            <span>{label(points[0].at)}</span>
            <span>{label(points[points.length - 1].at)}</span>
          </div>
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
