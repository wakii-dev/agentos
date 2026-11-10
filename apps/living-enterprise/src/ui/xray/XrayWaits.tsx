/**
 * What waits in one department (spec R-21), longest first: what it waits for, since how long, the approver by
 * title (never a person's name) and the cost of that wait. A wait for an approver reads "Đang chờ người duyệt ·
 * bước kiểm soát" in a calm tone: the control step of human-in-the-loop, never coloured as an error.
 */
import { fmt, t } from "@/i18n";
import type { WorkFeed } from "@/domain/types";
import type { XrayCell } from "@/engine/xray";
import { useStore } from "@/engine/store";
import { durationText, usdText as usd } from "./format";
import { XRAY_MSG as MSG } from "./messages";

const SHOWN = 6;
const KIND = { approval: MSG.waitApproval, data: MSG.waitData, login: MSG.waitLogin } as const;

export function WaitList({ cell, feed }: { cell: XrayCell; feed: WorkFeed }) {
  const humans = useStore((s) => s.humans);
  const rest = Math.max(0, cell.waiting - SHOWN);
  const unknownStart = Math.max(0, cell.waiting - cell.waits.length);
  return (
    <div data-testid="xray-waits" className="mt-2">
      <h3 className="m-0 text-[12px] font-semibold text-ink">{t(MSG.waitsTitle)}</h3>
      {cell.waits.length === 0 && <p className="m-0 mt-1 text-[12px] text-muted">{t(MSG.noWaits)}</p>}
      <ul className="m-0 mt-1 list-none space-y-1 p-0">
        {cell.waits.slice(0, SHOWN).map((w, i) => {
          const item = feed.items.find((it) => it.id === w.itemId);
          const role = item?.approverRole ?? humans.find((h) => h.id === item?.approverId)?.role ?? null;
          const cost = cell.waitCosts[i];
          return (
            <li key={w.itemId} data-testid="xray-wait" data-kind={w.kind} data-wait-ms={w.waitMs} className="rounded-md border border-line-soft bg-bg/40 px-2 py-1">
              <div className="flex items-baseline justify-between gap-2">
                <span className="min-w-0 text-[12px] leading-tight text-ink-2">{t(KIND[w.kind])}</span>
                <span className="shrink-0 text-[12px] font-semibold tabular-nums text-ink">{durationText(w.waitMs)}</span>
              </div>
              <div className="flex items-baseline justify-between gap-2 text-[11px] text-muted">
                <span className="min-w-0">{w.kind === "approval" ? (role ? t(MSG.approver, { role: t(role) }) : t(MSG.approverUnknown)) : ""}</span>
                <span className="shrink-0 tabular-nums">{cost === null ? t(MSG.na) : usd(cost)}</span>
              </div>
            </li>
          );
        })}
      </ul>
      {rest > 0 && <p className="m-0 mt-1 text-[11px] text-muted">{t(MSG.moreWaits, { n: fmt.int(rest) })}</p>}
      {unknownStart > 0 && <p className="m-0 mt-1 text-[11px] text-muted">{t(MSG.naWaits, { n: fmt.int(unknownStart) })}</p>}
      <p className="m-0 mt-1 text-[11px] text-muted">{cell.ratePerHourUsd === null ? t(MSG.rateNa) : t(MSG.rate, { v: usd(cell.ratePerHourUsd) })}</p>
      {feed.mode === "live" && <p className="m-0 mt-0.5 text-[11px] text-muted">{t(MSG.dataNa)}</p>}
    </div>
  );
}
