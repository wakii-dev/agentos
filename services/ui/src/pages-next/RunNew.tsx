/**
 * RunNew — thin composition root (MR !394 Package 2A.3 split).
 *
 * Every hook lives in ./runNew/useRunNewController; each surface below is a bounded
 * module in ./runNew. Wizard step order and gating, the pre-run gates, the run-start
 * payloads, the persistent error banner and post-success navigation are unchanged —
 * this file only wires them together.
 */
import { useIntl } from "react-intl";
import { motion } from 'framer-motion';
import { Skeleton } from "@/components/ui/skeleton";
import { Wizard } from "@/components/composite/Wizard";
import { ErrorState } from "@/components/composite/ErrorState";
import { workflowDisplayNameVi } from "@/lib/workflowLabels";
import { PageHeader } from '@/components/composite/PageHeader';
import { Breadcrumb } from '@/components/composite/Breadcrumb';
import { fadeInUp, stagger } from '@/lib/motion';
import { useRunNewController } from "./runNew/useRunNewController";
import {
  RunNewLiveModeToggle,
  RunNewNoSessionsNote,
  RunNewPendingRecordingBanner,
  RunNewSessionPanel,
} from "./runNew/RunNewPreflight";
import { RunNewErrorBanner } from "./runNew/RunNewErrorBanner";
import { RunNewParamsStep } from "./runNew/RunNewParamsStep";
import { RunNewMappingStep, RunNewUploadStep } from "./runNew/RunNewUploadSteps";
import { RunNewConfirmStep } from "./runNew/RunNewConfirmStep";

