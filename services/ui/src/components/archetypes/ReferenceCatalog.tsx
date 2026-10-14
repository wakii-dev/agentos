/**
 * Searchable, drill-down reference catalog for the agent-type Propose page
 * (authoring-loop reference panel, enriched). Three independent sections —
 * archetypes, tools, capabilities — each with:
 *   - a per-list controlled search box (case-insensitive substring; schemas are
 *     NOT searched),
 *   - a collapsible header (button + aria-expanded + rotating ChevronDown), open
 *     by default, that preserves its search filter while collapsed,
 *   - clickable rows that open a right-side detail {@link ArchetypeDetailSheet}.
 *
 * Tools + capabilities are fetched FAIL-SOFT (.catch(() => [])) so a user lacking
 * the mcp.invoke gate still sees the archetypes (mirrors ToolPicker). No extra
 * fetch for the detail — the Sheet reads the already-loaded item.
 */
import { useMemo, useState, type ReactNode } from 'react';
import { useIntl } from 'react-intl';
import { useQuery } from '@tanstack/react-query';
import { ChevronDown } from 'lucide-react';
import { Card, CardContent } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import { cn } from '@/lib/utils';
import { StatusBadge } from '@/components/foundation';
import { DelegationBadge } from '@/components/agents/DelegationBadge';
import { ToolRowContent, RISK_STATUS_MAP } from '@/components/builder/ToolRow';
import { useAgentTypes } from '@/hooks/useAgentTypes';
import { api } from '@/lib/api';
import type { Capability, ToolDescriptor } from '@/types/api';
import { ArchetypeDetailSheet, type CatalogSelection } from './ArchetypeDetailSheet';

/** Lowercased haystack helper — keeps the substring match case-insensitive. */
function matches(query: string, ...fields: (string | undefined)[]): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return fields.some((f) => (f ?? '').toLowerCase().includes(q));
}

/**
 * One collapsible section: a clickable uppercase header (the established
 * button + ChevronDown pattern), a per-list search box, and the rows. The search
 * state lives in the parent so collapsing does NOT drop the active filter.
 */
function CollapsibleSection({
  title,
  open,
  onToggle,
  search,
  onSearch,
  searchTestid,
  children,
}: {
  title: string;
  open: boolean;
  onToggle: () => void;
  search: string;
  onSearch: (v: string) => void;
  searchTestid: string;
  children: ReactNode;
}) {
  const intl = useIntl();
  return (
    <section className="space-y-2">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        data-testid={`${searchTestid}-header`}
        className="flex w-full items-center gap-2 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-sm"
      >
        <ChevronDown
          className={cn('h-4 w-4 text-muted-foreground shrink-0 transition-transform', !open && '-rotate-90')}
          aria-hidden="true"
        />
        <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{title}</h4>
      </button>
      {open && (
        <div className="space-y-2">
          <Input
            value={search}
            onChange={(e) => onSearch(e.target.value)}
            data-testid={searchTestid}
            placeholder={intl.formatMessage({ id: 'atp.reference.search.placeholder' })}
            className="h-8 text-[13px]"
          />
          {children}
        </div>
      )}
    </section>
  );
}

/** Distinct hints: truly-empty catalog vs. a non-empty query with zero matches. */
function EmptyHint({ filtered, emptyId }: { filtered: boolean; emptyId: string }) {
  const intl = useIntl();
  return (
    <p className="text-xs text-muted-foreground">
      {intl.formatMessage({ id: filtered ? 'atp.reference.empty.filtered' : emptyId })}
    </p>
  );
}

