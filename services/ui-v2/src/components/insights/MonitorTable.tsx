/**
 * Khối "Ticket theo Monitor" (spec insights-ticket-dashboard R-20, §Design 9): mỗi Monitor một dòng — tổng ticket và
 * số theo từng nhóm "Kết quả" (cùng bảy nhóm với thanh trạng thái); dòng cuối "Chưa gắn Monitor". Mọi ô số là một
 * nút (kể cả số 0) mở danh sách `monitor` với `value` = tên hoặc `tên|nhóm`; số trên ô = số dòng của ngăn = số dòng
 * Excel vì cùng ra từ MỘT hàm backend. FE chỉ in số backend trả, không cộng, không sắp lại ngoài việc đặt dòng "chưa
 * gắn" ở cuối. Phòng chưa khai kết luận ⇒ `groups` rỗng ⇒ chỉ còn cột Tổng. `null` ⇒ "Chưa cấu hình".
 * Trên bảng có một thanh xếp chồng dùng chung (`StackedBar`): MỘT thanh tổng chia theo Monitor (rộng theo `total`),
 * mỗi đoạn là nút mở danh sách của Monitor đó; ô màu ở cột đầu nối đoạn với dòng (màu chỉ là phụ).
 */
import { fmtNumber } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { HoverTip } from "@/components/insights/HoverTip";
import { EmptyLine, OverviewCard } from "@/components/insights/OverviewCard";
import { openAria, statusLabel } from "@/components/insights/OverviewPanel.messages";
import { NEUTRAL_SWATCH, StackedBar, seriesSwatch, type StackSegment } from "@/components/insights/StackedBar";
import { pct } from "@/components/insights/format";
import {
  NO_MONITOR, STATUS_GROUP_IDS, monitorValue, type MonitorRow, type StatusGroupId, type TicketListTarget,
} from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  title: { id: "misc.insights.tickets.monitors.title", defaultMessage: "Ticket theo Monitor", description: "Tiêu đề khối bảng ticket theo Monitor (người phụ trách)" },
  caption: { id: "misc.insights.tickets.monitors.caption", defaultMessage: "Số ticket của từng Monitor theo kết quả xử lý", description: "Caption (sr-only) bảng theo Monitor" },
  bar: { id: "misc.insights.tickets.monitors.bar", defaultMessage: "Tỉ lệ ticket theo Monitor", description: "Nhãn a11y thanh xếp chồng tỉ lệ ticket theo Monitor" },
  colMonitor: { id: "misc.insights.tickets.monitors.col-monitor", defaultMessage: "Monitor", description: "Cột tên Monitor" },
  colTotal: { id: "misc.insights.tickets.monitors.col-total", defaultMessage: "Tổng", description: "Cột tổng ticket của một Monitor" },
  none: { id: "misc.insights.tickets.monitors.none", defaultMessage: "Chưa gắn Monitor", description: "Dòng ticket chưa có Monitor" },
  totalTip: { id: "misc.insights.tickets.monitors.total-tip", defaultMessage: "{name} · {n} ticket", description: "Tooltip tổng ticket của một Monitor" },
  cellTip: { id: "misc.insights.tickets.monitors.cell-tip", defaultMessage: "{name} · {label} · {n} ticket · {pct}", description: "Tooltip số ticket của một Monitor ở một nhóm Kết quả; {pct} = tỉ lệ trên tổng của Monitor đó" },
});

type Open = (target: TicketListTarget) => void;

/** Dòng "chưa gắn" xuống cuối (backend đã đặt vậy; giữ ở đây để không phụ thuộc thứ tự). Sắp ổn định, không đổi thứ tự khác. */
const noneLast = (rows: MonitorRow[]): MonitorRow[] => [...rows].sort((a, b) => Number(a.monitor === null) - Number(b.monitor === null));

const rowId = (m: MonitorRow): string => m.monitor ?? NO_MONITOR;