export default function RunNewV2() {
  const intl = useIntl();
  const {
    id,
    workflowLoading,
    workflowError,
    retryWorkflow,
    wf,
    requiresSessions,
    liveMode,
    onLiveModeChange,
    step,
    setStep,
    steps,
    values,
    updateValue,
    uploads,
    handleUpload,
    visibleInputs,
    fileInputs,
    missingRequiredInputs,
    missingOfflineUploads,
    dateRangeViolations,
    pendingRecordings,
    hasPendingRecordings,
    teachFirstPending,
    sessionStatus,
    allSessionsReady,
    preview,
    previewPending,
    startPreview,
    matchColumn,
    runError,
    startPending,
    startRunVariables,
    onStartRun,
  } = useRunNewController();

  // ── Render ───────────────────────────────────────────────────────────

  if (workflowLoading) return (
    <div className="mx-auto max-w-3xl space-y-4 p-4 sm:p-6">
      <Skeleton className="h-8 w-48" />
      <Skeleton className="h-6 w-72" />
      <Skeleton className="h-48 w-full rounded-lg" />
    </div>
  );
  if (workflowError) return (
    <div className="mx-auto max-w-3xl p-4 sm:p-6">
      <ErrorState message={(workflowError as Error).message} onRetry={retryWorkflow} />
    </div>
  );
  if (!wf) return (
    <div className="mx-auto max-w-3xl p-4 sm:p-6">
      <ErrorState message={intl.formatMessage({ id: "common.error" })} />
    </div>
  );

  const confirmStepIdx = steps.length - 1;

  return (
    <motion.div className="mx-auto max-w-3xl space-y-4 sm:space-y-6 p-4 sm:p-6" variants={stagger()} initial="hidden" animate="visible">
      <motion.div variants={fadeInUp}>
        <Breadcrumb items={[
          { label: intl.formatMessage({ id: 'common.breadcrumb.dashboard' }), to: '/dashboard' },
          { label: intl.formatMessage({ id: 'common.breadcrumb.templates' }), to: '/workflows' },
          { label: wf.name, to: `/workflows` },
          { label: intl.formatMessage({ id: 'runNew.action.start' }) },
        ]} />
        <PageHeader
          title={intl.formatMessage({ id: 'runNew.title' }, { name: workflowDisplayNameVi(wf.id, wf.name) })}
          subtitle={wf.description}
        />
      </motion.div>

      {/* Live Mode Toggle — only for session-requiring (tax-reconciliation)
          workflows. Live vs upload is a tax-specific concept; generic workflows
          have a single run path so the toggle is hidden. */}
      {requiresSessions && (
      <motion.div variants={fadeInUp}>
        <RunNewLiveModeToggle liveMode={liveMode} onLiveModeChange={onLiveModeChange} />
      </motion.div>
      )}

      {/* Generic workflows (no required sessions): a brief note in place of the
          session-readiness panel — nothing to log into, the run is unblocked. */}
      {!requiresSessions && (
        <motion.div variants={fadeInUp}>
          <RunNewNoSessionsNote />
        </motion.div>
      )}

      {/*
       * UNTAUGHT browser-recording gate (option a): one or more fetch agents are bound
       * to a recording that has not been taught yet (rec_pending_*). The run cannot
       * replay them, so we surface a clear teach gate + CTA into the recording studio
       * and block the Run button until taught. Mirrors TeamCreation's teach-gate CTA.
       */}
      {hasPendingRecordings && (
        <motion.div variants={fadeInUp}>
          <RunNewPendingRecordingBanner
            pendingRecordings={pendingRecordings}
            teachFirstPending={teachFirstPending}
          />
        </motion.div>
      )}

      {/* Session Readiness Panel — session-requiring workflows, live mode only */}
      {requiresSessions && liveMode && (
        <RunNewSessionPanel sessionStatus={sessionStatus} allSessionsReady={allSessionsReady} />
      )}

      {/* Persistent canonical error banner for run start failures */}
      {runError !== null && (
        <motion.div variants={fadeInUp}>
          <RunNewErrorBanner
            runError={runError}
            workflowId={id}
            rerunInputs={startRunVariables}
          />
        </motion.div>
      )}

      {/* Wizard */}
      <Wizard steps={steps} currentStep={step} onStepChange={setStep}>
        {/* Step 0: Parameters */}
        {step === 0 && (
          <RunNewParamsStep
            requiresSessions={requiresSessions}
            visibleInputs={visibleInputs}
            fileInputs={fileInputs}
            values={values}
            uploads={uploads}
            missingRequiredInputs={missingRequiredInputs}
            dateRangeViolations={dateRangeViolations}
            updateValue={updateValue}
            handleUpload={handleUpload}
            setStep={setStep}
          />
        )}

        {/* Upload step (session-requiring + offline mode only, step index 1) */}
        {requiresSessions && !liveMode && step === 1 && (
          <RunNewUploadStep
            fileInputs={fileInputs}
            uploads={uploads}
            missingUploads={missingOfflineUploads}
            handleUpload={handleUpload}
            startPreview={startPreview}
            setStep={setStep}
          />
        )}

        {/* Mapping step (session-requiring + offline mode only, step index 2) */}
        {requiresSessions && !liveMode && step === 2 && (
          <RunNewMappingStep
            preview={preview}
            previewPending={previewPending}
            startPreview={startPreview}
            matchColumn={matchColumn}
            setStep={setStep}
          />
        )}

        {/* Confirm step (last step in both modes) */}
        {step === confirmStepIdx && (
          <RunNewConfirmStep
            wf={wf}
            requiresSessions={requiresSessions}
            liveMode={liveMode}
            visibleInputs={visibleInputs}
            fileInputs={fileInputs}
            values={values}
            uploads={uploads}
            missingRequiredInputs={missingRequiredInputs}
            dateRangeViolations={dateRangeViolations}
            hasPendingRecordings={hasPendingRecordings}
            teachFirstPending={teachFirstPending}
            confirmStepIdx={confirmStepIdx}
            setStep={setStep}
            onStartRun={onStartRun}
            startPending={startPending}
          />
        )}
      </Wizard>
    </motion.div>
  );
}
