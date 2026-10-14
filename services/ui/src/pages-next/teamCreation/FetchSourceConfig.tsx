// THE one shared op-source surface (rules.md §3.5). A fetch op's data
// SOURCE is a fixed enum (recording | live | upload | api) picked from a dropdown; THIS
// dispatcher renders that ONE dropdown (FetchSourcePicker, reused) plus the matching per-source
// config panel by op.params.source. It REPLACES the three forked affordances the incident grew
// (AgentOperationsList's inline picker+api block, AgentProfilePanel's separate AgentSourceSection,
// AgentSpecForm's nothing) with a SINGLE component mounted identically in all three surfaces.
// No per-screen variant — same dropdown + same panels everywhere.
//
// Returns null for a non-fetch op so callers can render it unconditionally per op.
import { FormattedMessage } from 'react-intl';
import type { AgentSpec, SpecOperation } from '@/types/agent-spec';
import { FetchSourcePicker } from './FetchSourcePicker';
import { ApiSourceConfig } from './ApiSourceConfig';
import { RecordingSourceConfig } from './RecordingSourceConfig';
import { UploadSourceConfig } from './UploadSourceConfig';
import { LiveSourceConfig } from './LiveSourceConfig';
import { UrlSourceConfig } from './UrlSourceConfig';

/** The result of a successful fetch-source PATCH (api.setFetchSource → {spec, version}).
 *  Passed back through onSaved so a host that owns local spec state (AgentSpecForm) can merge
 *  the rewritten op WITHOUT discarding other unsaved edits; hosts that reload the whole team
 *  (AgentOperationsList / AgentProfilePanel) simply ignore the argument. The reused
 *  FetchSourcePicker / ApiSourceConfig call onSaved() with NO argument — every consumer must
 *  tolerate `undefined`. */
export interface FetchSourceSaved { spec: AgentSpec; version: number }
export type OnFetchSourceSaved = (result?: FetchSourceSaved) => void;

export interface FetchSourceConfigProps {
  /** Active team-creation session (the spec lives under it). Empty → the picker is read-only. */
  sessionId: string;
  agentId: string;
  /** The operation. Non-fetch ops render nothing. */
  op: SpecOperation;
  /** A successful source switch / config save changed the spec. */
  onSaved?: OnFetchSourceSaved;
}

/** Read the op's current source (BE canonical default is 'upload' when unset). */
function opSource(op: SpecOperation): string {
  return String((op.params as Record<string, unknown> | undefined)?.source ?? 'upload');
}

export function FetchSourceConfig({ sessionId, agentId, op, onSaved }: FetchSourceConfigProps) {
  // Render only for a fetch op — a non-fetch op has no data-source affordance.
  if (op.kind !== 'fetch') return null;

  const source = opSource(op);

  return (
    <div
      className="mt-1.5 flex flex-col gap-1.5 rounded-md border border-line-soft bg-paper-2/40 p-3"
      data-testid={`fetch-source-config-${agentId}-${op.id}`}
      // Stop the click bubbling to a parent card (which would open the profile panel).
      onClick={(e) => e.stopPropagation()}
    >
      <span className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
        <FormattedMessage id="fetch_source.config.heading" defaultMessage="Nguồn dữ liệu" />
      </span>

      {/* The ONE shared source dropdown (reused). Switching source rewrites the op canonically
        * server-side, then onSaved reloads so the matching panel below appears. */}
      <FetchSourcePicker sessionId={sessionId} agentId={agentId} op={op} onSaved={onSaved} />

      {/* The matching per-source config panel. Each panel self-guards on op.params.source too. */}
      {source === 'api' && (
        <ApiSourceConfig sessionId={sessionId} agentId={agentId} op={op} onSaved={onSaved} />
      )}
      {source === 'recording' && (
        <RecordingSourceConfig sessionId={sessionId} agentId={agentId} op={op} onSaved={onSaved} />
      )}
      {source === 'upload' && (
        <UploadSourceConfig sessionId={sessionId} agentId={agentId} op={op} onSaved={onSaved} />
      )}
      {source === 'live' && (
        <LiveSourceConfig sessionId={sessionId} agentId={agentId} op={op} onSaved={onSaved} />
      )}
      {source === 'url' && (
        <UrlSourceConfig sessionId={sessionId} agentId={agentId} op={op} onSaved={onSaved} />
      )}
    </div>
  );
}
