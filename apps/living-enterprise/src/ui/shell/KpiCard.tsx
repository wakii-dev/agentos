/**
 * One headline tile of the KPI strip. Text never truncates: the tile sizes to its content, so a
 * number can not read as a different number ("$77" for "$77,000"). Links to the panel that holds
 * the detail behind the number. `value` null ⇒ N/A. `landing` is the moment a mission's value is
 * recorded: the number pulses once and the label says what just arrived, so the figure is seen to move.
 */
import { Link } from "react-router-dom";
import clsx from "clsx";
import { motion } from "motion/react";
import { COMMON, t } from "@/i18n";

export type KpiTone = "neutral" | "ok" | "warn" | "err" | "ai";

const TONE: Record<KpiTone, string> = {
  neutral: "text-ink",
  ok: "text-status-ok",
  warn: "text-status-warn",
  err: "text-status-err",
  ai: "text-ai",
};

export interface KpiLanding { key: number; text: string; animate: boolean }

export function KpiCard({ label, value, hint, tone = "neutral", to, testId, landing }: {
  label: string;
  value: string | null;
  hint?: string;
  tone?: KpiTone;
  to: string;
  testId?: string;
  landing?: KpiLanding | null;
}) {
  const text = value ?? t(COMMON.na);
  return (
    <Link
      to={to}
      data-testid={testId}
      data-landing={landing ? "true" : undefined}
      title={hint}
      aria-label={hint ? `${label}: ${text} (${hint})` : `${label}: ${text}`}
      className={clsx("flex shrink-0 flex-col justify-center whitespace-nowrap rounded-xl px-2.5 py-1 transition-colors hover:bg-card-2", landing && "bg-status-ok-bg")}
    >
      <motion.span
        key={landing?.key ?? 0}
        data-testid={testId && `${testId}-value`}
        initial={false}
        animate={landing?.animate ? { scale: [1, 1.12, 1] } : { scale: 1 }}
        transition={{ duration: 0.9, ease: [0.2, 0.8, 0.2, 1] }}
        style={{ transformOrigin: "left center" }}
        className={clsx("inline-block text-[17px] font-semibold leading-5 tabular-nums", value === null ? "text-muted" : TONE[tone])}
      >
        {text}
      </motion.span>
      <span data-testid={testId && `${testId}-label`} className={clsx("text-[10px] uppercase leading-3 tracking-wide", landing ? "font-semibold text-status-ok" : "text-ink-2")}>
        {landing ? landing.text : label}
      </span>
    </Link>
  );
}
