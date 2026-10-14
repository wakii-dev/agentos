// Đề xuất proposal card — the agent's op-chain ("Thao tác"), edited for REAL through the ONE
// SHARED op-chain surface (rules.md §3.5). Stage A2 replaces the old
// description-only inline editor (the incident's "description-only editor that can't change
// params") with `AgentOpChainContainer` — the SAME core AgentSpecForm (Đặc tả) and IntakePanel
// (Phân tích) use — so the user can change op PARAMETERS (keys/columns/tolerance) right here,
// not just the label. Read-only ops still render as friendly describeOp summaries (the core
// does this). Add/remove/reorder + every param edit SELF-SAVE through the EXISTING whole-spec
// PATCH (api.updateAgentSpec → PATCH /v1/teams/{sid}/agents/{aid}/spec) then reload the team
// (onSaved) — no new endpoint, no /intake/*.
//
// Degrades gracefully: when agent_spec is absent or has no operations the section renders
// nothing (R-6.3). Read-only when there is no active session (the container's `readOnly`).
import { useState, useCallback, useEffect, useRef } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Loader2, ListChecks, ExternalLink } from 'lucide-react';
import { api } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { formatApiError } from '@/lib/api-errors';
import { AgentOpChainContainer } from '@/components/builder/AgentOpChainContainer';
import { FetchSourceConfig } from './FetchSourceConfig';
import type { AgentSpec, SpecOperation } from '@/types/agent-spec';

interface AgentOperationsListProps {
  /** The proposal agent's id — the spec-edit endpoint key. */
  agentId: string;
  /** Active team-creation session (the spec lives under it). Empty → read-only. */
  sessionId: string;
  /** The embedded executable spec from /propose (carries operations[]). */
  spec: AgentSpec;
  /** Open the full spec editor (AgentProfilePanel → Đặc tả tab) for this agent. */
  onOpenEditor?: () => void;
  /** A successful edit changed the spec → ask the parent to reload the team so cards
   *  reflect the new op (mirrors AgentProfilePanel). This is the RELOAD path. */
  onSaved?: () => void;
}

/** Debounce window for the Đề xuất self-save: collapse a burst of picker keystrokes into ONE
 *  whole-spec PATCH + reload (instead of one per keystroke). Kept short so a pause persists
 *  promptly. */
const SAVE_DEBOUNCE_MS = 400;

export function AgentOperationsList({ agentId, sessionId, spec, onOpenEditor, onSaved }: AgentOperationsListProps) {
  const intl = useIntl();
  const operations = spec.operations ?? [];
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Optimistic display copy. The container is CONTROLLED, so WITHOUT a local copy a free-text
  // picker edit (reconcile left/right, derive expr, the key combobox …) snaps the input back
  // to the un-saved `spec` prop on every re-render and only reappears after the PATCH +
  // reloadTeam round-trip — dropping characters mid-typing. We drive the editor from `draft`
  // (updated synchronously per keystroke) and re-seed it from the prop whenever the prop
  // changes (after onSaved → reloadTeam) using the React 19 "adjust state while rendering"
  // idiom (no Effect, no extra paint; mirrors AgentOpChainContainer's verdict-cache reset).
  const [draft, setDraft] = useState(spec);
  const [seenSpec, setSeenSpec] = useState(spec);
  if (spec !== seenSpec) {
    setSeenSpec(spec);
    setDraft(spec);
  }
  const draftOps = draft.operations ?? [];

  const canEdit = Boolean(sessionId);

  // Debounced self-save: a burst of picker keystrokes must collapse into ONE whole-spec PATCH
  // (then the RELOAD), not one PATCH + full team refetch per keystroke (a network storm whose
  // transiently-invalid intermediate values also 422 mid-typing). Persist the WHOLE spec with
  // the re-lowered operations through the EXISTING PATCH /spec; errors surface inline
  // (fail-loud — never a silent swallow). The container is CONTROLLED; `draft` drives it and
  // onSaved (reloadTeam) re-seeds it from the server truth.
  const saveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => { if (saveTimer.current) clearTimeout(saveTimer.current); }, []);

  const handleOpsChange = useCallback((ops: SpecOperation[]) => {
    setDraft((s) => ({ ...s, operations: ops })); // optimistic, synchronous — the input reflects the edit at once
    setError(null);
    if (!sessionId) return; // no active session → read-only; nothing to persist
    if (saveTimer.current) clearTimeout(saveTimer.current);
    saveTimer.current = setTimeout(async () => {
      setSaving(true);
      try {
        await api.updateAgentSpec(sessionId, agentId, { ...spec, operations: ops });
        onSaved?.();
      } catch (e) {
        setError(formatApiError(e, intl));
      } finally {
        setSaving(false);
      }
    }, SAVE_DEBOUNCE_MS);
  }, [spec, sessionId, agentId, onSaved, intl]);

  // R-6.3: no operations → render nothing (graceful degrade). Gated on the server truth so a
  // transient optimistic remove-all doesn't yank the editor (and its add control) away.
  if (operations.length === 0) return null;

  return (
    <details
      data-testid={`agent-operations-${agentId}`}
      className="group mt-2 rounded-md border border-line-soft bg-paper-2/40"
      // Stop the click from bubbling to the card (which opens the profile panel).
      onClick={(e) => e.stopPropagation()}
    >
      <summary className="flex cursor-pointer list-none items-center gap-1.5 px-3 py-2 text-xs font-semibold text-muted-foreground">
        <span className="inline-block transition-transform group-open:rotate-90" aria-hidden="true">›</span>
        <ListChecks className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
        <FormattedMessage id="team_creation.operations.title" defaultMessage="Thao tác" /> ({draftOps.length})
        {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />}
      </summary>

      <div className="space-y-2 px-3 pb-3">
        {/* The ONE shared op-chain editor — REAL param edits (keys/columns/tolerance) +
            add/remove/reorder; read-only ops render as friendly describeOp summaries. Each
            change self-saves through the EXISTING PATCH /spec then reloads. Read-only when
            there is no active session. */}
        <AgentOpChainContainer
          spec={draft}
          readOnly={!canEdit}
          onOperationsChange={handleOpsChange}
        />

        {/* A fetch op's data SOURCE + per-source config is the ONE shared surface
          * (FetchSourceConfig): the source dropdown plus the matching config panel
          * (api/recording/upload/live). The container renders a fetch op as a read-only
          * summary; this affordance sits alongside it (it is a data-source switch, NOT an
          * op-chain param edit). SAME component used in Đặc tả + the profile panel. */}
        {draftOps.map((op, i) =>
          op.kind === 'fetch' ? (
            <div key={op.id || i} data-testid={`agent-operation-fetch-${agentId}-${i}`} className="ml-1">
              <FetchSourceConfig sessionId={sessionId} agentId={agentId} op={op} onSaved={onSaved} />
            </div>
          ) : null,
        )}

        {error && (
          <p className="text-xs text-status-err" role="alert" data-testid={`agent-operations-error-${agentId}`}>{error}</p>
        )}
      </div>

      {onOpenEditor && (
        <div className="px-3 pb-3">
          <Button
            size="sm"
            variant="ghost"
            className="h-7 text-xs"
            onClick={onOpenEditor}
            data-testid={`agent-operations-open-editor-${agentId}`}
          >
            <ExternalLink className="mr-1 h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            <FormattedMessage id="team_creation.operations.open_editor" defaultMessage="Sửa chi tiết trong trình soạn đặc tả" />
          </Button>
        </div>
      )}
    </details>
  );
}
