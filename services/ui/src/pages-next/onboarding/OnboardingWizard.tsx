/**
 * OnboardingWizard — Multi-step wizard for auto-onboarding new domains.
 *
 * Steps: Upload sample → Review profile → Choose pack vs custom →
 *        Review skeleton → Review workflow → Review redaction → Submit for review.
 *
 * WS 4.5 — Adaptive AI for new domains.
 */
import { useState, useCallback, useMemo } from "react";
import { useIntl, FormattedMessage } from "react-intl";
import { motion } from "framer-motion";
import { Upload } from "lucide-react";

import { PageHeader } from "@/components/composite/PageHeader";
import { ErrorState } from "@/components/composite/ErrorState";
import { Wizard } from "@/components/composite/Wizard";
import { Button } from "@/components/ui/button";
import { fadeInUp, stagger } from "@/lib/motion";

type WizardStep =
  | "upload"
  | "profile"
  | "pack"
  | "skeleton"
  | "workflow"
  | "redaction"
  | "submit";

interface OnboardingWizardProps {
  tenantId?: string;
}

export function OnboardingWizard({ tenantId: _tenantId = "default" }: OnboardingWizardProps) {
  const intl = useIntl();

  const STEPS: { key: WizardStep; id: string; label: string }[] = useMemo(() => [
    { key: "upload", id: "upload", label: intl.formatMessage({ id: "onboarding_wizard.step.upload" }) },
    { key: "profile", id: "profile", label: intl.formatMessage({ id: "onboarding_wizard.step.profile" }) },
    { key: "pack", id: "pack", label: intl.formatMessage({ id: "onboarding_wizard.step.pack" }) },
    { key: "skeleton", id: "skeleton", label: intl.formatMessage({ id: "onboarding_wizard.step.skeleton" }) },
    { key: "workflow", id: "workflow", label: intl.formatMessage({ id: "onboarding_wizard.step.workflow" }) },
    { key: "redaction", id: "redaction", label: intl.formatMessage({ id: "onboarding_wizard.step.redaction" }) },
    { key: "submit", id: "submit", label: intl.formatMessage({ id: "onboarding_wizard.step.submit" }) },
  ], [intl]);

  const [currentStep, setCurrentStep] = useState<WizardStep>("upload");
  const [_sessionId, _setSessionId] = useState<string | null>(null);
  const [profile, _setProfile] = useState<Record<string, unknown> | null>(null);
  const [suggestion, _setSuggestion] = useState<Record<string, unknown> | null>(null);
  const [skeleton, _setSkeleton] = useState<Record<string, unknown> | null>(null);
  const [workflow, _setWorkflow] = useState<Record<string, unknown> | null>(null);
  const [redaction, _setRedaction] = useState<Record<string, unknown> | null>(null);
  const [loading, _setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const currentIndex = STEPS.findIndex((s) => s.key === currentStep);

  const goNext = useCallback(() => {
    if (currentIndex < STEPS.length - 1) {
      setCurrentStep(STEPS[currentIndex + 1].key);
    }
  }, [currentIndex, STEPS]);

  const goBack = useCallback(() => {
    if (currentIndex > 0) {
      setCurrentStep(STEPS[currentIndex - 1].key);
    }
  }, [currentIndex, STEPS]);

  return (
    <motion.div className="space-y-6" initial="hidden" animate="visible" variants={stagger()}>
      <motion.div variants={fadeInUp}>
        <PageHeader
          title={intl.formatMessage({ id: "onboarding_wizard.title" })}
          subtitle={intl.formatMessage({ id: "onboarding_wizard.subtitle" })}
        />
      </motion.div>

      <motion.div variants={fadeInUp}>
        <Wizard
          steps={STEPS}
          currentStep={currentIndex}
          onStepChange={(i) => setCurrentStep(STEPS[i].key)}
        >
          {/* Error display */}
          {error && (
            <ErrorState message={error} onRetry={() => setError(null)} />
          )}

          {/* Step content */}
          <motion.div className="space-y-4" variants={fadeInUp}>
            {currentStep === "upload" && (
              <section aria-label={intl.formatMessage({ id: "onboarding_wizard.upload_aria" })}>
                <h2 className="text-[20px] font-semibold text-ink">
                  <FormattedMessage id="onboarding_wizard.upload.title" />
                </h2>
                <p className="text-sm text-muted-foreground mt-1">
                  <FormattedMessage id="onboarding_wizard.upload.desc" />
                </p>
                <div className="mt-4 flex flex-col items-center justify-center rounded-lg border-2 border-dashed border-line-soft p-8 text-center">
                  <Upload className="h-8 w-8 text-muted-foreground mb-2" aria-hidden />
                  <label htmlFor="file-upload" className="text-sm font-medium cursor-pointer text-accent hover:underline">
                    <FormattedMessage id="onboarding_wizard.upload.label" />
                  </label>
                  <input
                    id="file-upload"
                    type="file"
                    accept=".csv,.json,.xlsx,.xls"
                    aria-describedby="upload-help"
                    className="sr-only"
                  />
                  <p id="upload-help" className="text-xs text-muted-foreground mt-2">
                    <FormattedMessage id="onboarding_wizard.upload.help" />
                  </p>
                </div>
              </section>
            )}

            {currentStep === "profile" && profile && (
              <section aria-label={intl.formatMessage({ id: "onboarding_wizard.profile_aria" })}>
                <h2 className="text-[20px] font-semibold text-ink">
                  <FormattedMessage id="onboarding_wizard.profile.title" />
                </h2>
                <p className="text-sm text-muted-foreground mt-1">
                  <FormattedMessage id="onboarding_wizard.profile.desc" />
                </p>
                <pre className="font-mono text-xs bg-paper-2 border border-line-soft rounded-md p-3 overflow-x-auto mt-3">
                  {JSON.stringify(profile, null, 2)}
                </pre>
              </section>
            )}

            {currentStep === "pack" && suggestion && (
              <section aria-label={intl.formatMessage({ id: "onboarding_wizard.pack_aria" })}>
                <h2 className="text-[20px] font-semibold text-ink">
                  <FormattedMessage id="onboarding_wizard.pack.title" />
                </h2>
                <pre className="font-mono text-xs bg-paper-2 border border-line-soft rounded-md p-3 overflow-x-auto mt-3">
                  {JSON.stringify(suggestion, null, 2)}
                </pre>
              </section>
            )}

            {currentStep === "skeleton" && skeleton && (
              <section aria-label={intl.formatMessage({ id: "onboarding_wizard.skeleton_aria" })}>
                <h2 className="text-[20px] font-semibold text-ink">
                  <FormattedMessage id="onboarding_wizard.skeleton.title" />
                </h2>
                <pre className="font-mono text-xs bg-paper-2 border border-line-soft rounded-md p-3 overflow-x-auto mt-3">
                  {JSON.stringify(skeleton, null, 2)}
                </pre>
              </section>
            )}

            {currentStep === "workflow" && workflow && (
              <section aria-label={intl.formatMessage({ id: "onboarding_wizard.workflow_aria" })}>
                <h2 className="text-[20px] font-semibold text-ink">
                  <FormattedMessage id="onboarding_wizard.workflow.title" />
                </h2>
                <pre className="font-mono text-xs bg-paper-2 border border-line-soft rounded-md p-3 overflow-x-auto mt-3">
                  {JSON.stringify(workflow, null, 2)}
                </pre>
              </section>
            )}

            {currentStep === "redaction" && redaction && (
              <section aria-label={intl.formatMessage({ id: "onboarding_wizard.redaction_aria" })}>
                <h2 className="text-[20px] font-semibold text-ink">
                  <FormattedMessage id="onboarding_wizard.redaction.title" />
                </h2>
                <pre className="font-mono text-xs bg-paper-2 border border-line-soft rounded-md p-3 overflow-x-auto mt-3">
                  {JSON.stringify(redaction, null, 2)}
                </pre>
              </section>
            )}

            {currentStep === "submit" && (
              <section aria-label={intl.formatMessage({ id: "onboarding_wizard.submit_aria" })}>
                <h2 className="text-[20px] font-semibold text-ink">
                  <FormattedMessage id="onboarding_wizard.submit.title" />
                </h2>
                <p className="text-sm text-muted-foreground mt-1">
                  <FormattedMessage id="onboarding_wizard.submit.desc" />
                </p>
                <Button className="mt-4" disabled={loading} aria-busy={loading}>
                  {loading
                    ? intl.formatMessage({ id: "onboarding_wizard.submit.loading" })
                    : intl.formatMessage({ id: "onboarding_wizard.submit.cta" })}
                </Button>
              </section>
            )}
          </motion.div>
        </Wizard>
      </motion.div>

      {/* Navigation footer */}
      <motion.div className="flex justify-between gap-2" variants={fadeInUp}>
        <Button variant="outline" onClick={goBack} disabled={currentIndex === 0}>
          <FormattedMessage id="onboarding_wizard.back" />
        </Button>
        <Button onClick={goNext} disabled={currentIndex === STEPS.length - 1}>
          <FormattedMessage id="onboarding_wizard.next" />
        </Button>
      </motion.div>
    </motion.div>
  );
}

export default OnboardingWizard;
