/**
 * The non-text chat cards on the ui-v2 primitives. `citation` is NOT here — it
 * folds into the answer bubble (ChatBubble's own citation slot), exactly like
 * the portal's "Hỏi đáp quy định".
 */
import { CheckCircle2, Clock3, ExternalLink, PauseCircle, ShieldAlert, XCircle } from "lucide-react";

import { Badge, Button, Card } from "@/components/ui";

import { type ApprovalCard, type ChatCard, type ConfirmCard, type RunStatusCard, isPortalPath } from "../cards";
import { isWaitingForPerson, phaseLabel } from "../runStatus";
import type { CoworkChat } from "./useCoworkChat";
import { ConfirmAnswered } from "./ConfirmAnswered";
import { ErrorRecoveryView } from "./ErrorRecoveryView";
import { FormCardView } from "./FormCardView";
import { PermissionRequestView } from "./PermissionRequestView";
import { DownloadableRunResult } from "./RunResultView";
import { SheetPreviewView } from "./SheetPreviewView";
import { WorkPlanView } from "./WorkPlanView";

// Total over `RunStatusCard["phase"]` on purpose: a phase added to the contract
// is a type error here, not a card rendered with an undefined class.
export const PHASE_TONE: Record<RunStatusCard["phase"], string> = {
  pending: "bg-status-info-bg text-status-info",
  running: "bg-status-info-bg text-status-info",
  awaiting_approval: "bg-status-warn-bg text-status-warn",
  awaiting_login: "bg-status-warn-bg text-status-warn",
  degraded: "bg-status-warn-bg text-status-warn",
  succeeded: "bg-status-ok-bg text-status-ok",
  partially_failed: "bg-status-warn-bg text-status-warn",
  failed: "bg-status-err-bg text-status-err",
  cancelled: "bg-card-2 text-muted",
};

function PhaseIcon({ phase }: { phase: RunStatusCard["phase"] }) {
  const cls = "h-4 w-4";
  if (phase === "succeeded") return <CheckCircle2 className={cls} aria-hidden="true" />;
  if (phase === "failed" || phase === "cancelled") return <XCircle className={cls} aria-hidden="true" />;
  // Parked (waiting for a person) and degraded both read as "stopped, not done":
  // asked through the set so a new park state gets the pause icon for free.
  if (isWaitingForPerson(phase) || phase === "degraded") return <PauseCircle className={cls} aria-hidden="true" />;
  return <Clock3 className={cls} aria-hidden="true" />;
}

export function RunStatusView({ card, onOpen }: { card: RunStatusCard; onOpen?: (runId: string) => void }) {
  const ticket = card.artifacts.map((a) => JSON.stringify(a)).join(" ").match(/SSC-[A-Za-z0-9-]+/)?.[0];
  return (
    <Card className="p-4">
      <div data-testid="card-run_status" data-card="run_status" data-phase={card.phase} className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Badge className={PHASE_TONE[card.phase]}>
            <span className="inline-flex items-center gap-1"><PhaseIcon phase={card.phase} />{phaseLabel(card.phase)}</span>
          </Badge>
          {onOpen && (
            <Button variant="ghost" className="px-2 py-0.5 text-xs" data-testid="run-status-open" onClick={() => onOpen(card.run_id)}>
              Xem trực tiếp
            </Button>
          )}
          {card.steps_total > 0 && (
            <span className="text-xs text-muted">· bước {Math.min(card.step_index + 1, card.steps_total)}/{card.steps_total}</span>
          )}
        </div>
        <p className="text-sm text-ink">{card.status_text}</p>
        {card.degraded_reason && <p className="rounded-xl bg-status-warn-bg px-3 py-2 text-sm text-status-warn">{card.degraded_reason}</p>}
        {ticket && <p className="text-sm text-ink">Mã phiếu: <span className="font-semibold">{ticket}</span></p>}
      </div>
    </Card>
  );
}

function ConfirmView({ card, chat }: { card: ConfirmCard; chat: CoworkChat }) {
  const decision = chat.decisions[card.turn_id];
  return (
    <div data-testid="card-confirm" data-card="confirm" data-plan-hash={card.plan_hash} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-base font-semibold text-ink">{card.title}</h3>
        {card.effects === "write" && <Badge className="bg-status-warn-bg text-status-warn">Có ghi vào hệ thống</Badge>}
      </div>
      <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1.5 text-sm">
        {card.rows.map((row) => (
          <div key={row.label} className="contents">
            <dt className="text-muted">{row.label}</dt>
            <dd className="font-medium text-ink">{row.value}</dd>
          </div>
        ))}
      </dl>
      {decision ? <ConfirmAnswered decision={decision} /> : (
        <div className="flex gap-2">
          <Button data-testid="confirm-submit" disabled={chat.busy} onClick={() => chat.confirm(card, "approve")}>{card.confirm_label}</Button>
          <Button variant="ghost" data-testid="confirm-cancel" disabled={chat.busy} onClick={() => chat.confirm(card, "cancel")}>{card.cancel_label}</Button>
        </div>
      )}
    </div>
  );
}

