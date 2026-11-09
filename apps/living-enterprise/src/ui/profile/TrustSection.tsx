/**
 * Digital Trust: how far this worker may act alone, and how that has gone. Autonomy is the platform's
 * real delegation level, in plain language, beside the track record it has to be judged against.
 */
import { useMemo } from "react";
import type { Worker } from "@/domain/types";
import { defineMessages, fmt, t } from "@/i18n";
import { Chip, Metric } from "@/ui/common";
import { autonomyOf, AUTONOMY_MSG } from "./autonomy";
import { economyOf } from "./economyModel";
import { Section } from "./Section";
import { PROFILE_MSG } from "./messages";

const MSG = defineMessages({
  title: { vi: "Tin cậy số", en: "Digital trust" },
  autonomy: { vi: "Mức tự chủ", en: "Autonomy" },
  hint: { vi: "Mức tự chủ theo cấp uỷ quyền của nền tảng, từ cấp 0 đến cấp 5. Từ cấp 3 trở lên phải có người phê duyệt.", en: "Autonomy follows the platform's delegation levels, 0 to 5. From level 3 up, a person must approve." },
});

export function TrustSection({ worker }: { worker: Worker }) {
  const e = useMemo(() => economyOf(worker), [worker]);
  const a = autonomyOf(worker.delegationLevel);
  const p = e.provenance;
  const pct = (v: number | null) => (v === null ? null : fmt.pct(v));
  return (
    <Section title={t(MSG.title)} hint={t(MSG.hint)} testId="digital-trust">
      <div data-testid="autonomy" className="rounded-xl border border-line-soft bg-card-2/60 px-3 py-2">
        <div className="text-[11px] uppercase tracking-wide text-muted">{t(MSG.autonomy)}</div>
        <div className="mt-1 flex items-start gap-2">
          <span data-testid="autonomy-level" className="shrink-0 rounded-md bg-accent-soft px-1.5 text-sm font-semibold text-ink">{t(a.level)}</span>
          <span className="min-w-0 text-sm font-medium leading-snug text-ink">{t(a.label)}</span>
        </div>
        <div className="mt-1.5">
          <Chip tone={a.requiresApproval ? "warn" : "neutral"} testId="autonomy-approval" className="whitespace-nowrap">
            {t(a.requiresApproval ? AUTONOMY_MSG.approvalRequired : AUTONOMY_MSG.noGate)}
          </Chip>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-2">
        <Metric size="sm" label={t(PROFILE_MSG.successRate)} value={pct(e.successRate)} provenance={p} />
        <Metric size="sm" label={t(PROFILE_MSG.failureRate)} value={pct(e.failureRate)} provenance={p} />
        <Metric size="sm" label={t(PROFILE_MSG.interventionRate)} value={pct(e.interventionRate)} provenance={p} />
        <Metric size="sm" label={t(PROFILE_MSG.approvalCompliance)} value={pct(e.approvalCompliance)} provenance={p} />
      </div>
    </Section>
  );
}
