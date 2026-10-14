import { useState, useCallback, useEffect } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { api } from '@/lib/api';
import { Badge } from '@/components/ui/badge';
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription } from '@/components/ui/sheet';
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs';
import { AgentIOFlow } from '@/components/builder/AgentIOFlow';
import { AgentProfileChat, type ChatMsg } from '@/components/builder/AgentProfileChat';
import { AgentSpecTab } from '@/components/builder/AgentSpecTab';
import { FetchSourceConfig } from '@/pages-next/teamCreation/FetchSourceConfig';
import { ActivityConfigEditor } from '@/pages-next/teamCreation/ActivityConfigEditor';
import { archetypeGroupLabel } from '@/components/neon-flow/statusVisual';
import { ApiError, formatApiError } from '@/lib/api-errors';
import type { AgentData } from '@/pages-next/teamCreation/draftReducer';
import type { AgentSpec } from '@/types/agent-spec';

interface AgentProfilePanelProps {
  agent: AgentData | null;
  open: boolean;
  onClose: () => void;
  sessionId: string;
  onDirectiveApplied?: (graph: { nodes: unknown[]; edges: unknown[] }) => void;
  /** Wave 3: a decompose replaced this agent with N — refresh the team view. */
  onTeamChanged?: () => void;
  /** spec intake-column-provenance-picker R-3: columns available at this agent's input from
   *  upstream agents, with live step-ordinal label pre-formatted by the caller (so the label
   *  updates on reorder without a re-fetch). Passed to AgentSpecTab → AgentSpecForm →
   *  AgentOpChainContainer → picker. */
  upstreamColumns?: { column: string; sourceLabel: string }[];
}

