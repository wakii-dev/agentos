/**
 * One proposal (spec R-27): who proposes, one sentence, the evidence with numbers, and the four choices.
 * "Chấp nhận" and "Bỏ qua" only record the choice in this session; nothing is carried out or sent.
 * Demo numbers carry the DEMO badge (the Settings switch); a Live number from the assumption table always
 * carries "theo giả định · bản n · ngày".
 */
import { useNavigate } from "react-router-dom";
import clsx from "clsx";
import { Check, ChevronRight, FlaskConical, MapPin, X } from "lucide-react";
import { t, useLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import type { WatchProposal } from "@/engine/watch";
import { Button, Chip, DemoBadge, IconButton } from "@/ui/common";
import { assumedLabel } from "@/ui/common/provenanceLabels";
import { evidenceRows, proposalSentence } from "./proposalCopy";
import { WATCH_MSG as MSG } from "./messages";

export interface ProposalCardProps {
  proposal: WatchProposal;
  status: "open" | "accepted";
  /** Position among the proposals shown, and how many there are. */
  index: number;
  count: number;
  onNext: () => void;
  onHide: () => void;
}

export function ProposalCard({ proposal: p, status, index, count, onNext, onHide }: ProposalCardProps) {
  useLocale();
  const navigate = useNavigate();
  const showMe = () => {
    const s = useStore.getState();
    s.setXray(true, "bottleneck");
    s.focusDepartment(p.groupId);
  };
  const tryWhatIf = () => {
    useStore.getState().openWhatIf(p.change);
    navigate("/economy");
  };
  return (
    <section
      role="region"
      aria-label={t(MSG.region)}
      data-testid="watch-card"
      data-group={p.groupId}
      data-kind={p.kind}
      data-status={status}
      data-count={count}
      className="glass pointer-events-auto w-[360px] rounded-[var(--radius-card)] border border-line-soft px-4 py-3 shadow-[var(--shadow-card)] animate-rise"
    >
      <header className="flex items-center gap-2">
        <span aria-hidden className="h-2 w-2 shrink-0 rounded-full bg-ai" />
        <h2 className="m-0 min-w-0 flex-1 truncate text-[13px] font-semibold text-ink">{t(MSG.title)}</h2>
        {p.provenance === "assumed" && p.assumptions
          ? <Chip tone="warn" testId="watch-assumed">{assumedLabel(p.assumptions)}</Chip>
          : <DemoBadge />}
        {status === "accepted" && <IconButton label={t(MSG.hideLabel)} onClick={onHide} data-testid="watch-hide"><X aria-hidden className="h-4 w-4" /></IconButton>}
      </header>
      <p data-testid="watch-sentence" className="m-0 mt-2 text-[14px] leading-snug text-ink">{proposalSentence(p)}</p>
      {/* A cell never pushes past the card: the value wraps under its label rather than run out (the
          "Nhân sự (2 nhân viên số rảnh)" overflow at 1440 px), and is never cut. */}
      <dl data-testid="watch-evidence" className="m-0 mt-2 grid grid-cols-2 gap-x-3 gap-y-1">
        {evidenceRows(p).map((r) => (
          <div key={r.id} data-testid={`watch-ev-${r.id}`} className={clsx("flex min-w-0 flex-wrap items-baseline justify-between gap-x-2 border-b border-line-soft py-0.5", r.wide && "col-span-2")}>
            <dt className="min-w-0 truncate text-[11px] text-muted">{r.label}</dt>
            <dd className="m-0 ml-auto min-w-0 text-right text-[12px] font-semibold tabular-nums text-ink break-words">{r.value}</dd>
          </div>
        ))}
      </dl>
      {status === "accepted"
        ? <p data-testid="watch-accepted" className="m-0 mt-2"><Chip tone="ok"><Check aria-hidden className="h-3 w-3" />{t(MSG.accepted)}</Chip></p>
        : <p className="m-0 mt-2 text-[11px] text-muted">{t(MSG.note)}</p>}
      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
        <Button size="sm" variant="outline" onClick={showMe} aria-label={t(MSG.showMeLabel)} data-testid="watch-show"><MapPin aria-hidden className="h-3.5 w-3.5" />{t(MSG.showMe)}</Button>
        <Button size="sm" variant="outline" onClick={tryWhatIf} aria-label={t(MSG.whatIfLabel)} data-testid="watch-whatif"><FlaskConical aria-hidden className="h-3.5 w-3.5" />{t(MSG.whatIf)}</Button>
        {status === "open" && (
          <>
            <Button size="sm" variant="primary" onClick={() => useStore.getState().decideProposal(p.id, "accepted")} aria-label={t(MSG.acceptLabel)} data-testid="watch-accept">{t(MSG.accept)}</Button>
            <Button size="sm" variant="ghost" onClick={() => useStore.getState().decideProposal(p.id, "declined")} aria-label={t(MSG.dismissLabel)} data-testid="watch-dismiss">{t(MSG.dismiss)}</Button>
          </>
        )}
        {count > 1 && (
          <Button size="sm" variant="ghost" className="ml-auto" onClick={onNext} data-testid="watch-next">
            {t(MSG.next, { i: index + 1, n: count })}<ChevronRight aria-hidden className="h-3.5 w-3.5" />
          </Button>
        )}
      </div>
    </section>
  );
}