export function ReferenceCatalog() {
  const intl = useIntl();
  const { agentTypes } = useAgentTypes();

  const { data: tools = [] } = useQuery<ToolDescriptor[]>({
    queryKey: ['tools-reference'],
    queryFn: () => api.listTools().catch(() => [] as ToolDescriptor[]),
    staleTime: 5 * 60_000,
  });

  const { data: capabilities = [] } = useQuery<Capability[]>({
    queryKey: ['capabilities-reference'],
    queryFn: () => api.listCapabilities().catch(() => [] as Capability[]),
    staleTime: 5 * 60_000,
  });

  // Per-list search strings (one each).
  const [archetypeQuery, setArchetypeQuery] = useState('');
  const [toolQuery, setToolQuery] = useState('');
  const [capabilityQuery, setCapabilityQuery] = useState('');

  // Per-section collapse state — all OPEN by default (preserves prior behavior).
  const [archetypeOpen, setArchetypeOpen] = useState(true);
  const [toolOpen, setToolOpen] = useState(true);
  const [capabilityOpen, setCapabilityOpen] = useState(true);

  const [selection, setSelection] = useState<CatalogSelection | null>(null);

  // Case-insensitive substring filters — schemas are intentionally NOT searched.
  const filteredArchetypes = useMemo(
    () => agentTypes.filter((t) => matches(archetypeQuery, t.type_id, t.display_name, t.description)),
    [agentTypes, archetypeQuery],
  );
  const filteredTools = useMemo(
    () => tools.filter((t) => matches(toolQuery, t.name, t.description)),
    [tools, toolQuery],
  );
  const filteredCapabilities = useMemo(
    () => capabilities.filter((c) => matches(capabilityQuery, c.name, c.description)),
    [capabilities, capabilityQuery],
  );

  return (
    <Card data-testid="atp-reference-panel" className="shadow-1 border-line-soft">
      <CardContent className="p-5 space-y-5">
        <div className="space-y-1">
          <h3 className="text-sm font-semibold text-ink">{intl.formatMessage({ id: 'atp.reference.title' })}</h3>
          <p className="text-[13px] text-muted-foreground">{intl.formatMessage({ id: 'atp.reference.subtitle' })}</p>
        </div>

        {/* Existing archetypes */}
        <CollapsibleSection
          title={intl.formatMessage({ id: 'atp.reference.archetypes' })}
          open={archetypeOpen}
          onToggle={() => setArchetypeOpen((o) => !o)}
          search={archetypeQuery}
          onSearch={setArchetypeQuery}
          searchTestid="atp-archetype-search"
        >
          {filteredArchetypes.length === 0 ? (
            <EmptyHint filtered={archetypeQuery.trim().length > 0} emptyId="atp.reference.archetypes.empty" />
          ) : (
            <div className="space-y-1.5">
              {filteredArchetypes.map((t) => (
                <button
                  key={t.type_id}
                  type="button"
                  data-testid={`atp-ref-archetype-${t.type_id}`}
                  onClick={() => setSelection({ kind: 'archetype', item: t })}
                  className="w-full text-left rounded-md border border-line-soft px-3 py-2 space-y-1 hover:bg-paper-2 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[13px] font-medium text-ink">{t.display_name}</span>
                    <span className="font-mono text-[12px] text-muted-foreground">{t.type_id}</span>
                    {typeof t.delegation_level === 'number' && <DelegationBadge level={t.delegation_level} />}
                  </div>
                  {t.default_tools && t.default_tools.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {t.default_tools.map((tool) => (
                        <Badge key={tool} variant="secondary" className="font-mono text-[11px]">{tool}</Badge>
                      ))}
                    </div>
                  )}
                </button>
              ))}
            </div>
          )}
        </CollapsibleSection>

        {/* Existing tools (read-only — reuses the ToolPicker row layout) */}
        <CollapsibleSection
          title={intl.formatMessage({ id: 'atp.reference.tools' })}
          open={toolOpen}
          onToggle={() => setToolOpen((o) => !o)}
          search={toolQuery}
          onSearch={setToolQuery}
          searchTestid="atp-tool-search"
        >
          {filteredTools.length === 0 ? (
            <EmptyHint filtered={toolQuery.trim().length > 0} emptyId="atp.reference.tools.empty" />
          ) : (
            <div data-testid="tool-list" className="space-y-1.5">
              {filteredTools.map((tool) => (
                <button
                  key={tool.name}
                  type="button"
                  data-testid={`tool-ref-row-${tool.name}`}
                  onClick={() => setSelection({ kind: 'tool', item: tool })}
                  className="flex w-full items-start gap-2.5 text-left rounded-md border border-line-soft px-3 py-2 hover:bg-paper-2 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <ToolRowContent tool={tool} />
                </button>
              ))}
            </div>
          )}
        </CollapsibleSection>

        {/* Existing capabilities */}
        <CollapsibleSection
          title={intl.formatMessage({ id: 'atp.reference.capabilities' })}
          open={capabilityOpen}
          onToggle={() => setCapabilityOpen((o) => !o)}
          search={capabilityQuery}
          onSearch={setCapabilityQuery}
          searchTestid="atp-capability-search"
        >
          {filteredCapabilities.length === 0 ? (
            <EmptyHint filtered={capabilityQuery.trim().length > 0} emptyId="atp.reference.capabilities.empty" />
          ) : (
            <div className="space-y-1.5">
              {filteredCapabilities.map((c) => (
                <button
                  key={c.name}
                  type="button"
                  data-testid={`atp-ref-capability-${c.name}`}
                  onClick={() => setSelection({ kind: 'capability', item: c })}
                  className="w-full text-left rounded-md border border-line-soft px-3 py-2 space-y-0.5 hover:bg-paper-2 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-[13px] font-medium text-ink">{c.name}</span>
                    {c.risk_level && (
                      <StatusBadge
                        status={RISK_STATUS_MAP[c.risk_level] ?? 'neutral'}
                        label={intl.formatMessage({ id: 'tool_picker.risk' }, { risk: c.risk_level })}
                        size="sm"
                      />
                    )}
                  </div>
                  {c.description && <p className="text-xs text-muted-foreground">{c.description}</p>}
                </button>
              ))}
            </div>
          )}
        </CollapsibleSection>
      </CardContent>

      <ArchetypeDetailSheet selection={selection} onClose={() => setSelection(null)} />
    </Card>
  );
}
