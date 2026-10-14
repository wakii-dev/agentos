import { useMemo } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Users, Check, Loader2 } from 'lucide-react';
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubTrigger,
  DropdownMenuSubContent,
} from '@/components/ui/dropdown-menu';
import { useReusableAgents } from '@/hooks/useReusableAgents';
import type { ReusableAgent } from '@/lib/api';

interface ReuseAgentPickerProps {
  /** The archetype of the card's agent — only same-archetype candidates are offered. */
  archetype: string;
  /** Called with the chosen candidate; the host persists it via updateAgentSpec. */
  onSelect: (candidate: ReusableAgent) => void;
  /** True while the host is applying a selection (disables the trigger + shows a spinner). */
  applying?: boolean;
  /** Hide entirely when the feature is not usable (e.g. no sessionId). */
  disabled?: boolean;
}

/** Group candidates by their source workflow (preserving first-seen order). */
function groupByWorkflow(agents: ReusableAgent[]): Array<{ id: string; name: string; agents: ReusableAgent[] }> {
  const byId = new Map<string, { id: string; name: string; agents: ReusableAgent[] }>();
  for (const a of agents) {
    const { id, name } = a.source_workflow;
    let g = byId.get(id);
    if (!g) { g = { id, name, agents: [] }; byId.set(id, g); }
    g.agents.push(a);
  }
  return [...byId.values()];
}

/** One selectable agent row (shared by the flat + grouped layouts). */
function AgentItem({ a, onSelect }: { a: ReusableAgent; onSelect: (c: ReusableAgent) => void }) {
  return (
    <DropdownMenuItem
      data-testid="reuse-agent-item"
      className="flex-col items-start gap-0.5 py-2"
      onSelect={() => onSelect(a)}
    >
      <span className="font-medium text-ink">{a.display_name}</span>
      {a.mission && <span className="line-clamp-2 text-xs text-muted-foreground">{a.mission}</span>}
      <span className="mt-0.5 flex items-center gap-2 text-[11px] text-muted-foreground">
        {a.has_recording && (
          <span className="inline-flex items-center gap-0.5 text-status-ok">
            <Check className="h-3 w-3" aria-hidden="true" />
            <FormattedMessage id="team_creation.reuse.taught" defaultMessage="Đã dạy" />
          </span>
        )}
        <FormattedMessage id="team_creation.reuse.op_count" defaultMessage="{n} thao tác" values={{ n: a.op_count }} />
      </span>
    </DropdownMenuItem>
  );
}

/**
 * "Dùng agent có sẵn" — a per-card dropdown at the Đề xuất step that lets the user
 * REPLACE the auto-proposed agent with a previously-built one (same archetype) from an
 * activated workflow, bringing its operations + taught recording so no re-teach/re-config
 * is needed (spec teams-new-agent-reuse).
 *
 * Two-tier layout: candidates are GROUPED BY SOURCE WORKFLOW (a workflow can contribute
 * several same-archetype agents, so a flat list got noisy). Tier-1 rows are workflows
 * ("tên · N agent"); opening one reveals its agents in a submenu (tier-2). Grouping is
 * purely client-side over the SAME response — no BE change.
 *
 * Fetches eagerly (not gated on open) so the `enabled` kill-switch flag is known BEFORE
 * the user clicks: when the feature is OFF the picker renders NOTHING. React Query dedups
 * per archetype so N cards share one request. Applying the spec + refreshing the team is
 * the host's job (updateAgentSpec → reloadTeam) via onSelect.
 */
export function ReuseAgentPicker({ archetype, onSelect, applying = false, disabled = false }: ReuseAgentPickerProps) {
  const intl = useIntl();
  const { agents, isLoading, featureEnabled } = useReusableAgents(archetype, !disabled);
  const groups = useMemo(() => groupByWorkflow(agents), [agents]);

  // Kill-switch: BE reports the feature is OFF → hide the picker entirely (not just empty).
  // `featureEnabled` is undefined while loading → keep showing (default-on assumption).
  if (disabled || featureEnabled === false) return null;

  const triggerLabel = intl.formatMessage({
    id: 'team_creation.reuse.trigger',
    defaultMessage: 'Dùng agent có sẵn',
  });

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        type="button"
        data-testid="reuse-agent-trigger"
        aria-label={triggerLabel}
        disabled={applying}
        // The whole card is a button that opens the profile panel — stop the click here
        // so opening the dropdown never also opens the panel.
        onClick={(e) => e.stopPropagation()}
        className="mt-2 inline-flex items-center gap-1.5 rounded-md border border-line-soft bg-paper-2 px-2 py-1 text-xs text-ink transition-colors hover:bg-paper focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
      >
        {applying ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
        ) : (
          <Users className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
        )}
        {triggerLabel}
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="start"
        className="w-[min(20rem,90vw)]"
        onClick={(e) => e.stopPropagation()}
      >
        <DropdownMenuLabel>
          <FormattedMessage id="team_creation.reuse.heading" defaultMessage="Thay bằng agent có sẵn" />
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        {isLoading ? (
          <div data-testid="reuse-agent-loading" className="flex items-center gap-2 px-2 py-3 text-xs text-muted-foreground">
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            <FormattedMessage id="team_creation.reuse.loading" defaultMessage="Đang tải…" />
          </div>
        ) : groups.length === 0 ? (
          <div data-testid="reuse-agent-empty" className="px-2 py-3 text-xs text-muted-foreground">
            <FormattedMessage
              id="team_creation.reuse.empty"
              defaultMessage="Chưa có agent phù hợp để tái dùng"
            />
          </div>
        ) : (
          groups.map((g) => (
            <DropdownMenuSub key={g.id}>
              <DropdownMenuSubTrigger data-testid="reuse-workflow-row" className="gap-2">
                <span className="min-w-0 flex-1 truncate text-ink">{g.name || g.id}</span>
                <span className="shrink-0 text-[11px] text-muted-foreground">
                  <FormattedMessage
                    id="team_creation.reuse.workflow_agents"
                    defaultMessage="{n} agent"
                    values={{ n: g.agents.length }}
                  />
                </span>
              </DropdownMenuSubTrigger>
              <DropdownMenuSubContent className="w-[min(20rem,90vw)]">
                {g.agents.map((a) => (
                  <AgentItem key={a.reuse_id} a={a} onSelect={onSelect} />
                ))}
              </DropdownMenuSubContent>
            </DropdownMenuSub>
          ))
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
