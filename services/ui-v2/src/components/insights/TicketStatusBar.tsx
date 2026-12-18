/**
 * Khối "Trạng thái ticket" (spec insights-ticket-dashboard §Design 2, 3): thanh xếp chồng toàn chiều ngang +
 * chú thích 4 nhóm. "Đang chạy / chờ người" và "Chưa có kết luận" vẽ chung MỘT đoạn xám (OQ-3); tooltip và
 * ngăn nguồn tách hai loại. Mỗi đoạn, mỗi dòng chú thích và tổng là một nút mở danh sách; số bằng 0 vẫn bấm
 * được (ở chú thích). Màu chỉ là phụ — tên nhóm luôn có chữ (R-11). Nhóm "Chưa có kết luận" tách tiếp theo lý do
 * (R-19, `status.reasons`): mỗi lý do là một dòng con của chú thích và một dòng trong tooltip, bấm mở danh sách `reason`.
 */
import type { ReactNode } from "react";
import { fmtNumber } from "@/lib/format";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { HoverTip } from "@/components/insights/HoverTip";
import { EmptyLine, OverviewCard } from "@/components/insights/OverviewCard";
import { MSG as SHARED, openAria, reasonLabel, statusLabel } from "@/components/insights/OverviewPanel.messages";
import { pct } from "@/components/insights/format";
import type { ReasonId, StatusGroupId, TicketListTarget, TicketStatusBlock } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  title: { id: "misc.insights.tickets.status.title", defaultMessage: "Trạng thái ticket", description: "Tiêu đề khối thanh trạng thái ticket" },
  total: { id: "misc.insights.tickets.status.total", defaultMessage: "{n} ticket tiếp nhận", description: "Tổng ticket tiếp nhận trong kỳ (bấm được); {n} = số" },
  totalAria: { id: "misc.insights.tickets.status.total-aria", defaultMessage: "Ticket tiếp nhận trong kỳ: {n}", description: "aria-label của tổng ticket" },
  tip: { id: "misc.insights.tickets.status.tip", defaultMessage: "{label} · {n} ticket · {pct}", description: "Tooltip một nhóm trạng thái; {pct} = tỉ lệ trên tổng" },
  split: { id: "misc.insights.tickets.status.split", defaultMessage: "{running}: {a} · {unconcluded}: {b}", description: "Dòng 2 tooltip đoạn xám: tách hai loại đang xử lý" },
  gAuto: { id: "misc.insights.tickets.status.group-auto", defaultMessage: "Tự động hoàn toàn", description: "Nhóm chú thích: xong không cần người" },
  gIntervened: { id: "misc.insights.tickets.status.group-intervened", defaultMessage: "Xong sau can thiệp", description: "Nhóm chú thích: xong sau khi chạy lại hoặc xử lý tay" },
  gError: { id: "misc.insights.tickets.status.group-error", defaultMessage: "Đang lỗi", description: "Nhóm chú thích: đang lỗi hệ thống hoặc AI chưa chắc" },
  gProcessing: { id: "misc.insights.tickets.status.group-processing", defaultMessage: "Đang xử lý", description: "Nhóm chú thích: đang chạy hoặc chưa có kết luận" },
  reasons: { id: "misc.insights.tickets.status.reasons", defaultMessage: "Lý do chưa có kết luận", description: "Nhãn a11y danh sách lý do dưới dòng 'Chưa có kết luận' của chú thích" },
});

/** Lớp nền token của từng nhóm — hai nhóm "đang xử lý" cùng màu xám (vẽ chung một đoạn). */
const SWATCH: Record<StatusGroupId, string> = {
  auto_done: "bg-status-ok",
  rerun_done: "bg-status-info",
  manual_done: "bg-tab-teams",
  system_error: "bg-status-err",
  needs_review: "bg-status-warn",
  running: "bg-muted",
  unconcluded: "bg-muted",
};

const LEGEND: { title: MessageDescriptor; ids: StatusGroupId[] }[] = [
  { title: MSG.gAuto, ids: ["auto_done"] },
  { title: MSG.gIntervened, ids: ["rerun_done", "manual_done"] },
  { title: MSG.gError, ids: ["system_error", "needs_review"] },
  { title: MSG.gProcessing, ids: ["running", "unconcluded"] },
];

/** Đoạn có số in trong thanh khi chiếm ít nhất ngần này của tổng (hẹp hơn thì chỉ rê chuột). */
const LABEL_MIN_SHARE = 0.06;

type Open = (target: TicketListTarget) => void;

function tipOf(label: string, n: number, total: number): string {
  return t(MSG.tip, { label, n: fmtNumber(n), pct: pct(total > 0 ? n / total : null) });
}

function Segment({ id, count, total, tip, label, onOpen }: {
  id: StatusGroupId; count: number; total: number; tip: ReactNode; label: string; onOpen: Open;
}) {
  return (
    <HoverTip
      tip={tip}
      label={openAria(label)}
      onClick={() => onOpen({ metric: "status", value: id, period: "current" })}
      testId={`status-seg-${id}`}
      style={{ flexGrow: count, flexBasis: 0 }}
      className={`grid place-items-center rounded-md text-xs font-bold text-card ${SWATCH[id]}`}
    >
      {count / total >= LABEL_MIN_SHARE ? fmtNumber(count) : null}
    </HoverTip>
  );
}

