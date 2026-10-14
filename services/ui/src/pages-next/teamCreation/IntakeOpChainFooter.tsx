import { useMemo } from 'react';
import type { IntakeDryRunResult } from '@/lib/api';
import type { SourceSample } from '@/lib/api/intakeTypes';
import { DryRunPanel } from './DryRunPanel';
import { FetchTestRunPanel } from './FetchTestRunPanel';
import type { IntakeSourceContract } from './IntakeOpChainContainerDerivations';

export function useIntakeSourcePresentation(
  sourceContracts: readonly (readonly IntakeSourceContract[])[],
) {
  return useMemo(() => {
    const contracts = [
      ...new Map(sourceContracts.flatMap((opContracts) => opContracts.map(
        (contract) => [contract.sourceName, contract] as const,
      ))).values(),
    ];
    const hasTabularUpload = contracts.some(
      (contract) => contract.contentKind === 'table' && contract.inputMode !== 'url',
    );
    const tabularUploadOnly = contracts.length === 0 || contracts.every(
      (contract) => contract.contentKind === 'table' && contract.inputMode !== 'url',
    );
    return { contracts, hasTabularUpload, tabularUploadOnly };
  }, [sourceContracts]);
}

interface IntakeOpChainFooterProps {
  sessionId: string;
  contracts: IntakeSourceContract[];
  tabularUploadOnly: boolean;
  sourceSamples: Record<string, SourceSample>;
  onDryRun: (result: IntakeDryRunResult | null) => void;
  onBeforeRun: () => Promise<void>;
}

export function IntakeOpChainFooter({
  sessionId, contracts, tabularUploadOnly, sourceSamples, onDryRun, onBeforeRun,
}: IntakeOpChainFooterProps) {
  if (tabularUploadOnly) {
    return (
      <DryRunPanel
        sessionId={sessionId}
        contracts={contracts}
        sourceSamples={sourceSamples}
        onResult={onDryRun}
        onBeforeRun={onBeforeRun}
      />
    );
  }
  return contracts.length > 0
    ? <FetchTestRunPanel sessionId={sessionId} contracts={contracts} sourceSamples={sourceSamples} onBeforeRun={onBeforeRun} />
    : null;
}
