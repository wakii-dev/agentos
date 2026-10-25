/**
 * ErrorRecovery — the `error_recovery` card (cowork-sheet-row-enrich R-9/R-12,
 * U8 "hỏng thì chỉ cách sửa"): what went wrong in one sentence and the ways out,
 * as buttons.
 *
 * The actions are data (cards.ts invariant 3): `retry_failed` and `reteach` go
 * back to the server as a chip turn carrying the action's `id` (the server that
 * offered them knows what each id means); `open_login` opens the live run view,
 * where each row waiting for a sign-in has its own box (the existing sign-in
 * path, `RunLivePanel`); `dismiss` only hides this card. The run id is a detail.
 */
import { useState } from "react";
import { AlertTriangle } from "lucide-react";

import { Button, Card } from "@/components/ui";

import type { ErrorRecoveryCard, RecoveryAction } from "../cards";
import type { CoworkChat } from "./useCoworkChat";

const NUMBER = new Intl.NumberFormat("vi-VN");

export function ErrorRecoveryView({ card, chat, onOpenRun }: {
  card: ErrorRecoveryCard;
  chat: CoworkChat;
  /** Opens the live run view ("Lượt chạy"); absent ⇒ `open_login` cannot be offered here. */
  onOpenRun?: (runId: string) => void;
}) {
  const [hidden, setHidden] = useState(false);
  if (hidden) return null;

  const loginReachable = onOpenRun !== undefined && card.run_id !== undefined;
  const act = (action: RecoveryAction) => {
    switch (action.kind) {
      case "retry_failed":
      case "reteach":
        chat.pickChip(action.id, action.label);
        return;
      case "open_login":
        if (loginReachable) onOpenRun(card.run_id as string);
        return;
      case "dismiss":
        setHidden(true);
    }
  };

  return (
    <Card className="p-4">
      <section data-testid="card-error_recovery" data-card="error_recovery" aria-label={card.title}
        className="flex flex-col gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-status-warn">
          <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />{card.title}
        </h3>
        <p className="text-sm text-ink">{card.reason_text}</p>
        {card.failed_rows !== undefined && card.failed_rows > 0 && (
          <p className="text-xs text-muted" data-testid="error-recovery-rows">
            {NUMBER.format(card.failed_rows)} dòng chưa làm được — các dòng khác vẫn giữ kết quả.
          </p>
        )}
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Cách xử lý">
          {card.actions.map((action, i) => {
            const blocked = action.kind === "open_login" && !loginReachable;
            const busy = (action.kind === "retry_failed" || action.kind === "reteach") && chat.busy;
            return (
              <Button key={action.id} variant={i === 0 && action.kind !== "dismiss" ? "primary" : "ghost"}
                className="px-3 py-1.5 text-xs" data-testid={`recovery-${action.kind}`} data-action-id={action.id}
                disabled={blocked || busy} onClick={() => act(action)}>
                {action.label}
              </Button>
            );
          })}
        </div>
        {card.actions.some((a) => a.kind === "open_login") && !loginReachable && (
          <p className="text-xs text-muted" data-testid="error-recovery-login-note">
            Để đăng nhập, anh chị mở tab Lượt chạy của lượt này — mỗi dòng cần đăng nhập có ô riêng.
          </p>
        )}
        {card.run_id && (
          <details className="text-xs text-muted">
            <summary className="cursor-pointer select-none rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">Chi tiết</summary>
            <p className="mt-1">Lượt chạy {card.run_id}</p>
          </details>
        )}
      </section>
    </Card>
  );
}
