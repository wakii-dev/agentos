/**
 * Khối "Phiếu được tự duyệt" (spec insights-ticket-dashboard §Design 2, 3): tỉ lệ tự duyệt trên số phiếu đã quyết
 * (`approved`/`rejected`, không tính `cancelled`), chênh lệch với kỳ trước ghi bằng "điểm", thanh hai đoạn tự duyệt /
 * người duyệt. Số do backend đếm; ở đây chỉ chia tỉ lệ để hiển thị.
 */
import { cn, fmtNumber } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { HoverTip } from "@/components/insights/HoverTip";
import { OverviewCard } from "@/components/insights/OverviewCard";
import { openAria } from "@/components/insights/OverviewPanel.messages";
import { pct } from "@/components/insights/format";
import type { ApprovalsBlock, TicketListTarget } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  title: { id: "misc.insights.tickets.approvals.title", defaultMessage: "Phiếu được tự duyệt", description: "Tiêu đề khối tỉ lệ phiếu tự duyệt" },
  auto: { id: "misc.insights.tickets.approvals.auto", defaultMessage: "Tự duyệt", description: "Phiếu được hệ thống tự duyệt" },
  human: { id: "misc.insights.tickets.approvals.human", defaultMessage: "Người duyệt", description: "Phiếu do người duyệt hoặc từ chối" },
  partTip: { id: "misc.insights.tickets.approvals.part-tip", defaultMessage: "{label} · {n} phiếu · {pct} · kỳ trước {before}", description: "Tooltip một đoạn tự duyệt / người duyệt" },
  rateTip: { id: "misc.insights.tickets.approvals.rate-tip", defaultMessage: "Tự duyệt {pct} của {total} phiếu đã quyết · kỳ trước {before}", description: "Tooltip tỉ lệ tự duyệt" },
  up: { id: "misc.insights.tickets.approvals.up", defaultMessage: "Tăng {d} điểm so với kỳ trước", description: "Chênh tỉ lệ tự duyệt, tăng; {d} = số điểm phần trăm" },
  down: { id: "misc.insights.tickets.approvals.down", defaultMessage: "Giảm {d} điểm so với kỳ trước", description: "Chênh tỉ lệ tự duyệt, giảm" },
  same: { id: "misc.insights.tickets.approvals.same", defaultMessage: "Không đổi so với kỳ trước", description: "Tỉ lệ tự duyệt không đổi" },
  noPrevious: { id: "misc.insights.tickets.approvals.no-previous", defaultMessage: "Kỳ trước chưa có phiếu nào được quyết", description: "Không so được vì kỳ trước 0 phiếu" },
  none: { id: "misc.insights.tickets.approvals.none", defaultMessage: "Chưa có phiếu nào được quyết trong kỳ này.", description: "Khối tự duyệt khi 0 phiếu" },
});

const ONE_DECIMAL: Intl.NumberFormatOptions = { minimumFractionDigits: 1, maximumFractionDigits: 1 };

const rate = (auto: number, human: number): number | null => (auto + human > 0 ? auto / (auto + human) : null);

/** Câu chênh lệch tỉ lệ bằng "điểm" (điểm phần trăm), không phải % của %. */
export function deltaPoints(block: ApprovalsBlock): string {
  const now = rate(block.auto, block.human);
  const before = rate(block.previous.auto, block.previous.human);
  if (before === null) return t(MSG.noPrevious);
  if (now === null) return t(MSG.none);
  const d = Math.round((now - before) * 1000) / 10;
  if (d === 0) return t(MSG.same);
  return t(d > 0 ? MSG.up : MSG.down, { d: fmtNumber(Math.abs(d), ONE_DECIMAL) });
}

export function AutoApprovalCard({ block, onOpen }: { block: ApprovalsBlock; onOpen: (target: TicketListTarget) => void }) {
  const total = block.auto + block.human;
  const now = rate(block.auto, block.human);
  const beforeRate = pct(rate(block.previous.auto, block.previous.human));
  const open = (value: "auto" | "human" | "all") => onOpen({ metric: "approval", value, period: "current" });
  const parts = [
    { id: "auto" as const, label: t(MSG.auto), n: block.auto, before: block.previous.auto, tone: "bg-accent" },
    { id: "human" as const, label: t(MSG.human), n: block.human, before: block.previous.human, tone: "bg-line-field" },
  ];
  const rateTip = t(MSG.rateTip, { pct: pct(now), total: fmtNumber(total), before: beforeRate });

  return (
    <OverviewCard title={t(MSG.title)} testId="block-approvals">
      <div className="flex flex-wrap items-baseline gap-3">
        {/* Tỉ lệ là phần của MỌI phiếu đã quyết ⇒ bấm mở danh sách tất cả (`all`), không chỉ phần tự duyệt. */}
        <HoverTip
          tip={rateTip}
          label={openAria(rateTip)}
          onClick={() => open("all")}
          testId="approval-rate"
          className="rounded-lg px-1 text-2xl font-semibold text-ink hover:text-accent"
        >
          {pct(now)}
        </HoverTip>
        <span className="text-xs text-muted" data-testid="approval-delta">{deltaPoints(block)}</span>
      </div>
      <div className="flex h-3 w-full gap-0.5">
        {total > 0 &&
          parts.map((p) =>
            p.n > 0 ? (
              <HoverTip
                key={p.id}
                tip={t(MSG.partTip, { label: p.label, n: fmtNumber(p.n), pct: pct(p.n / total), before: fmtNumber(p.before) })}
                label={openAria(t(MSG.partTip, { label: p.label, n: fmtNumber(p.n), pct: pct(p.n / total), before: fmtNumber(p.before) }))}
                onClick={() => open(p.id)}
                style={{ flexGrow: p.n, flexBasis: 0 }}
                className={cn("rounded-sm", p.tone)}
              />
            ) : null,
          )}
      </div>
      <ul className="flex flex-col gap-0.5">
        {parts.map((p) => (
          <li key={p.id}>
            <HoverTip
              tip={t(MSG.partTip, { label: p.label, n: fmtNumber(p.n), pct: pct(total > 0 ? p.n / total : null), before: fmtNumber(p.before) })}
              label={openAria(t(MSG.partTip, { label: p.label, n: fmtNumber(p.n), pct: pct(total > 0 ? p.n / total : null), before: fmtNumber(p.before) }))}
              onClick={() => open(p.id)}
              testId={`approval-legend-${p.id}`}
              className="flex w-full items-center gap-2 rounded-lg px-1 py-0.5 text-left text-sm hover:bg-card-2"
            >
              <span aria-hidden="true" className={cn("h-2.5 w-2.5 shrink-0 rounded-sm", p.tone)} />
              <span className="min-w-0 flex-1 text-ink">{p.label}</span>
              <span className="font-semibold text-ink">{fmtNumber(p.n)}</span>
            </HoverTip>
          </li>
        ))}
      </ul>
    </OverviewCard>
  );
}
