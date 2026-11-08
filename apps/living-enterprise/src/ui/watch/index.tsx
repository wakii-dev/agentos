/**
 * "Điều phối viên AI đề xuất" (spec R-27): the proposal card in the right-hand HUD slot of the office, one
 * sentence, evidence with numbers, and four buttons (Xem nơi · Thử nếu như · Chấp nhận · Bỏ qua). Only on the
 * office view, and out of the way of the intro, the day replay, Presentation Mode and the Value Reveal.
 * Live with no risk: one quiet line per department (no SLA target in the table, or N/A) so the silence is
 * explained, never a made-up "all good".
 *
 * Mounted by Stage R3-0 in App.tsx. State: `store.proposals` (openProposal / decideProposal, session only);
 * detection: engine/watch.ts on `selectFeed`.
 */
import { useState } from "react";
import { t, useLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import type { WatchResult } from "@/engine/watch";
import { DEPARTMENT_SHORT } from "@/ui/labels";
import { MARGIN, PODS_BAND_H, TOP_BAND_BOTTOM } from "@/ui/shell/layout";
import { rightInset } from "@/ui/shell/useHudSlot";
import { selectRevealOpen, useReveal } from "@/ui/shell/reveal/revealStore";
import { ProposalCard } from "./ProposalCard";
import { useWatch } from "./useWatch";
import { WATCH_MSG as MSG } from "./messages";

const QUIET_MSG = { "no-target": MSG.noTarget, na: MSG.na, ok: MSG.ok } as const;

export function WatchCard() {
  useLocale();
  const shown = useStore((s) => s.intro === "done" && s.view === "office" && !s.day.playing && !s.presentation.active);
  const revealOpen = useReveal(selectRevealOpen);
  const active = shown && !revealOpen;
  const result = useWatch(active);
  const decisions = useStore((s) => s.proposals);
  const mode = useStore((s) => s.mode);
  const right = useStore(rightInset);
  const [hidden, setHidden] = useState<ReadonlySet<string>>(new Set());
  const [pick, setPick] = useState(0);
  if (!active) return null;

  const statusOf = (id: string) => decisions.find((d) => d.id === id)?.status ?? "open";
  const visible = result.proposals.filter((p) => statusOf(p.id) !== "declined" && !hidden.has(p.id));
  const style = { top: TOP_BAND_BOTTOM + PODS_BAND_H + MARGIN, right };

  if (visible.length === 0) {
    return mode === "live" ? <div className="pointer-events-none fixed z-20" style={style}><LiveQuiet result={result} /></div> : null;
  }
  const index = pick % visible.length;
  const p = visible[index];
  const status = statusOf(p.id) === "accepted" ? "accepted" : "open";
  return (
    <div className="pointer-events-none fixed z-20" style={style}>
      <ProposalCard
        key={p.id}
        proposal={p}
        status={status}
        index={index}
        count={visible.length}
        onNext={() => setPick(index + 1)}
        onHide={() => setHidden((h) => new Set([...h, p.id]))}
      />
    </div>
  );
}

/** Live with nothing to propose: why, per department. */
function LiveQuiet({ result }: { result: WatchResult }) {
  return (
    <details data-testid="watch-quiet" className="glass pointer-events-auto w-[300px] rounded-[var(--radius-card)] border border-line-soft px-3 py-2 text-[12px] shadow-[var(--shadow-card)]">
      <summary className="cursor-pointer text-[12px] font-semibold text-ink">{t(MSG.watching)}</summary>
      {!result.ready
        ? <p className="m-0 mt-1.5 text-muted">{t(MSG.notRead)}</p>
        : (
          <ul className="m-0 mt-1.5 list-none space-y-0.5 p-0">
            {result.quiet.map((q) => (
              <li key={q.groupId} data-testid={`watch-quiet-${q.groupId}`} data-status={q.status} className="flex justify-between gap-2">
                <span className="text-ink-2">{t(DEPARTMENT_SHORT[q.groupId])}</span>
                <span className="text-right text-muted">{t(QUIET_MSG[q.status])}</span>
              </li>
            ))}
          </ul>
        )}
    </details>
  );
}
