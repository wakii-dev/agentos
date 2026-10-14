import { AlertTriangle } from 'lucide-react';
import type { IntakeTransform, SourceSample } from '@/lib/api';
import { OrgLine } from './OpRowParts';
import { JoinSuggest } from './JoinSuggest';
import type { StepOrg } from './opChainHelpers';
import { intakeEditorKind } from './IntakeOpChainContainerMapping';
import type { IntakeSourceContract } from './IntakeOpChainContainerDerivations';
import { joinSourceRefs } from './sourceSampleReadiness';

/** Org label, issues, and source-key discovery ahead of the shared picker. */
export function IntakeOpLead({
  index, op, org, displayName, issues, sessionId, contracts, sourceSamples, onPatch,
}: {
  index: number;
  op: IntakeTransform;
  org: StepOrg;
  displayName: Map<string, string>;
  issues?: string[];
  sessionId: string;
  contracts: readonly IntakeSourceContract[];
  sourceSamples: Record<string, SourceSample>;
  onPatch: (params: Record<string, unknown>) => void;
}) {
  const kind = intakeEditorKind(op.op, op.params);
  return <>
    <OrgLine org={org} displayName={displayName} testid={`op-org-${index}`} />
    {issues?.map((message, key) => (
      <p key={key} role="alert" data-testid={`op-issue-${index}`} className="text-xs text-status-err-text flex items-start gap-1">
        <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />
        <span>{message}</span>
      </p>
    ))}
    {(kind === 'join' || kind === 'reconcile') && (
      <JoinSuggest sessionId={sessionId}
        {...joinSourceRefs(op, contracts, sourceSamples)}
        kind={kind} onPatch={onPatch} />
    )}
  </>;
}
