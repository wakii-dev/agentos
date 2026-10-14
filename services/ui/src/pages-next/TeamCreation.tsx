import { useState, useReducer, useCallback, useRef, useEffect, useMemo } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useSearchParams, useNavigate } from 'react-router-dom';
import { FormattedMessage, useIntl } from 'react-intl';
import { toast } from 'sonner';
import { motion } from 'framer-motion';
import { ArrowLeft, Check as CheckIcon } from 'lucide-react';
import '@xyflow/react/dist/style.css';
import { api, AnalyzeStatus, type GraphOperation, type TeamContractValidation, type IntakeReadinessIssueDetail, type ReusableAgent } from '@/lib/api';
import { formatApiError, ApiError, extractGraphInvalid, presentApiError } from '@/lib/api-errors';
import { connectSSE } from '@/lib/sse';
import { computeFrontierBatches, frontierBatchIndex } from './teamCreation/trialBatch'; // TD-0094
import { Button } from '@/components/ui/button';
import { type ChatThreadMessage } from '@/components/chat';
import { PageHeader } from '@/components/composite/PageHeader';
import { SessionAwareErrorBanner } from '@/components/composite/SessionAwareErrorBanner';
import { AgentProfilePanel } from '@/components/builder/AgentProfilePanel';
import { BindSessionDialog } from '@/components/RunDetail/BindSessionDialog';
import { fadeInUp, stagger } from '@/lib/motion';
import './teamCreation/orchestration-legend.css';
import { useAgentTypes } from '@/hooks/useAgentTypes';
import { useDepartments } from '@/hooks/useDepartments';
import { useDomains } from '@/hooks/useDomains';
import {
  draftReducer, initialDraftState, needsTeaching, PHASES,
  activateBlockedByUnresolved,
  type Phase, type AgentData, type GraphData, type GraphSyncNode, type Step1InputType,
} from './teamCreation/draftReducer';
import { type ScheduleMode } from './teamCreation/ScheduleEditor';
import { TrialPanel } from './teamCreation/TrialPanel';
import { useTrialOrchestration } from './teamCreation/useTrialOrchestration';
import { ProposePhase } from './teamCreation/ProposePhase';
import { OrchestratePhase } from './teamCreation/OrchestratePhase';
import { RecruitPhase } from './teamCreation/RecruitPhase';
// TD-0092 group C: the Activate phase JSX (pre-activation form + confirm modal +
// post-activation success card) was extracted VERBATIM into this presentational
// component tree. The activation ORCHESTRATION (handleActivate / requestActivate /
// handleSaveSchedule / handleCopyWorkflowId + the activate useState) STAYS in this
// host (INV-1); only the RENDER moved.
import { ActivatePhase } from './teamCreation/ActivatePhase';
// TD-0092 group B: the persistent chat dock JSX (FAB + corner drawer + ChatThread +
// changed-analysis footer) was extracted VERBATIM into this presentational component.
// The chat ORCHESTRATION (handleChatSend / handleChatUndo / the /chat SSE turn +
// analysis dispatch + auto-propose) STAYS in this host (INV-1); only the RENDER moved.
import { TeamChatDock } from './teamCreation/TeamChatDock';
import { GateNotice } from './teamCreation/phaseHelpers';
import { ReportFormatProvider } from './teamCreation/ReportFormatContext';
import { useReportFormatGate } from './teamCreation/useReportFormatGate';
import type { ProposedNewType } from '@/types/api';

// TD-0092: re-export the test-facing symbols that moved into phaseHelpers so existing
// importers keep resolving them from '@/pages-next/TeamCreation' (OrchestrationDiagram.
// dimensions.test, TeamCreationRunMode.test). Behaviour unchanged — only their home moved.
export { OrchestrationDiagram, currentRunMode, edgeOpsForRunMode } from './teamCreation/phaseHelpers';
export type { RunMode } from './teamCreation/phaseHelpers';

// R-10/T-13: File validation — accept whitelist + 10MB size cap.
// Module-scope constants (stable references, no need to be effect/callback deps).
const ACCEPTED_EXTS = ['.docx', '.pdf', '.txt', '.md'];
const MAX_FILE_BYTES = 10 * 1024 * 1024;

// F-22 fix: the composer's `new_types_needed` is an array of objects
// ({proposed_id, reason, suggested_config_schema}). Defensive normaliser so a
// stale cache or legacy string payload never reaches the banner as raw strings
// (which would re-introduce the "[object Object]" / bare-slug rendering).
function normalizeNewTypes(raw: unknown): ProposedNewType[] {
  if (!Array.isArray(raw)) return [];
  return raw
    .map((item): ProposedNewType | null => {
      if (typeof item === 'string') return { proposed_id: item, reason: '' };
      if (item && typeof item === 'object' && 'proposed_id' in item) {
        const o = item as Record<string, unknown>;
        return {
          proposed_id: String(o.proposed_id),
          reason: typeof o.reason === 'string' ? o.reason : '',
          suggested_config_schema:
            o.suggested_config_schema && typeof o.suggested_config_schema === 'object'
              ? (o.suggested_config_schema as Record<string, unknown>)
              : undefined,
        };
      }
      return null;
    })
    .filter((x): x is ProposedNewType => x !== null);
}

// P2-B: the activate contract-issue text map (CONTRACT_ISSUE_MESSAGE +
// contractIssueText) and the contract-blocked ApiError builder moved into
// ./teamCreation/contractError alongside the ActivatePhase split (TD-0092) — their
// sole consumer is now ActivateForm's contract-blocked banner. Behaviour unchanged.

// archetypeGroupLabel + ARCHETYPE_GROUP_KEY now live in
// @/components/neon-flow/statusVisual (co-located with the archetype colors so
// the legend can reuse them without an import cycle). Imported above.
// AgentData / GraphData / TrialResult / Phase / PHASES / isTaught / mergeAgents /
// resumePhase now live in ./teamCreation/draftReducer (the single source of truth).

// TD-0092 (recruit split): the determinate 3-step POST /propose checklist
// (ProposeChecklist + PROPOSE_CHECKLIST_STEPS) moved VERBATIM into
// ./teamCreation/phaseHelpers alongside the recruit-phase extraction — its sole
// consumer is now RecruitAnalysisCard. Behaviour unchanged; only its home moved.

// R-12 frontier batching (computeFrontierBatches / frontierBatchIndex) moved to the pure
// leaf module ./teamCreation/trialBatch (TD-0094): it no longer forces trial-only memos to
// live in this host, and a trial hook can import it without a host↔hook cycle. Re-exported
// here so existing importers (e.g. TeamCreationRunMode.test) keep resolving them from this
// module. Imported at the top of this file.
export { computeFrontierBatches, frontierBatchIndex };

