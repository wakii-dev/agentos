import { useEffect, useMemo, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Loader2 } from 'lucide-react';
import { api } from '@/lib/api';
import { Checkbox } from '@/components/ui/checkbox';
import { ToolRowContent, levelNum } from '@/components/builder/ToolRow';
import type { Archetype, ToolDescriptor } from '@/types/api';

/** Sentinel category key for tools with no `category` set. */
const UNCATEGORIZED = '__uncategorized__';

/**
 * Resolve the Vietnamese section header for a category (R-5). Known categories map
 * to an i18n key (`tool_picker.category.<cat>`); an unknown category falls back to
 * the raw category string; the uncategorized bucket has no header.
 */
function categoryLabel(category: string, intl: ReturnType<typeof useIntl>): string {
  if (category === UNCATEGORIZED) return '';
  // Probe the catalog directly so an unknown category doesn't log a
  // MISSING_TRANSLATION error; fall back to the raw category string.
  const i18nId = `tool_picker.category.${category}`;
  return intl.messages[i18nId] ? intl.formatMessage({ id: i18nId }) : category;
}

/**
 * Group tools by `category`, preserving the catalog order WITHIN each group and
 * the first-seen order OF the groups (stable, deterministic). Tools with no
 * category collapse into a single trailing UNCATEGORIZED bucket. Returns an array
 * of `[category, tools]` pairs so the renderer can emit one section per group.
 */
export function groupByCategory(tools: ToolDescriptor[]): Array<[string, ToolDescriptor[]]> {
  const groups = new Map<string, ToolDescriptor[]>();
  for (const tool of tools) {
    const key = tool.category && tool.category.trim() ? tool.category.trim() : UNCATEGORIZED;
    const bucket = groups.get(key);
    if (bucket) bucket.push(tool);
    else groups.set(key, [tool]);
  }
  return Array.from(groups.entries());
}

interface ToolPickerProps {
  /** Currently selected tool names (the spec's explicit allowed_tools). */
  value: string[];
  /** Emit the next allow-list when the user toggles a tool. */
  onChange: (next: string[]) => void;
  /** Archetype id — used to gate tools whose delegation exceeds the archetype. */
  archetype?: string;
  disabled?: boolean;
}

/**
 * Tool picker (authoring-loop R-A4). Fetches the MCP catalog, renders a checkbox
 * per tool with risk + delegation badges, and disables tools whose delegation
 * level exceeds the agent archetype's. The server-side validator
 * (_tool_errors → check_tool_delegation) is the authoritative gate; this is an
 * early, fail-closed UX hint so the user can't easily author an invalid spec.
 *
 * Self-contained data fetching (useEffect, not react-query) so the host form
 * stays embeddable without imposing a QueryClient on its tree.
 */
export function ToolPicker({ value, onChange, archetype, disabled }: ToolPickerProps) {
  const intl = useIntl();
  const [tools, setTools] = useState<ToolDescriptor[]>([]);
  const [agentTypes, setAgentTypes] = useState<Archetype[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(false);
    Promise.all([api.listTools(), api.getArchetypes().catch(() => [] as Archetype[])])
      .then(([toolList, typeList]) => {
        if (cancelled) return;
        setTools(toolList);
        setAgentTypes(typeList);
      })
      .catch(() => { if (!cancelled) setError(true); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, []);

  // Resolve the archetype's delegation level (for the disable gate). Unknown
  // archetype → no gate (mirrors the BE, which skips archetypes it can't resolve).
  const archetypeLevel = useMemo<number | null>(() => {
    if (!archetype) return null;
    const t = agentTypes.find((x) => x.type_id === archetype);
    return typeof t?.delegation_level === 'number' ? t.delegation_level : null;
  }, [agentTypes, archetype]);

  const selected = useMemo(() => new Set(value), [value]);

  // Group the catalog by category once per tool-list change (R-5).
  const grouped = useMemo(() => groupByCategory(tools), [tools]);

  const toggle = (name: string, checked: boolean) => {
    const next = new Set(selected);
    if (checked) next.add(name);
    else next.delete(name);
    onChange(Array.from(next));
  };

  // One selectable tool row. The <label> is associated with the Radix Checkbox via
  // htmlFor + a matching id (fixes jsx-a11y/label-has-associated-control) so a
  // screen reader announces the friendly label when the checkbox is focused.
  const renderRow = (tool: ToolDescriptor) => {
    const tl = levelNum(tool.delegation_level);
    const isChecked = selected.has(tool.name);
    // Gate: tool delegation exceeds archetype's. Never disable a tool that is
    // already selected — the user must be able to remove it (fail-open on
    // un-tick, fail-closed on tick).
    const overLevel = archetypeLevel !== null && tl !== null && tl > archetypeLevel;
    const disabledByGate = overLevel && !isChecked;
    const rowDisabled = disabled || disabledByGate;
    const checkboxId = `tool-cb-${tool.name}`;
    return (
      <label
        key={tool.name}
        htmlFor={checkboxId}
        data-testid={`tool-row-${tool.name}`}
        className={`flex items-start gap-2.5 rounded-md border border-line-soft px-3 py-2 ${rowDisabled ? 'opacity-60' : 'hover:border-accent/40'}`}
      >
        <Checkbox
          id={checkboxId}
          data-testid={`tool-checkbox-${tool.name}`}
          className="mt-0.5"
          checked={isChecked}
          disabled={rowDisabled}
          onCheckedChange={(c) => toggle(tool.name, c === true)}
        />
        <ToolRowContent tool={tool} gatedNote={disabledByGate} />
      </label>
    );
  };

  if (loading) {
    return (
      <div data-testid="tool-picker-loading" className="flex items-center gap-2 py-3 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
        <FormattedMessage id="tool_picker.loading" />
      </div>
    );
  }
  if (error) {
    return (
      <div data-testid="tool-picker-error" role="alert" className="rounded-md border border-status-err-text/40 bg-status-err-bg/20 px-3 py-2 text-sm text-status-err-text">
        <FormattedMessage id="tool_picker.error" />
      </div>
    );
  }
  if (tools.length === 0) {
    return (
      <div data-testid="tool-picker-empty" className="rounded-md border border-line-soft px-3 py-2 text-sm text-muted-foreground">
        <FormattedMessage id="tool_picker.empty" />
      </div>
    );
  }

  // When every tool lives in the single uncategorized bucket, render a flat list
  // (no section header) — the ungrouped fallback. Otherwise emit one labelled
  // section per category (R-5).
  const ungrouped = grouped.length === 1 && grouped[0][0] === UNCATEGORIZED;

  return (
    <div data-testid="tool-picker" className="space-y-3">
      <p className="text-xs text-muted-foreground">
        <FormattedMessage id="tool_picker.hint" />
      </p>
      {ungrouped ? (
        <div className="space-y-1.5">{grouped[0][1].map(renderRow)}</div>
      ) : (
        grouped.map(([category, groupTools]) => {
          const header = categoryLabel(category, intl);
          return (
            <section key={category} data-testid={`tool-group-${category}`}>
              {header && (
                <h4 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                  {header}
                </h4>
              )}
              <div className="space-y-1.5">{groupTools.map(renderRow)}</div>
            </section>
          );
        })
      )}
    </div>
  );
}
