/**
 * Right-side drill-down detail for one reference-catalog row (agent-type Propose
 * page). One Sheet, three body variants keyed by `kind`:
 *   - archetype  → display_name + type_id + DelegationBadge + default_tools chips
 *                  + config/input/output schemas
 *   - tool       → ToolRowContent header + input/output schema + version
 *   - capability → name + risk StatusBadge + description
 *
 * Pure presentation — the selected item is passed in from the catalog (read from
 * the react-query cache); this component performs NO data fetch.
 */
import { useIntl } from 'react-intl';
import { Badge } from '@/components/ui/badge';
import { StatusBadge } from '@/components/foundation';
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetDescription,
} from '@/components/ui/sheet';
import { DelegationBadge } from '@/components/agents/DelegationBadge';
import { ToolRowContent, RISK_STATUS_MAP } from '@/components/builder/ToolRow';
import type { Archetype, Capability, ToolDescriptor } from '@/types/api';

export type CatalogSelection =
  | { kind: 'archetype'; item: Archetype }
  | { kind: 'tool'; item: ToolDescriptor }
  | { kind: 'capability'; item: Capability };

/** An object is "empty" (worth a "no config" hint) when it has no own keys. */
function isEmptyObject(obj: Record<string, unknown> | undefined): boolean {
  return !obj || Object.keys(obj).length === 0;
}

/** Pretty-printed JSON block with a graceful "nothing here" fallback. */
function SchemaBlock({
  label,
  schema,
  testid,
}: {
  label: string;
  schema: Record<string, unknown> | undefined;
  testid: string;
}) {
  const intl = useIntl();
  return (
    <div className="space-y-1">
      <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{label}</h4>
      {isEmptyObject(schema) ? (
        <p className="text-xs text-muted-foreground">{intl.formatMessage({ id: 'atp.detail.noConfig' })}</p>
      ) : (
        <pre
          data-testid={testid}
          className="max-h-64 overflow-auto rounded-md border border-line-soft bg-paper-2 px-3 py-2 font-mono text-[12px] leading-[1.5] text-ink"
        >
          {JSON.stringify(schema, null, 2)}
        </pre>
      )}
    </div>
  );
}

export function ArchetypeDetailSheet({
  selection,
  onClose,
}: {
  selection: CatalogSelection | null;
  onClose: () => void;
}) {
  const intl = useIntl();

  const title =
    selection == null
      ? ''
      : selection.kind === 'archetype'
        ? selection.item.display_name
        : selection.item.name;

  return (
    <Sheet open={selection !== null} onOpenChange={(open) => { if (!open) onClose(); }}>
      <SheetContent
        side="right"
        data-testid="atp-detail-sheet"
        className="w-full overflow-y-auto sm:max-w-md"
      >
        {selection !== null && (
          <>
            <SheetHeader>
              <SheetTitle data-testid="atp-detail-title">{title}</SheetTitle>
              <SheetDescription>
                {intl.formatMessage({ id: `atp.detail.kind.${selection.kind}` })}
              </SheetDescription>
            </SheetHeader>

            <div className="mt-5 space-y-5">
              {selection.kind === 'archetype' && <ArchetypeBody item={selection.item} />}
              {selection.kind === 'tool' && <ToolBody item={selection.item} />}
              {selection.kind === 'capability' && <CapabilityBody item={selection.item} />}
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}

function ArchetypeBody({ item }: { item: Archetype }) {
  const intl = useIntl();
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[12px] text-muted-foreground">{item.type_id}</span>
        {typeof item.delegation_level === 'number' && <DelegationBadge level={item.delegation_level} />}
      </div>

      {item.description && <p className="text-[13px] leading-[1.5] text-ink-2">{item.description}</p>}

      {item.default_tools && item.default_tools.length > 0 && (
        <div className="space-y-1">
          <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {intl.formatMessage({ id: 'atp.detail.defaultTools' })}
          </h4>
          <div className="flex flex-wrap gap-1" data-testid="atp-detail-default-tools">
            {item.default_tools.map((tool) => (
              <Badge key={tool} variant="secondary" className="font-mono text-[11px]">{tool}</Badge>
            ))}
          </div>
        </div>
      )}

      <SchemaBlock
        label={intl.formatMessage({ id: 'atp.detail.configSchema' })}
        schema={item.config_schema}
        testid="atp-detail-config-schema"
      />
      <SchemaBlock
        label={intl.formatMessage({ id: 'atp.detail.inputSchema' })}
        schema={item.input_schema}
        testid="atp-detail-input-schema"
      />
      <SchemaBlock
        label={intl.formatMessage({ id: 'atp.detail.outputSchema' })}
        schema={item.output_schema}
        testid="atp-detail-output-schema"
      />
    </>
  );
}

function ToolBody({ item }: { item: ToolDescriptor }) {
  const intl = useIntl();
  return (
    <>
      <div className="rounded-md border border-line-soft px-3 py-2">
        <ToolRowContent tool={item} />
      </div>

      <SchemaBlock
        label={intl.formatMessage({ id: 'atp.detail.inputSchema' })}
        schema={item.input_schema}
        testid="atp-detail-input-schema"
      />
      <SchemaBlock
        label={intl.formatMessage({ id: 'atp.detail.outputSchema' })}
        schema={item.output_schema}
        testid="atp-detail-output-schema"
      />

      <div className="space-y-1">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          {intl.formatMessage({ id: 'atp.detail.version' })}
        </h4>
        <p className="font-mono text-[12px] text-ink">{item.version}</p>
      </div>
    </>
  );
}

function CapabilityBody({ item }: { item: Capability }) {
  const intl = useIntl();
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[13px] font-medium text-ink">{item.name}</span>
        {item.risk_level && (
          <StatusBadge
            status={RISK_STATUS_MAP[item.risk_level] ?? 'neutral'}
            label={intl.formatMessage({ id: 'tool_picker.risk' }, { risk: item.risk_level })}
            size="sm"
          />
        )}
      </div>
      {item.description && <p className="text-[13px] leading-[1.5] text-ink-2">{item.description}</p>}
    </>
  );
}