export default function TeamCreation() {
  const intl = useIntl();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  // ── Durable draft state: ONE reducer is the single writer (R-C3). Destructured
  // into the same names the render already used, so reads are unchanged; only the
  // writers became dispatch(...) calls. See ./teamCreation/draftReducer.
  const [draft, dispatch] = useReducer(draftReducer, initialDraftState);
  const { sessionId, phase, name, analysis, agents, graph, trialResults, activationResult, proposeStale, ruleCoverage, furthestPhase, lastTrialMode, trialModeGreen, sampleAvailable, publishGateEnforced, unresolved } = draft;
  const [loading, setLoading] = useState(false);
  // Canonical expected errors remain visible in the active workflow phase; a toast
  // alone is too brief to communicate phase, task, issue, resolution, and trace ID.
  const [phaseError, setPhaseError] = useState<unknown | null>(null);
  // Structured-intake ("Cổng vào") per-tenant flag (intake.structured). Read from the
  // session/bootstrap detail (teamGet) — the IntakePanel mounts as the front intake
  // step ONLY when this is on; OFF (the default / an unflagged tenant) leaves the
  // established wizard completely unchanged. Kept as transient UI state hydrated on
  // resume, not part of the durable draft. Phase 6 adds the param pickers + dry-run.
  const [intakeStructuredEnabled, setIntakeStructuredEnabled] = useState(false);
  // Remount token for the shared IntakePanel: bump to re-run its restore-first GET when an atomic chat receipt replaces the intake (backend stays SoT).
  const [intakeRefreshVersion, setIntakeRefreshVersion] = useState(0);
  // spec intake-column-provenance-picker R-1/R-2: per-agent input columns with provenance
  // from the last teamGet. Transient (re-derived on resume/reload); not in DraftState.
  const [agentInputColumnsMap, setAgentInputColumnsMap] = useState<
    Record<string, Array<{ column: string; producing_agent_id: string; producing_agent_name: string; op_kind: string }>>
  >({});
  // P5 FE re-wire: archetype display labels sourced from the registry (GET
  // /archetypes) so the Phase-2 group badge renders newly-registered archetypes
  // gracefully instead of falling through to a hardcoded ternary.
  const { displayName: archetypeDisplayName, archetypeIds } = useAgentTypes();
  const { formats: reportFormats, issues: reportFormatIssues, blockTarget: blockReportTarget } = useReportFormatGate(agents);

  // Phase 1 state (transient UI inputs — not part of the durable draft)
  const [file, setFile] = useState<File | null>(null);
  const [description, setDescription] = useState('');
  // AI-native chat (spec teams-new-ai-native-redesign R-01/02/05). The thread is
  // a durable transcript hydrated from the backend (survives F5); chatPending is
  // its OWN in-flight flag (NOT the page `loading` — which used to make the Next
  // button spin "Đang đề xuất đồng đội…" while a chat reply streamed, F-01).
  const [chatMessages, setChatMessages] = useState<ChatThreadMessage[]>([]);
  const [chatPending, setChatPending] = useState(false);
  const [chatSuggestions, setChatSuggestions] = useState<string[]>([]);
  const [chatToolNote, setChatToolNote] = useState('');
  // The pending interview question from the chat assistant's ask_user tool. When set,
  // the chat shows it as a question bubble with optional answer chips; the user's reply
  // is sent as the NEXT /chat message. Cleared once the user answers (the next turn
  // starts). null = no open question. teams-unified-flow R-11: data-driven (rendered
  // when there's a question), not gated on an entry mode — FE2 finishes the chat work.
  const [askUser, setAskUser] = useState<{ question: string; options: string[]; turn_id: string } | null>(null);
  // AC-5.1 + R-12: the chat is a PERSISTENT assistant reachable in all 5 phases, but
  // it no longer occupies a right rail that competes for width. It renders as a
  // bounded, fixed-position corner drawer toggled by a floating button (FAB), so the
  // work area (incl. the wide IntakePanel/OpChainEditor) always gets full width and
  // the chat can NEVER cause horizontal overflow. teams-unified-flow R-11: the chat is
  // a standing assistant (not an entry-mode); it defaults COLLAPSED with the FAB always
  // available. R-11: it AUTO-OPENS ONCE the first time a session exists (a preference, NOT
  // a fork) — once the user closes it, it stays closed (the effect below fires exactly once
  // per mount via chatAutoOpenedRef, so a manual close is never re-overridden).
  const [chatDockOpen, setChatDockOpen] = useState(false);
  // R-11: one-shot guard so the auto-open is a PREFERENCE (opens once when the assistant
  // first becomes useful), never a behavior that re-opens a drawer the user closed.
  const chatAutoOpenedRef = useRef(false);
  // R-11: whether this mount RESUMED an existing draft (?session= present at mount). The
  // assistant auto-opens only for a FRESH authoring session (a new flow the user just
  // started), never on a resume that lands mid-/post-authoring — a resumed draft keeps the
  // dock collapsed (the user came back to do a specific thing, not to chat).
  const wasResumedAtMountRef = useRef<boolean>(searchParams.get('session') !== null);
  // turn_id of the most recent analysis-changing turn → drives the one-tap undo.
  const [undoTurnId, setUndoTurnId] = useState<string | null>(null);
  // W2 T-2.3: brief highlight on the analysis card after a chat-driven change so the
  // user SEES "AI vừa sửa gì" instead of the card silently swapping under them.
  const [analysisFlash, setAnalysisFlash] = useState(false);
  // W2 T-2.3: the analysis sub-sections a chat refine just changed (from the
  // draft_updated `fields`). Drives a "Mới/Đã sửa" badge on each changed section +
  // the "✎ Đã cập nhật …" footer line whose click scrolls to the first changed card.
  const [changedAnalysisFields, setChangedAnalysisFields] = useState<string[]>([]);
  // ── Trial orchestration (Package 3A.3) ───────────────────────────────────
  // The trial step's transient state, SSE-progress derivations, publish-gate
  // derivation and run callbacks were extracted VERBATIM into
  // ./teamCreation/useTrialOrchestration. The call sits at the exact position the
  // trial state used to be declared, so hook order — and with it the mount order of
  // the mode auto-pick effect relative to every other effect here — is unchanged.
  // DraftState stays the single durable writer: the hook reads its trial fields
  // through these arguments and writes them only through this same `dispatch`.
  const {
    setTrialProgress, setTrialRunningPhase,
    trialMode, setTrialMode,
    liveTrialRows, showLiveTrial, trialPending,
    publishGate,
    trialRerunConfirmOpen, setTrialRerunConfirmOpen,
    trialSkipConfirmThisSession, setTrialSkipConfirmThisSession,
    runTrial, handleTrial,
    bindTrialAgentId, setBindTrialAgentId, bindTrialOpen, setBindTrialOpen,
  } = useTrialOrchestration({
    sessionId, agents, graph, trialResults, lastTrialMode, trialModeGreen,
    sampleAvailable, publishGateEnforced, dispatch, setPhaseError,
  });
  // W2 T-2.1: a determinate 3-step checklist shown during the POST /propose await
  // (1–2 min). NOT event-driven: the backend propose emits only phase_start/
  // phase_complete (no per-stage progress), which add nothing over the request
  // lifecycle itself — so the first two stages advance on a paced timer and the
  // response settles the last. Replaces the misleading shared "Đang đề xuất…"
  // page spinner. -1 = idle; 0..2 = active stage; 3 = done.
  const [proposeStage, setProposeStage] = useState(-1);

  // Idempotency baseline for ANALYZE (Task 2.1). At analyze time we snapshot the
  // recruit inputs (file identity + description + name). Re-entering recruit and
  // re-clicking "Phân tích" with the SAME inputs is a NO-OP — it must NOT mint a
  // new session, re-run the LLM, and orphan the prior proposal/graph/trial. Only a
  // GENUINE change to the recruit inputs triggers a (confirmed) re-analyze.
  const recruitBaselineRef = useRef<string | null>(null);
  // Async analyze (R-1): the session whose background LLM analyze we're waiting on.
  // Drives the deadline safety-net timer; the SSE `phase_complete{analysis}` event
  // (or `analysis_failed`) resolves it first in the common case. `loading` stays
  // true for the whole wait (reuses the existing busy UI); resolveAnalysis clears both.
  const [analyzingSession, setAnalyzingSession] = useState<string | null>(null);
  // The recruit-input signature of the in-flight analyze — promoted to the no-op
  // baseline only when the analysis actually SUCCEEDS (so a failed analyze stays
  // retryable with the same input).
  const pendingAnalyzeSigRef = useRef<string | null>(null);
  // Auto-propose one-shot machinery. `proposeRef` lets handleAnalyze (declared FIRST)
  // invoke the later-declared handlePropose without a forward-ref; `pendingAutoProposeRef`
  // carries a just-minted session id from the analyze tick into the effect that fires
  // handlePropose EXACTLY ONCE for that arm (guarding double-fire under re-render). The
  // firing effect + one-shot guard are kept verbatim (teams-unified-flow R-03).
  // SEAM (FE2): with the entry-mode fork dropped, no path arms this on a plain analyze
  // anymore — the chat-assistant flow that re-arms a deterministic auto-propose lands in
  // FE2. The machinery stays so FE2 only sets `pendingAutoProposeRef.current` to re-enable
  // it; the fire-once contract here needs no change.
  const proposeRef = useRef<((opts?: { skipRestaleConfirm?: boolean }) => Promise<void>) | null>(null);
  const pendingAutoProposeRef = useRef<string | null>(null);

  // Phase 2 state.
  // F-22 fix: the backend returns OBJECTS ({proposed_id, reason, ...}) here, not
  // strings — the old `string[]` typing + `.join` rendered the banner as
  // "[object Object]". The composer also AUTO-SUBMITS each into the
  // /agent-type-proposals review queue, which the banner links to.
  const [newTypesNeeded, setNewTypesNeeded] = useState<ProposedNewType[]>([]);

  // Phase 3+4 state
  const [orchNeon, setOrchNeon] = useState(true);

  // Phase 5 (Activate) form inputs (buffer; persisted to the backend in Wave B, the SoT)
  // NOTE: the workflow name is NOT a separate field — it IS the team name
  // (DraftState.name). The recruit "Tên team" input and the activate "Tên workflow"
  // input are two views of the same reducer value, so they are always identical and
  // there is exactly one name from recruit → activate → Runs/History (single SoT).
  const [schedule, setSchedule] = useState('');
  // R-3/R-4 (Issue 3+4): run-mode for activation. 'auto' → schedule required +
  // Temporal schedule created; 'manual' → no schedule, run-on-demand only. Persisted
  // in the form_draft so a resumed draft restores the user's choice. `editingSchedule`
  // toggles the post-activate inline schedule editor on the success card.
  const [scheduleMode, setScheduleMode] = useState<ScheduleMode>('auto');
  const [editingSchedule, setEditingSchedule] = useState(false);
  // `departments` stays a comma-separated string (the persisted form_draft shape +
  // the source for department_scope on activate). The picker below is a multiselect
  // over the DB department catalog (sot-closeout A1 — Department SoT) that reads/
  // writes this CSV string, so persistence + the activate split are unchanged.
  const [departments, setDepartments] = useState('');
  const [notifyOn, setNotifyOn] = useState<string[]>([]);
  const [supervisor, setSupervisor] = useState('');

  // Task 2.3: last-persisted Phase-5 form snapshot (the SoT the server holds). The
  // nav guard compares the LIVE form values against THIS — a confirm fires only on
  // a TRUE diff, not merely "some field is non-empty" (which spuriously prompted
  // even though the fields are already debounce-persisted). Captured on HYDRATE and
  // after every successful debounced save; serialized so the compare is value-based.
  const persistedFormDraftRef = useRef<string>(
    JSON.stringify({ schedule: '', scheduleMode: 'auto', departments: '', notifyOn: [], supervisor: '' }),
  );
  const formDraftSignature = useCallback(
    () => JSON.stringify({ schedule, scheduleMode, departments, notifyOn, supervisor }),
    [schedule, scheduleMode, departments, notifyOn, supervisor],
  );

  // DB-backed department catalog for the activate-form dept multiselect.
  const { departments: deptCatalog } = useDepartments();
  // DB-backed domain catalog (Domain SoT, GET /domains) for the domain-override
  // picker — the user can correct an LLM mis-detection. Only active slugs; no free
  // text. The override is dispatched into the reducer (SET_DOMAIN_OVERRIDE, the
  // analysis SoT) AND persisted server-side so activate_flow prefers it.
  const { domains: domainCatalog } = useDomains();
  const [domainPickerOpen, setDomainPickerOpen] = useState(false);
  const onDomainOverride = useCallback((slug: string) => {
    dispatch({ type: 'SET_DOMAIN_OVERRIDE', domain: slug });
    setDomainPickerOpen(false);
    if (sessionId) {
      api.teamUpdateMeta(sessionId, { domain: slug })
        .catch(() => { /* best-effort; the override also lives in the reducer */ });
    }
  }, [sessionId]);
  // F-08: resolve a raw domain slug ("finance") to its VN catalog name
  // ("Tài chính") for display. Falls back to the slug only if the catalog hasn't
  // loaded or the slug is unknown (e.g. "unknown"), so nothing renders blank.
  const domainName = useCallback(
    (slug: string | undefined | null): string => {
      if (!slug) return '';
      return domainCatalog.find((d) => d.slug === slug)?.name ?? slug;
    },
    [domainCatalog],
  );
  const selectedDepts = useMemo(
    () => new Set(departments.split(',').map((s) => s.trim()).filter(Boolean)),
    [departments],
  );
  const toggleDept = useCallback((slug: string, checked: boolean) => {
    setDepartments((prev) => {
      const set = new Set(prev.split(',').map((s) => s.trim()).filter(Boolean));
      if (checked) set.add(slug); else set.delete(slug);
      return Array.from(set).join(', ');
    });
  }, []);

  // Agent profile panel
  const [selectedAgent, setSelectedAgent] = useState<AgentData | null>(null);
  const [profileOpen, setProfileOpen] = useState(false);
  // R-15/T-18: remember trigger element so we can restore focus when sheet closes
  const panelTriggerRef = useRef<HTMLElement | null>(null);

  // SSE connection state (R-08/T-11) — drives the live/reconnecting indicator.
  const [sseState, setSseState] = useState<'connected' | 'reconnecting' | 'offline'>('connected');
  const sseCleanupRef = useRef<(() => void) | null>(null);

  // ── Single source of truth: the backend session (R-C1) ──
  // No sessionStorage snapshot. Durable state is hydrated from the backend on
  // resume/reload (teamGet) and persisted via the dedicated endpoints; there is no
  // competing local copy to drift (this was the root of F-28/F-30/F-31). Reload-
  // resilience comes from the ?session=<id> URL anchor, set on create + resume — a
  // refresh re-fetches the authoritative state. The teach sub-flow returns via the
  // same ?session= anchor, so the recording binding + phase come back through
  // HYDRATE (recording_id is hydrated server-side, F-31) — no fragile ?taught/&rid.

  // Resume / reload a draft: ?session=<id> → fetch authoritative state from the
  // backend and hydrate the reducer in one HYDRATE action.
  useEffect(() => {
    const resumeId = searchParams.get('session');
    if (!resumeId) return;
    let alive = true;
    let resumeStillAnalyzing = false;
    setLoading(true);
    setPhaseError(null);
    api.teamGet(resumeId)
      .then((d) => {
        if (!alive) return;
        // Async analyze (R-1/R-5): resumed mid-analyze (refresh during the ~tens-of-
        // seconds LLM call). Keep the wait armed — the SSE event or deadline safety-net
        // will hydrate the analysis when it lands. Keep loading true through the wait.
        if (d.analyzeStatus === AnalyzeStatus.Analyzing) {
          resumeStillAnalyzing = true;
          setAnalyzingSession(d.session_id);
        }
        // ONE action hydrates the whole draft. The reducer applies the merge rules
        // (preserve recording_id, derive the furthest phase) so resume/teach-return
        // land correctly without scattered setters. Form fields stay local inputs.
        dispatch({ type: 'HYDRATE', payload: {
          session_id: d.session_id, name: d.name, analysis: d.analysis,
          agents: d.agents, graph: d.graph, activation: d.activation, ruleCoverage: d.ruleCoverage,
          trialResults: d.trialResults, phase: d.phase,
          // R-13: the backend's persisted per-mode trial verdict — the publish gate
          // hydrates from the SAME facts the server-side activate gate reads — plus
          // whether THIS tenant enforces the gate at all (lock-step with activate).
          trialStatus: d.trialStatus,
          publishGateEnabled: d.publishGateEnabled,
        } });
        // Structured-intake flag rides the session/bootstrap detail — surface it so
        // the IntakePanel mounts only for flagged tenants (additive; OFF by default).
        setIntakeStructuredEnabled(d.intakeStructuredEnabled);
        // spec intake-column-provenance-picker R-1/R-2: hydrate per-agent input columns.
        if (d.agentInputColumns) setAgentInputColumnsMap(d.agentInputColumns);
        // intake-resolvable-inputs (R-4/R-5): the team-detail resume payload does NOT carry
        // the resolvable gaps — they live on the intake spec. Fold a best-effort GET /intake
        // so a degraded draft resumed at ANY phase (e.g. straight to Activate, where the
        // IntakePanel is not mounted) restores `unresolved` and keeps activation blocked.
        if (d.intakeStructuredEnabled) {
          api.getIntake(d.session_id)
            .then((spec) => { if (alive) dispatch({ type: 'SET_UNRESOLVED', unresolved: spec.unresolved ?? [] }); })
            .catch(() => { /* best-effort: no intake spec yet / older backend → leave [] */ });
        }
        // R-02: restore the chat transcript so the conversation survives F5/resume
        // (it used to live only in component state and vanished on reload).
        if (Array.isArray(d.chatHistory) && d.chatHistory.length > 0) {
          setChatMessages(d.chatHistory.map((m) => ({ role: m.role, text: m.text })));
        }
        // Capture the persisted form snapshot as the nav-guard baseline (Task 2.3).
        // Whatever the server holds is, by definition, saved — so a live form equal
        // to this must NOT trigger an unsaved-changes confirm.
        const hydratedSchedule = typeof d.formDraft?.schedule === 'string' ? d.formDraft.schedule : '';
        const hydratedScheduleMode: ScheduleMode = d.formDraft?.scheduleMode === 'manual' ? 'manual' : 'auto';
        const hydratedDepartments = typeof d.formDraft?.departments === 'string' ? d.formDraft.departments : '';
        const hydratedNotifyOn = Array.isArray(d.formDraft?.notifyOn) ? d.formDraft.notifyOn : [];
        const hydratedSupervisor = typeof d.formDraft?.supervisor === 'string' ? d.formDraft.supervisor : '';
        if (d.formDraft) {
          setSchedule(hydratedSchedule);
          setScheduleMode(hydratedScheduleMode);
          setDepartments(hydratedDepartments);
          setNotifyOn(hydratedNotifyOn);
          setSupervisor(hydratedSupervisor);
        }
        persistedFormDraftRef.current = JSON.stringify({
          schedule: hydratedSchedule, scheduleMode: hydratedScheduleMode, departments: hydratedDepartments,
          notifyOn: hydratedNotifyOn, supervisor: hydratedSupervisor,
        });
      })
      .catch((e) => {
        if (!alive) return;
        if (e instanceof ApiError && e.status === 404) {
          // Draft no longer exists — send the user back to the list rather than
          // leaving an empty, broken wizard pointed at a ghost session.
          toast.error(intl.formatMessage({ id: 'team_creation.error.draft_gone', defaultMessage: 'Draft không còn tồn tại.' }));
          navigate('/teams', { replace: true });
        } else {
          toast.error(formatApiError(e, intl, 'team_creation.error.resume_failed'));
        }
      })
      // Keep the ?session= anchor in the URL (do NOT scrub) so a reload re-fetches
      // the authoritative state — the backend is the single source of truth.
      // When resumed mid-analyze, KEEP loading true — resolveAnalysis releases it
      // once the background analysis lands (SSE event or deadline safety-net).
      .finally(() => { if (alive && !resumeStillAnalyzing) setLoading(false); });
    return () => { alive = false; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Persist the current phase to the backend so the /teams draft list reflects
  // real progress (and resume lands on the right step). This also doubles as a
  // liveness probe: a restored sessionId that no longer exists on the backend
  // (expired/deleted) returns 404 — recover instead of letting the user keep
  // operating on a ghost session (which made directives silently fail).
  useEffect(() => {
    if (!sessionId) return;
    api.teamUpdateMeta(sessionId, { phase }).catch((e) => {
      if (e instanceof ApiError && e.status === 404) {
        // Ghost session (expired/deleted): reset to a clean wizard + drop the URL
        // anchor so a reload doesn't re-resume a dead session.
        dispatch({ type: 'SESSION_GONE' });
        setSearchParams({}, { replace: true });
        toast.error(intl.formatMessage({
          id: 'team_creation.error.session_gone',
          defaultMessage: 'Phiên làm việc không còn tồn tại — hãy bắt đầu lại hoặc chọn từ danh sách Đội nhóm.',
        }));
      }
      // other errors: non-blocking (phase persistence is best-effort)
    });
  }, [sessionId, phase, intl, setSearchParams]);

  // ── Per-phase funnel telemetry (teams-unified-flow R-13) ─────────────────────
  // Fire-and-forget POST /telemetry on each phase transition. The funnel dimension is
  // now the STEP-1 INPUT TYPE (text / upload / both) — the entry-mode fork it replaced
  // was dropped (R-01), and the unified step-1 takes a description AND an optional
  // upload, so "what input did the user give" is the meaningful cut. Semantics:
  //   • entering a phase            → event 'enter'
  //   • leaving a phase forward     → event 'complete' (the phase was finished)
  //   • leaving a phase backward    → no extra event (the user is reviewing)
  //   • unmount before activation   → event 'drop' for the phase last viewed
  // Best-effort: every call is `.catch()`-swallowed so a telemetry outage NEVER
  // blocks the flow (the BE endpoint may also lag this FE during rollout).
  // The step-1 input type captured at the FIRST telemetry report for this session
  // (it is a property of how the draft was seeded, so it stays stable for the funnel).
  const step1InputType: Step1InputType = file
    ? (description.trim() ? 'both' : 'upload')
    : 'text';
  const telemetryInputTypeRef = useRef<Step1InputType | null>(null);
  const telemetryPrevPhaseRef = useRef<Phase | null>(null);
  // Refs mirror the latest values so the unmount-cleanup 'drop' reads them without
  // re-subscribing the effect on every render (which would defeat the cleanup).
  const telemetryCtxRef = useRef({ sessionId, phase, hasActivation: Boolean(activationResult) });
  useEffect(() => {
    telemetryCtxRef.current = { sessionId, phase, hasActivation: Boolean(activationResult) };
  }, [sessionId, phase, activationResult]);

  // Fix C: the SSE effect subscribes on [sessionId] only, so a draft_updated handler that
  // read `phase`/`agents` directly would see a STALE closure. Mirror the two values the
  // chat-built advance needs — current phase + whether the roster is currently empty — into
  // a ref so the handler can decide an empty→non-empty transition while still in 'recruit'
  // (the ONLY case that should advance the flow; a cross-tab graph edit of a built team
  // must NOT yank the phase).
  const recruitAdvanceRef = useRef({ phase, agentsEmpty: agents.length === 0 });
  useEffect(() => {
    recruitAdvanceRef.current = { phase, agentsEmpty: agents.length === 0 };
  }, [phase, agents.length]);

  // Time-to-value clock: seconds since this mount first reported for the session.
  // Client-side best effort — survives phase changes, not reloads (a resumed session
  // restarts the clock; the BE histogram is coarse-bucketed).
  const telemetryStartRef = useRef<number | null>(null);
  const sendTelemetry = useCallback((sid: string, ph: Phase, ev: 'enter' | 'complete' | 'drop', inputType: Step1InputType) => {
    if (telemetryStartRef.current === null) telemetryStartRef.current = Date.now();
    const elapsedSeconds = Math.max(0, (Date.now() - telemetryStartRef.current) / 1000);
    // Defensive: the BE endpoint (and test mocks) may lag this FE during rollout —
    // a missing method must NEVER throw inside an effect. Guard + swallow.
    // teams-unified-flow R-13: the funnel dimension is the step-1 input type
    // (text/upload/both); the api.ts wire field is `input_type` (the entry-mode fork
    // rename landed in this integration) so the value passes through directly.
    try {
      void api.teamTelemetry?.(sid, { input_type: inputType, phase: ph, event: ev, elapsed_seconds: elapsedSeconds })
        ?.catch(() => { /* best-effort funnel metric; never blocks the flow */ });
    } catch { /* method absent / sync throw — telemetry is fire-and-forget */ }
  }, []);

  useEffect(() => {
    if (!sessionId) return;
    // Latch the step-1 input type on the first report so the whole funnel is tagged
    // with how this draft was seeded (later edits to the form don't re-tag it).
    if (telemetryInputTypeRef.current === null) telemetryInputTypeRef.current = step1InputType;
    const inputType = telemetryInputTypeRef.current;
    const prev = telemetryPrevPhaseRef.current;
    if (prev !== phase) {
      // A genuine phase change. If we moved FORWARD, the prior phase was completed.
      if (prev && PHASES.indexOf(phase) > PHASES.indexOf(prev)) {
        sendTelemetry(sessionId, prev, 'complete', inputType);
      }
      sendTelemetry(sessionId, phase, 'enter', inputType);
      telemetryPrevPhaseRef.current = phase;
    }
  }, [sessionId, phase, step1InputType, sendTelemetry]);

  // Unmount: if the user leaves /teams/new WITHOUT activating, record a 'drop' on
  // the phase last viewed (funnel abandonment). Runs once on teardown; reads the
  // latest context from the ref so it isn't re-armed on every phase change.
  useEffect(() => {
    return () => {
      const c = telemetryCtxRef.current;
      if (c.sessionId && !c.hasActivation) {
        sendTelemetry(c.sessionId, c.phase, 'drop', telemetryInputTypeRef.current ?? 'text');
      }
    };
  }, [sendTelemetry]);

  // B2: debounce-persist the Phase-5 form draft to the backend (server is the
  // source of truth — was client-only and lost after the sessionStorage TTL).
  // 800ms after the last edit; the clearTimeout cleanup gives the debounce.
  useEffect(() => {
    if (!sessionId) return;
    const t = setTimeout(() => {
      // Snapshot the exact values being persisted so, on success, the nav-guard
      // baseline reflects what the server now holds (Task 2.3 — no spurious confirm).
      const snapshot = JSON.stringify({ schedule, scheduleMode, departments, notifyOn, supervisor });
      api.teamUpdateMeta(sessionId, { form_draft: { schedule, scheduleMode, departments, notifyOn, supervisor } })
        .then(() => { persistedFormDraftRef.current = snapshot; })
        .catch(() => { /* best-effort; the phase-persist effect handles 404 recovery */ });
    }, 800);
    return () => clearTimeout(t);
  }, [sessionId, schedule, scheduleMode, departments, notifyOn, supervisor]);

  // Persist a mid-session team-name edit to the backend (SoT). Without this, a name
  // changed after analyze lived only in the reducer and reverted on reload — the
  // last field whose edits the sessionStorage snapshot used to mask. Debounced;
  // skipped while empty (the PATCH rejects an empty name).
  useEffect(() => {
    if (!sessionId || !name.trim()) return;
    const t = setTimeout(() => {
      api.teamUpdateMeta(sessionId, { name: name.trim() }).catch(() => { /* best-effort */ });
    }, 800);
    return () => clearTimeout(t);
  }, [sessionId, name]);

  // (Removed) The getAgent-based "đã dạy" self-heal effect is now redundant: the
  // backend hydrates recording_id into the proposal at read time (F-31), and
  // mergeAgents preserves a known binding on every reload — so the badge survives
  // refresh/resume/edit without a per-agent fetch. One fewer writer of `agents`.

  // Async analyze (R-1/R-4): resolve a waited-on analysis. Called by the SSE
  // event (fast path) AND the deadline safety-net (covers a dropped event / dead
  // task / Redis gap). teamGet (Postgres) is the cross-pod source of truth; this
  // is idempotent — a double-resolve just re-reads the same analyzed row.
  const resolveAnalysis = useCallback(async (
    sid: string,
    failedPayload?: { code?: string; message_vi?: string; analysis_error_canonical?: unknown },
  ) => {
    const friendlyFail = (err?: { message_vi?: string } | null) =>
      err?.message_vi || intl.formatMessage({
        id: 'team_creation.error.analysis_failed',
        defaultMessage: 'Phân tích yêu cầu thất bại. Vui lòng thử lại.',
      });
    // TD-0044: an async analyze failure carries a canonical RFC-9457 problem (in the SSE
    // `analysis_failed` payload and, on resume, from teamGet). Build an ApiError from it so
    // ErrorMessage renders a PERSISTENT banner with trace id + resolution — the toast alone
    // is transient and carries neither. No canonical (older server) → toast only, as before.
    const surfaceCanonical = (canonical: unknown): void => {
      if (!canonical || typeof canonical !== 'object') return;
      const c = canonical as { status?: unknown; title?: unknown };
      const status = typeof c.status === 'number' ? c.status : 503;
      const title = typeof c.title === 'string' ? c.title : 'Analysis failed';
      setPhaseError(new ApiError(status, title, JSON.stringify(canonical)));
    };
    const clear = () => {
      setAnalyzingSession((cur) => (cur === sid ? null : cur));
      setLoading(false);
    };
    try {
      if (failedPayload) {
        surfaceCanonical(failedPayload.analysis_error_canonical);
        toast.error(friendlyFail(failedPayload));
        clear();
        return;
      }
      const fresh = await api.teamGet(sid);
      if (fresh.analyzeStatus === AnalyzeStatus.Analyzed && fresh.analysis) {
        recruitBaselineRef.current = pendingAnalyzeSigRef.current;
        setChangedAnalysisFields([]);
        setPhaseError(null);
        dispatch({ type: 'ANALYZE', sessionId: sid, analysis: fresh.analysis });
        setIntakeStructuredEnabled(!!fresh.intakeStructuredEnabled);
      } else if (fresh.analyzeStatus === AnalyzeStatus.Failed) {
        surfaceCanonical(fresh.analysis_error_canonical);
        toast.error(friendlyFail(fresh.analysis_error));
      } else {
        // Deadline reached while still "analyzing" → fail loud, offer retry.
        toast.error(intl.formatMessage({
          id: 'team_creation.error.analysis_timeout',
          defaultMessage: 'Phân tích mất nhiều thời gian hơn dự kiến. Vui lòng thử lại.',
        }));
      }
    } catch {
      toast.error(friendlyFail());
    } finally {
      clear();
    }
  }, [intl]);
  // Ref so the SSE effect (keyed only on sessionId) calls the freshest resolver
  // without re-subscribing every render.
  const resolveAnalysisRef = useRef(resolveAnalysis);
  resolveAnalysisRef.current = resolveAnalysis;

  // Subscribe to SSE when session starts
  useEffect(() => {
    if (!sessionId) return;
    const BASE = import.meta.env.VITE_API_BASE || '/api';
    const cleanup = connectSSE({
      url: `${BASE}/v1/teams/${sessionId}/stream`,
      // W2 T-2.1: server-side changes now drive the UI. Three signals matter:
      //  • `draft_updated` (chat tool edits + cross-tab graph ops): soft-refetch the
      //    authoritative agents/graph so an edit made elsewhere reflects here without
      //    a reload. Analysis changes from THIS tab's chat are handled in
      //    handleChatSend.onDone.
      //  • `progress` for phase 'trial': flip the per-agent status live so the trial
      //    table renders row-by-row, NOT after POST /trial resolves.
      //  • `phase_start` / `phase_complete` for phase 'trial': toggle the running flag
      //    (and reset the per-agent map at the start of a fresh run).
      onMessage: (ev) => {
        // Frames on the session topic carry the FULL ADR-0005 bus envelope in the
        // SSE `data:` field — {event, data, ts} (see sse_drain.drain_subscription) —
        // so the per-event payload lives under `.data` and must be unwrapped before
        // reading fields. (The chat POST stream is DIFFERENT: it frames the bare
        // payload directly — see api.teamChatStream.) Parse defensively so a torn
        // frame never throws inside the SSE callback; tolerate a bare payload too
        // in case a future emitter skips the envelope.
        let payload: { phase?: string; agent_id?: string; status?: string; fields?: string[] } = {};
        try {
          const parsed: unknown = ev.data ? JSON.parse(ev.data) : {};
          const env = parsed && typeof parsed === 'object' ? (parsed as Record<string, unknown>) : {};
          payload = (env.data && typeof env.data === 'object' ? env.data : env) as typeof payload;
        } catch { return; }
        if (ev.event === 'draft_updated') {
          // AC-4.1: a server-side draft change (chat tool edits, another tab) lands live.
          // Agents/graph always soft-reload; a 'analysis' field also applies fresh analysis
          // (SET_ANALYSIS marks the proposal stale). This tab's own turn handles flash/badges
          // in handleChatSend.onDone; double-dispatch of the same fresh data is benign.
          const analysisChanged = Array.isArray(payload.fields) && payload.fields.includes('analysis');
          if (Array.isArray(payload.fields) && payload.fields.includes('intake_spec')) {
            setIntakeRefreshVersion((version) => version + 1);
          }
          api.teamGet(sessionId)
            .then((fresh) => {
              // Fix C: if an out-of-band build made the roster go empty→non-empty WHILE on
              // recruit, advance to 'propose' via TEAM_BUILT (lands agents + bumps phase).
              // The empty→non-empty + phase==='recruit' guard lets a cross-tab edit of an
              // ALREADY-built team fall through to a plain RELOAD. Otherwise: soft-reload.
              const before = recruitAdvanceRef.current;
              const becameNonEmpty = before.agentsEmpty && (fresh.agents?.length ?? 0) > 0;
              if (becameNonEmpty && before.phase === 'recruit') {
                dispatch({ type: 'TEAM_BUILT', agents: fresh.agents, graph: fresh.graph });
              } else {
                dispatch({ type: 'RELOAD', agents: fresh.agents, graph: fresh.graph, ruleCoverage: fresh.ruleCoverage });
              }
              if (analysisChanged && fresh.analysis) dispatch({ type: 'SET_ANALYSIS', analysis: fresh.analysis });
            })
            .catch(() => { /* best-effort realtime sync */ });
          return;
        }
        // Fix C: a successful structured-intake build emits phase_complete with
        // phase='intake_confirm' (routes_intake). The old `phase !== 'trial' → return`
        // SWALLOWED it, so a build that completed via the IntakePanel (or another tab)
        // never refreshed the agents here — the canonical advance never observed it.
        // Soft-reload the team so the freshly-built agents land in state; the IntakePanel's
        // own onBuilt handles THIS tab's advance, this covers the cross-tab / dropped-resolve
        // case so the agents still surface.
        if (payload.phase === 'intake_confirm' && ev.event === 'phase_complete') {
          api.teamGet(sessionId)
            .then((fresh) => {
              if ((fresh.agents?.length ?? 0) > 0) {
                dispatch({ type: 'TEAM_BUILT', agents: fresh.agents, graph: fresh.graph });
              } else {
                dispatch({ type: 'RELOAD', agents: fresh.agents, graph: fresh.graph, ruleCoverage: fresh.ruleCoverage });
              }
            })
            .catch(() => { /* best-effort realtime sync */ });
          return;
        }
        // Async analyze (R-1): the background LLM analyze finished. `phase_complete`
        // with phase 'analysis' → hydrate the result from the store; `analysis_failed`
        // → surface friendly copy now (no wait for the deadline safety-net). The
        // Redis-backed bus makes these reach the pod holding this SSE stream even
        // when the analyze ran on a different replica.
        if (payload.phase === 'analysis' && ev.event === 'phase_complete') {
          resolveAnalysisRef.current(sessionId);
          return;
        }
        if (ev.event === 'analysis_failed') {
          const ap = payload as { code?: string; message_vi?: string; analysis_error_canonical?: unknown };
          resolveAnalysisRef.current(sessionId, {
            code: ap.code, message_vi: ap.message_vi,
            analysis_error_canonical: ap.analysis_error_canonical,
          });
          return;
        }
        if (payload.phase !== 'trial') return;
        if (ev.event === 'phase_start') {
          setTrialProgress({});
          setTrialRunningPhase(true);
        } else if (ev.event === 'progress' && payload.agent_id) {
          const agentId = payload.agent_id;
          const status = payload.status ?? 'running';
          setTrialProgress((prev) => ({ ...prev, [agentId]: status }));
        } else if (ev.event === 'phase_complete') {
          setTrialRunningPhase(false);
        }
      },
      onConnectionStateChange: setSseState,
    });
    sseCleanupRef.current = cleanup;
    return () => { cleanup(); };
    // setTrialProgress/setTrialRunningPhase are useState setters returned by
    // useTrialOrchestration: referentially STABLE for the component's lifetime, so
    // listing them (required now that they cross a hook boundary) can never
    // re-subscribe the stream. The subscription still keys on `sessionId` alone.
  }, [sessionId, setTrialProgress, setTrialRunningPhase]);

  // Async analyze deadline safety-net (R-1/R-8): if no SSE event resolved the
  // analysis within the window (dropped event, dead task on an evicted pod, Redis
  // gap), do ONE teamGet — NOT a poll loop. ~5s past the backend's 90s deadline.
  useEffect(() => {
    if (!analyzingSession) return;
    const ANALYZE_DEADLINE_MS = 95_000;
    const sid = analyzingSession;
    const t = window.setTimeout(() => { resolveAnalysis(sid); }, ANALYZE_DEADLINE_MS);
    return () => window.clearTimeout(t);
  }, [analyzingSession, resolveAnalysis]);

  const phaseIndex = PHASES.indexOf(phase);

  // R-11: auto-open the chat assistant ONCE the first time a FRESH authoring session exists
  // (a preference, not a fork). The one-shot ref guards it: after this fires, a user who
  // closes the drawer keeps it closed — we never re-open it. Skipped on a RESUMED draft
  // (wasResumedAtMountRef) — coming back to a saved draft keeps the dock collapsed (matches
  // the established "default collapsed" contract; the FAB is always available).
  useEffect(() => {
    if (chatAutoOpenedRef.current) return;
    if (!sessionId || wasResumedAtMountRef.current) return;
    if (phase !== 'recruit') return; // only at the start of a new flow
    chatAutoOpenedRef.current = true;
    setChatDockOpen(true);
  }, [sessionId, phase]);

  // R-12 (OQ-3): mirror the runtime frontier batching into the trial preview so
  // INDEPENDENT agents read as "chạy đồng thời" (concurrent), not a misleading strict
  // topo-line. Map each agent NAME → its frontier batch index (the trial rows key on
  // agent_name; agents/edges key on id). A batch with >1 member ran concurrently.
  const trialBatchByName = useMemo(() => {
    const idx = frontierBatchIndex(agents, graph.edges || []);
    const sizeByBatch = new Map<number, number>();
    for (const b of idx.values()) sizeByBatch.set(b, (sizeByBatch.get(b) ?? 0) + 1);
    const byName = new Map<string, { batch: number; concurrent: boolean }>();
    for (const a of agents) {
      const batch = idx.get(a.id);
      if (batch != null) byName.set(a.name, { batch, concurrent: (sizeByBatch.get(batch) ?? 0) > 1 });
    }
    return byName;
  }, [agents, graph.edges]);

  // P2-B: the FRONT-DOOR contract gate (POST /validate) — the SAME issue set activate
  // enforces (incl. COLUMN_NOT_IN_SAMPLE / NEEDS_SAMPLE_PREFLIGHT / GRAPH_INVALID /
  // UNDECLARED_SESSION). Fetched ONCE when entering the activate phase so its `blocking`
  // issues surface in the readiness checklist + disable the activate button — keeping the
  // checklist + button in lock-step with the gate (no "click → 422 surprise"). `null`
  // while not yet checked (the button stays enabled — the server stays authoritative).
  const [contractValidation, setContractValidation] = useState<TeamContractValidation | null>(null);
  // Idempotency guard: validate ONCE per (session, activate-entry), not every render.
  const validatedForRef = useRef<string | null>(null);
  // The front-door contract gate's BLOCKING issues. When non-empty the activate button is
  // disabled + the issues render in the checklist — so the button + checklist match the
  // activate gate (no click→422). A `null` validation (not yet run / errored) ⇒ NO block.
  const contractBlocking = useMemo<IntakeReadinessIssueDetail[]>(
    () => contractValidation?.blocking ?? [],
    [contractValidation],
  );
  const contractBlocksActivate = contractBlocking.length > 0;
  // intake-resolvable-inputs (R-5): a degraded draft with open resolvable gaps can be
  // viewed/edited but NOT activated. Reads the DraftState SoT (INV-1) via the pure gate
  // predicate — independent of the publish + contract gates; ALL three must pass.
  const unresolvedBlocksActivate = activateBlockedByUnresolved(unresolved);

  // Signature of the recruit inputs (file identity + description + name). The file
  // contents aren't read; identity (name:size:lastModified) is enough to tell a
  // genuine new upload from the same file re-submitted. Compared against the
  // baseline captured at the last successful analyze to decide no-op vs re-analyze.
  const recruitSignature = useCallback((): string => {
    const fileId = file ? `${file.name}:${file.size}:${file.lastModified}` : '';
    return `${fileId}|${description}|${name.trim()}`;
  }, [file, description, name]);

  // Phase 1: Upload & Analyze (Task 2.1 — per-step idempotency).
  // Rule: "return cached unless inputs changed."
  //  - No analysis yet  → genuine first analyze (always call).
  //  - Analysis exists + signature === baseline → NO-OP (no API, no orphaned
  //    session): just move forward to the analysis result the user already has.
  //  - Analysis exists + signature changed → GENUINE re-analyze. Downstream steps
  //    (proposal/graph/trial) are intentionally reset, so confirm first; then
  //    re-analyze IN PLACE on the same session row (send session_id) instead of
  //    minting a new session that orphans the prior work.
  const handleAnalyze = useCallback(async () => {
    // R-2 (Issue 2): file is OPTIONAL — analyze proceeds with EITHER a file OR a
    // non-empty description (team name still required). Block only when BOTH the
    // file AND the trimmed description are empty.
    if ((!file && !description.trim()) || !name.trim()) return;
    const sig = recruitSignature();

    // Already analyzed with these exact inputs → no-op (defends against the pill
    // round-trip re-enabling the button). Nothing to do; the result is on screen.
    if (sessionId && analysis && recruitBaselineRef.current === sig) {
      return;
    }

    // A genuine re-analyze on an existing session wipes downstream work — confirm.
    const isReanalyze = Boolean(sessionId && analysis);
    if (isReanalyze) {
      const ok = window.confirm(intl.formatMessage({ id: 'team_creation.nav.reanalyze_confirm' }));
      if (!ok) return;
    }

    setLoading(true);
    try {
      // Re-target the SAME session row only for a genuine confirmed re-analyze;
      // a fresh analyze creates a new session as before. The backend owner-checks
      // the session_id (a client cannot re-target an arbitrary session).
      // teams-unified-flow R-01: the entry-mode fork is gone — the unified step-1
      // always seeds the same single flow, so no mode rides the create form.
      //
      // Async analyze (R-1): this POST now returns FAST with status="analyzing".
      // The LLM analyze runs in the background (no more ~54s blocking request that
      // tripped the upstream LB timeout). We arm the wait (analyzingSession drives
      // the deadline safety-net) and KEEP loading=true; resolveAnalysis dispatches
      // ANALYZE — or surfaces a friendly error — when the SSE event (or deadline)
      // lands. The signature is promoted to the no-op baseline only on SUCCESS
      // (resolveAnalysis), so a failed analyze stays retryable with the same input.
      const res = await api.teamFromRequirement(
        file, description, name.trim(),
        isReanalyze && sessionId ? sessionId : undefined,
      );
      pendingAnalyzeSigRef.current = sig;
      // Anchor the (possibly unchanged) session in the URL so a reload re-fetches it
      // (and the SSE effect subscribes to the analysis stream).
      setSearchParams({ session: res.session_id }, { replace: true });
      // R-03 SEAM (FE2): the entry-mode-gated auto-propose arm was removed with the
      // fork. The one-shot machinery (pendingAutoProposeRef + the firing effect) stays
      // intact so FE2's chat-assistant flow can re-arm a deterministic auto-propose.
      if (res.analysis) {
        // Fast path: a quick analyze settled within the server budget.
        setPhaseError(null);
        recruitBaselineRef.current = sig;
        setChangedAnalysisFields([]);
        dispatch({ type: 'ANALYZE', sessionId: res.session_id, analysis: res.analysis });
        setIntakeStructuredEnabled(!!res.intake_structured_enabled);
        setLoading(false);
      } else {
        // Slow path: arm the wait — resolveAnalysis will clear phaseError on success.
        setPhaseError(null);
        dispatch({ type: 'SET_SESSION_ID', sessionId: res.session_id });
        setAnalyzingSession(res.session_id);
      }
    } catch (e) {
      // A synchronous fail-fast (bad file / validation / rate-limit) — surface as a
      // persistent ErrorMessage banner (user must correct input) plus a secondary toast.
      setPhaseError(e);
      toast.error(formatApiError(e, intl, 'team_creation.error.upload_failed'));
      setLoading(false);
    }
  }, [file, description, name, sessionId, analysis, recruitSignature, intl, setSearchParams]);

  // Phase 2: Propose (Task 2.2 — idempotency).
  // "Tiếp" from the analysis card calls the LLM ONLY when there is no proposal yet
  // (agents.length === 0) OR the proposal is stale (a real re-analyze / domain
  // override / chat refine since the last propose). Otherwise re-entering recruit
  // and clicking Tiếp just navigates to the cached proposal — PROPOSE hard-replaces
  // agents+graph, so re-running would silently discard directive edits in steps 2/3.
  const handlePropose = useCallback(async (opts?: { skipRestaleConfirm?: boolean }) => {
    if (!sessionId) return;
    if (agents.length > 0 && !proposeStale) {
      // Cached proposal is current — load it (no LLM, no clobber of directive edits).
      dispatch({ type: 'SET_PHASE', phase: 'propose' });
      return;
    }
    // W2 T-2.4: a STALE re-propose over an EXISTING team hard-replaces agents+graph
    // (discarding manual edits in steps 2/3) and clears the trial results. That used
    // to happen silently (F-05) — confirm first, naming what is lost. Fix A: the
    // conversational auto-propose passes skipRestaleConfirm — the re-analyze it follows
    // ALREADY asked the user to confirm losing downstream work, so a second prompt here
    // would be a redundant double-confirm. `opts` is a plain object (NOT the click event)
    // — the button's onClick wraps the call so React's event never reaches this param.
    if (agents.length > 0 && proposeStale && !opts?.skipRestaleConfirm) {
      const ok = window.confirm(intl.formatMessage({
        id: 'team_creation.propose.restale_confirm',
        defaultMessage: 'Phân tích đã thay đổi. Dựng lại đội sẽ thay toàn bộ đồng đội/sơ đồ hiện tại (mất các chỉnh sửa tay) và xoá kết quả chạy thử cũ. Tiếp tục?',
      }));
      if (!ok) return;
    }
    setLoading(true);
    setPhaseError(null);
    // W2 T-2.1: determinate 3-step checklist for the long compose await. The propose
    // SSE only brackets the call (phase_start/phase_complete), so pace the FIRST two
    // stages on a timer and let the response settle the last; reset on settle/error.
    setProposeStage(0);
    const stageTimers = [
      window.setTimeout(() => setProposeStage((s) => (s < 1 ? 1 : s)), 1200),
      window.setTimeout(() => setProposeStage((s) => (s < 2 ? 2 : s)), 4000),
    ];
    try {
      const res = await api.teamPropose(sessionId);
      setProposeStage(3);
      dispatch({ type: 'PROPOSE', agents: res.agents, graph: res.orchestration });
      setNewTypesNeeded(normalizeNewTypes(res.new_types_needed));
    } catch (e) {
      setPhaseError(e);
      toast.error(formatApiError(e, intl, 'team_creation.error.propose_failed'));
    } finally {
      stageTimers.forEach((t) => window.clearTimeout(t));
      setProposeStage(-1);
      setLoading(false);
    }
  }, [sessionId, agents.length, proposeStale, intl]);

  // Fix A: keep proposeRef pointed at the LATEST handlePropose so handleAnalyze (declared
  // earlier) can invoke it without a forward reference, and FIRE the one-shot conversational
  // auto-propose once the freshly-analyzed session has landed in state. Gated on:
  //   • a pending arm whose session id MATCHES the current sessionId (the analyze settled),
  //   • analysis present (handlePropose needs it),
  //   • no proposal yet OR the proposal is stale (don't clobber an existing team — e.g. a
  //     resume where agents already exist; handlePropose itself also no-ops a fresh one).
  // The ref is cleared BEFORE the await so a re-render mid-propose can't double-fire.
  // Assigned in an effect (NOT during render) to stay side-effect-free under concurrent
  // rendering; it runs before the firing effect below on every commit that changes it.
  useEffect(() => { proposeRef.current = handlePropose; }, [handlePropose]);
  useEffect(() => {
    const pending = pendingAutoProposeRef.current;
    if (!pending || pending !== sessionId || !analysis) return;
    if (agents.length > 0 && !proposeStale) { pendingAutoProposeRef.current = null; return; }
    pendingAutoProposeRef.current = null;
    void proposeRef.current?.({ skipRestaleConfirm: true });
  }, [sessionId, analysis, agents.length, proposeStale]);

  // Wave 3: after a chat decompose replaces an agent with N per-entity agents,
  // reload the team (proposal + graph) from the server WITHOUT re-proposing.
  // Fix C: RETURNS the freshly-fetched agents (or undefined on failure) so a caller —
  // the intake build's onBuilt — can GUARD its phase advance on agents.length > 0 (never
  // advance to a propose view with zero agents). Existing void callers ignore the return.
  const reloadTeam = useCallback(async (opts?: { asBuild?: boolean }): Promise<AgentData[] | undefined> => {
    if (!sessionId) return undefined;
    try {
      const d = await api.teamGet(sessionId);
      // RELOAD merges agents (the reducer preserves a known recording_id — F-31)
      // and refreshes the graph, without clobbering an in-flight teach binding.
      const freshGraph = d.graph?.nodes ? d.graph : undefined;
      if (opts?.asBuild && (d.agents?.length ?? 0) > 0) {
        dispatch({ type: 'TEAM_BUILT', agents: d.agents, graph: freshGraph, navigation: 'explicit' });
      } else {
        dispatch({ type: 'RELOAD', agents: d.agents, graph: freshGraph, ruleCoverage: d.ruleCoverage });
      }
      // spec intake-column-provenance-picker R-1/R-2 (TD-0028): the same teamGet payload
      // carries per-agent input-column provenance. The initial-mount/resume path hydrates
      // it; reloadTeam (in-session reuse / spec-save re-hydrate) must too, else the picker
      // provenance dropdown (ReportPicker/DerivePicker column labels) falls back to this
      // agent's own columns until an F5. Best-effort: absent → leave the map unchanged.
      if (d.agentInputColumns) setAgentInputColumnsMap(d.agentInputColumns);
      // selectedAgent is a LOCAL snapshot taken at click time — the open profile
      // panel renders off it, so RELOAD alone (which only touches the reducer's
      // `agents`) left the panel STALE: switching a fetch op's source via the
      // dropdown persisted but the detail/teach button never reacted (the "blind
      // fix" bug). Re-point selectedAgent at the freshly reloaded agent (matched by
      // id) so the panel re-renders with the new spec/source.
      setSelectedAgent((prev) => (prev ? (d.agents?.find((a) => a.id === prev.id) ?? prev) : prev));
      return d.agents;
    } catch (e) {
      toast.error(formatApiError(e, intl, 'team_creation.error.resume_failed'));
      return undefined;
    }
  }, [sessionId, intl]);

  // Reuse: replace one proposed agent-slot with a previously-built agent (spec
  // teams-new-agent-reuse). Goes through the SAME persist→reload path as an inline
  // spec edit — updateAgentSpec replaces the slot's operations (keeping its agent_id /
  // graph node id + invalidating the persisted trial verdict server-side), then
  // reloadTeam re-hydrates DraftState (the ONE writer). No bespoke reducer action: the
  // recording travels in the spec's fetch op params and resolves by recording_id at
  // replay, so a same-tenant reuse needs no recording clone.
  const [reuseApplyingId, setReuseApplyingId] = useState<string | null>(null);
  const handleReuseAgent = useCallback(async (agentId: string, candidate: ReusableAgent) => {
    if (!sessionId) return;
    setReuseApplyingId(agentId);
    try {
      await api.updateAgentSpec(sessionId, agentId, candidate.agent_spec);
      await reloadTeam();
      toast.success(intl.formatMessage(
        { id: 'team_creation.reuse.applied', defaultMessage: 'Đã thay bằng “{name}”.' },
        { name: candidate.display_name }));
    } catch (e) {
      toast.error(formatApiError(e, intl, 'team_creation.reuse.apply_failed'));
    } finally {
      setReuseApplyingId(null);
    }
  }, [sessionId, reloadTeam, intl]);

  // Phase 5: Activate
  // R-02/T-03: Client-side validation runs BEFORE the API call so users
  // see inline errors instead of raw server JSON.
  const [activateFieldErrors, setActivateFieldErrors] = useState<Record<string, string>>({});
  const handleActivate = useCallback(async () => {
    if (!sessionId) return;
    // Client-side validation. R-4 (Issue 4): a schedule is required ONLY in 'auto'
    // mode — manual workflows run on demand and carry no cron.
    const errs: Record<string, string> = {};
    if (!name.trim()) errs.workflow_name = 'required';
    if (scheduleMode === 'auto' && !schedule.trim()) errs.schedule = 'required';
    if (Object.keys(errs).length > 0) {
      setActivateFieldErrors(errs);
      // Focus first invalid field
      const firstErrField = document.getElementById(`tc-${Object.keys(errs)[0]}`);
      firstErrField?.focus();
      firstErrField?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }
    setActivateFieldErrors({});
    setLoading(true);
    setPhaseError(null);
    try {
      const res = await api.teamActivate(sessionId, {
        workflow_name: name.trim(),
        schedule_mode: scheduleMode,
        schedule: scheduleMode === 'auto' ? (schedule || undefined) : undefined,
        department_scope: departments ? departments.split(',').map((s) => s.trim()) : undefined,
        notify_on: notifyOn.length > 0 ? notifyOn : undefined,
        supervisor: supervisor || undefined,
      });
      dispatch({ type: 'SET_ACTIVATION', activation: { workflow_id: res.workflow_id, next_run: res.next_run ?? undefined, schedule_mode: res.schedule_mode ?? scheduleMode } });
      // Activation IS the funnel's value moment — record the 'complete' of the
      // activate phase (the unmount 'drop' is suppressed once an activation exists),
      // so time-to-value covers the WHOLE funnel. Tagged with the latched step-1 input
      // type (R-13); falls back to 'text' if no phase-transition has reported yet.
      sendTelemetry(sessionId, 'activate', 'complete', telemetryInputTypeRef.current ?? 'text');
      // The newly-activated workflow is now a tenant-scoped row in the backend.
      // Invalidate the cached workflows list (global staleTime=30s) so /templates
      // refreshes and shows it instead of a stale list missing the new workflow.
      queryClient.invalidateQueries({ queryKey: ['workflows'] });
    } catch (e) {
      setPhaseError(e);
      const presentation = presentApiError(e, intl);
      // Map canonical errors[] to inline field errors. Also check top-level
      // location.field for single-field codes like INVALID_SCHEDULE which carry
      // the field in location rather than a ValidationIssue errors[] array.
      if (presentation.fieldErrors.length > 0) {
        setActivateFieldErrors(Object.fromEntries(
          presentation.fieldErrors.map(({ field, message }) => {
            // Normalize pointer-style field names like "/schedule" → "schedule"
            const key = field.startsWith('/') ? field.slice(1) : field;
            return [key, message];
          }),
        ));
      } else if (e instanceof ApiError && e.location?.field) {
        // Single-field error (e.g. INVALID_SCHEDULE): map top-level location.field
        setActivateFieldErrors({ [e.location.field]: presentation.description });
      }
      toast.error(formatApiError(e, intl, 'team_creation.error.activation_failed'));
      // P2-B defense-in-depth: a 422 from the activate gate means the checklist was stale
      // (e.g. a binding changed under us). Re-run /validate so the blocking issues surface
      // + the button locks — the click→422 never repeats silently.
      try { setContractValidation(await api.teamValidate(sessionId)); } catch { /* advisory */ }
    } finally {
      setLoading(false);
    }
  }, [sessionId, name, schedule, scheduleMode, departments, notifyOn, supervisor, intl, queryClient, sendTelemetry]);

  // P2-B: run the front-door contract gate (POST /validate) for the current team — the
  // SAME issue set activate enforces. Best-effort (read-only): a transport error leaves
  // `contractValidation` null so the button stays enabled (server stays authoritative).
  const runContractValidate = useCallback(async () => {
    if (!sessionId) return;
    try {
      setContractValidation(await api.teamValidate(sessionId));
    } catch {
      // Validation is advisory at the UI; the activate gate is still enforced server-side.
      setContractValidation(null);
    }
  }, [sessionId]);

  // Fetch the contract gate ONCE on entering the activate phase (idempotent via the ref —
  // not every render). A successful activation has its own success card, so we only check
  // while the form is shown. Re-runs if the session changes under the same phase.
  //
  // P2-B (stale-revalidate): the ref is RESET whenever the activate form is not shown
  // (phase ≠ activate, or an activation already exists). Without this, a user who enters
  // activate (gets a blocking issue), navigates BACK to fix the chain, then RETURNS to
  // activate would keep the STALE blocking issue + a disabled button (a soft-lock — they
  // cannot click activate to trigger the on-422 re-validate because the button is
  // disabled). Resetting on exit makes "validate once per activate-ENTRY" literally true:
  // each fresh entry re-validates against the current graph, so the checklist + button
  // never lag a back-nav edit. Still no per-render spam (the key guard holds within one
  // activate session) and no loop (the reset branch never calls validate).
  useEffect(() => {
    if (phase !== 'activate' || activationResult || !sessionId) {
      validatedForRef.current = null;
      return;
    }
    const key = `${sessionId}:activate`;
    if (validatedForRef.current === key) return;
    validatedForRef.current = key;
    void runContractValidate();
  }, [phase, activationResult, sessionId, runContractValidate]);

  const handleGraphUpdate = useCallback((newGraph: { nodes: unknown[]; edges: unknown[]; parallel_groups?: string[][] }) => {
    // Normalise the directive panel / editor's loosely-typed graph once, then let
    // the reducer own the agents-sync merge (preserving recording_id — F-31 class).
    // CARRY position + type: the interactive editor persists node positions in
    // current_graph.nodes[].position; dropping them here would snap a dragged node
    // back on the next render. parallel_groups is re-derived server-side after each
    // op-set, so carry the server's value (don't recompute on the client).
    const rawNodes = (newGraph.nodes || []) as Array<{ id: string; type?: string; position?: { x: number; y: number }; parallel_group?: string; data?: { label?: string; title?: string; stepType?: string; config?: Record<string, unknown>; mission?: string; needs_spec?: boolean } }>;
    const rawEdges = (newGraph.edges || []) as Array<{ source: string; target: string }>;
    const graph: GraphData = {
      nodes: rawNodes.map((n) => ({
        id: n.id,
        label: n.data?.label || n.data?.title || n.id,
        type: n.data?.stepType || n.type,
        position: n.position,
        needs_spec: n.data?.needs_spec,
        parallel_group: n.parallel_group,
      })),
      edges: rawEdges.map((e) => ({ source: e.source, target: e.target })),
      parallel_groups: newGraph.parallel_groups,
    };
    const syncNodes: GraphSyncNode[] = rawNodes.map((n) => ({
      id: n.id, name: n.data?.label || n.data?.title, archetype: n.data?.stepType || n.type,
      mission: n.data?.mission, config: n.data?.config,
    }));
    dispatch({ type: 'GRAPH_UPDATE', graph, nodes: syncNodes });
    // selectedAgent is local UI state — reflect the synced node (or close if removed).
    setSelectedAgent((prev) => {
      if (!prev) return prev;
      const n = syncNodes.find((s) => s.id === prev.id);
      if (!n) return null;
      const rid = prev.config_draft?.recording_id;
      const config_draft = n.config ? (rid ? { ...n.config, recording_id: rid } : n.config) : prev.config_draft;
      return { ...prev, name: n.name || prev.name, archetype: n.archetype || prev.archetype, mission: n.mission || prev.mission, config_draft };
    });
  }, []);

  // Interactive orchestration editor: apply a batch of deterministic graph ops
  // (drag/connect/delete/add-node), then round-trip the server-authoritative
  // current_graph through the reducer (carrying position + type). Throws on a 422
  // GRAPH_INVALID so the diagram reverts local state + surfaces the error inline.
  const handleGraphOps = useCallback(async (ops: GraphOperation[]) => {
    if (!sessionId) return;
    const res = await api.teamGraphOperations(sessionId, ops);
    handleGraphUpdate(res.current_graph);
  }, [sessionId, handleGraphUpdate]);

  // R-08/R-09: apply a parallel/sequential run-mode change (writes EDGES). On a 422
  // GRAPH_INVALID (the R-09 barrier-ancestor coherence assertion refusing to make a
  // gate-guarded step parallel) surface a FRIENDLY reason instead of a raw 500/error —
  // the diagram's own state is untouched (the server graph is unchanged on refusal).
  const [runModeError, setRunModeError] = useState<string[] | null>(null);
  const handleRunModeApply = useCallback(
    async (_mode: 'sequential' | 'parallel', ops: GraphOperation[]) => {
      if (!sessionId || ops.length === 0) return;
      setRunModeError(null);
      try {
        await handleGraphOps(ops);
      } catch (e) {
        if (e instanceof ApiError && e.status === 422) {
          const gi = extractGraphInvalid(e.body);
          // Always set a non-null array so the GateNotice-style banner renders with a
          // friendly reason even when the backend returned no per-edge detail.
          setRunModeError(gi?.validation_errors ?? []);
          return;
        }
        toast.error(formatApiError(e, intl, 'team_creation.orchestrate.run_mode.apply_failed'));
      }
    },
    [sessionId, handleGraphOps, intl],
  );

  const handleNodeClick = useCallback((agentId: string) => {
    const agent = agents.find((a) => a.id === agentId);
    if (agent) {
      setSelectedAgent(agent);
      setProfileOpen(true);
    }
  }, [agents]);

  // `goBack` is a plain (non-memoized) arrow recreated every render, so it always
  // reads the live phaseIndex — no stale-closure risk (unlike the old goNextGated).
  const goBack = () => {
    if (phaseIndex > 0) {
      setPhaseError(null);
      dispatch({ type: 'SET_PHASE', phase: PHASES[phaseIndex - 1] });
    }
  };

  // Proceed gate: a fetch agent whose SOURCE is browser-recording MUST be taught
  // before the wizard advances (it has no executable data otherwise). upload/api/
  // live fetch agents — and every non-fetch agent — never block. Replaces the old
  // "nothing change, không đi tiếp được" dead end (the source-aware needsTeaching).
  const untaughtRecordingAgents = useMemo(() => agents.filter(needsTeaching), [agents]);
  // W2 T-2.5 (AC-5.5): don't just BLOCK — hand the user straight to the teaching
  // flow for the first untaught agent (the toast used to dead-end with no path).
  // Shared by the Tiếp gate AND the forward pill jump (AC-5.4: "vẫn qua gate dạy").
  const notifyNeedsTeaching = useCallback(() => {
    const first = untaughtRecordingAgents[0];
    toast.error(intl.formatMessage(
      { id: 'team_creation.proceed.needs_teaching', defaultMessage: '{n} tác nhân nguồn “ghi trình duyệt” cần được dạy trước khi tiếp.' },
      { n: untaughtRecordingAgents.length },
    ), {
      action: {
        label: intl.formatMessage({ id: 'team_creation.proceed.teach_now', defaultMessage: 'Dạy ngay' }),
        onClick: () => {
          const ctx = sessionId ? `?from=teams&session=${encodeURIComponent(sessionId)}` : '';
          navigate(`/builder/agents/${first.id}/recording-studio${ctx}`);
        },
      },
    });
  }, [untaughtRecordingAgents, intl, sessionId, navigate]);
  const goNextGated = useCallback(() => {
    if (untaughtRecordingAgents.length > 0) {
      notifyNeedsTeaching();
      return;
    }
    if (phaseIndex < PHASES.length - 1 && blockReportTarget(PHASES[phaseIndex + 1])) return;
    if (phaseIndex < PHASES.length - 1) {
      setPhaseError(null);
      dispatch({ type: 'SET_PHASE', phase: PHASES[phaseIndex + 1] });
    }
  }, [untaughtRecordingAgents, notifyNeedsTeaching, phaseIndex, blockReportTarget]);

  // One streaming chat turn (R-01). The reply renders token-by-token; a grounded
  // tool call surfaces as a faint status line; an analysis/draft change refetches
  // the authoritative state (backend is SoT) and marks the proposal stale. Errors
  // land in the thread (no torn stream). chatPending single-flights the turn.
  const handleChatSend = useCallback((text: string) => {
    const userText = text.trim();
    if (!sessionId || chatPending || !userText) return;
    setChatMessages((prev) => [...prev, { role: 'user', text: userText }]);
    setChatSuggestions([]);
    setChatToolNote('');
    // W2.5: this turn answers any open interview question — clear it so the chips
    // don't linger over the AI's next reply (the user's answer is THIS message).
    setAskUser(null);
    setChatPending(true);
    let acc = '';
    let started = false;     // first delta has appended the streaming assistant bubble
    let draftDirty = false;  // a draft_updated arrived → refetch authoritative draft
    let changedFields: string[] = [];  // the draft_updated `fields` → T-2.3 diff badges
    // Append the assistant bubble on the first token, then update it in place.
    const writeAssistant = (patch: ChatThreadMessage) => {
      setChatMessages((prev) => {
        const next = prev.slice();
        if (started && next.length && next[next.length - 1].role === 'assistant') {
          next[next.length - 1] = patch;
        } else {
          next.push(patch);
        }
        return next;
      });
      started = true;
    };
    api.teamChatStream(sessionId, userText, {
      onDelta: (t) => { acc += t; writeAssistant({ role: 'assistant', text: acc, streaming: true }); },
      onToolCall: (_name, summaryVi) => { if (summaryVi) setChatToolNote(summaryVi); },
      onDraftUpdated: (fields) => {
        draftDirty = true;
        if (fields?.length) changedFields = [...new Set([...changedFields, ...fields])];
      },
      // W2.5 T-2.5.1: the interview asked a question and ended the turn. Render partial text
      // as a bubble, then surface the question + chips; the reply is the NEXT /chat message.
      onAskUser: (q) => {
        if (acc.trim()) writeAssistant({ role: 'assistant', text: acc });
        setChatPending(false);
        setChatToolNote('');
        setAskUser({ question: q.question, options: q.options, turn_id: q.turn_id });
      },
      onDone: (d) => {
        writeAssistant({ role: 'assistant', text: d.reply || acc, mock: d.mock });
        setChatPending(false);
        setChatToolNote('');
        setChatSuggestions([...(d.clarifying_questions || []), ...(d.suggested_replies || [])].slice(0, 6));
        setUndoTurnId(d.analysis_changed ? d.turn_id : null);
        if (changedFields.includes('intake_spec')) {
          setIntakeRefreshVersion((version) => version + 1);
        }
        if (d.analysis_changed || draftDirty) {
          // Reflect the chat's edit on the wizard immediately (F-RT); this refetch updates
          // THIS tab's analysis card + marks the proposal stale (SSE nudges other tabs).
          api.teamGet(sessionId)
            .then((fresh) => {
              if (d.analysis_changed && fresh.analysis) dispatch({ type: 'SET_ANALYSIS', analysis: fresh.analysis });
              dispatch({ type: 'RELOAD', agents: fresh.agents, graph: fresh.graph, ruleCoverage: fresh.ruleCoverage });
              if (d.analysis_changed) {
                // W2 T-2.3: flash the card + mark changed sub-sections so the user SEES "AI
                // vừa sửa gì" (badge/footer); fall back to a generic 'analysis' marker.
                setAnalysisFlash(true);
                setChangedAnalysisFields(changedFields.length ? changedFields : ['analysis']);
                window.setTimeout(() => setAnalysisFlash(false), 1500);
              }
            })
            .catch(() => { /* best-effort — backend already persisted the change */ });
        }
      },
      onError: (msgVi) => {
        writeAssistant({ role: 'assistant', text: msgVi, error: true });
        setChatPending(false);
        setChatToolNote('');
      },
    });
  }, [sessionId, chatPending]);

  // One-tap undo of the last analysis-changing chat turn (restores the backend turn snapshot).
  const handleChatUndo = useCallback(async () => {
    if (!sessionId || !undoTurnId) return;
    try {
      const { analysis: restored } = await api.teamChatUndo(sessionId, undoTurnId);
      dispatch({ type: 'SET_ANALYSIS', analysis: restored });
      setUndoTurnId(null);
      // The change is reverted → drop the "Mới/Đã sửa" markers it raised (T-2.3).
      setChangedAnalysisFields([]);
      toast.success(intl.formatMessage({ id: 'team_creation.chat.undo_done', defaultMessage: 'Đã hoàn tác thay đổi.' }));
    } catch (e) {
      toast.error(formatApiError(e, intl));
    }
  }, [sessionId, undoTurnId, intl]);

  const fileInputRef = useRef<HTMLInputElement>(null);
  // W2 T-2.3: analysis card element so the "✎ Đã cập nhật …" footer can scroll to the change.
  const analysisCardRef = useRef<HTMLDivElement>(null);
  const scrollToChangedAnalysis = useCallback(() => {
    analysisCardRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    // Re-flash on click so the eye lands on the highlighted card.
    setAnalysisFlash(true);
    window.setTimeout(() => setAnalysisFlash(false), 1500);
  }, []);

  // R-10/T-13: File validation — accept whitelist + 10MB cap (consts at module scope).
  const handleFileChosen = useCallback((f: File | null) => {
    if (!f) { setFile(null); return; }
    const lower = f.name.toLowerCase();
    if (!ACCEPTED_EXTS.some((ext) => lower.endsWith(ext))) {
      toast.error(intl.formatMessage({ id: 'team_creation.upload.error.invalid_type' }, { types: ACCEPTED_EXTS.join(', ') }));
      return;
    }
    if (f.size > MAX_FILE_BYTES) {
      toast.error(intl.formatMessage({ id: 'team_creation.upload.error.too_large' }, { maxMB: 10 }));
      return;
    }
    setFile(f);
  }, [intl]);
  const handleFileRemove = useCallback(() => {
    setFile(null);
    if (fileInputRef.current) fileInputRef.current.value = '';
    fileInputRef.current?.focus();
  }, []);

  // T-25: subtle "Đã lưu" indicator triggered on every save.
  const [savedFlash, setSavedFlash] = useState(false);
  useEffect(() => {
    if (!sessionId) return;
    setSavedFlash(true);
    const t = setTimeout(() => setSavedFlash(false), 1500);
    return () => clearTimeout(t);
    // Flash on each save (any state change tracked by the save effect above).
  }, [sessionId, phase, analysis, agents, graph, trialResults, activationResult, schedule, departments, notifyOn, supervisor]);

  // T-23: copy workflow_id to clipboard.
  const [copyFlash, setCopyFlash] = useState(false);
  const handleCopyWorkflowId = useCallback(async () => {
    if (!activationResult?.workflow_id) return;
    try {
      await navigator.clipboard.writeText(activationResult.workflow_id);
      setCopyFlash(true);
      setTimeout(() => setCopyFlash(false), 2000);
    } catch {
      toast.error(intl.formatMessage({ id: 'team_creation.activate.copy_failed' }));
    }
  }, [activationResult, intl]);

  // R-3/R-4 (Issue 3+4): save an edited schedule from the post-activate success
  // card. The natural-language `schedule` string is sent verbatim — the BACKEND
  // parses it to a cron (the client never computes cron). On success we reflect the
  // new mode + next_run in the activation result, toast, and close the editor.
  const handleSaveSchedule = useCallback(async (
    mode: ScheduleMode,
    nlSchedule: string,
    defaultInputs?: Record<string, unknown>,
  ) => {
    if (!activationResult?.workflow_id) return;
    try {
      const res = await api.teamUpdateWorkflowSchedule(activationResult.workflow_id, {
        schedule_mode: mode,
        schedule: mode === 'auto' ? nlSchedule : undefined,
        default_inputs: mode === 'auto' ? defaultInputs : undefined,
      });
      setScheduleMode(mode);
      if (mode === 'auto') setSchedule(nlSchedule);
      dispatch({
        type: 'SET_ACTIVATION',
        activation: {
          workflow_id: activationResult.workflow_id,
          next_run: res.next_run ?? (mode === 'manual' ? undefined : activationResult.next_run),
          schedule_mode: res.schedule_mode ?? mode,
        },
      });
      void queryClient.invalidateQueries({ queryKey: ['schedule', activationResult.workflow_id] });
      void queryClient.invalidateQueries({ queryKey: ['workflow', activationResult.workflow_id] });
      void queryClient.invalidateQueries({ queryKey: ['workflows'] });
      setEditingSchedule(false);
      toast.success(intl.formatMessage({ id: 'team_creation.activate.schedule_updated' }));
    } catch (e) {
      // Surface schedule errors through the shared phaseError banner so the user
      // sees what/where/fix (trace ID for INVALID_SCHEDULE) rather than a toast alone.
      setPhaseError(e);
      toast.error(formatApiError(e, intl, 'team_creation.error.schedule_update_failed'));
    }
  }, [activationResult, intl, queryClient]);

  // T-22: Activate confirm modal.
  const [activateConfirmOpen, setActivateConfirmOpen] = useState(false);
  // Senior review [P1]: remember what was focused before the modal opened so we can
  // restore focus when the modal closes (a11y requirement for alertdialog).
  const activateTriggerRef = useRef<HTMLElement | null>(null);
  const activateConfirmYesRef = useRef<HTMLButtonElement | null>(null);
  const requestActivate = useCallback(() => {
    if (!sessionId) return;
    // R-13 publish gate (defense-in-depth): never open the confirm modal when the
    // gate is closed. The button is also disabled, but guard here so a programmatic
    // click / stale render can't slip a publish past an un-real (or simulated) trial.
    if (!publishGate.canPublish) {
      // Build a canonical-shaped error so the phaseError banner shows what/where/fix
      // instead of just a toast.
      const gateDetail = intl.formatMessage({ id: `team_creation.publish_gate.${publishGate.reason}` });
      const gateBody = JSON.stringify({
        type: '/problems/workflow-contract-invalid',
        title: intl.formatMessage({ id: 'errors.title.workflow_contract' }),
        status: 409,
        detail: gateDetail,
        instance: '/problem-instances/publish-gate',
        code: 'WORKFLOW_CONTRACT_INVALID',
        category: 'workflow_contract',
        retryable: false,
        trace_id: 'publish-gate',
        location: { scope: 'team_creation', phase: 'activate' },
        context: {
          phase_label: intl.formatMessage({ id: 'team_creation.phase.activate' }),
          step_name: intl.formatMessage({ id: 'team_creation.phase.activate' }),
          step_task: gateDetail,
        },
        resolution: { detail: intl.formatMessage({
          id: 'team_creation.publish_gate.resolution',
          defaultMessage: 'Chạy thử thật (Mode B) và đạt kết quả xanh trước khi kích hoạt.',
        }) },
      });
      setPhaseError(new ApiError(409, 'Publish Gate', gateBody));
      toast.error(gateDetail);
      return;
    }
    // intake-resolvable-inputs (R-5, defense-in-depth): never open the confirm modal while
    // a degraded draft still has open resolvable gaps (the button is also disabled).
    if (activateBlockedByUnresolved(unresolved)) {
      toast.error(intl.formatMessage(
        { id: 'team_creation.activate.unresolved_blocked', defaultMessage: 'Còn {count} mục cần xác nhận ở Cổng vào (bảng ‘Cần bạn xác nhận’) trước khi kích hoạt.' },
        { count: unresolved.length },
      ));
      return;
    }
    // Run client-side validation FIRST so the confirm modal never opens with bad input.
    // R-4: schedule required only in 'auto' mode (manual runs on demand).
    const errs: Record<string, string> = {};
    if (!name.trim()) errs.workflow_name = 'required';
    if (scheduleMode === 'auto' && !schedule.trim()) errs.schedule = 'required';
    if (Object.keys(errs).length > 0) {
      setActivateFieldErrors(errs);
      document.getElementById(`tc-${Object.keys(errs)[0]}`)?.focus();
      document.getElementById(`tc-${Object.keys(errs)[0]}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }
    setActivateFieldErrors({});
    // Capture the element that triggered the modal (the activate-submit button) so
    // focus can return there on close — required for keyboard users.
    activateTriggerRef.current = (document.activeElement as HTMLElement | null) ?? null;
    setActivateConfirmOpen(true);
  }, [sessionId, name, schedule, scheduleMode, publishGate, intl, unresolved]);

  // Senior review [P1]: ESC closes the activate confirm modal + autofocus the
  // primary action button on open. Without these the alertdialog fails a11y.
  useEffect(() => {
    if (!activateConfirmOpen) return;
    // Autofocus the primary CTA on next paint so screen readers announce the dialog.
    const focusTimer = requestAnimationFrame(() => {
      activateConfirmYesRef.current?.focus();
    });
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        setActivateConfirmOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => {
      cancelAnimationFrame(focusTimer);
      window.removeEventListener('keydown', onKey);
    };
  }, [activateConfirmOpen]);

  // Restore focus to the trigger after the modal closes.
  useEffect(() => {
    if (activateConfirmOpen) return;
    if (!activateTriggerRef.current) return;
    const t = activateTriggerRef.current;
    // Defer to next frame to avoid racing the modal unmount.
    const handle = requestAnimationFrame(() => {
      t.focus();
    });
    return () => cancelAnimationFrame(handle);
  }, [activateConfirmOpen]);

  // T-12 / Task 2.3: Phase pills navigation guard. We only warn when leaving the
  // activate phase (where the Phase-5 form draft lives) AND the live form TRULY
  // differs from the last-persisted snapshot. The prior "any field non-empty"
  // check fired spuriously even though every field is already debounce-persisted
  // server-side — so a backward pill on an already-saved form prompted needlessly.
  // Now it is a value-diff against persistedFormDraftRef (updated on HYDRATE + each
  // successful save), so the confirm fires only on genuinely unsaved live edits.
  const hasUnsavedDraft = useCallback((): boolean => {
    if (phase !== 'activate') return false;
    return formDraftSignature() !== persistedFormDraftRef.current;
  }, [phase, formDraftSignature]);
  const furthestIndex = PHASES.indexOf(furthestPhase);
  const handlePillClick = useCallback((targetPhase: Phase, targetIdx: number) => {
    // W2 T-2.5: free navigation across VISITED phases — forward up to the
    // furthest reached (not just back). A phase never reached stays locked.
    if (targetIdx > furthestIndex) return;
    // AC-5.4: a forward jump STILL passes the teach gate — moving beyond the
    // propose step with untaught browser-recording agents is blocked exactly
    // like Tiếp (same toast + "Dạy ngay" CTA). Jumping INTO propose stays open:
    // that's where teaching happens.
    if (targetIdx > phaseIndex && targetIdx > PHASES.indexOf('propose') && untaughtRecordingAgents.length > 0) {
      notifyNeedsTeaching();
      return;
    }
    if (blockReportTarget(targetPhase)) return;
    if (targetIdx < phaseIndex && hasUnsavedDraft()) {
      const ok = window.confirm(intl.formatMessage({ id: 'team_creation.nav.unsaved_confirm' }));
      if (!ok) return;
    }
    setPhaseError(null);
    dispatch({ type: 'SET_PHASE', phase: targetPhase });
  }, [phaseIndex, furthestIndex, hasUnsavedDraft, intl, untaughtRecordingAgents, notifyNeedsTeaching, blockReportTarget]);

  // teams-unified-flow R-01: the binary entry-mode door was dropped — /teams/new opens
  // directly on the single unified step-1 screen (quick-start intro + the recruit form
  // that takes a description AND an optional upload). There is no selector to gate, so
  // the body renders unconditionally below.

  return (
    <ReportFormatProvider formats={reportFormats}>
    <motion.div className="mx-auto max-w-5xl p-4 sm:p-6 lg:p-8 space-y-4 sm:space-y-6" variants={stagger()} initial="hidden" animate="visible">
      {/* Phase indicator */}
      <motion.header variants={fadeInUp}>
        <PageHeader title={intl.formatMessage({ id: 'team_creation.title' })} />
        {sseState !== 'connected' && sessionId && (
          <p
            data-testid="sse-connection-indicator"
            role="status"
            aria-live="polite"
            className={`mt-1 text-xs ${sseState === 'offline' ? 'text-status-err-text' : 'text-status-warn-text'}`}
          >
            <FormattedMessage id={`team_creation.sse.${sseState}`} />
          </p>
        )}
        {/* teams-unified-flow R-02 (INV-1): ONE clickable step-tab nav for EVERY state
            — the old `isConversational ? <ol read-only> : <nav>` fork is gone (the
            chat is a standing assistant, not a mode). Clicking a VISITED step (≤
            furthestIndex) navigates; gating (visited-lock, AC-5.4 teach-gate, unsaved
            back-confirm) lives verbatim in handlePillClick. Per-button data-state +
            data-testid lets E2E read the tab state without a mode-specific selector. */}
        <div className="mt-3">
          {/* T-3.3: a "Bước x/5" caption so the user always knows where they are. */}
          <p data-testid="stepper-progress-caption" className="mb-1.5 text-[11px] font-medium text-muted-foreground">
            <FormattedMessage
              id="team_creation.nav.step_of"
              defaultMessage="Bước {current}/{total}"
              values={{ current: phaseIndex + 1, total: PHASES.length }}
            />
          </p>
          <nav
            data-testid="phase-nav"
            aria-label={intl.formatMessage({ id: 'team_creation.nav.progress_label', defaultMessage: 'Tiến độ tạo đội' })}
            className="flex flex-wrap items-center gap-1"
          >
            {PHASES.map((p, i) => {
              const done = i < phaseIndex;            // a completed, behind-us step
              const current = i === phaseIndex;
              const visited = i <= furthestIndex;     // reachable (forward or back)
              const state = current ? 'current' : done ? 'done' : visited ? 'visited' : 'locked';
              return (
                <div key={p} className="flex items-center">
                  <Button
                    type="button"
                    data-testid={`phase-progress-${p}`}
                    data-state={state}
                    variant={current ? 'default' : done ? 'secondary' : visited ? 'outline' : 'ghost'}
                    size="sm"
                    aria-current={current ? 'step' : undefined}
                    title={!visited ? intl.formatMessage({ id: 'team_creation.nav.locked_hint', defaultMessage: 'Hoàn thành các bước trước để mở' }) : undefined}
                    onClick={() => handlePillClick(p, i)}
                    disabled={!visited}
                    className={!visited ? 'opacity-50' : undefined}
                  >
                    {/* T-3.3: check = done; dot = current; faded number for the rest. */}
                    {done ? (
                      <CheckIcon className="h-3 w-3 mr-1 text-status-ok-text" aria-hidden />
                    ) : current ? (
                      <span className="mr-1 text-[10px] leading-none" aria-hidden>●</span>
                    ) : null}
                    {i + 1}. {intl.formatMessage({ id: `team_creation.phase.${p}` })}
                  </Button>
                  {/* connector between steps (not after the last one) */}
                  {i < PHASES.length - 1 && (
                    <span
                      aria-hidden
                      className={`mx-0.5 h-px w-3 ${i < phaseIndex ? 'bg-status-ok-text' : 'bg-line'}`}
                    />
                  )}
                </div>
              );
            })}
            {/* T-25: auto-save flash indicator */}
            {savedFlash && sessionId && (
              <span data-testid="autosave-indicator" className="ml-auto text-[11px] text-muted-foreground inline-flex items-center gap-1 animate-in fade-in" aria-live="polite">
                <CheckIcon className="h-3 w-3 text-status-ok-text" />
                <FormattedMessage id="team_creation.autosave.saved" />
              </span>
            )}
          </nav>
        </div>
      </motion.header>

      {/* teams-unified-flow R-01: the body renders unconditionally — no entry-mode
          selector gates it anymore. The chat is no longer an in-flow column — it lives
          in a fixed corner drawer (rendered below) that never affects the work area's
          width (R-12 removed the old flex right-rail that overflowed). */}
      <div className="flex flex-col gap-4" data-testid="team-creation-body">
        {/* R-12: the work area is now FULL WIDTH at every breakpoint. The chat is no
            longer a flex sibling that competes for width (the old right-rail
            <aside> made <main> + chat exceed the viewport once the wide
            IntakePanel/OpChainEditor landed → horizontal overflow). It now lives in
            a bounded, fixed-position drawer (rendered below, outside this flow) that
            overlays the corner and never affects <main>'s width. `min-w-0` keeps a
            wide child (tables/diagrams) from forcing the column past 100%. */}
        {/* Main content */}
        <main className="flex-1 min-w-0 space-y-4" aria-live="polite">
          {phaseError !== null && (
            // Session-gate refusals (409 + session_outcomes[]) render typed per-row
            // actions; every other error keeps the canonical presentation. One shared
            // surface with the run lane — see components/composite/SessionAwareErrorBanner.
            <SessionAwareErrorBanner
              id="team-creation-phase-error"
              error={phaseError}
              surface={`team_creation.${phase}`}
              onRerun={() => { void runTrial('real'); }}
            />
          )}
          {/* Phase 1: Recruit — the JSX was extracted VERBATIM into the presentational
              ./teamCreation/RecruitPhase (TD-0092). The recruit orchestration stays here:
              handleAnalyze (POST /from-requirement + async-analyze SSE wait + dispatch
              ANALYZE), the idempotency baseline refs (recruitBaselineRef / pendingAnalyzeSig
              / recruitSignature) and every DraftState write — the component only renders +
              invokes these passed callbacks (INV-1). The team NAME + intake gap writes go
              through dispatch-backed setters passed as props; the op-chain surface is the
              reused shared IntakePanel (INV-2). */}
          {phase === 'recruit' && (
            <RecruitPhase
              sessionId={sessionId}
              name={name}
              setName={(n) => dispatch({ type: 'SET_NAME', name: n })}
              analysis={analysis}
              intakeStructuredEnabled={intakeStructuredEnabled}
              intakeRefreshVersion={intakeRefreshVersion}
              unresolved={unresolved}
              deptCatalog={deptCatalog}
              selectedDepts={selectedDepts}
              departments={departments}
              setDepartments={setDepartments}
              toggleDept={toggleDept}
              domainPickerOpen={domainPickerOpen}
              setDomainPickerOpen={setDomainPickerOpen}
              domainCatalog={domainCatalog}
              onDomainOverride={onDomainOverride}
              domainName={domainName}
              file={file}
              description={description}
              loading={loading}
              acceptExts={ACCEPTED_EXTS}
              fileInputRef={fileInputRef}
              handleFileChosen={handleFileChosen}
              handleFileRemove={handleFileRemove}
              setDescription={setDescription}
              handleAnalyze={handleAnalyze}
              analysisCardRef={analysisCardRef}
              analysisFlash={analysisFlash}
              changedAnalysisFields={changedAnalysisFields}
              handlePropose={handlePropose}
              proposeStage={proposeStage}
              onUnresolvedChange={(u) => dispatch({ type: 'SET_UNRESOLVED', unresolved: u })}
              onResolutionRecorded={(transformIndex, resolution) => dispatch({ type: 'SET_RESOLUTION', transformIndex, resolution })}
              reloadTeam={reloadTeam}
            />
          )}
          {/* Phase 2: Propose */}
          {phase === 'propose' && (
            <ProposePhase
              agents={agents}
              graph={graph}
              sessionId={sessionId}
              loading={loading}
              proposeStale={proposeStale} ruleCoverage={ruleCoverage}
              newTypesNeeded={newTypesNeeded}
              reuseApplyingId={reuseApplyingId}
              untaughtRecordingAgents={untaughtRecordingAgents}
              reportFormatIssues={reportFormatIssues}
              archetypeDisplayName={archetypeDisplayName}
              agentInputColumns={agentInputColumnsMap}
              handlePropose={handlePropose}
              handleReuseAgent={handleReuseAgent}
              goNextGated={goNextGated}
              handleGraphUpdate={handleGraphUpdate}
              reloadTeam={reloadTeam}
              setSelectedAgent={setSelectedAgent}
              setProfileOpen={setProfileOpen}
              panelTriggerRef={panelTriggerRef}
            />
          )}

          {/* Phase 3: Orchestrate */}
          {phase === 'orchestrate' && (
            <OrchestratePhase
              agents={agents}
              graph={graph}
              sessionId={sessionId}
              loading={loading}
              orchNeon={orchNeon}
              archetypeIds={archetypeIds}
              runModeError={runModeError}
              untaughtRecordingAgents={untaughtRecordingAgents}
              setOrchNeon={setOrchNeon}
              handleGraphOps={handleGraphOps}
              handleNodeClick={handleNodeClick}
              handleGraphUpdate={handleGraphUpdate}
              handleRunModeApply={handleRunModeApply}
              goNextGated={goNextGated}
              panelTriggerRef={panelTriggerRef}
            />
          )}

          {/* Phase 4: Trial */}
          {phase === 'trial' && (
            <TrialPanel
              loading={trialPending}
              trialMode={trialMode}
              setTrialMode={setTrialMode}
              sampleAvailable={sampleAvailable}
              trialModeGreen={trialModeGreen}
              handleTrial={async () => { if (!blockReportTarget('trial')) await handleTrial(); }}
              goNextGated={goNextGated}
              trialRerunConfirmOpen={trialRerunConfirmOpen}
              setTrialRerunConfirmOpen={setTrialRerunConfirmOpen}
              trialSkipConfirmThisSession={trialSkipConfirmThisSession}
              setTrialSkipConfirmThisSession={setTrialSkipConfirmThisSession}
              runTrial={runTrial}
              showLiveTrial={showLiveTrial}
              liveTrialRows={liveTrialRows}
              trialResults={trialResults}
              agents={agents}
              trialBatchByName={trialBatchByName}
              onOpenSpec={(agent, trigger) => { panelTriggerRef.current = trigger; setSelectedAgent(agent); setProfileOpen(true); }}
              onBindSession={(agentId) => { setBindTrialAgentId(agentId); setBindTrialOpen(true); }}
              gateNotice={<GateNotice untaught={untaughtRecordingAgents.length} sessionId={sessionId} firstAgentId={untaughtRecordingAgents[0]?.id} />}
            />
          )}

          {/* Phase 5: Activate (the 5th and final wizard step) */}
          {phase === 'activate' && (
            <ActivatePhase
              activationResult={activationResult}
              name={name}
              setName={(n) => dispatch({ type: 'SET_NAME', name: n })}
              schedule={schedule}
              setSchedule={setSchedule}
              scheduleMode={scheduleMode}
              setScheduleMode={setScheduleMode}
              notifyOn={notifyOn}
              setNotifyOn={setNotifyOn}
              supervisor={supervisor}
              setSupervisor={setSupervisor}
              departments={departments}
              activateFieldErrors={activateFieldErrors}
              setActivateFieldErrors={setActivateFieldErrors}
              loading={loading}
              unresolved={unresolved}
              unresolvedBlocksActivate={unresolvedBlocksActivate}
              publishGate={publishGate}
              contractBlocksActivate={contractBlocksActivate || reportFormatIssues.length > 0}
              contractBlocking={contractBlocking}
              activateConfirmOpen={activateConfirmOpen}
              setActivateConfirmOpen={setActivateConfirmOpen}
              activateConfirmYesRef={activateConfirmYesRef}
              requestActivate={requestActivate}
              handleActivate={handleActivate}
              copyFlash={copyFlash}
              editingSchedule={editingSchedule}
              setEditingSchedule={setEditingSchedule}
              handleCopyWorkflowId={handleCopyWorkflowId}
              handleSaveSchedule={handleSaveSchedule}
            />
          )}
        </main>

        {/* AC-5.1 + R-12: PERSISTENT chat — usable in ALL 5 phases, but rendered as a
            bounded, fixed-position CORNER DRAWER (not a flex sibling that competes for
            width). Phase-aware: the message routes server-side by the session's
            current phase (AC-5.2 — refiner in recruit, directive engine in
            propose/orchestrate, schedule/name in activate); the FE just sends to the
            one chat endpoint. A floating button (FAB) opens it; the work area below
            always keeps full width and the drawer can never push the layout past the
            viewport. Rendered only once a session exists (nothing to talk to before). */}
        {sessionId && (
          <TeamChatDock
            sessionId={sessionId}
            chatDockOpen={chatDockOpen}
            setChatDockOpen={setChatDockOpen}
            phase={phase}
            chatToolNote={chatToolNote}
            chatMessages={chatMessages}
            chatPending={chatPending}
            askUser={askUser}
            chatSuggestions={chatSuggestions}
            analysis={analysis}
            changedAnalysisFields={changedAnalysisFields}
            undoTurnId={undoTurnId}
            handleChatSend={handleChatSend}
            scrollToChangedAnalysis={scrollToChangedAnalysis}
            handleChatUndo={handleChatUndo}
          />
        )}

      </div>

      {/* Navigation */}
      {phaseIndex > 0 && phase !== 'recruit' && (
        <div className="flex gap-2 pt-2 border-t">
          <Button variant="ghost" size="sm" onClick={goBack}><ArrowLeft className="h-4 w-4 mr-1" /><FormattedMessage id="team_creation.back" /></Button>
        </div>
      )}

      {/* Agent Profile Panel */}
      {/* spec intake-column-provenance-picker R-3/R-5: compute upstream columns + live
          step-ordinal for the selected agent. Topo order from current_graph nodes (the
          order the user sees in the wizard) gives each agent its step number. The BE
          provenance (agentInputColumnsMap) provides the stable column→agent mapping;
          the step number is FE-derived so it updates on reorder without a re-fetch. */}
      {(() => {
        let upstreamColumnsForPanel: { column: string; sourceLabel: string }[] | undefined;
        if (selectedAgent) {
          const provenanceItems = agentInputColumnsMap[selectedAgent.id] ?? [];
          if (provenanceItems.length > 0) {
            // Build agent_id → step ordinal from graph.nodes order (topo-stable FE view).
            const nodeOrder: string[] = (graph?.nodes ?? []).map((n: { id?: string }) => String(n.id ?? ''));
            const ordinal: Record<string, number> = {};
            nodeOrder.forEach((nid, i) => { ordinal[nid] = i + 1; });
            const agentNameById: Record<string, string> = {};
            for (const a of (agents ?? [])) agentNameById[a.id] = a.name;
            upstreamColumnsForPanel = provenanceItems.map(({ column, producing_agent_id, producing_agent_name, op_kind }) => {
              const step = ordinal[producing_agent_id];
              const agentLabel = agentNameById[producing_agent_id] || producing_agent_name;
              const stepPart = step != null ? `bước ${step} · ` : '';
              const opLabel = op_kind === 'aggregate' ? 'Gộp' : op_kind === 'derive_column' ? 'Tính toán' : op_kind === 'source' ? '' : op_kind;
              const fromPart = opLabel ? `từ "${agentLabel}" (${opLabel})` : `từ "${agentLabel}"`;
              return { column, sourceLabel: `${stepPart}${fromPart}`.trim() };
            });
          }
        }
        return (
          <AgentProfilePanel
            agent={selectedAgent}
            open={profileOpen}
            onClose={() => {
              setProfileOpen(false);
              requestAnimationFrame(() => { panelTriggerRef.current?.focus(); });
            }}
            sessionId={sessionId || ''}
            onDirectiveApplied={handleGraphUpdate}
            onTeamChanged={reloadTeam}
            upstreamColumns={upstreamColumnsForPanel}
          />
        );
      })()}

      {/* Item #1 (Trial UX): bind a login session for a recording-fetch agent whose
          session is missing/expired — REUSES the run-page dialog. `returnTo` brings the
          user back to THIS trial step after capturing a new session; binding an existing
          one auto re-runs the real flow so the stuck state resolves without a manual step. */}
      <BindSessionDialog
        open={bindTrialOpen}
        onClose={() => setBindTrialOpen(false)}
        agentId={bindTrialAgentId}
        returnTo={sessionId ? `/teams/new?session=${sessionId}` : undefined}
        onBound={() => { setBindTrialOpen(false); void runTrial('real'); }}
      />
    </motion.div>
    </ReportFormatProvider>
  );
}
