// Op-chain step pickers — join-key discovery + join / group / reconcile / filter
// (R-03a guided builders). Extracted from OpChainEditor.tsx; derive/pivot/raw live in
// OpChainPickers2.tsx. R-3: the column controls are ColumnCombobox (choose-or-type).
import { useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Trash2, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { SELECT_CLS, INPUT_CLS, PickerLabel } from './opChainUi';
import { ColumnCombobox } from './OpRowParts';
import { slugifyVi } from '@/lib/slug';
import { AGG_FUNCS, asStringList, asAggMap, type PickerProps } from './pickerShared';
import { syncAggregationsFromMap } from './opChainHelpers';
export { JoinSuggest } from './JoinSuggest';

// ── join_key picker (R-03a + R-3 choose-or-type). The join_key is a CHOOSE-OR-TYPE
// combobox so a mid-chain column (in no sample) can still be picked; the join_how stays
// a closed <select> (a fixed enum, not a column). ──
export function JoinPicker({ index, op, columns, onPatch, onUploadHint }: PickerProps) {
  const intl = useIntl();
  const on = asStringList(op.params.on);
  const how = typeof op.params.how === 'string' ? op.params.how : 'inner';
  const value = on[0] ?? '';
  return (
    <div className="flex flex-wrap items-end gap-3">
      <ColumnCombobox
        labelId="team_creation.intake.opChain.joinKey"
        labelDefault={intl.formatMessage({ id: 'team_creation.intake.opChain.joinKey', defaultMessage: 'Khóa nối (join_key)' })}
        testid={`op-join-key-${index}`}
        value={value}
        suggestions={columns}
        onUploadHint={onUploadHint}
        onChange={(v) => onPatch({ ...op.params, on: v ? [v] : [] })}
      />
      <label className="flex flex-col gap-1" htmlFor={`op-join-how-${index}`}>
        <PickerLabel id="team_creation.intake.opChain.joinHow" defaultMessage="Kiểu nối" />
        <Select value={how} onValueChange={(v) => onPatch({ ...op.params, how: v })}>
          <SelectTrigger id={`op-join-how-${index}`} className={SELECT_CLS} data-testid={`op-join-how-${index}`}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {['inner', 'left', 'right', 'outer'].map((h) => (
              <SelectItem key={h} value={h}>{h}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </label>
    </div>
  );
}

// ── group_by + aggregations picker (R-03a + R-3 choose-or-type). The group_by columns
// are added via a choose-or-type combobox (a typed mid-chain column is always allowed),
// shown as removable chips; each aggregation column is likewise typed/chosen so a derived
// column produced upstream can be summed. ──
export function GroupPicker({ index, op, columns, onPatch, onUploadHint }: PickerProps) {
  const by = asStringList(op.params.by);
  const agg = asAggMap(op.params.agg);
  const aggEntries = Object.entries(agg);
  const [byDraft, setByDraft] = useState('');
  const [aggDraft, setAggDraft] = useState('');

  // Every group edit routes through here so the op-shaped `aggregations` list (what the
  // builder reads) is ALWAYS rebuilt from the `agg` map in the SAME patch — a stale list can
  // never shadow the user's edit. Rebuilding even on a `by`-only change self-heals a group
  // whose two shapes were already out of sync when the card opened.
  const patchGroup = (nextParams: Record<string, unknown>) => {
    const nextAgg = asAggMap(nextParams.agg);
    onPatch({ ...nextParams, aggregations: syncAggregationsFromMap(nextAgg, op.params.aggregations) });
  };

  const addBy = (col: string) => {
    const c = col.trim();
    if (!c || by.includes(c)) return;
    patchGroup({ ...op.params, by: [...by, c] });
  };
  const removeBy = (col: string) => patchGroup({ ...op.params, by: by.filter((c) => c !== col) });
  const setAgg = (col: string, func: string) => patchGroup({ ...op.params, agg: { ...agg, [col]: func } });
  const addAgg = (col: string) => {
    const c = col.trim();
    if (!c || c in agg) return;
    patchGroup({ ...op.params, agg: { ...agg, [c]: 'sum' } });
  };
  const removeAgg = (col: string) => {
    const next = { ...agg };
    delete next[col];
    patchGroup({ ...op.params, agg: next });
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-col gap-1">
        <PickerLabel id="team_creation.intake.opChain.groupBy" defaultMessage="Nhóm theo (group_by)" />
        <div className="flex flex-col gap-1.5" data-testid={`op-group-by-${index}`}>
          {by.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {by.map((c) => (
                <Badge key={c} variant="outline" className="text-[10px] px-1.5 py-0 gap-1" data-testid={`op-group-by-${index}-${c}`}>
                  {c}
                  <button type="button" onClick={() => removeBy(c)} aria-label="remove-group-by" className="hover:text-status-err-text">
                    <Trash2 className="h-2.5 w-2.5" aria-hidden="true" />
                  </button>
                </Badge>
              ))}
            </div>
          )}
          <div className="flex items-end gap-2">
            <ColumnCombobox
              testid={`op-group-by-add-${index}`}
              value={byDraft}
              suggestions={columns.filter((c) => !by.includes(c))}
              onUploadHint={onUploadHint}
              onChange={(v) => { setByDraft(v); }}
            />
            <Button type="button" size="sm" variant="outline" className="h-8 text-xs"
              onClick={() => { addBy(byDraft); setByDraft(''); }} disabled={!byDraft.trim()}
              data-testid={`op-group-by-add-btn-${index}`}>
              <Plus className="h-3 w-3" aria-hidden="true" />
            </Button>
          </div>
        </div>
      </div>

      <div className="flex flex-col gap-1">
        <PickerLabel id="team_creation.intake.opChain.aggregations" defaultMessage="Tổng hợp (cột + hàm)" />
        <ul className="space-y-1 list-none" data-testid={`op-agg-${index}`}>
          {aggEntries.map(([col, func]) => (
            <li key={col} className="flex items-center gap-2">
              <span className="text-xs text-ink min-w-[120px] truncate">{col}</span>
              <Select value={func} onValueChange={(v) => setAgg(col, v)}>
                <SelectTrigger className={SELECT_CLS} data-testid={`op-agg-func-${index}-${col}`}>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {AGG_FUNCS.map((f) => (
                    <SelectItem key={f} value={f}>{f}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button
                type="button" size="sm" variant="ghost"
                className="h-6 w-6 p-0 text-muted-foreground hover:text-status-err-text"
                onClick={() => removeAgg(col)}
                aria-label="remove-agg"
              >
                <Trash2 className="h-3 w-3" aria-hidden="true" />
              </Button>
            </li>
          ))}
        </ul>
        <div className="flex items-end gap-2 mt-1">
          <ColumnCombobox
            testid={`op-agg-add-${index}`}
            value={aggDraft}
            suggestions={columns.filter((c) => !(c in agg))}
            onUploadHint={onUploadHint}
            onChange={(v) => { setAggDraft(v); }}
          />
          <Button type="button" size="sm" variant="outline" className="h-8 text-xs"
            onClick={() => { addAgg(aggDraft); setAggDraft(''); }} disabled={!aggDraft.trim()}
            data-testid={`op-agg-add-btn-${index}`}>
            <Plus className="h-3 w-3" aria-hidden="true" />
          </Button>
          <span className="text-[10px] text-muted-foreground">
            <FormattedMessage id="team_creation.intake.opChain.addAgg" defaultMessage="Thêm cột tổng hợp" />
          </span>
        </div>
      </div>
    </div>
  );
}

// ── reconcile left_ref / right_ref + key picker (R-03a + R-3 choose-or-type key) +
// the đối-soát COMPARISON RULE (compare_fields + tolerance) as an EDITABLE form. The
// comparison-field chips + numeric tolerance render ONLY when the op already carries them
// (a match-only reconcile keeps the left/right/key-only form so its no-op round-trip stays
// IDENTITY — agentOpAdapter.canEditReconcile). EVERY onPatch spreads { ...op.params } so
// on_mismatch (and any other key the picker does not edit) rides along untouched. ──
export function ReconcilePicker({ index, op, columns, onPatch, onUploadHint }: PickerProps) {
  const intl = useIntl();
  const left = typeof op.params.left === 'string' ? op.params.left : '';
  const right = typeof op.params.right === 'string' ? op.params.right : '';
  const key = asStringList(op.params.key)[0] ?? '';
  // The đối-soát comparison rule — present only on a reconcile that compares values. Never
  // INJECTED when absent (a match-only reconcile must keep its left/right/key-only shape).
  const hasCompareFields = op.params.compare_fields !== undefined;
  const hasTolerance = op.params.tolerance !== undefined;
  const compareFields = asStringList(op.params.compare_fields);
  const tolerance = op.params.tolerance;
  const [compareDraft, setCompareDraft] = useState('');

  const addCompare = (col: string) => {
    const c = col.trim();
    if (!c || compareFields.includes(c)) return;
    onPatch({ ...op.params, compare_fields: [...compareFields, c] });
  };
  const removeCompare = (col: string) =>
    onPatch({ ...op.params, compare_fields: compareFields.filter((c) => c !== col) });

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1">
          <PickerLabel id="team_creation.intake.opChain.leftRef" defaultMessage="Nguồn trái (left_ref)" />
          <input
            className={INPUT_CLS}
            data-testid={`op-reconcile-left-${index}`}
            value={left}
            onChange={(e) => onPatch({ ...op.params, left: e.target.value })}
          />
        </label>
        <label className="flex flex-col gap-1">
          <PickerLabel id="team_creation.intake.opChain.rightRef" defaultMessage="Nguồn phải (right_ref)" />
          <input
            className={INPUT_CLS}
            data-testid={`op-reconcile-right-${index}`}
            value={right}
            onChange={(e) => onPatch({ ...op.params, right: e.target.value })}
          />
        </label>
        <ColumnCombobox
          labelId="team_creation.intake.opChain.reconcileKey"
          labelDefault={intl.formatMessage({ id: 'team_creation.intake.opChain.reconcileKey', defaultMessage: 'Khóa đối soát' })}
          testid={`op-reconcile-key-${index}`}
          value={key}
          suggestions={columns}
          onUploadHint={onUploadHint}
          onChange={(v) => onPatch({ ...op.params, key: v ? [v] : [] })}
        />
      </div>

      {/* đối-soát comparison rule — which value columns are compared. Removable chips +
          a choose-or-type add box (EXACTLY mirrors the GroupPicker `by` chip pattern). */}
      {hasCompareFields && (
        <div className="flex flex-col gap-1">
          <PickerLabel id="team_creation.intake.opChain.compareFields" defaultMessage="Cột so sánh (compare_fields)" />
          <div className="flex flex-col gap-1.5" data-testid={`op-reconcile-compare-${index}`}>
            {compareFields.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {compareFields.map((c) => (
                  <Badge key={c} variant="outline" className="text-[10px] px-1.5 py-0 gap-1" data-testid={`op-reconcile-compare-${index}-${c}`}>
                    {c}
                    <button type="button" onClick={() => removeCompare(c)} aria-label="remove-compare-field" className="hover:text-status-err-text">
                      <Trash2 className="h-2.5 w-2.5" aria-hidden="true" />
                    </button>
                  </Badge>
                ))}
              </div>
            )}
            <div className="flex items-end gap-2">
              <ColumnCombobox
                testid={`op-reconcile-compare-add-${index}`}
                value={compareDraft}
                suggestions={columns.filter((c) => !compareFields.includes(c))}
                onUploadHint={onUploadHint}
                onChange={(v) => { setCompareDraft(v); }}
              />
              <Button
                type="button" size="sm" variant="outline" className="h-8 text-xs"
                onClick={() => { addCompare(compareDraft); setCompareDraft(''); }} disabled={!compareDraft.trim()}
                data-testid={`op-reconcile-compare-add-btn-${index}`}
                aria-label="add-compare-field"
              >
                <Plus className="h-3 w-3" aria-hidden="true" />
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* numeric tolerance (the đối-soát dung sai) — rendered ONLY when present. */}
      {hasTolerance && (
        <label className="flex flex-col gap-1">
          <PickerLabel id="team_creation.intake.opChain.tolerance" defaultMessage="Dung sai (tolerance)" />
          <input
            className={INPUT_CLS}
            style={{ maxWidth: '12rem' }}
            data-testid={`op-reconcile-tolerance-${index}`}
            inputMode="decimal"
            value={tolerance === undefined || tolerance === null ? '' : String(tolerance)}
            onChange={(e) => {
              const n = Number(e.target.value);
              onPatch({ ...op.params, tolerance: Number.isFinite(n) ? n : op.params.tolerance });
            }}
          />
        </label>
      )}
    </div>
  );
}

// ── filter builder — Giữ/Xóa toggle + multi-condition, NO expression needed. ──
// Spec teams-new-filter-no-expression (R-1..R-4): the user expresses e.g. "xóa dòng có
// cột chứa CẢ 'A' VÀ 'B'" entirely from dropdowns — no regex, no `not(...)` negation.
// Emits {mode, match, conditions[]}; the raw `expr:` escape-hatch remains for rare cases.
type FilterCond = { column?: string; op?: string; value?: string; ci?: boolean };

// B0: a run-time parameter value is a bare ${name} identifier. The "Hỏi lúc chạy" toggle
// swaps a literal comparison value for ${slug(column)}; the backend then declares the
// matching source:"user" run-input (sync_user_param_inputs), so the run form asks the
// user for it and the interpreter substitutes it at run time.
const PARAM_RE = /^\$\{[A-Za-z_][A-Za-z0-9_]*\}$/;
function isRuntimeParam(v?: string): boolean { return !!v && PARAM_RE.test(v.trim()); }
function paramNameFor(column: string | undefined, i: number): string {
  const base = slugifyVi(column ?? '', `tham_so_${i + 1}`);
  return /^[a-z_]/.test(base) ? base : `p_${base}`;
}

const COND_OPS: { v: string; id: string; defaultMessage: string }[] = [
  { v: 'contains', id: 'team_creation.intake.filter.op.contains', defaultMessage: 'chứa' },
  { v: 'not_contains', id: 'team_creation.intake.filter.op.notContains', defaultMessage: 'không chứa' },
  { v: '==', id: 'team_creation.intake.filter.op.eq', defaultMessage: 'bằng' },
  { v: '!=', id: 'team_creation.intake.filter.op.ne', defaultMessage: 'khác' },
  { v: '>', id: 'team_creation.intake.filter.op.gt', defaultMessage: 'lớn hơn' },
  { v: '>=', id: 'team_creation.intake.filter.op.ge', defaultMessage: 'lớn hơn hoặc bằng' },
  { v: '<', id: 'team_creation.intake.filter.op.lt', defaultMessage: 'nhỏ hơn' },
  { v: '<=', id: 'team_creation.intake.filter.op.le', defaultMessage: 'nhỏ hơn hoặc bằng' },
  { v: 'startswith', id: 'team_creation.intake.filter.op.startswith', defaultMessage: 'bắt đầu bằng' },
  { v: 'in', id: 'team_creation.intake.filter.op.inset', defaultMessage: 'thuộc danh sách' },
];
const CI_OPS = new Set(['contains', 'not_contains', 'startswith']);

export function FilterPicker({ index, op, columns, onPatch }: PickerProps) {
  const intl = useIntl();
  const params = op.params as Record<string, unknown>;
  // Coerce defensively: persisted/LLM-generated params may carry a non-object entry
  // (null / string) in `conditions`. Keep only object entries so reading `.column` etc.
  // below can never throw at render (the recurring white-screen class). Mirrors the BE
  // `_compose_one`, which likewise skips non-dict conditions.
  const structured = Array.isArray(params.conditions)
    ? (params.conditions as unknown[]).filter(
        (c): c is FilterCond => typeof c === 'object' && c !== null,
      )
    : null;
  const legacyPredicate = typeof params.predicate === 'string' ? params.predicate : '';
  // A legacy {column,predicate}/expr filter opens the raw editor (never silently
  // reinterpreted); a structured or fresh op uses the no-expression builder.
  const [showRaw, setShowRaw] = useState(!structured && legacyPredicate.trim() !== '');

  const mode: 'keep' | 'drop' = params.mode === 'drop' ? 'drop' : 'keep';
  const match: 'all' | 'any' = params.match === 'any' ? 'any' : 'all';
  const conditions: FilterCond[] = structured && structured.length
    ? structured
    : [{ column: typeof params.column === 'string' ? params.column : '', op: 'contains', value: '', ci: true }];

  const write = (m: 'keep' | 'drop', mt: 'all' | 'any', conds: FilterCond[]) => {
    const cleaned: Record<string, unknown> = { ...params };
    delete cleaned.column;      // structured form supersedes the legacy single-condition keys
    delete cleaned.predicate;
    onPatch({ ...cleaned, mode: m, match: mt, conditions: conds });
  };
  const setCond = (i: number, patch: Partial<FilterCond>) =>
    write(mode, match, conditions.map((c, j) => (j === i ? { ...c, ...patch } : c)));

  return (
    <div className="space-y-2">
      {!showRaw && (
        <div className="space-y-2">
          {/* R-1: Giữ / Xóa */}
          <div className="flex items-center gap-3 text-[13px]">
            <PickerLabel id="team_creation.intake.filter.action" defaultMessage="Hành động" />
            <label className="flex items-center gap-1">
              <input type="radio" data-testid={`op-filter-mode-keep-${index}`} checked={mode === 'keep'}
                onChange={() => write('keep', match, conditions)} />
              <FormattedMessage id="team_creation.intake.filter.keep" defaultMessage="Giữ dòng khớp" />
            </label>
            <label className="flex items-center gap-1">
              <input type="radio" data-testid={`op-filter-mode-drop-${index}`} checked={mode === 'drop'}
                onChange={() => write('drop', match, conditions)} />
              <FormattedMessage id="team_creation.intake.filter.drop" defaultMessage="Xóa dòng khớp" />
            </label>
          </div>
          {/* R-2: VÀ / HOẶC (only when >1 condition) */}
          {conditions.length > 1 && (
            <div className="flex items-center gap-2 text-[13px]">
              <FormattedMessage id="team_creation.intake.filter.when" defaultMessage="Khi" />
              <Select value={match} onValueChange={(v) => write(mode, v === 'any' ? 'any' : 'all', conditions)}>
                <SelectTrigger className={SELECT_CLS} data-testid={`op-filter-match-${index}`}>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">{intl.formatMessage({ id: 'team_creation.intake.filter.matchAll', defaultMessage: 'TẤT CẢ' })}</SelectItem>
                  <SelectItem value="any">{intl.formatMessage({ id: 'team_creation.intake.filter.matchAny', defaultMessage: 'BẤT KỲ' })}</SelectItem>
                </SelectContent>
              </Select>
              <FormattedMessage id="team_creation.intake.filter.conditionsTrue" defaultMessage="điều kiện đúng" />
            </div>
          )}
          {conditions.map((c, i) => (
            <div key={i} className="flex flex-wrap items-end gap-2">
              {/* No per-field upload CTA: it is the only variable-height item and broke the
                * row's items-end baseline (the reported misaligned-UI bug). The step-level
                * sample-upload CTA already offers the upload. */}
              <ColumnCombobox labelId="team_creation.intake.opChain.filterColumn"
                labelDefault={intl.formatMessage({ id: 'team_creation.intake.opChain.filterColumn', defaultMessage: 'Cột' })}
                testid={`op-filter-column-${index}-${i}`} value={c.column ?? ''} suggestions={columns}
                onChange={(v) => setCond(i, { column: v })} />
              <label className="flex flex-col gap-1" htmlFor={`op-filter-op-${index}-${i}`}>
                <PickerLabel id="team_creation.intake.opChain.filterOp" defaultMessage="Phép so sánh" />
                <Select value={c.op ?? 'contains'} onValueChange={(v) => setCond(i, { op: v })}>
                  <SelectTrigger id={`op-filter-op-${index}-${i}`} className={SELECT_CLS} data-testid={`op-filter-op-${index}-${i}`}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {COND_OPS.map((o) => (
                      <SelectItem key={o.v} value={o.v}>{intl.formatMessage({ id: o.id, defaultMessage: o.defaultMessage })}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </label>
              <div className="flex flex-col gap-1">
                <div className="flex items-center gap-2">
                  <PickerLabel id="team_creation.intake.opChain.filterValue" defaultMessage="Giá trị" />
                  <label className="flex items-center gap-1 text-[12px]">
                    <input type="checkbox" data-testid={`op-filter-runtime-${index}-${i}`}
                      checked={isRuntimeParam(c.value)}
                      onChange={(e) => setCond(i, { value: e.target.checked ? `\${${paramNameFor(c.column, i)}}` : '' })} />
                    <FormattedMessage id="team_creation.intake.filter.askAtRun" defaultMessage="Hỏi lúc chạy" />
                  </label>
                </div>
                {isRuntimeParam(c.value) ? (
                  <div className="text-[13px] px-2 py-1 rounded-md bg-accent-soft text-ink"
                    data-testid={`op-filter-param-${index}-${i}`}>
                    <code>{c.value}</code>{' '}
                    <span className="text-muted-foreground">
                      <FormattedMessage id="team_creation.intake.filter.askAtRunHint"
                        defaultMessage="— người dùng nhập khi chạy" />
                    </span>
                  </div>
                ) : (
                  <input className={INPUT_CLS} data-testid={`op-filter-value-${index}-${i}`} value={c.value ?? ''}
                    onChange={(e) => setCond(i, { value: e.target.value })} />
                )}
              </div>
              {CI_OPS.has(c.op ?? 'contains') && (
                <label className="flex items-center gap-1 text-[12px] pb-1">
                  <input type="checkbox" data-testid={`op-filter-ci-${index}-${i}`} checked={c.ci !== false}
                    onChange={(e) => setCond(i, { ci: e.target.checked })} />
                  <FormattedMessage id="team_creation.intake.filter.ignoreCase" defaultMessage="bỏ qua hoa/thường" />
                </label>
              )}
              {conditions.length > 1 && (
                <button type="button" data-testid={`op-filter-remove-${index}-${i}`}
                  onClick={() => write(mode, match, conditions.filter((_, j) => j !== i))}
                  className="pb-1 text-muted-foreground hover:text-status-err"
                  aria-label={intl.formatMessage({ id: 'team_creation.intake.filter.removeCondition', defaultMessage: 'Xóa điều kiện' })}>
                  <Trash2 size={15} />
                </button>
              )}
            </div>
          ))}
          <button type="button" data-testid={`op-filter-add-${index}`}
            onClick={() => write(mode, match, [...conditions, { column: '', op: 'contains', value: '', ci: true }])}
            className="flex items-center gap-1 text-[12px] text-accent hover:underline">
            <Plus size={13} /> <FormattedMessage id="team_creation.intake.filter.addCondition" defaultMessage="Thêm điều kiện" />
          </button>
        </div>
      )}
      {showRaw && (
        <label className="flex flex-col gap-1 flex-1 min-w-[180px]">
          <PickerLabel id="team_creation.intake.opChain.rawExpr" defaultMessage="Biểu thức (nâng cao)" />
          <input className={INPUT_CLS} data-testid={`op-filter-raw-${index}`} value={legacyPredicate}
            placeholder="expr: CL != 0" onChange={(e) => onPatch({ ...params, predicate: e.target.value })} />
        </label>
      )}
      <button type="button" className="text-[11px] text-accent underline-offset-2 hover:underline"
        data-testid={`op-filter-toggle-raw-${index}`} onClick={() => setShowRaw((v) => !v)}>
        {showRaw
          ? <FormattedMessage id="team_creation.intake.opChain.useGuided" defaultMessage="Dùng trình tạo có hướng dẫn" />
          : <FormattedMessage id="team_creation.intake.opChain.useRaw" defaultMessage="Nhập biểu thức nâng cao" />}
      </button>
    </div>
  );
}