function Cell({ tip, n, onClick, testId, strong = false }: {
  tip: string; n: number; onClick: () => void; testId: string; strong?: boolean;
}) {
  return (
    <HoverTip
      tip={tip}
      label={openAria(tip)}
      onClick={onClick}
      testId={testId}
      className={`rounded-lg px-2 py-0.5 text-sm hover:bg-card-2 hover:text-accent ${strong ? "font-semibold text-ink" : n > 0 ? "text-ink" : "text-muted"}`}
    >
      {fmtNumber(n)}
    </HoverTip>
  );
}

export function MonitorTable({ monitors, onOpen }: { monitors: MonitorRow[] | null | undefined; onOpen: Open }) {
  const rows = monitors ? noneLast(monitors) : [];
  const split = rows.some((m) => Object.keys(m.groups).length > 0);
  const groups: readonly StatusGroupId[] = split ? STATUS_GROUP_IDS : [];
  const open = (m: MonitorRow, state?: StatusGroupId) => onOpen({ metric: "monitor", value: monitorValue(m.monitor, state), period: "current" });
  // Thanh = MỘT thanh tổng chia theo Monitor (đoạn rộng theo `total`); màu chỉ là phụ, tên có ở tooltip và cột đầu bảng.
  const named = rows.filter((m) => m.monitor !== null);
  const swatchOf = (m: MonitorRow): string => (m.monitor === null ? NEUTRAL_SWATCH : seriesSwatch(named.indexOf(m)));
  const nameOf = (m: MonitorRow): string => m.monitor ?? t(MSG.none);
  const segments: StackSegment[] = rows.map((m) => {
    const tip = t(MSG.totalTip, { name: nameOf(m), n: fmtNumber(m.total) });
    return { id: rowId(m), weight: m.total, text: fmtNumber(m.total), swatch: swatchOf(m), tip, label: tip, onClick: () => open(m), testId: `monitor-seg-${rowId(m)}` };
  });
  return (
    <OverviewCard title={t(MSG.title)} configured={monitors != null} testId="block-monitors">
      {rows.length === 0 ? (
        <EmptyLine />
      ) : (
        <>
        <StackedBar segments={segments} testId="monitor-bar" ariaLabel={t(MSG.bar)} />
        <div className="scrollbar-ui overflow-x-auto">
          <table className="w-full text-left text-sm" data-testid="monitor-table">
            <caption className="sr-only">{t(MSG.caption)}</caption>
            <thead className="text-xs uppercase tracking-wide text-muted">
              <tr>
                <th scope="col" className="px-2 py-2">{t(MSG.colMonitor)}</th>
                <th scope="col" className="px-2 py-2 text-right">{t(MSG.colTotal)}</th>
                {groups.map((g) => <th key={g} scope="col" className="px-2 py-2 text-right">{statusLabel(g)}</th>)}
              </tr>
            </thead>
            <tbody>
              {rows.map((m) => {
                const name = nameOf(m);
                return (
                  <tr key={rowId(m)} className="border-t border-line" data-testid={`monitor-row-${rowId(m)}`}>
                    <th scope="row" className="max-w-[16rem] break-words px-2 py-1.5 text-left font-medium [overflow-wrap:anywhere]">
                      <span aria-hidden="true" className={`mr-2 inline-block h-2.5 w-2.5 rounded-sm ${swatchOf(m)}`} />
                      {m.monitor === null ? <span className="text-muted">{name}</span> : <span className="text-ink" data-i18n="user-content">{name}</span>}
                    </th>
                    <td className="px-2 py-1 text-right">
                      <Cell
                        tip={t(MSG.totalTip, { name, n: fmtNumber(m.total) })} n={m.total} strong
                        onClick={() => open(m)} testId={`monitor-total-${rowId(m)}`}
                      />
                    </td>
                    {groups.map((g) => {
                      const n = m.groups[g] ?? 0;
                      return (
                        <td key={g} className="px-2 py-1 text-right">
                          <Cell
                            tip={t(MSG.cellTip, { name, label: statusLabel(g), n: fmtNumber(n), pct: pct(m.total > 0 ? n / m.total : null) })}
                            n={n} onClick={() => open(m, g)} testId={`monitor-cell-${rowId(m)}-${g}`}
                          />
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        </>
      )}
    </OverviewCard>
  );
}
