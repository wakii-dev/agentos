import { FormattedMessage } from 'react-intl';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Loader2,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { OpChainEditor } from './OpChainEditor';
import { UnresolvedPanel } from './UnresolvedPanel';
import { unionSampleColumns } from './opChainHelpers';
import { IntakePanelAssessment } from './IntakePanelAssessment';
import { IntakeRetentionEditor } from './IntakeRetentionEditor';
import { IntakeSourceTypes } from './IntakeSourceTypes';
import {
  issueIsBlocking,
  issueText,
  type IntakeSource,
} from './IntakePanelHelpers';
import type { IntakePanelController } from './useIntakePanelController';

export function IntakePanelView({
  intl,
  sessionId,
  unresolved,
  loading,
  building,
  error,
  mapped,
  readiness,
  transforms,
  rawIntake,
  sampleColumns,
  sourceSamples,
  intakeVersion,
  capabilityRequest,
  resolving,
  savingSourceKind,
  runIntake,
  handleEditorConfirmed,
  handleMappedChange,
  handleSampleColumnsChange,
  refreshSourceSamples,
  handleConfirm,
  changeSourceKind,
  changeRetention,
  resolveSource,
  resolveSheets,
  resolveJoin,
  resolveUnion,
  applyResolutions,
}: IntakePanelController) {
  if (loading && !mapped) {
    return (
      <Card data-testid="intake-panel" className="mb-4">
        <CardContent className="flex items-center gap-2 py-6 text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          <FormattedMessage
            id="team_creation.intake.loading"
            defaultMessage="Đang phân tích yêu cầu thành cấu trúc…"
          />
        </CardContent>
      </Card>
    );
  }

  return (
    <Card data-testid="intake-panel" className="mb-4">
      <CardContent className="space-y-5 pt-5">
        <div className="flex items-center gap-2">
          <Sparkles
            className="h-4 w-4 text-accent shrink-0"
            strokeWidth={1.75}
            aria-hidden="true"
          />
          <h3 className="text-sm font-semibold text-ink">
            <FormattedMessage
              id="team_creation.intake.title"
              defaultMessage="Cổng vào — Đánh giá &amp; sẵn sàng"
            />
          </h3>
          <Button
            size="sm"
            variant="ghost"
            className="ml-auto h-7 text-xs"
            disabled={loading}
            onClick={() => void runIntake()}
            data-testid="intake-rerun"
          >
            {loading ? (
              <Loader2
                className="mr-1 h-3.5 w-3.5 animate-spin"
                aria-hidden="true"
              />
            ) : null}
            <FormattedMessage
              id="team_creation.intake.rerun"
              defaultMessage="Phân tích lại"
            />
          </Button>
        </div>

        {error && (
          <p className="text-sm text-status-err-text" role="alert" data-testid="intake-error">
            {error}
          </p>
        )}

        {mapped && (
          <IntakePanelAssessment
            mapped={mapped}
            capabilityRequest={capabilityRequest}
            intl={intl}
          />
        )}

        {readiness && (
          <section aria-labelledby="intake-readiness-heading" data-testid="intake-readiness">
            <h4 id="intake-readiness-heading" className="text-xs font-semibold uppercase text-muted-foreground mb-2">
              <FormattedMessage
                id="team_creation.intake.readiness.titlePlain"
                defaultMessage="Còn thiếu gì để chạy"
              />
            </h4>
            {readiness.ok ? (
              <p className="flex items-center gap-2 text-sm text-status-ok-text" data-testid="intake-readiness-ok">
                <CheckCircle2
                  className="h-4 w-4 shrink-0"
                  strokeWidth={1.75}
                  aria-hidden="true"
                />
                <FormattedMessage
                  id="team_creation.intake.readiness.ok"
                  defaultMessage="Hợp lệ — sẵn sàng dựng đội."
                />
              </p>
            ) : (
              <ul className="space-y-1.5 list-none" data-testid="intake-readiness-issues">
                {(readiness.issues ?? []).map((issue, index) => {
                  const blocking = issueIsBlocking(issue);
                  return (
                    <li
                      key={index}
                      data-testid={`intake-readiness-issue-${index}`}
                      data-severity={blocking ? 'error' : 'warn'}
                      className="flex items-start gap-2 text-sm"
                    >
                      {blocking ? (
                        <XCircle
                          className="mt-0.5 h-4 w-4 shrink-0 text-status-err-text"
                          strokeWidth={1.75}
                          aria-hidden="true"
                        />
                      ) : (
                        <AlertTriangle
                          className="mt-0.5 h-4 w-4 shrink-0 text-status-warn-text"
                          strokeWidth={1.75}
                          aria-hidden="true"
                        />
                      )}
                      <span className={blocking ? 'text-status-err-text' : 'text-ink'}>
                        {issueText(issue)}
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        )}

        <UnresolvedPanel
          unresolved={unresolved ?? []}
          intake={rawIntake}
          columns={unionSampleColumns(sampleColumns)}
          busy={resolving}
          onResolveSource={resolveSource}
          onResolveUnion={resolveUnion}
          onResolveJoin={resolveJoin}
          onResolveSheets={resolveSheets}
          onApply={() => void applyResolutions()}
        />

        {rawIntake && Array.isArray(rawIntake.sources) && (
          <IntakeSourceTypes sources={rawIntake.sources as IntakeSource[]}
            intl={intl} savingSourceKind={savingSourceKind} onChange={changeSourceKind} />
        )}

        {mapped && Array.isArray(rawIntake?.retentions) && rawIntake.retentions.length > 0 &&
          <IntakeRetentionEditor retentions={rawIntake.retentions as Record<string, unknown>[]}
            columns={unionSampleColumns(sampleColumns)} startIndex={0}
            onChange={changeRetention} />}

        {mapped && transforms.length > 0 && (
          <OpChainEditor
            key={`${sessionId}:${intakeVersion}`}
            sessionId={sessionId}
            transforms={transforms}
            intake={rawIntake ?? undefined}
            mapped={mapped}
            sampleColumns={sampleColumns}
            sourceSamples={sourceSamples}
            opIssues={readiness?.op_issues}
            stepNumberOffset={(rawIntake?.retentions as Record<string, unknown>[] | undefined)?.reduce(
              (count, item) => count + (item.mode === 'write_then_read' ? 2 : 1), 0,
            ) ?? 0}
            onConfirmed={handleEditorConfirmed}
            onMappedChange={handleMappedChange}
            onSampleColumnsChange={handleSampleColumnsChange}
            onSourceSamplesChange={refreshSourceSamples}
          />
        )}

        {mapped && (
          <div>
            <Button
              onClick={() => void handleConfirm()}
              disabled={building || loading}
              data-testid="intake-build"
            >
              {building ? (
                <>
                  <Loader2 className="mr-1 h-4 w-4 animate-spin" aria-hidden="true" />
                  <FormattedMessage
                    id="team_creation.intake.building"
                    defaultMessage="Đang dựng đội…"
                  />
                </>
              ) : (
                <>
                  <FormattedMessage
                    id="team_creation.intake.build"
                    defaultMessage="Dựng đội"
                  />
                  <ArrowRight className="ml-1 h-4 w-4" aria-hidden="true" />
                </>
              )}
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
