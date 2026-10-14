/**
 * Shared, read-only tool-row presentation (authoring-loop R-A4, DRY extraction).
 *
 * The exact risk + delegation badge layout that {@link ToolPicker} renders per
 * tool, factored out so it can be reused WITHOUT a checkbox: the agent-type
 * proposal reference panel shows the same tool catalog read-only. ToolPicker keeps
 * its own `<label>` + `Checkbox` wrapper and embeds {@link ToolRowContent}; the
 * read-only {@link ToolList} embeds the same content in a plain row.
 *
 * Presentation only — no data fetching, no selection state. Keeping it dumb means
 * adopting it in ToolPicker cannot change ToolPicker's behavior or its consumers.
 */
import type { IntlShape } from 'react-intl';
import { FormattedMessage, useIntl } from 'react-intl';
import { StatusBadge } from '@/components/foundation';
import { DelegationBadge } from '@/components/agents/DelegationBadge';
import type { ToolDescriptor } from '@/types/api';

export const RISK_STATUS_MAP: Record<string, 'ok' | 'warn' | 'err' | 'neutral'> = {
  low: 'ok',
  normal: 'ok',
  medium: 'warn',
  med: 'warn',
  sensitive: 'warn',
  high: 'err',
  risky_action: 'err',
};

/** Parse a delegation label like "L3" → 3. Returns null when unparseable. */
export function levelNum(label: string | undefined): number | null {
  if (!label) return null;
  const m = /^L(\d+)$/.exec(label.trim());
  return m ? Number(m[1]) : null;
}

/**
 * Resolve the FRIENDLY (Vietnamese) label for a tool (R-5). Resolution order:
 *   1. backend `display_name` (the SoT — populated in builtin_tools.py),
 *   2. an i18n fallback map keyed by the technical id (`tool.<id>.name`) — covers
 *      builtins whose backend display_name has not yet been backfilled,
 *   3. the raw technical `name`.
 * Returns `{ label, fromFriendly }` so the row knows whether to surface the raw
 * id as a secondary detail (only when a friendly label was actually found).
 */
export function toolLabel(tool: ToolDescriptor, intl: IntlShape): { label: string; fromFriendly: boolean } {
  if (tool.display_name && tool.display_name.trim()) {
    return { label: tool.display_name.trim(), fromFriendly: true };
  }
  // Look the key up in the message catalog directly: calling formatMessage on an
  // unknown id logs a MISSING_TRANSLATION error, so probe `intl.messages` first.
  const i18nId = `tool.${tool.name}.name`;
  if (intl.messages[i18nId]) {
    return { label: intl.formatMessage({ id: i18nId }), fromFriendly: true };
  }
  return { label: tool.name, fromFriendly: false };
}

/**
 * Resolve a friendly (Vietnamese) description for a tool (R-5 / AC-5.1). Resolution
 * order — i18n map WINS over the raw backend description:
 *   1. an i18n key keyed by the technical id (`tool.<id>.desc`) — the friendly,
 *      localized SoT for the builtins (Q-P1: "1 field tiếng Việt + i18n override"),
 *   2. the raw backend `description` — covers tools with no i18n entry yet,
 *   3. undefined when neither is present.
 *
 * Rationale: `GET /v1/tools` always returns a non-empty ENGLISH `description` for
 * the builtins (and the DB overlay keeps it English), so probing the backend field
 * first would make the Vietnamese `tool.<id>.desc` keys dead code and render an
 * English sentence under a Vietnamese name. Probing the i18n key first fixes that.
 */
export function toolDescription(tool: ToolDescriptor, intl: IntlShape): string | undefined {
  // Probe the catalog directly: formatMessage on an unknown id logs a
  // MISSING_TRANSLATION error, so only call it when the key actually exists.
  const i18nId = `tool.${tool.name}.desc`;
  if (intl.messages[i18nId]) return intl.formatMessage({ id: i18nId });
  return tool.description && tool.description.trim() ? tool.description : undefined;
}

/**
 * The inner presentation of a single tool: friendly name (normal font), risk
 * StatusBadge, delegation badge, description, and — only when a friendly label
 * exists — the raw technical id as a small monospace secondary detail (R-5).
 * Shared by ToolPicker (inside its checkbox label) and the read-only ToolList.
 * `gatedNote` is the ToolPicker-only over-level hint; the read-only list omits it.
 */
export function ToolRowContent({
  tool,
  gatedNote = false,
}: {
  tool: ToolDescriptor;
  gatedNote?: boolean;
}) {
  const intl = useIntl();
  const tl = levelNum(tool.delegation_level);
  const { label, fromFriendly } = toolLabel(tool, intl);
  const description = toolDescription(tool, intl);
  return (
    <div className="min-w-0 flex-1 space-y-0.5">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[13px] font-medium text-ink">{label}</span>
        {tool.risk_level && (
          <StatusBadge
            status={RISK_STATUS_MAP[tool.risk_level] ?? 'neutral'}
            label={intl.formatMessage(
              { id: 'tool_picker.risk', defaultMessage: 'Risk: {risk}' },
              { risk: tool.risk_level },
            )}
            size="sm"
          />
        )}
        {tl !== null && <DelegationBadge level={tl} />}
      </div>
      {/* Raw technical id — secondary detail, shown only when the primary label is
          a friendly name (otherwise the label already IS the id, no need to repeat). */}
      {fromFriendly && (
        <p data-testid={`tool-id-${tool.name}`} className="font-mono text-[11px] text-muted-foreground">
          {tool.name}
        </p>
      )}
      {description && (
        <p className="text-xs text-muted-foreground">{description}</p>
      )}
      {gatedNote && (
        <p data-testid={`tool-gated-${tool.name}`} className="text-[11px] text-status-warn-text">
          <FormattedMessage
            id="tool_picker.gated"
            defaultMessage="Requires a higher delegation level than the current archetype"
          />
        </p>
      )}
    </div>
  );
}

/**
 * Read-only list of tools (no checkboxes, no selection). Reuses
 * {@link ToolRowContent} so the badge layout matches ToolPicker exactly. Used by
 * the agent-type proposal reference panel.
 */
export function ToolList({ tools }: { tools: ToolDescriptor[] }) {
  return (
    <div data-testid="tool-list" className="space-y-1.5">
      {tools.map((tool) => (
        <div
          key={tool.name}
          data-testid={`tool-ref-row-${tool.name}`}
          className="flex items-start gap-2.5 rounded-md border border-line-soft px-3 py-2"
        >
          <ToolRowContent tool={tool} />
        </div>
      ))}
    </div>
  );
}