function ApprovalView({ card, onReview }: { card: ApprovalCard; onReview: (id: string) => void }) {
  return (
    <div data-testid="card-approval" data-card="approval" data-state={card.state} className="flex flex-wrap items-center gap-2 text-sm">
      <Badge className="bg-status-warn-bg text-status-warn">Chờ duyệt</Badge>
      <span className="text-ink">Người duyệt: <span className="font-semibold">{card.approver_display ?? card.approver_role}</span></span>
      <Button variant="ghost" className="px-3 py-1 text-xs" data-testid={`review-${card.approval_id}`} onClick={() => onReview(card.approval_id)}>Mở phiếu duyệt</Button>
    </div>
  );
}

/**
 * One card inside (or under) an answer — the component registry of the chat
 * (kind → trusted component). Returns null for kinds the bubble owns; a kind this
 * client does not know never reaches here (`isChatCard` skips it).
 */
export function CardView({ card, chat, onReview, onOpenRun }: {
  card: ChatCard;
  chat: CoworkChat;
  onReview: (approvalId: string) => void;
  /** Opens "Lượt chạy" for a run (`error_recovery` "đăng nhập", `run_result` "Xem chi tiết"); optional. */
  onOpenRun?: (runId: string) => void;
}) {
  switch (card.card) {
    case "clarify":
      // Same look as the portal's clarify box; the options here are intents.
      return (
        <div data-testid="card-clarify" data-card="clarify" className="mt-3 rounded-xl bg-status-info-bg/50 p-3">
          <p className="text-xs font-semibold text-ink">{card.question}</p>
          <div className="mt-2 flex flex-col items-start gap-2" role="group" aria-label="Chọn việc anh chị muốn làm">
            {card.options.map((o) => (
              <Button key={o.label} variant="ghost" className="justify-start text-left" disabled={chat.busy}
                data-testid={`chip-${o.label}`} onClick={() => chat.pickChip(o.label, o.title)}>
                {o.title}
              </Button>
            ))}
          </div>
        </div>
      );
    case "next_steps":
      return (
        <div data-testid="card-next_steps" data-card="next_steps" className="flex flex-wrap gap-2">
          {card.options.map((o) =>
            o.kind === "link" ? (
              // A Portal page (e.g. the teach session a `teach` turn opened): opened
              // in the browser, never posted back as a chip turn. A path that is not
              // a plain Portal path is not drawn at all.
              isPortalPath(o.id) && (
                <Button key={o.id} variant="ghost" className="rounded-full px-3 py-1.5 text-xs"
                  data-testid={`link-${o.id}`} data-kind="link" onClick={() => chat.openLink(o.id)}>
                  {o.label}<ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              )
            ) : (
              <Button key={o.id} variant="ghost" className="rounded-full px-3 py-1.5 text-xs"
                data-testid={`chip-${o.id}`} disabled={chat.busy} onClick={() => chat.pickChip(o.id, o.label)}>
                {o.label}
              </Button>
            ),
          )}
        </div>
      );
    case "form":
      return <Card className="p-4"><FormCardView card={card} disabled={chat.busy} onSubmit={chat.submitForm} /></Card>;
    case "confirm":
      return <Card className="p-4"><ConfirmView card={card} chat={chat} /></Card>;
    case "approval":
      return <ApprovalView card={card} onReview={onReview} />;
    case "held":
      return (
        <p data-testid="card-held" data-card="held" className="flex items-start gap-2 rounded-xl bg-card-2 px-3 py-2 text-sm text-muted">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />{card.text}
        </p>
      );
    case "run_result":
      // R-3: in the chat only the summary + download + "Xem chi tiết"; the
      // cell-by-cell table lives in the "Lượt chạy" tab.
      return <DownloadableRunResult card={card} variant="summary" onOpenDetail={onOpenRun} />;
    case "work_plan":
      return <WorkPlanView card={card} chat={chat} />;
    case "sheet_preview":
      return <SheetPreviewView card={card} />;
    case "permission_request":
      return <PermissionRequestView card={card} />;
    case "error_recovery":
      return <ErrorRecoveryView card={card} chat={chat} onOpenRun={onOpenRun} />;
    default:
      return null;
  }
}