export function TicketStatusBar({ block, onOpen }: { block: TicketStatusBlock | null; onOpen: Open }) {
  const count = (id: StatusGroupId) => block?.groups.find((g) => g.id === id)?.count ?? 0;
  const total = block?.total ?? 0;
  const running = count("running");
  const unconcluded = count("unconcluded");
  const processing = running + unconcluded;
  // Nhóm "Chưa có kết luận" tách theo lý do (R-19); các lý do cộng bằng `unconcluded`.
  const reasons = block?.reasons ?? [];
  const reasonText = (r: { id: ReasonId; count: number }) => tipOf(reasonLabel(r.id), r.count, total);
  const processingTip = (
    <>
      <span className="block">{tipOf(t(SHARED.sProcessing), processing, total)}</span>
      <span className="block">
        {t(MSG.split, { running: statusLabel("running"), a: fmtNumber(running), unconcluded: statusLabel("unconcluded"), b: fmtNumber(unconcluded) })}
      </span>
      {reasons.filter((r) => r.count > 0).map((r) => (
        <span key={r.id} className="block pl-3" data-testid={`status-tip-reason-${r.id}`}>{`${reasonLabel(r.id)}: ${fmtNumber(r.count)}`}</span>
      ))}
    </>
  );
  const processingLabel = [
    tipOf(t(SHARED.sProcessing), processing, total),
    t(MSG.split, { running: statusLabel("running"), a: fmtNumber(running), unconcluded: statusLabel("unconcluded"), b: fmtNumber(unconcluded) }),
    ...reasons.filter((r) => r.count > 0).map((r) => `${reasonLabel(r.id)}: ${fmtNumber(r.count)}`),
  ].join(". ");

  return (
    <OverviewCard
      title={t(MSG.title)}
      configured={block !== null}
      testId="block-status"
      aside={
        <HoverTip
          tip={t(MSG.totalAria, { n: fmtNumber(total) })}
          label={openAria(t(MSG.totalAria, { n: fmtNumber(total) }))}
          onClick={() => onOpen({ metric: "status", value: "all", period: "current" })}
          className="rounded-lg px-1 text-sm font-semibold text-ink hover:text-accent"
        >
          {t(MSG.total, { n: fmtNumber(total) })}
        </HoverTip>
      }
    >
      {total > 0 ? (
        <div className="flex h-8 w-full gap-0.5" data-testid="status-bar">
          {(["auto_done", "rerun_done", "manual_done", "system_error", "needs_review"] as const).map((id) =>
            count(id) > 0 ? (
              <Segment
                key={id} id={id} count={count(id)} total={total} onOpen={onOpen}
                tip={tipOf(statusLabel(id), count(id), total)}
                label={tipOf(statusLabel(id), count(id), total)}
              />
            ) : null,
          )}
          {processing > 0 && (
            <Segment
              id={running > 0 ? "running" : "unconcluded"} count={processing} total={total} onOpen={onOpen}
              tip={processingTip}
              label={processingLabel}
            />
          )}
        </div>
      ) : (
        <EmptyLine />
      )}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {LEGEND.map((group) => (
          <div key={group.title.id} className="min-w-0">
            <p className="text-xs font-medium uppercase tracking-wide text-muted">{t(group.title)}</p>
            <ul className="mt-1 flex flex-col gap-0.5">
              {group.ids.map((id) => (
                <li key={id}>
                  <HoverTip
                    tip={tipOf(statusLabel(id), count(id), total)}
                    label={openAria(tipOf(statusLabel(id), count(id), total))}
                    onClick={() => onOpen({ metric: "status", value: id, period: "current" })}
                    testId={`status-legend-${id}`}
                    className="flex w-full items-center gap-2 rounded-lg px-1 py-0.5 text-left text-sm hover:bg-card-2"
                  >
                    <span aria-hidden="true" className={`h-2.5 w-2.5 shrink-0 rounded-sm ${SWATCH[id]}`} />
                    <span className="min-w-0 flex-1 text-ink">{statusLabel(id)}</span>
                    <span className="font-semibold text-ink">{fmtNumber(count(id))}</span>
                  </HoverTip>
                  {id === "unconcluded" && reasons.length > 0 && (
                    <ul className="ml-6 mt-0.5 flex flex-col gap-0.5" aria-label={t(MSG.reasons)} data-testid="status-reasons">
                      {reasons.map((r) => (
                        <li key={r.id}>
                          <HoverTip
                            tip={reasonText(r)}
                            label={openAria(reasonText(r))}
                            onClick={() => onOpen({ metric: "reason", value: r.id, period: "current" })}
                            testId={`status-reason-${r.id}`}
                            className="flex w-full items-center gap-2 rounded-lg px-1 py-0.5 text-left text-xs hover:bg-card-2"
                          >
                            <span className="min-w-0 flex-1 text-muted">{reasonLabel(r.id)}</span>
                            <span className="font-semibold text-ink">{fmtNumber(r.count)}</span>
                          </HoverTip>
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </OverviewCard>
  );
}
