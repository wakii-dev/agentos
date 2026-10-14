// AgentSpecAdvanced — the "Chi tiết kỹ thuật (nâng cao)" disclosure of the per-agent edit
// form (Đặc tả tab). Stage A2 (rules.md §3.5) makes the agent edit
// surface FRIENDLY-FIRST: Identity + the SHARED op-chain core (AgentOpChainContainer) are the
// primary surface in AgentSpecForm; EVERY technical field — inputs, outputs, tools, iteration,
// the RAW operations editor, and acceptance_criteria — moves behind this single
// `<details data-testid="agent-spec-advanced">`.
//
// It is a thin PRESENTATIONAL split of AgentSpecForm (extracted only to keep each file < 500
// LOC — it is still ONE form): it owns NO state. It reads the parent's `spec` and writes every
// edit through the parent's `patch(updater)` (the form's local `spec` stays the single source
// of truth — no parallel useState, no second persistence path). Save / validation / persistence
// all remain in AgentSpecForm.
import { FormattedMessage, useIntl } from 'react-intl';
import { Plus, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import type {
  AgentSpec,
  SpecInput,
  SpecOutput,
  SpecOperation,
  SpecAcceptanceCriterion,
} from '@/types/agent-spec';
import { OperationRowEditor, AcceptanceRowEditor, autoOpId, autoAcId } from '@/components/builder/AgentSpecRows';
import { canEditAsPicker } from '@/components/builder/agentOpAdapter';
import { ToolPicker } from '@/components/builder/ToolPicker';

export interface AgentSpecAdvancedProps {
  spec: AgentSpec;
  /** Mirror of the form's `inputDisabled` (true while saving). */
  disabled: boolean;
  /** The parent form's pure updater — the form's `spec` stays the single source of truth. */
  patch: (updater: (s: AgentSpec) => AgentSpec) => void;
}

/**
 * The technical (advanced) section of the agent spec form. Collapsed by default so the
 * friendly op-chain core leads; everything here is the user's full-control escape hatch
 * (rules.md §3.5: "Technical fields … belong in the advanced disclosure").
 */
export function AgentSpecAdvanced({ spec, disabled, patch }: AgentSpecAdvancedProps) {
  const intl = useIntl();

  return (
    <details data-testid="agent-spec-advanced" className="rounded-md border border-line-soft">
      <summary className="cursor-pointer select-none px-3 py-2 text-xs font-medium text-muted-foreground">
        <FormattedMessage id="agent_spec.opchain.advanced" defaultMessage="Chi tiết kỹ thuật (nâng cao)" />
      </summary>
      <div className="space-y-5 border-t border-line-soft p-3">
        {/* Inputs */}
        <section className="space-y-2">
          <div className="flex items-center justify-between">
            <h5 className="text-[11px] font-semibold uppercase text-muted-foreground"><FormattedMessage id="agent_spec.section.inputs" /></h5>
            <Button type="button" size="sm" variant="ghost" data-testid="add-input" disabled={disabled}
              onClick={() => patch((s) => ({ ...s, inputs: [...s.inputs, { name: '', type: '' } as SpecInput] }))}>
              <Plus className="h-3.5 w-3.5 mr-1" /><FormattedMessage id="agent_spec.add" />
            </Button>
          </div>
          {spec.inputs.map((inp, i) => (
            <div key={i} data-testid={`input-row-${i}`} className="flex gap-2 items-start">
              <Input aria-label={intl.formatMessage({ id: 'agent_spec.field.name' })} placeholder={intl.formatMessage({ id: 'agent_spec.field.name' })}
                data-testid={`input-name-${i}`} value={inp.name} disabled={disabled}
                onChange={(e) => patch((s) => { const inputs = [...s.inputs]; inputs[i] = { ...inputs[i], name: e.target.value }; return { ...s, inputs }; })} />
              <Input aria-label={intl.formatMessage({ id: 'agent_spec.field.type' })} placeholder={intl.formatMessage({ id: 'agent_spec.field.type' })}
                data-testid={`input-type-${i}`} value={inp.type} disabled={disabled}
                onChange={(e) => patch((s) => { const inputs = [...s.inputs]; inputs[i] = { ...inputs[i], type: e.target.value }; return { ...s, inputs }; })} />
              <Button type="button" size="icon" variant="ghost" aria-label={intl.formatMessage({ id: 'agent_spec.remove' })}
                data-testid={`remove-input-${i}`} disabled={disabled}
                onClick={() => patch((s) => ({ ...s, inputs: s.inputs.filter((_, j) => j !== i) }))}>
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            </div>
          ))}
        </section>

        {/* Outputs */}
        <section className="space-y-2">
          <div className="flex items-center justify-between">
            <h5 className="text-[11px] font-semibold uppercase text-muted-foreground"><FormattedMessage id="agent_spec.section.outputs" /></h5>
            <Button type="button" size="sm" variant="ghost" data-testid="add-output" disabled={disabled}
              onClick={() => patch((s) => ({ ...s, outputs: [...s.outputs, { name: '', type: '' } as SpecOutput] }))}>
              <Plus className="h-3.5 w-3.5 mr-1" /><FormattedMessage id="agent_spec.add" />
            </Button>
          </div>
          {spec.outputs.map((out, i) => (
            <div key={i} data-testid={`output-row-${i}`} className="flex gap-2 items-start">
              <Input aria-label={intl.formatMessage({ id: 'agent_spec.field.name' })} placeholder={intl.formatMessage({ id: 'agent_spec.field.name' })}
                data-testid={`output-name-${i}`} value={out.name} disabled={disabled}
                onChange={(e) => patch((s) => { const outputs = [...s.outputs]; outputs[i] = { ...outputs[i], name: e.target.value }; return { ...s, outputs }; })} />
              <Input aria-label={intl.formatMessage({ id: 'agent_spec.field.type' })} placeholder={intl.formatMessage({ id: 'agent_spec.field.type' })}
                data-testid={`output-type-${i}`} value={out.type} disabled={disabled}
                onChange={(e) => patch((s) => { const outputs = [...s.outputs]; outputs[i] = { ...outputs[i], type: e.target.value }; return { ...s, outputs }; })} />
              <Button type="button" size="icon" variant="ghost" aria-label={intl.formatMessage({ id: 'agent_spec.remove' })}
                data-testid={`remove-output-${i}`} disabled={disabled}
                onClick={() => patch((s) => ({ ...s, outputs: s.outputs.filter((_, j) => j !== i) }))}>
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            </div>
          ))}
        </section>

        {/*
         * Tools (authoring-loop R-A4) — explicit MCP allow-list. Omitting it
         * inherits the archetype's default_tools; an explicit selection is the
         * spec's allowed_tools. The save validator is the authoritative gate.
         */}
        <section className="space-y-2">
          <h5 className="text-[11px] font-semibold uppercase text-muted-foreground">
            <FormattedMessage id="agent_spec.section.tools" defaultMessage="Công cụ (tools)" />
          </h5>
          <ToolPicker
            value={spec.allowed_tools ?? []}
            archetype={spec.archetype}
            disabled={disabled}
            onChange={(tools) => patch((s) => ({ ...s, allowed_tools: tools }))}
          />
        </section>

        {/* Iteration (Wave 2 foreach) — run this agent once per item, fan out <output>__<item> */}
        {spec.iteration && (
          <section className="space-y-2">
            <div className="flex items-center justify-between">
              <h5 className="text-[11px] font-semibold uppercase text-muted-foreground">
                <FormattedMessage id="agent_spec.section.iteration" defaultMessage="Lặp (foreach)" />
              </h5>
              <Button type="button" size="sm" variant="ghost" disabled={disabled}
                onClick={() => patch((s) => { const next = { ...s }; delete next.iteration; return next; })}>
                <FormattedMessage id="agent_spec.iteration.remove" defaultMessage="Bỏ lặp" />
              </Button>
            </div>
            <div className="rounded-md border border-line-soft p-2 space-y-2 text-sm">
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted-foreground w-24 shrink-0">
                  <FormattedMessage id="agent_spec.iteration.over" defaultMessage="Lặp qua" />
                </span>
                <Input
                  aria-label={intl.formatMessage({ id: 'agent_spec.iteration.over', defaultMessage: 'Lặp qua' })}
                  value={Array.isArray(spec.iteration.over) ? spec.iteration.over.join(', ') : String(spec.iteration.over)}
                  disabled={disabled}
                  placeholder="HCM, HNI, DAG"
                  onChange={(e) => { const v = e.target.value; patch((s) => ({ ...s, iteration: { ...s.iteration!, over: v.split(',').map((x) => x.trim()).filter(Boolean) } })); }}
                />
              </div>
              <div className="text-xs text-muted-foreground">
                <FormattedMessage
                  id="agent_spec.iteration.detail"
                  defaultMessage="Biến: {as} · Phiên theo: {bind} · Output tách thành <tên>__<{as}>"
                  values={{ as: spec.iteration.as, bind: spec.iteration.bind_session_by || '—' }}
                />
              </div>
            </div>
          </section>
        )}

        {/* Operations — the RAW per-op editor (full control). teams-wizard-coherence P4: the
            friendly picker surface (the SHARED AgentOpChainContainer) above is now the PRIMARY
            editor for every round-trippable op, so this raw list SHRINKS to ONLY the ops that
            are genuinely NOT picker-editable (fetch/report/detect/llm_generate, multi-rule or
            predicate transforms, asymmetric join/reconcile, …) — computed via the SAME
            `canEditAsPicker` round-trip gate the picker uses (the FINAL AUTHORITY). Strictly
            THIS agent's spec.operations[] — never the whole-team intake chain, never
            /intake/confirm (the !248-class double-surface mistake). */}
        <section className="space-y-2">
          <div className="flex items-center justify-between">
            <h5 className="text-[11px] font-semibold uppercase text-muted-foreground"><FormattedMessage id="agent_spec.section.operations" /></h5>
            <Button type="button" size="sm" variant="ghost" data-testid="add-operation" disabled={disabled}
              onClick={() => patch((s) => ({ ...s, operations: [...s.operations, { id: autoOpId(s, 'transform'), kind: 'transform' } as SpecOperation] }))}>
              <Plus className="h-3.5 w-3.5 mr-1" /><FormattedMessage id="agent_spec.add" />
            </Button>
          </div>
          {(() => {
            // Keep the ORIGINAL index for each op so patch/remove + testids stay index-correct,
            // then drop the picker-editable ops (they're edited friendly above — not forced raw).
            const rawOps = spec.operations.map((op, i) => ({ op, i })).filter(({ op }) => !canEditAsPicker(op));
            const editableCount = spec.operations.length - rawOps.length;
            return (
              <>
                {editableCount > 0 && (
                  <p data-testid="agent-ops-editable-above" className="text-[11px] text-muted-foreground">
                    <FormattedMessage
                      id="agent_spec.advanced.editable_above"
                      defaultMessage="{count} bước đã sửa được ở trình soạn thân thiện phía trên."
                      values={{ count: editableCount }}
                    />
                  </p>
                )}
                {rawOps.map(({ op, i }) => (
                  <OperationRowEditor
                    key={op.id || i}
                    op={op}
                    index={i}
                    disabled={disabled}
                    onChange={(next) => patch((s) => { const operations = [...s.operations]; operations[i] = next; return { ...s, operations }; })}
                    onRemove={() => patch((s) => ({ ...s, operations: s.operations.filter((_, j) => j !== i) }))}
                  />
                ))}
              </>
            );
          })()}
        </section>

        {/* Acceptance criteria */}
        <section className="space-y-2">
          <div className="flex items-center justify-between">
            <h5 className="text-[11px] font-semibold uppercase text-muted-foreground"><FormattedMessage id="agent_spec.section.acceptance" /></h5>
            <Button type="button" size="sm" variant="ghost" data-testid="add-acceptance" disabled={disabled}
              onClick={() => patch((s) => ({ ...s, acceptance_criteria: [...s.acceptance_criteria, { id: autoAcId(s), kind: 'invariant' } as SpecAcceptanceCriterion] }))}>
              <Plus className="h-3.5 w-3.5 mr-1" /><FormattedMessage id="agent_spec.add" />
            </Button>
          </div>
          {spec.acceptance_criteria.map((ac, i) => (
            <AcceptanceRowEditor
              key={ac.id || i}
              ac={ac}
              index={i}
              disabled={disabled}
              onChange={(next) => patch((s) => { const acceptance_criteria = [...s.acceptance_criteria]; acceptance_criteria[i] = next; return { ...s, acceptance_criteria }; })}
              onRemove={() => patch((s) => ({ ...s, acceptance_criteria: s.acceptance_criteria.filter((_, j) => j !== i) }))}
            />
          ))}
        </section>
      </div>
    </details>
  );
}