export function AgentProfilePanel({ agent, open, onClose, sessionId, onTeamChanged, upstreamColumns }: AgentProfilePanelProps) {
  const intl = useIntl();
  const [chatInput, setChatInput] = useState('');
  const [chatMessages, setChatMessages] = useState<ChatMsg[]>([]);
  const [sending, setSending] = useState(false);
  // Bumped after an approved re-proposal so the Spec tab re-fetches (R-04 visible result).
  const [specRefreshKey, setSpecRefreshKey] = useState(0);
  const [tab, setTab] = useState('profile');
  // The readable Đầu vào→Thao tác→Đầu ra summary (R-04) needs the full spec,
  // which the panel's AgentData doesn't carry — fetch it on demand.
  const [ioSpec, setIoSpec] = useState<AgentSpec | null>(null);
  const [ioLoading, setIoLoading] = useState(false);
  // R-1 degrade: the spec was not (yet) generated for this teammate (GET …/spec
  // → 404 SPEC_NOT_FOUND). Instead of a dead error we show a friendly state with a
  // (re)generate action, keeping the rest of the panel usable.
  const [specMissing, setSpecMissing] = useState(false);
  const [regenerating, setRegenerating] = useState(false);
  const [regenError, setRegenError] = useState<string | null>(null);

  const agentSpecSig = JSON.stringify(agent?.agent_spec?.operations ?? null);

  useEffect(() => {
    setChatMessages([]);
    setChatInput('');
    setTab('profile');
  }, [agent?.id]);

  useEffect(() => {
    if (!agent?.id || !sessionId || agent.activity_backed || agent.archetype.startsWith('dataset_')) {
      setIoSpec(null);
      setIoLoading(false);
      setSpecMissing(false);
      return;
    }
    let cancelled = false;
    setIoLoading(true);
    setSpecMissing(false);
    setIoSpec(null);
    Promise.resolve()
      .then(() => api.getAgentSpec(sessionId, agent.id))
      .then((s) => { if (!cancelled) { setIoSpec(s); setSpecMissing(false); } })
      .catch((e) => {
        if (cancelled) return;
        setIoSpec(null);
        if (e instanceof ApiError && e.status === 404) setSpecMissing(true);
      })
      .finally(() => { if (!cancelled) setIoLoading(false); });
    return () => { cancelled = true; };
    // `agentSpecSig` (a signature of the embedded operations) is a dependency so the
    // Đặc tả tab re-fetches the LIVE spec when the dropdown rewrites the fetch op's
    // source — otherwise the detail would keep showing the pre-switch spec.
  }, [agent?.id, agent?.activity_backed, agent?.archetype, sessionId, specRefreshKey, agentSpecSig]);

  // Edit an agent by WHOLE-SPEC re-proposal: the model returns a complete revised
  // spec (or honestly says it can't), we show the diff, the user approves. No silent
  // ℹ️ no-op. spec: llm-agent-edit-spec-reproposal R-01/R-03.
  const handleSend = useCallback(async () => {
    if (!chatInput.trim() || !agent) return;
    const input = chatInput.trim();
    setChatInput('');
    setChatMessages((prev) => [...prev, { role: 'user', text: input }]);
    setSending(true);
    try {
      const res = await api.teamSpecEdit(sessionId, agent.id, input);
      if (res.status === 'proposed' && res.directive_id) {
        setChatMessages((prev) => [...prev, {
          role: 'assistant',
          kind: 'proposed',
          text: `${res.change_summary || res.interpretation}`,
          proposal: { directiveId: res.directive_id!, diff: res.diff },
        }]);
      } else if (res.status === 'needs_clarification') {
        setChatMessages((prev) => [...prev, { role: 'assistant', kind: 'clarify', text: `${res.clarification_question || res.change_summary}` }]);
      } else if (res.status === 'error') {
        const detail = res.validation_errors.join('; ') || res.change_summary
          || intl.formatMessage({ id: 'agent_profile.chat.error', defaultMessage: 'Không xử lý được chỉnh sửa.' });
        setChatMessages((prev) => [...prev, { role: 'assistant', kind: 'error', text: detail }]);
      } else {
        // not_applicable — say so honestly + suggest the representable alternative.
        const reason = res.change_summary || res.not_applicable_reason
          || intl.formatMessage({ id: 'agent_profile.chat.not_applicable', defaultMessage: 'Chưa áp dụng được thay đổi này.' });
        setChatMessages((prev) => [...prev, { role: 'assistant', kind: 'not_applicable', text: reason, hint: res.suggestion || undefined }]);
      }
    } catch (e) {
      setChatMessages((prev) => [...prev, { role: 'assistant', kind: 'failed', text: formatApiError(e, intl) }]);
    }
    setSending(false);
  }, [chatInput, agent, sessionId, intl]);

  const handleApprove = useCallback(async (msgIdx: number, directiveId: string) => {
    setSending(true);
    try {
      const r = await api.teamSpecEditApprove(sessionId, directiveId);
      setChatMessages((prev) => prev.map((m, i) =>
        i === msgIdx && m.proposal ? { ...m, proposal: { ...m.proposal, resolved: 'approved' } } : m));
      if (r.decomposed) {
        // Wave 3: the edited agent was replaced by N — refresh the team + close.
        setChatMessages((prev) => [...prev, { role: 'assistant', kind: 'done',
          text: intl.formatMessage({ id: 'agent_profile.chat.decomposed', defaultMessage: 'Đã tách thành {n} agent.' }, { n: r.into?.length ?? 0 }) }]);
        onTeamChanged?.();
        onClose();
      } else {
        const v = (r.agent_spec?.version as number | undefined);
        setChatMessages((prev) => [...prev, { role: 'assistant', kind: 'done',
          text: intl.formatMessage({ id: 'agent_profile.chat.applied', defaultMessage: 'Đã cập nhật đặc tả (phiên bản v{v}). Xem tab Đặc tả.' }, { v: v ?? '?' }) }]);
        setSpecRefreshKey((k) => k + 1);  // R-04: Spec tab re-fetches the new spec
        setTab('spec');  // surface the change: jump to the Đặc tả tab where the new spec shows
      }
    } catch (e) {
      setChatMessages((prev) => [...prev, { role: 'assistant', kind: 'failed', text: formatApiError(e, intl) }]);
    }
    setSending(false);
  }, [sessionId, intl, onTeamChanged, onClose]);

  const handleDiscard = useCallback((msgIdx: number) => {
    setChatMessages((prev) => prev.map((m, i) =>
      i === msgIdx && m.proposal ? { ...m, proposal: { ...m.proposal, resolved: 'discarded' } } : m));
  }, []);

  // R-1 degrade: (re)generate the missing spec. Re-running /propose backfills
  // sess.agent_specs over the EXISTING proposal (the BE cached path now ensures +
  // attaches specs without re-proposing the team), so a subsequent spec fetch
  // resolves. Bump specRefreshKey to re-fetch + refresh the team view.
  const handleRegenerate = useCallback(async () => {
    if (!sessionId) return;
    setRegenerating(true);
    setRegenError(null);
    try {
      await api.teamPropose(sessionId);
      setSpecMissing(false);
      setSpecRefreshKey((k) => k + 1);
      onTeamChanged?.();
    } catch (e) {
      setRegenError(formatApiError(e, intl));
    } finally {
      setRegenerating(false);
    }
  }, [sessionId, intl, onTeamChanged]);

  if (!agent) return null;

  // Show ONE mission — the current one. When the full spec is loaded its mission
  // is authoritative (the panel's AgentData can be stale after an edit); fall back
  // to the card's mission only until the spec arrives.
  const currentMission = (ioSpec?.mission?.trim() ? ioSpec.mission : agent.mission) || '';
  const missionLines = currentMission.split('\n').filter((l) => l.trim());

  // The agent's fetch op (if any) — drives the shared fetch-source surface below. Prefer the
  // freshly fetched live spec (authoritative right after a source switch), else the embedded spec.
  const fetchOp = (ioSpec?.operations ?? agent.agent_spec?.operations)?.find((o) => o.kind === 'fetch');

  return (
    <Sheet open={open} onOpenChange={(o) => { if (!o) onClose(); }}>
      <SheetContent
        data-testid="agent-profile-panel"
        side="right"
        className="w-full sm:max-w-lg lg:max-w-xl overflow-y-auto flex flex-col"
        aria-label={intl.formatMessage({ id: 'agent_profile.title' })}
      >
        {/* Header */}
        <SheetHeader className="pb-4 border-b border-line-soft">
          <SheetTitle className="text-xl">{agent.name}</SheetTitle>
          {/* Screen-reader description so Radix Dialog (Sheet) has an aria-describedby —
              fixes the "Missing Description for DialogContent" a11y warning. sr-only keeps
              the visual layout unchanged. */}
          <SheetDescription className="sr-only">
            <FormattedMessage
              id="agent_profile.sheet_description"
              defaultMessage="Hồ sơ, đặc tả và nguồn dữ liệu của đồng đội này."
            />
          </SheetDescription>
          <div className="flex items-center gap-2 mt-1">
            <Badge variant="outline">
              {intl.formatMessage({ id: 'team_creation.propose.group_prefix' })} {archetypeGroupLabel(agent.archetype, intl)}
            </Badge>
          </div>
        </SheetHeader>

        <Tabs value={tab} onValueChange={setTab} className="flex-1 flex flex-col overflow-hidden">
          <TabsList className="mt-3 self-start">
            <TabsTrigger value="profile" data-testid="agent-profile-tab">
              <FormattedMessage id="agent_profile.tab.profile" defaultMessage="Hồ sơ" />
            </TabsTrigger>
            <TabsTrigger value="spec" data-testid="agent-spec-tab">
              <FormattedMessage id="agent_profile.tab.spec" defaultMessage="Đặc tả" />
            </TabsTrigger>
          </TabsList>

          <TabsContent value="profile" className="flex-1 flex flex-col overflow-hidden">
        {/* Content sections */}
        <div className="flex-1 overflow-y-auto space-y-5 py-4">
          {/* Mission / Job Description */}
          <section>
            <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-2">
              <FormattedMessage id="agent_profile.section.mission" defaultMessage="Nhiệm vụ" />
            </h4>
            <div className="space-y-1.5">
              {missionLines.map((line, i) => {
                const stepMatch = line.match(/^[•\-]\s*(?:Bước\s*)?(\d+)\s*[:.]\s*(.*)/);
                if (stepMatch) {
                  return <p key={i} className="text-sm text-ink pl-1"><span className="font-semibold">{stepMatch[1]}.</span> {stepMatch[2]}</p>;
                }
                const bulletMatch = line.match(/^[•\-]\s*(.*)/);
                if (bulletMatch) {
                  return <p key={i} className="text-sm text-ink pl-1">— {bulletMatch[1]}</p>;
                }
                return <p key={i} className="text-sm text-ink font-medium">{line}</p>;
              })}
            </div>
          </section>

          {/* Đầu vào → Thao tác → Đầu ra — the prominent, readable summary (R-04/R-06).
              Falls back gracefully: skeleton while loading, hidden if no spec. */}
          {ioLoading && !ioSpec && (
            <div data-testid="agent-io-loading" className="space-y-2">
              <div className="h-3 w-24 rounded bg-paper-2 animate-pulse" />
              <div className="h-12 rounded-md bg-paper-2 animate-pulse" />
              <div className="h-12 rounded-md bg-paper-2 animate-pulse" />
            </div>
          )}
          {ioSpec && (
            <section data-testid="agent-io-section">
              <AgentIOFlow spec={ioSpec} />
            </section>
          )}

          {/* Config — full detail, collapsed behind a "Technical details"
              disclosure (T-3.3 / F-08): the raw config dump is for power users, so
              it no longer dominates the panel for everyone. */}
          {agent.config_draft && Object.keys(agent.config_draft).length > 0 && (
            <section>
              <details data-testid="agent-config-disclosure" className="group">
                <summary className="cursor-pointer list-none text-xs font-semibold uppercase text-muted-foreground mb-2 flex items-center gap-1.5">
                  <span className="inline-block transition-transform group-open:rotate-90" aria-hidden="true">›</span>
                  <FormattedMessage id="agent_profile.section.config" defaultMessage="Chi tiết kỹ thuật" />
                </summary>
                <div className="rounded-md bg-paper-2 p-3 text-xs font-mono space-y-1.5">
                  {Object.entries(agent.config_draft).map(([k, v]) => (
                    <div key={k} className="flex gap-2 flex-wrap">
                      <span className="text-muted-foreground shrink-0">{k}:</span>
                      <span className="text-ink break-all whitespace-pre-wrap">{typeof v === 'object' ? JSON.stringify(v, null, 2) : String(v)}</span>
                    </div>
                  ))}
                </div>
              </details>
            </section>
          )}

          {/* Fetch source — the ONE shared op-source surface (FetchSourceConfig): the source
              dropdown + the matching per-source config panel (recording teach/status, upload,
              live capability picker, api). SAME component as Đề xuất + Đặc tả (no per-screen
              fork). onSaved re-fetches the live spec so the panel reflects the new source. */}
          {fetchOp && sessionId && (
            <section data-testid="agent-fetch-source-section">
              <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-1">
                <FormattedMessage id="fetch_source.label" defaultMessage="Nguồn dữ liệu" />
              </h4>
              <FetchSourceConfig
                key={`${agent.id}-${fetchOp.id}`}
                sessionId={sessionId}
                agentId={agent.id}
                op={fetchOp}
                onSaved={() => setSpecRefreshKey((k) => k + 1)}
              />
            </section>
          )}
        </div>

        {/* Chat section — fixed at bottom. State + orchestration live here (the
            container) so the transcript survives a Đặc tả ↔ Hồ sơ tab switch. */}
        <AgentProfileChat
          messages={chatMessages}
          input={chatInput}
          sending={sending}
          onInputChange={setChatInput}
          onSend={handleSend}
          onApprove={handleApprove}
          onDiscard={handleDiscard}
        />
          </TabsContent>

          <TabsContent value="spec" className="flex-1 overflow-y-auto py-4">
            {agent.activity_backed || agent.archetype.startsWith('dataset_') ? (
              <ActivityConfigEditor
                sessionId={sessionId}
                agentId={agent.id}
                archetype={agent.archetype}
                config={agent.config_draft}
                columns={(upstreamColumns ?? []).map((item) => item.column)}
                onSaved={onTeamChanged}
              />
            ) : <AgentSpecTab
              sessionId={sessionId}
              agentId={agent.id}
              specRefreshKey={specRefreshKey}
              specMissing={specMissing}
              regenerating={regenerating}
              upstreamColumns={upstreamColumns}
              regenError={regenError}
              onRegenerate={handleRegenerate}
              onSaved={() => {
                // A normal spec-edit save (not a chat decompose) also changes the
                // agent's mission/IO → refresh this panel's IO summary AND the
                // propose-view card so it doesn't show a stale mission.
                setSpecRefreshKey((k) => k + 1);
                onTeamChanged?.();
              }}
            />}
          </TabsContent>
        </Tabs>
      </SheetContent>
    </Sheet>
  );
}
