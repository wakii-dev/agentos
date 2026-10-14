import { useEffect, useMemo, useRef } from 'react';
import { useIntl } from 'react-intl';
import type { IntakeTransform, SampleColumnsResponse, SourceSample } from '@/lib/api';
import { MissingColumnWarn } from './OpRowParts';
import { missingColumns, referencedColumns } from './opChainHelpers';
import type { IntakeSourceContract } from './IntakeOpChainContainerDerivations';
import { IntakeSourceUploader } from './IntakeSourceUploader';

interface IntakeOpExtrasProps {
  index: number;
  op: IntakeTransform;
  suggestions: string[];
  columns: Record<string, SampleColumnsResponse>;
  sessionId: string;
  hasDryRun: boolean;
  sourceContracts: readonly IntakeSourceContract[];
  sourceUrls?: Record<string, string | undefined>;
  sourceSamples: Record<string, SourceSample>;
  onSourceSamplesChange?: (samples?: Record<string, SourceSample>) => Promise<void>;
  onSourceUrlSave: (sourceName: string, url: string) => Promise<void>;
  onSlotChange: (key: string, slot: SampleColumnsResponse | null) => void;
  registerOpener: (open?: () => void) => void;
}

/** Intake-only content below a shared op card: fidelity warning + source uploaders. */
export function IntakeOpExtras({
  index, op, suggestions, columns, sessionId, hasDryRun, sourceContracts, sourceUrls,
  sourceSamples, onSourceSamplesChange, onSlotChange, onSourceUrlSave, registerOpener,
}: IntakeOpExtrasProps) {
  const intl = useIntl();
  const groupRef = useRef<HTMLDivElement | null>(null);
  const missing = useMemo(
    () => (hasDryRun ? missingColumns(referencedColumns(op), suggestions) : []),
    [op, suggestions, hasDryRun],
  );
  const isMultiSource = sourceContracts.length > 1;

  useEffect(() => {
    if (!isMultiSource) return;
    registerOpener(() => {
      groupRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      groupRef.current?.focus({ preventScroll: true });
    });
    return () => registerOpener(undefined);
  }, [isMultiSource, registerOpener]);

  return (
    <>
      <MissingColumnWarn columns={missing} testid={`op-missing-cols-${index}`} />
      {sourceContracts.length > 0 && (
        <div
          ref={groupRef}
          role="group"
          className="space-y-2"
          data-testid={`source-uploader-group-${index}`}
          tabIndex={isMultiSource ? -1 : undefined}
          aria-label={isMultiSource ? intl.formatMessage({
            id: 'team_creation.intake.opChain.sourceUploadGroup',
            defaultMessage: 'Tệp mẫu cho các nguồn của bước này',
          }) : undefined}
        >
          {sourceContracts.map((contract) => (
            <IntakeSourceUploader
              key={contract.sourceName}
              opIndex={index}
              isMultiSource={isMultiSource}
              contract={contract}
              columns={columns}
              sessionId={sessionId}
              sourceUrl={sourceUrls?.[contract.sourceName]}
              sample={sourceSamples[contract.sourceName]}
              onSourceSamplesChange={onSourceSamplesChange}
              onSourceUrlSave={onSourceUrlSave}
              onSlotChange={onSlotChange}
              registerOpener={isMultiSource ? undefined : registerOpener}
            />
          ))}
        </div>
      )}
    </>
  );
}
