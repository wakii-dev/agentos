import { FormattedMessage, useIntl, type IntlShape } from 'react-intl';
import { XCircle } from 'lucide-react';
import type {
  IntakeMapped,
  IntakeMappedEntry,
  IntakeResponse,
} from '@/lib/api';
import { Badge } from '@/components/ui/badge';
import {
  CONFIDENCE_BADGE_CLASS,
  confidenceLevel,
  overallConfidence,
} from './IntakePanelHelpers';

interface IntakePanelAssessmentProps {
  mapped: IntakeMapped;
  capabilityRequest?: IntakeResponse['capability_request'];
  intl: IntlShape;
}

export function IntakePanelAssessment({
  mapped,
  capabilityRequest,
  intl,
}: IntakePanelAssessmentProps) {
  return (
    <section aria-labelledby="intake-assessment-heading" data-testid="intake-assessment">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h4 id="intake-assessment-heading" className="text-xs font-semibold uppercase text-muted-foreground">
          <FormattedMessage id="team_creation.intake.assessment.title" defaultMessage="Đánh giá ánh xạ" />
        </h4>
        {mapped.mapped.length > 0 && (() => {
          const overall = overallConfidence(mapped);
          const level = confidenceLevel(overall);
          return (
            <span
              data-testid="intake-overall-confidence"
              data-tier={level}
              data-value={overall.toFixed(3)}
              className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium ${CONFIDENCE_BADGE_CLASS[level]}`}
            >
              <FormattedMessage
                id="team_creation.intake.overall_confidence"
                defaultMessage="Độ tin cậy: {value}"
                values={{
                  value: intl.formatNumber(overall, {
                    style: 'percent',
                    maximumFractionDigits: 0,
                  }),
                }}
              />
            </span>
          );
        })()}
      </div>
      {mapped.mapped.length === 0 && mapped.unmapped.length === 0 ? (
        <p className="text-sm text-muted-foreground" data-testid="intake-assessment-empty">
          <FormattedMessage
            id="team_creation.intake.assessment.empty"
            defaultMessage="Chưa trích xuất được phần tử nào từ yêu cầu."
          />
        </p>
      ) : (
        <ul className="space-y-2 list-none">
          {mapped.mapped.map((entry, index) => (
            <IntakeMappedRow
              key={entry.element_ref || index}
              entry={entry}
              index={index}
              intlLocale={intl.locale}
            />
          ))}
          {mapped.unmapped.map((unmapped, index) => (
            <li
              key={`unmapped-${index}`}
              data-testid={`intake-unmapped-${index}`}
              className="rounded-md border border-status-err-border bg-status-err-bg/30 px-3 py-2 text-sm"
            >
              <div className="flex items-start gap-2">
                <XCircle
                  className="mt-0.5 h-4 w-4 shrink-0 text-status-err-text"
                  strokeWidth={1.75}
                  aria-hidden="true"
                />
                <div className="flex-1">
                  <p className="font-medium text-ink">{unmapped.requirement}</p>
                  <p className="text-xs text-status-err-text">
                    <FormattedMessage
                      id="team_creation.intake.needs_capability"
                      defaultMessage="Cần năng lực mới: {capability}"
                      values={{ capability: unmapped.needs_capability }}
                    />
                  </p>
                  {unmapped.reason && (
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      {unmapped.reason}
                    </p>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
      {capabilityRequest && (
        <p className="mt-2 text-xs text-muted-foreground" data-testid="intake-capability-ref">
          <FormattedMessage
            id="team_creation.intake.capability_request"
            defaultMessage="Đã gửi yêu cầu cho đội phát triển #{ref}"
            values={{ ref: capabilityRequest.ref }}
          />
        </p>
      )}
    </section>
  );
}

function IntakeMappedRow({
  entry,
  index,
  intlLocale,
}: {
  entry: IntakeMappedEntry;
  index: number;
  intlLocale: string;
}) {
  const intl = useIntl();
  const level = confidenceLevel(entry.confidence);
  return (
    <li
      data-testid={`intake-mapped-${index}`}
      data-unknown={entry.unknown ? 'true' : 'false'}
      className={`rounded-md border px-3 py-2 text-sm ${entry.unknown ? 'border-status-warn-border bg-status-warn-bg/30' : 'border-line-soft bg-paper-2/40'}`}
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
          {entry.primitive_kind}
        </span>
        <span className="font-medium text-ink">
          {entry.primitive || entry.element_ref}
        </span>
        {entry.unknown ? (
          <Badge
            variant="outline"
            data-testid={`intake-mapped-unknown-${index}`}
            className="text-[10px] px-1.5 py-0 bg-status-warn-bg text-status-warn-text border-status-warn-border"
          >
            <FormattedMessage id="team_creation.intake.unknown" defaultMessage="Chưa hỗ trợ" />
          </Badge>
        ) : (
          <Badge
            variant="outline"
            data-testid={`intake-mapped-confidence-${index}`}
            data-level={level}
            className={`text-[10px] px-1.5 py-0 ${CONFIDENCE_BADGE_CLASS[level]}`}
          >
            <FormattedMessage
              id={`team_creation.intake.confidence.${level}`}
              defaultMessage={level === 'high' ? 'Độ tin cậy cao' : level === 'med' ? 'Độ tin cậy vừa' : 'Độ tin cậy thấp'}
            />{' '}
            {intl.formatNumber(
              Math.max(0, Math.min(1, entry.confidence)),
              { style: 'percent', maximumFractionDigits: 0 },
            )}
          </Badge>
        )}
      </div>
      {entry.rationale && (
        <p className="mt-0.5 text-xs text-muted-foreground" lang={intlLocale}>
          {entry.rationale}
        </p>
      )}
      {entry.unknown && entry.needs_capability && (
        <p className="mt-0.5 text-xs text-status-warn-text">
          <FormattedMessage
            id="team_creation.intake.needs_capability"
            defaultMessage="Cần năng lực mới: {capability}"
            values={{ capability: entry.needs_capability }}
          />
        </p>
      )}
    </li>
  );
}
