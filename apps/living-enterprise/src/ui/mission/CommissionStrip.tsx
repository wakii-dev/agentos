/**
 * The compact mission beat the sequence collapses into while the office runs: the executive's words,
 * who is on which step right now, the camera note, and the one thing the executive may be asked for
 * (approval). At the end it says so and offers a new mission; the value itself is the shell's reveal.
 */
import { useNavigate } from "react-router-dom";
import { motion } from "motion/react";
import { useShallow } from "zustand/react/shallow";
import { ArrowRight, Check, OctagonX, ShieldCheck, Video } from "lucide-react";
import clsx from "clsx";
import { selectMission, useStore } from "@/engine/store";
import { t, useLocale } from "@/i18n";
import { Button, Chip } from "@/ui/common";
import { selectApprovalGate } from "@/ui/shell/approvalGate";
import { selectMissionPhase } from "@/ui/shell/missionStatus";
import { useReduced } from "./useCommissionSequence";
import { COMMAND } from "./messages";

export function CommissionStrip() {
  useLocale();
  const navigate = useNavigate();
  const reduced = useReduced();
  const mission = useStore(selectMission);
  const workers = useStore((s) => s.workers);
  const prompt = useStore((s) => s.commission.prompt);
  const phase = useStore((s) => s.commission.phase);
  const missionPhase = useStore(selectMissionPhase);
  const currentStepId = useStore((s) => s.snapshot.currentStepId);
  const following = useStore((s) => s.camera.preset === "follow-workflow");
  const gate = useStore(useShallow(selectApprovalGate));
  const grant = useStore((s) => s.grantApproval);
  const open = useStore((s) => s.openCommandBar);
  const step = mission.steps.find((s) => s.id === currentStepId);
  const worker = step ? workers.find((w) => w.id === step.workerId) : undefined;
  const ended = phase === "done" || missionPhase === "completed" || missionPhase === "stopped";
  const stopped = ended && missionPhase === "stopped";
  const waiting = !!gate && gate.interactive && !gate.granted;

  return (
    <motion.section
      data-testid="command-bar"
      data-phase={phase}
      aria-live="polite"
      aria-label={t(COMMAND.region)}
      initial={reduced ? false : { opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: reduced ? 0 : 0.35 }}
      className={clsx("glass-strong pointer-events-auto w-full rounded-2xl px-4 py-2.5", waiting && "border-status-warn/60")}
    >
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            {ended
              ? <Chip tone={stopped ? "err" : "ok"} className="whitespace-nowrap" testId="command-status">{stopped ? <OctagonX size={11} aria-hidden /> : <Check size={11} aria-hidden />}{t(stopped ? COMMAND.stopped : COMMAND.done)}</Chip>
              : waiting
                ? <Chip tone="warn" pulse className="whitespace-nowrap" testId="command-status"><ShieldCheck size={11} aria-hidden />{t(COMMAND.waitingApproval)}</Chip>
                : <Chip tone="info" pulse className="whitespace-nowrap" testId="command-status">{t(COMMAND.running)}</Chip>}
            {following && !ended && <span className="hidden items-center gap-1 whitespace-nowrap text-[11px] text-ai sm:inline-flex" data-testid="command-camera"><Video size={11} aria-hidden />{t(COMMAND.cameraFollows)}</span>}
          </div>
          {/* The executive's words and the current step wrap whole: nothing on this card is cut mid-word. */}
          <p data-testid="command-prompt" className="m-0 mt-0.5 text-[13px] font-medium leading-snug text-ink [overflow-wrap:anywhere] [text-wrap:pretty]">{prompt}</p>
          {!ended && step && (
            <p data-testid="command-step" className="m-0 text-[11px] leading-snug text-ink-2 [overflow-wrap:anywhere] [text-wrap:pretty]">{t(COMMAND.currentStep, { worker: worker?.name ?? step.workerId, step: t(step.name) })}</p>
          )}
        </div>
        <div className="flex shrink-0 flex-wrap items-center justify-end gap-1.5 self-center">
          {waiting && gate && (
            <Button size="sm" variant="primary" className="whitespace-nowrap" data-testid="command-approve" onClick={() => grant(gate.stepId)}>
              <ShieldCheck size={13} aria-hidden />{t(COMMAND.approve)}
            </Button>
          )}
          {ended && (
            <Button size="sm" variant="primary" className="whitespace-nowrap" data-testid="command-new" onClick={() => open()}>
              {t(COMMAND.newMission)}
            </Button>
          )}
          <Button size="sm" className="whitespace-nowrap" data-testid="command-details" onClick={() => navigate("/mission")}>
            {t(COMMAND.details)}<ArrowRight size={12} aria-hidden />
          </Button>
        </div>
      </div>
    </motion.section>
  );
}
