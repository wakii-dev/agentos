/**
 * Executive-in-the-loop: what is waiting for a decision, who asks, how risky, and the one action that
 * exists in this version. While the attract loop or a presentation plays the script through, the card
 * only informs. `gate` comes from selectApprovalGate.
 */
import { ShieldCheck } from "lucide-react";
import { selectMission, useStore } from "@/engine/store";
import { defineMessages, t, useLocale } from "@/i18n";
import { Button, Chip } from "@/ui/common";
import { RISK_LABEL } from "@/ui/timeline/messages";
import { actorName } from "./actors";
import type { ApprovalGate } from "./approvalGate";

const MSG = defineMessages({
  needs: { vi: "Cần phê duyệt", en: "Approval needed" },
  asks: { vi: "{name} đề nghị", en: "Requested by {name}" },
  decides: { vi: "{role} cần quyết định", en: "{role} must decide" },
  risk: { vi: "Rủi ro {risk}", en: "Risk: {risk}" },
  approve: { vi: "Duyệt", en: "Approve" },
  waiting: { vi: "Đang chờ anh/chị quyết định", en: "Waiting for your decision" },
  approved: { vi: "Đã duyệt, đang tiếp tục", en: "Approved, continuing" },
  script: { vi: "Tự chạy trình diễn: bước này đi tiếp theo kịch bản. Chạm vào điều khiển để tự quyết định.", en: "Showcase run: this step continues as scripted. Touch any control to decide for yourself." },
});

const RISK_TONE = { low: "ok", med: "warn", high: "err" } as const;

export function ApprovalCard({ gate }: { gate: ApprovalGate }) {
  useLocale();
  const mission = useStore(selectMission);
  const approval = useStore((s) => s.snapshot.steps[gate.stepId]?.approval);
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const grant = useStore((s) => s.grantApproval);
  const step = mission.steps.find((x) => x.id === gate.stepId);
  if (!approval || !step) return null;
  const asker = actorName(step.workerId, workers, humans);
  const approverId = approval.approverId;

  return (
    <div data-testid="approval-card" aria-live="polite" className="max-w-[280px] rounded-lg border border-status-warn/50 bg-status-warn-bg px-3 py-2">
      <div className="flex items-center justify-between gap-3">
        <span className="flex items-center gap-1 whitespace-nowrap text-[10px] font-semibold uppercase tracking-wide text-status-warn">
          <ShieldCheck aria-hidden className="h-3.5 w-3.5" />
          {t(MSG.needs)}
        </span>
        <Chip tone={RISK_TONE[approval.risk]} className="whitespace-nowrap" testId="approval-risk">{t(MSG.risk, { risk: t(RISK_LABEL[approval.risk]) })}</Chip>
      </div>
      <p data-testid="approval-title" className="m-0 mt-1 text-[13px] font-semibold leading-snug text-ink">{t(approval.title)}</p>
      <p data-testid="approval-asker" className="m-0 mt-0.5 text-[11px] leading-4 text-ink-2">{t(MSG.asks, { name: asker })}</p>
      {approverId && <p data-testid="approval-decider" className="m-0 mt-0.5 text-[11px] font-medium leading-4 text-human">{t(MSG.decides, { role: actorName(approverId, workers, humans) })}</p>}
      {gate.interactive ? (
        gate.granted ? (
          <p data-testid="approval-granted" className="m-0 mt-1.5 text-[11px] font-medium text-status-ok">{t(MSG.approved)}</p>
        ) : (
          <div className="mt-1.5 flex items-center gap-2">
            <Button size="sm" variant="primary" data-testid="approve-step" className="shrink-0" onClick={() => grant(gate.stepId)}>{t(MSG.approve)}</Button>
            {gate.held && <span data-testid="approval-waiting" className="text-[11px] font-medium leading-4 text-ink">{t(MSG.waiting)}</span>}
          </div>
        )
      ) : (
        <p data-testid="approval-info" className="m-0 mt-1 text-[11px] leading-4 text-muted">{t(MSG.script)}</p>
      )}
    </div>
  );
}
