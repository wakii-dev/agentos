/**
 * What stays on the HUD once the Value Reveal (shell/reveal) has had the stage. Success: the record of
 * the converted value, time saved, tokens, cost reconciled (AI + infrastructure = total) and steps
 * succeeded. A mission that did not finish every step shows no value and says that it stopped: value
 * is only ever claimed for completed work.
 */
import { motion } from "motion/react";
import { ArrowRight, OctagonX } from "lucide-react";
import { successRate, type MissionEconomy } from "@/domain/economics";
import type { Mission, MissionSnapshot, Worker } from "@/domain/types";
import { COMMON, defineMessages, fmt, t, useLocale } from "@/i18n";
import { usd } from "@/ui/charts";
import { DemoBadge } from "@/ui/common";
import { CostLine } from "./reveal/RevealHeadline";
import { failurePointOf } from "./reveal/revealModel";

const MSG = defineMessages({
  saved: { vi: "Thời gian tiết kiệm", en: "Time saved" },
  tokens: { vi: "Token", en: "Tokens" },
  cost: { vi: "Chi phí thực hiện", en: "Cost of execution" },
  success: { vi: "Bước thành công", en: "Steps succeeded" },
  thisMission: { vi: "Nhiệm vụ này", en: "This mission" },
  details: { vi: "Chi tiết", en: "Details" },
  stopped: { vi: "Nhiệm vụ đã dừng", en: "The mission stopped" },
  stoppedAt: { vi: "Dừng ở bước: {step}", en: "Stopped at: {step}" },
  noValue: { vi: "Không ghi nhận giá trị vì nhiệm vụ chưa hoàn thành.", en: "No value is recorded because the mission did not finish." },
});

function Figure({ label, value, testId }: { label: string; value: string; testId?: string }) {
  return (
    <div className="min-w-0">
      <div className="text-[10px] uppercase leading-3 tracking-wide text-ink-2">{label}</div>
      <div data-testid={testId} className="text-[13px] font-semibold tabular-nums text-ink">{value}</div>
    </div>
  );
}

interface Result { econ: MissionEconomy; snapshot: MissionSnapshot; selfHosted: boolean }

/** The record that stays on the HUD once the reveal has settled. */
export function ValueMoment({ onDetails, econ, snapshot, selfHosted }: Result & { onDetails: () => void }) {
  useLocale();
  const rate = successRate(snapshot.completedSteps, snapshot.failedSteps);
  return (
    <motion.div
      data-testid="mission-hud-value"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4 }}
      className="rounded-lg border border-status-ok/40 bg-status-ok-bg px-3 py-2"
    >
      <div className="flex items-center justify-between gap-4">
        <span className="whitespace-nowrap text-[10px] font-semibold uppercase tracking-wide text-status-ok">{t(MSG.thisMission)} · {t(COMMON.estimated)}</span>
        <DemoBadge />
      </div>
      <div className="mt-0.5 flex items-baseline justify-between gap-3">
        <div data-testid="hud-value" className="text-2xl font-semibold leading-tight tabular-nums text-status-ok">{usd(econ.valueUsd, 0)}</div>
        <button type="button" onClick={onDetails} className="inline-flex items-center gap-0.5 whitespace-nowrap text-[11px] text-ink-2 hover:text-ink">
          {t(MSG.details)} <ArrowRight aria-hidden className="h-3 w-3" />
        </button>
      </div>
      <div className="mt-1.5 grid grid-cols-3 gap-x-4 gap-y-1">
        <Figure label={t(MSG.saved)} value={fmt.hours(econ.timeSavedHours)} testId="hud-saved" />
        <Figure label={t(MSG.tokens)} value={fmt.tokens(econ.totalTokens)} testId="hud-tokens" />
        <Figure label={t(MSG.success)} value={rate === null ? t(COMMON.na) : fmt.pct(rate, 0)} testId="hud-success" />
      </div>
      <div className="mt-1.5 border-t border-status-ok/30 pt-1.5">
        <div className="text-[10px] uppercase leading-3 tracking-wide text-ink-2">{t(MSG.cost)}</div>
        <div className="text-[11px] leading-4 text-ink-2"><CostLine econ={econ} selfHosted={selfHosted} testId="hud-cost" /></div>
      </div>
    </motion.div>
  );
}

export function MissionStopped({ mission, snapshot, workers }: { mission: Mission; snapshot: MissionSnapshot; workers: readonly Worker[] }) {
  useLocale();
  const failure = failurePointOf(mission, snapshot);
  const worker = failure ? workers.find((w) => w.id === failure.step.workerId) : undefined;
  return (
    <div data-testid="mission-hud-stopped" role="status" className="max-w-[280px] rounded-lg border border-status-err/50 bg-status-err-bg px-3 py-2">
      <div className="flex items-center gap-1.5 text-[13px] font-semibold text-status-err">
        <OctagonX aria-hidden className="h-4 w-4 shrink-0" />
        {t(MSG.stopped)}
      </div>
      {failure && <p className="m-0 mt-1 text-[11px] leading-4 text-ink">{t(MSG.stoppedAt, { step: t(failure.step.name) })}{worker ? ` · ${worker.name}` : ""}</p>}
      {failure?.error && <p className="m-0 mt-0.5 text-[11px] leading-4 text-ink-2">{t(failure.error)}</p>}
      <p className="m-0 mt-1 text-[11px] leading-4 text-ink-2">{t(MSG.noValue)}</p>
    </div>
  );
}
