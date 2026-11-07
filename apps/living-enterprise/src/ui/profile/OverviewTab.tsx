/** Overview: summary · skills · capabilities · model. */
import { MODEL_PRICING } from "@/domain/pricing";
import { Chip } from "@/ui/common";
import type { Worker } from "@/domain/types";
import { COMMON, t } from "@/i18n";
import { plainTerms, skillTypeLabel } from "./glossary";
import { BulletList, Section } from "./Section";
import { PROFILE_MSG as MSG } from "./messages";

export function OverviewTab({ worker }: { worker: Worker }) {
  const pricing = worker.model ? MODEL_PRICING[worker.model] : undefined;
  return (
    <div className="flex flex-col gap-5" data-testid="tab-overview">
      <Section title={t(MSG.summary)}>
        <p className="m-0 text-sm leading-relaxed text-ink-2">{t(worker.summary)}</p>
      </Section>
      <Section title={t(MSG.skills)}>
        <BulletList items={worker.skills.map((s) => t(s))} />
      </Section>
      <Section title={t(MSG.capabilities)}>
        <BulletList items={worker.capabilities.map((c) => plainTerms(t(c)))} />
      </Section>
      <Section title={t(MSG.skillTypes)}>
        <div className="flex flex-wrap gap-1">
          {worker.skillTypes.map((st) => <span key={st} title={st}><Chip tone="neutral">{t(skillTypeLabel(st))}</Chip></span>)}
        </div>
      </Section>
      <Section title={t(MSG.model)}>
        {worker.kind === "automation" ? (
          <p className="m-0 text-sm font-medium text-automation">{t(MSG.noLlm)}</p>
        ) : pricing ? (
          <div>
            <p className="m-0 text-sm font-medium text-ink">{pricing.label}</p>
            <p className="m-0 text-xs text-muted">
              {pricing.kind === "self-hosted" ? t(MSG.selfHosted) : `${pricing.provider} · ${t(MSG.apiProvider)}`}
            </p>
          </div>
        ) : (
          <p className="m-0 text-sm text-muted">{worker.model ?? t(COMMON.unavailable)}</p>
        )}
      </Section>
    </div>
  );
}
