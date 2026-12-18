/**
 * Khối việc (spec cowork-chat-sessions R-2/R-3/R-4): every card of ONE task, in
 * one block, where the turn that started it stands.
 *
 * It CONTAINS the existing card views (`CardView`, `RunStatusView`) — no card is
 * redrawn here and no card contract changes. Order is fixed: file preview → plan
 * → permission → approval or run status → result → recovery. Parts the task has moved past
 * fold to one line (a `<details>` the person can open); the part that needs the
 * person now (permission button, progress) is drawn open; once the run is done
 * the result summary is the block's main content. A parked run says what it waits
 * for ONCE, in place (not one notice per status frame). Ids only under "Chi tiết".
 */
import { type ReactNode, useState } from "react";
import { CheckCircle2 } from "lucide-react";

import { Badge, Card } from "@/components/ui";

import { isDesktopHost } from "../ipc";
import { parkedNotice, phaseLabel } from "../runStatus";
import { CardView, PHASE_TONE, RunStatusView } from "./CardView";
import { originHost } from "./PermissionRequestView";
import { LateRunWatch } from "./TaskBlockLate";
import { type TaskBlockData, type TaskStage, taskStage, taskTime, taskTitle } from "./TaskBlockGroups";
import type { CoworkChat } from "./useCoworkChat";

const NUMBER = new Intl.NumberFormat("vi-VN");
const INFO = "bg-status-info-bg text-status-info";
const WARN = "bg-status-warn-bg text-status-warn";
const OK = "bg-status-ok-bg text-status-ok";

/** The compact status chip in the block header. */
export function taskChip(block: TaskBlockData, stage: TaskStage): { text: string; cls: string } {
  if (block.status && stage !== "plan" && stage !== "permission" && stage !== "understood") {
    return { text: phaseLabel(block.status.phase), cls: PHASE_TONE[block.status.phase] };
  }
  switch (stage) {
    case "done":
      return block.result?.summary && block.result.summary.failed > 0
        ? { text: "Xong một phần", cls: WARN }
        : { text: "Xong", cls: OK };
    case "permission":
      return { text: "Cần anh chị cho phép", cls: WARN };
    case "plan":
      return block.plan?.readiness.ok ? { text: "Chờ anh chị bấm Chạy", cls: INFO } : { text: "Cần chuẩn bị thêm", cls: WARN };
    case "waiting":
      return { text: "Chờ duyệt", cls: WARN };
    default:
      return { text: "Đã đọc file", cls: INFO };
  }
}

/** A part the task has moved past: one line, expandable to the full card. */
function DoneStep({ testId, line, children }: { testId: string; line: string; children: ReactNode }) {
  return (
    <details data-testid={testId} className="group rounded-xl border border-line-soft">
      <summary className="flex cursor-pointer select-none items-center gap-2 rounded-xl px-3 py-2 text-sm text-muted focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
        <CheckCircle2 className="h-4 w-4 shrink-0 text-status-ok" aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate">{line}</span>
        <span className="text-xs text-accent group-open:hidden">Xem lại</span>
      </summary>
      <div className="px-1 pb-1">{children}</div>
    </details>
  );
}

export function TaskBlock({ block, chat, onReview, onOpenRun }: {
  block: TaskBlockData;
  chat: CoworkChat;
  onReview: (approvalId: string) => void | Promise<void>;
  onOpenRun?: (runId: string) => void;
}) {
  const stage = taskStage(block);
  const chip = taskChip(block, stage);
  const time = taskTime(block);
  const card = (c: Parameters<typeof CardView>[0]["card"]) => (
    <CardView card={c} chat={chat} onReview={onReview} onOpenRun={onOpenRun} />
  );
  const [doing, setDoing] = useState("");
  const ran = block.status !== null || block.result !== null;
  const ticket = stage === "waiting" && (!block.status || block.status.phase === "awaiting_approval") ? block.approval : null;
  // R-3: the chat relay closed before the run ended ⇒ follow the run itself.
  // R-5: a resumed conversation may hold a run that finished after its turn was
  // stored (status "succeeded", no result card) ⇒ read the result the same way.
  const resultMissing = stage === "done" && !block.result && !block.recovery &&
    ["succeeded", "degraded", "partially_failed"].includes(block.status?.phase ?? "");
  // A run that failed while followed: still followed until it said where and why (#3345).
  const late = block.runId === null ? undefined : chat.late[block.runId];
  const failureMissing = late?.phase === "failed" && late.failure === null;
  const watch = block.runId !== null && (stage !== "done" || resultMissing || failureMissing) && !block.streaming && isDesktopHost();

  return (
    <Card className="p-4">
      <section data-testid="task-block" data-task-key={block.key} data-stage={stage}
        aria-label={`Việc: ${taskTitle(block)}`} className="flex flex-col gap-3">
        <header className="flex flex-wrap items-center gap-2">
          <h3 className="min-w-0 flex-1 truncate text-sm font-semibold text-ink" data-testid="task-block-title">
            {taskTitle(block)}{time ? <span className="font-normal text-muted"> · {time}</span> : null}
          </h3>
          <Badge className={chip.cls}><span data-testid="task-block-status">{chip.text}</span></Badge>
        </header>

        {block.sheet && (block.plan || block.permission || ran
          ? <DoneStep testId="task-step-sheet" line={`Đã xem file ${block.sheet.filename} · ${NUMBER.format(block.sheet.row_count)} dòng`}>{card(block.sheet)}</DoneStep>
          : card(block.sheet))}
        {block.plan && (ran
          ? <DoneStep testId="task-step-plan" line={`Kế hoạch · ${block.plan.steps.length} bước`}>{card(block.plan)}</DoneStep>
          : card(block.plan))}
        {block.permission && (ran
          ? <DoneStep testId="task-step-permission" line={`Đã xin phép mở ${originHost(block.permission.origin)}`}>{card(block.permission)}</DoneStep>
          : card(block.permission))}

        {/* What the run waits for is said once: by the ticket with its button, else by the notice. */}
        {ticket && <div key={ticket.approval_id}>{card(ticket)}</div>}
        {stage === "waiting" && !ticket && block.status && (
          <p data-testid="task-block-notice" role="status" className="rounded-xl bg-status-info-bg px-4 py-2 text-sm text-status-info">
            {parkedNotice(block.status.phase)}
          </p>
        )}
        {block.status && (stage !== "done" || !block.result) && (
          <RunStatusView card={!block.streaming && block.status.phase === "running" ? { ...block.status, status_text: doing } : block.status}
            onOpen={onOpenRun} inBlock />
        )}
        {block.result && card(block.result)}
        {block.recovery && card(block.recovery)}

        {block.runId && (
          <details className="text-xs text-muted" data-testid="task-block-details">
            <summary className="cursor-pointer select-none rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">Chi tiết</summary>
            <p className="mt-1">Mã lượt chạy: {block.runId}</p>
          </details>
        )}
        {watch && block.runId && <LateRunWatch runId={block.runId} onSettle={chat.settleRun} onDoing={setDoing} />}
      </section>
    </Card>
  );
}
