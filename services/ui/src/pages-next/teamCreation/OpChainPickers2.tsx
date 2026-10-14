// Op-chain derive / pivot / raw pickers (R-03a) — split from OpChainPickers.tsx so
// each file stays under the 500-LOC guardrail. R-3 column-aware: the derive chips +
// pivot role lists draw from the per-step suggestions (sampled ∪ upstream outputs).
import { useCallback, useMemo, useRef } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import type { IntakeTransform } from '@/lib/api';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { INPUT_CLS, PickerLabel } from './opChainUi';
import { ColumnCombobox } from './OpRowParts';
import { PIVOT_AGG_FUNCS, asStringList, dateColumnsInExpr, firstDerivation, type PickerProps } from './pickerShared';
import exprVocabulary from '@/generated/exprVocabulary.json';

// Reference a column inside a FREE expression token (chip insert): a clean ASCII
// identifier stays bare; anything else (spaces / Vietnamese "Ký hiệu HĐ") becomes
// col['…'] — the per-row dict the derive op binds — so it is always valid. (Over-quoting
// a unicode-but-identifier name is harmless: col['Số'] evaluates the same as Số.)
const colToken = (c: string) => (/^[A-Za-z_$][\w$]*$/.test(c) ? c : `col[${JSON.stringify(c)}]`);

// ── derive picker (R-03a): new column name + a safe expression, with column-aware
// hints from the sampled columns. The op (`derive_column`) evaluates the expr per row
// through the hardened expr_engine (NEVER raw eval) — e.g. the đối-soát `CL = Tien_x -
// Tien_y` after an outer-join. Guided primary (named column + expr) with the SAME field
// the accountant types into Excel; the chips insert a column token at the caret so the
// expression always references a REAL column (no typo → silent run failure). A raw-
// expression escape-hatch (mirrors the FilterPicker toggle) lets the accountant paste a
// longer Excel-style formula into a wider field. EITHER path writes the SAME canonical
// `params.derivations = [{as, expr}]` (the only shape the build relies on). ──
// Cách tính: nối chuỗi (Excel &), cộng/trừ/nhân/chia 2 cột, hoặc biểu thức tự do.
const DERIVE_KINDS: { v: string; id: string; defaultMessage: string }[] = [
  { v: 'concat', id: 'team_creation.intake.derive.kind.concat', defaultMessage: 'Nối chuỗi' },
  { v: 'add', id: 'team_creation.intake.derive.kind.add', defaultMessage: 'Cộng (+)' },
  { v: 'sub', id: 'team_creation.intake.derive.kind.sub', defaultMessage: 'Trừ (−)' },
  { v: 'mul', id: 'team_creation.intake.derive.kind.mul', defaultMessage: 'Nhân (×)' },
  { v: 'div', id: 'team_creation.intake.derive.kind.div', defaultMessage: 'Chia (÷)' },
  { v: 'expr', id: 'team_creation.intake.derive.kind.expr', defaultMessage: 'Biểu thức tự do' },
];

export function DerivePicker({ index, op, columns, columnLabels, columnMeta, onPatch }: PickerProps) {
  const intl = useIntl();
  const p = op.params as Record<string, unknown>;
  const legacy = useMemo(() => firstDerivation(p), [p]);
  const asName = typeof p.as === 'string' ? p.as : legacy.as;
  const kindRaw = typeof p.kind === 'string' ? p.kind : '';
  const left = typeof p.left === 'string' ? p.left : '';
  const right = typeof p.right === 'string' ? p.right : '';
  const sep = typeof p.sep === 'string' ? p.sep : '';
  const expr = legacy.expr || (typeof p.expr === 'string' ? p.expr : '');
  // Free (typed) mode when kind=expr OR a legacy expr/derivations exists with no kind;
  // a fresh op defaults to the no-typing builder (concat).
  const isLegacyFree = !kindRaw && (legacy.expr !== '' || Array.isArray(p.derivations));
  const kind = kindRaw === 'expr' || kindRaw === 'free' || isLegacyFree ? 'expr' : kindRaw || 'concat';

  const rawRef = useRef<HTMLTextAreaElement | null>(null);

  // ── Date format of the time columns this formula reads (spec derive-date-format R-5) ──
  // The ONLY extra thing a user fills in when a free expression computes with time. The
  // flagged set is the union of: what the formula itself reads through a `dt_*` call (the
  // same deterministic rule the backend applies), the LLM's `date_columns` hint, and any
  // column the backend reported as missing a format (`missing_date_formats`, spec OQ-1).
  const columnFormats = (p.column_formats && typeof p.column_formats === 'object'
    ? p.column_formats : {}) as Record<string, unknown>;
  const dateCols = useMemo(() => {
    const out: string[] = [];
    const seen = new Set<string>();
    for (const name of [
      ...dateColumnsInExpr(expr),
      ...asStringList(p.date_columns),
      ...asStringList(p.missing_date_formats),
    ]) {
      if (!seen.has(name)) { seen.add(name); out.push(name); }
    }
    return out;
  }, [expr, p.date_columns, p.missing_date_formats]);

  const setColumnFormat = (column: string, value: string) => {
    const next: Record<string, unknown> = { ...columnFormats };
    if (value.trim()) next[column] = value;
    else delete next[column];
    onPatch({ ...p, as: asName, kind: 'expr', expr, column_formats: next });
  };

  const writeStructured = (patch: Partial<{ as: string; kind: string; left: string; right: string; sep: string }>) =>
    onPatch({
      as: patch.as ?? asName,
      kind: patch.kind ?? (kind === 'expr' ? 'concat' : kind),
      left: patch.left ?? left, right: patch.right ?? right, sep: patch.sep ?? sep,
    });
  const writeFree = (nextExpr: string, nextAs?: string) =>
    onPatch({ as: nextAs ?? asName, kind: 'expr', expr: nextExpr });
  const onKind = (k: string) => (k === 'expr' ? writeFree(expr) : writeStructured({ kind: k }));
  const setAs = (v: string) => (kind === 'expr' ? writeFree(expr, v) : writeStructured({ as: v }));

  // Free-mode chip: insert a (space-safe) column token at the caret of the expr textarea.
  const insertColumn = useCallback((c: string) => {
    const tok = colToken(c);
    const el = rawRef.current;
    if (!el) { writeFree((expr ? `${expr} ` : '') + tok); return; }
    const start = el.selectionStart ?? expr.length;
    const end = el.selectionEnd ?? expr.length;
    writeFree(expr.slice(0, start) + tok + expr.slice(end));
    requestAnimationFrame(() => { el.focus(); const pos = start + tok.length; el.setSelectionRange(pos, pos); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expr, asName]);

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1">
          <PickerLabel id="team_creation.intake.opChain.deriveField" defaultMessage="Tên cột mới" />
          <input className={INPUT_CLS} data-testid={`op-derive-field-${index}`} value={asName}
            placeholder="MAP" onChange={(e) => setAs(e.target.value)} />
        </label>
        <div className="flex flex-col gap-1">
          <PickerLabel id="team_creation.intake.derive.kind" defaultMessage="Cách tính" />
          <Select value={kind} onValueChange={onKind}>
            <SelectTrigger className="h-8 w-auto text-xs" data-testid={`op-derive-kind-${index}`}
              aria-label={intl.formatMessage({ id: 'team_creation.intake.derive.kind', defaultMessage: 'Cách tính' })}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {DERIVE_KINDS.map((k) => (
                <SelectItem key={k.v} value={k.v}>{intl.formatMessage({ id: k.id, defaultMessage: k.defaultMessage })}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      {kind !== 'expr' && (
        <div className="flex flex-wrap items-end gap-2">
          <ColumnCombobox labelId="team_creation.intake.derive.left"
            labelDefault={intl.formatMessage({ id: 'team_creation.intake.derive.left', defaultMessage: 'Cột 1' })}
            testid={`op-derive-left-${index}`} value={left} suggestions={columns} suggestionLabels={columnLabels}
            onChange={(v) => writeStructured({ left: v })} />
          {kind === 'concat' && (
            <label className="flex flex-col gap-1">
              <PickerLabel id="team_creation.intake.derive.sep" defaultMessage="Dấu nối (tuỳ chọn)" />
              <input className={INPUT_CLS} data-testid={`op-derive-sep-${index}`} value={sep}
                placeholder="-" style={{ maxWidth: '5rem' }} onChange={(e) => writeStructured({ sep: e.target.value })} />
            </label>
          )}
          <ColumnCombobox labelId="team_creation.intake.derive.right"
            labelDefault={intl.formatMessage({ id: 'team_creation.intake.derive.right', defaultMessage: 'Cột 2' })}
            testid={`op-derive-right-${index}`} value={right} suggestions={columns} suggestionLabels={columnLabels}
            onChange={(v) => writeStructured({ right: v })} />
        </div>
      )}

      {kind === 'expr' && (
        <>
          <label className="flex flex-col gap-1">
            <PickerLabel id="team_creation.intake.opChain.deriveExpr" defaultMessage="Công thức (biểu thức)" />
            <textarea ref={rawRef}
              className={`${INPUT_CLS} h-auto min-h-[3rem] py-1.5 font-mono leading-snug resize-y`}
              data-testid={`op-derive-expr-${index}`} value={expr} placeholder="Tien_x - Tien_y"
              onChange={(e) => writeFree(e.target.value)} />
          </label>
          <details className="rounded border border-line-soft bg-paper-2 px-2 py-1 text-[10px] text-muted-foreground"
            data-testid={`op-derive-vocabulary-${index}`}>
            <summary className="cursor-pointer text-ink">Từ vựng biểu thức an toàn · v{exprVocabulary.language_version}</summary>
            <div className="mt-1 flex flex-wrap gap-1">
              {Object.entries(exprVocabulary.functions).map(([name, entry]) => (
                <code key={name} title={entry.description_vi}>{entry.signature}</code>
              ))}
            </div>
          </details>
          {columns.length > 0 && (
            <div className="flex flex-wrap items-center gap-1" data-testid={`op-derive-columns-${index}`}>
              <span className="text-[10px] text-muted-foreground mr-1">
                <FormattedMessage id="team_creation.intake.opChain.insertColumn" defaultMessage="Chèn cột:" />
              </span>
              {columns.map((c) => (
                <button key={c} type="button"
                  className="rounded border border-line-soft bg-paper px-1.5 py-0.5 text-[10px] text-ink hover:bg-paper-2"
                  data-testid={`op-derive-col-${index}-${c}`} onClick={() => insertColumn(c)}>
                  {c}
                </button>
              ))}
            </div>
          )}

          {/* Date format per time column the formula reads (R-5/R-6). A column that is
              already a REAL date in the file needs none → input disabled + auto note. */}
          {dateCols.length > 0 && (
            <div className="flex flex-wrap items-end gap-2" data-testid={`op-derive-date-formats-${index}`}>
              {dateCols.map((c) => {
                const isReal = columnMeta?.[c]?.is_datetime === true;
                const value = typeof columnFormats[c] === 'string' ? (columnFormats[c] as string) : '';
                return (
                  <label key={c} className="flex flex-col gap-1">
                    <span className="text-[10px] text-muted-foreground">
                      <FormattedMessage
                        id="team_creation.intake.derive.dateFormatFor"
                        defaultMessage="Định dạng ngày · {column}"
                        values={{ column: c }}
                      />
                    </span>
                    <input
                      className={INPUT_CLS}
                      data-testid={`op-derive-date-format-${index}-${c}`}
                      value={isReal ? '' : value}
                      disabled={isReal}
                      placeholder={isReal
                        ? intl.formatMessage({ id: 'team_creation.intake.derive.dateFormatAuto', defaultMessage: 'Tự nhận từ tệp' })
                        : 'dd/MM/yyyy HH:mm:ss'}
                      aria-label={intl.formatMessage(
                        { id: 'team_creation.intake.derive.dateFormatFor', defaultMessage: 'Định dạng ngày · {column}' },
                        { column: c },
                      )}
                      style={{ maxWidth: '12rem' }}
                      onChange={(e) => setColumnFormat(c, e.target.value)}
                    />
                  </label>
                );
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
}

// ── normalize picker (R-03a): pick ONE column + one or more no-typing cleanups — the
// messy-Excel fixes the real đối-soát exports need (Chuẩn hóa ngày → dd/MM/yyyy, bỏ dấu
// nháy đầu ', cắt khoảng trắng, CHỮ HOA/thường, bỏ số 0 đầu). This is exactly the BRD
// step "Chuẩn hóa ngày: Cột E → dd/MM/yyyy" the user could NOT express before (no
// builder, and the messy '17/05/2026 08:00:38' needed apostrophe+time stripping).
// Writes the canonical `params = {field, ops:[...], date_format?}` the build lowers to a
// `normalize` transform rule. Guided-only — nothing to type but the (optional) date
// format. ──
const NORMALIZE_OPS: { v: string; id: string; defaultMessage: string }[] = [
  { v: 'date', id: 'team_creation.intake.normalize.op.date', defaultMessage: 'Chuẩn hóa ngày' },
  { v: 'strip_apostrophe', id: 'team_creation.intake.normalize.op.apostrophe', defaultMessage: "Bỏ dấu nháy đầu (')" },
  { v: 'trim', id: 'team_creation.intake.normalize.op.trim', defaultMessage: 'Cắt khoảng trắng' },
  { v: 'upper', id: 'team_creation.intake.normalize.op.upper', defaultMessage: 'CHỮ HOA' },
  { v: 'lower', id: 'team_creation.intake.normalize.op.lower', defaultMessage: 'chữ thường' },
  { v: 'lstrip_zeros', id: 'team_creation.intake.normalize.op.zeros', defaultMessage: 'Bỏ số 0 ở đầu' },
];

export function NormalizePicker({ index, op, columns, onPatch }: PickerProps) {
  const intl = useIntl();
  const p = op.params as Record<string, unknown>;
  const field = typeof p.field === 'string' ? p.field : (typeof p.column === 'string' ? p.column : '');
  const ops = asStringList(p.ops);
  const dateFormat = typeof p.date_format === 'string' ? p.date_format : '';

  // EITHER edit writes the WHOLE canonical params so the build never sees a half-shape;
  // date_format rides only while the `date` cleanup is selected.
  const write = (patch: Partial<{ field: string; ops: string[]; date_format: string }>) => {
    const nextOps = patch.ops ?? ops;
    const next: Record<string, unknown> = { field: patch.field ?? field, ops: nextOps };
    const fmt = patch.date_format ?? dateFormat;
    if (nextOps.includes('date') && fmt) next.date_format = fmt;
    onPatch(next);
  };
  const toggle = (v: string) =>
    write({ ops: ops.includes(v) ? ops.filter((o) => o !== v) : [...ops, v] });

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-end gap-2">
        <ColumnCombobox labelId="team_creation.intake.normalize.field"
          labelDefault={intl.formatMessage({ id: 'team_creation.intake.normalize.field', defaultMessage: 'Cột cần chuẩn hóa' })}
          testid={`op-normalize-field-${index}`} value={field} suggestions={columns}
          onChange={(v) => write({ field: v })} />
      </div>
      <fieldset className="flex flex-wrap gap-x-4 gap-y-1" data-testid={`op-normalize-ops-${index}`}>
        {NORMALIZE_OPS.map((o) => (
          <label key={o.v} className="flex items-center gap-1.5 text-xs text-ink">
            <input type="checkbox" checked={ops.includes(o.v)}
              data-testid={`op-normalize-op-${index}-${o.v}`} onChange={() => toggle(o.v)} />
            <FormattedMessage id={o.id} defaultMessage={o.defaultMessage} />
          </label>
        ))}
      </fieldset>
      {ops.includes('date') && (
        <label className="flex flex-col gap-1">
          <PickerLabel id="team_creation.intake.normalize.dateFormat" defaultMessage="Định dạng ngày (vd dd/MM/yyyy)" />
          <input className={INPUT_CLS} data-testid={`op-normalize-format-${index}`}
            value={dateFormat} placeholder="dd/MM/yyyy" style={{ maxWidth: '12rem' }}
            onChange={(e) => write({ date_format: e.target.value })} />
        </label>
      )}
    </div>
  );
}

// ── pivot picker (R-03a): index / columns / values chosen from the sampled columns,
// plus the aggfunc. Builds the `pivot` op's cross-tab (pandas pivot_table, flattened).
// Each of index/columns/values is a multi-select of REAL columns; a column may sit in
// only one role (the op fail-closes on a column used twice), so a chip is shown under
// exactly one group. Guided-only (no raw escape needed — it is three column lists). ──
export function PivotPicker({ index, op, columns, onPatch }: PickerProps) {
  const intl = useIntl();
  const idx = asStringList(op.params.index);
  const cols = asStringList(op.params.columns);
  const vals = asStringList(op.params.values);
  const aggfunc = typeof op.params.aggfunc === 'string' ? op.params.aggfunc : 'sum';

  // A column already used in another pivot role is disabled in the other groups, so the
  // user cannot pick a column twice (which the op rejects). Returns the role or null.
  const roleOf = useCallback(
    (c: string): 'index' | 'columns' | 'values' | null => {
      if (idx.includes(c)) return 'index';
      if (cols.includes(c)) return 'columns';
      if (vals.includes(c)) return 'values';
      return null;
    },
    [idx, cols, vals],
  );

  const toggle = (role: 'index' | 'columns' | 'values', c: string, checked: boolean) => {
    const cur = role === 'index' ? idx : role === 'columns' ? cols : vals;
    const next = checked ? [...cur, c] : cur.filter((x) => x !== c);
    onPatch({ ...op.params, [role]: next });
  };

  const group = (role: 'index' | 'columns' | 'values', labelId: string, labelMsg: string) => (
    <div className="flex flex-col gap-1">
      <PickerLabel id={labelId} defaultMessage={labelMsg} />
      <div className="flex flex-wrap gap-2" data-testid={`op-pivot-${role}-${index}`}>
        {columns.length === 0 && <span className="text-xs text-muted-foreground">—</span>}
        {columns.map((c) => {
          const owner = roleOf(c);
          const mine = owner === role;
          const takenElsewhere = owner !== null && !mine;
          return (
            <label
              key={c}
              className={`flex items-center gap-1 text-xs ${takenElsewhere ? 'opacity-40' : 'text-ink'}`}
            >
              <input
                type="checkbox"
                checked={mine}
                disabled={takenElsewhere}
                onChange={(e) => toggle(role, c, e.target.checked)}
                data-testid={`op-pivot-${role}-${index}-${c}`}
              />
              {c}
            </label>
          );
        })}
      </div>
    </div>
  );

  return (
    <div className="space-y-2">
      {group('index', 'team_creation.intake.opChain.pivotIndex', intl.formatMessage({ id: 'team_creation.intake.opChain.pivotIndex', defaultMessage: 'Hàng (index)' }))}
      {group('columns', 'team_creation.intake.opChain.pivotColumns', intl.formatMessage({ id: 'team_creation.intake.opChain.pivotColumns', defaultMessage: 'Cột trải ngang (columns)' }))}
      {group('values', 'team_creation.intake.opChain.pivotValues', intl.formatMessage({ id: 'team_creation.intake.opChain.pivotValues', defaultMessage: 'Giá trị (values)' }))}
      <label className="flex flex-col gap-1" htmlFor={`op-pivot-aggfunc-${index}`}>
        <PickerLabel id="team_creation.intake.opChain.pivotAggfunc" defaultMessage="Hàm tổng hợp" />
        <Select value={aggfunc} onValueChange={(v) => onPatch({ ...op.params, aggfunc: v })}>
          <SelectTrigger
            id={`op-pivot-aggfunc-${index}`}
            className="h-8 w-auto text-xs"
            data-testid={`op-pivot-aggfunc-${index}`}
            aria-label={intl.formatMessage({ id: 'team_creation.intake.opChain.pivotAggfunc', defaultMessage: 'Hàm tổng hợp' })}
          >
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {PIVOT_AGG_FUNCS.map((f) => <SelectItem key={f} value={f}>{f}</SelectItem>)}
          </SelectContent>
        </Select>
      </label>
    </div>
  );
}

// ── unpivot picker (pandas melt — wide-to-long): pick id_vars (kept as identifiers)
// + value_vars (columns unfolded into rows; empty = auto = every non-id column) + the
// output column names + dropna. A column may sit in only ONE role (id XOR value — the
// op fail-closes on overlap), so a chip is disabled in the other group. Same friendly-
// first shape as the PivotPicker. Guided-only (no raw escape needed — five simple fields).
export function UnpivotPicker({ index, op, columns, onPatch }: PickerProps) {
  const intl = useIntl();
  const idVars = asStringList(op.params.id_vars);
  const valueVars = asStringList(op.params.value_vars);
  const varName = typeof op.params.var_name === 'string' ? op.params.var_name : '';
  const valueName = typeof op.params.value_name === 'string' ? op.params.value_name : '';
  const dropna = op.params.dropna !== false; // default true (op default)

  // A column already picked as id_var is disabled under value_vars (and vice versa) so
  // the user cannot pick a column twice — the op rejects overlapping roles.
  const roleOf = useCallback(
    (c: string): 'id_vars' | 'value_vars' | null => {
      if (idVars.includes(c)) return 'id_vars';
      if (valueVars.includes(c)) return 'value_vars';
      return null;
    },
    [idVars, valueVars],
  );

  const toggle = (role: 'id_vars' | 'value_vars', c: string, checked: boolean) => {
    const cur = role === 'id_vars' ? idVars : valueVars;
    const next = checked ? [...cur, c] : cur.filter((x) => x !== c);
    onPatch({ ...op.params, [role]: next });
  };

  const group = (role: 'id_vars' | 'value_vars', labelId: string, labelMsg: string) => (
    <div className="flex flex-col gap-1">
      <PickerLabel id={labelId} defaultMessage={labelMsg} />
      <div className="flex flex-wrap gap-2" data-testid={`op-unpivot-${role}-${index}`}>
        {columns.length === 0 && <span className="text-xs text-muted-foreground">—</span>}
        {columns.map((c) => {
          const owner = roleOf(c);
          const mine = owner === role;
          const takenElsewhere = owner !== null && !mine;
          return (
            <label
              key={c}
              className={`flex items-center gap-1 text-xs ${takenElsewhere ? 'opacity-40' : 'text-ink'}`}
            >
              <input
                type="checkbox"
                checked={mine}
                disabled={takenElsewhere}
                onChange={(e) => toggle(role, c, e.target.checked)}
                data-testid={`op-unpivot-${role}-${index}-${c}`}
              />
              {c}
            </label>
          );
        })}
      </div>
    </div>
  );

  return (
    <div className="space-y-2">
      {group(
        'id_vars',
        'team_creation.intake.opChain.unpivotIdVars',
        intl.formatMessage({ id: 'team_creation.intake.opChain.unpivotIdVars', defaultMessage: 'Cột định danh (giữ nguyên)' }),
      )}
      {group(
        'value_vars',
        'team_creation.intake.opChain.unpivotValueVars',
        intl.formatMessage({ id: 'team_creation.intake.opChain.unpivotValueVars', defaultMessage: 'Cột cần bung (để trống = tất cả cột còn lại)' }),
      )}
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1" htmlFor={`op-unpivot-var-name-${index}`}>
          <PickerLabel id="team_creation.intake.opChain.unpivotVarName" defaultMessage="Tên cột chứa tên cột gốc" />
          <input
            id={`op-unpivot-var-name-${index}`}
            className={INPUT_CLS}
            data-testid={`op-unpivot-var-name-${index}`}
            value={varName}
            placeholder="variable"
            onChange={(e) => onPatch({ ...op.params, var_name: e.target.value })}
          />
        </label>
        <label className="flex flex-col gap-1" htmlFor={`op-unpivot-value-name-${index}`}>
          <PickerLabel id="team_creation.intake.opChain.unpivotValueName" defaultMessage="Tên cột chứa giá trị" />
          <input
            id={`op-unpivot-value-name-${index}`}
            className={INPUT_CLS}
            data-testid={`op-unpivot-value-name-${index}`}
            value={valueName}
            placeholder="value"
            onChange={(e) => onPatch({ ...op.params, value_name: e.target.value })}
          />
        </label>
        <label className="flex items-center gap-1 text-xs text-ink self-end pb-1">
          <input
            type="checkbox"
            checked={dropna}
            data-testid={`op-unpivot-dropna-${index}`}
            onChange={(e) => onPatch({ ...op.params, dropna: e.target.checked })}
          />
          <FormattedMessage
            id="team_creation.intake.opChain.unpivotDropna"
            defaultMessage="Bỏ dòng có ô rỗng (NaN)"
          />
        </label>
      </div>
    </div>
  );
}

// ── report picker (spec intake-naming-report-projection R-2): pick the OUTPUT column
// projection from the REAL upstream columns + the result filename. A column currently
// projected but NOT in the upstream columns (a phantom like a business name the plan
// meant to derive but no op produced — e.g. Thu_Bravo) is shown as a REMOVABLE warn-chip
// so the user can drop it and pick a real column. The report op only PROJECTS (no rename)
// — a pretty output header is a rename step upstream, not here. onPatch spreads op.params
// so format rides along untouched. ──
// ── raw escape-hatch for unhandled ops (R-03a): field + expr, raw. ──
export function RawParams({ index, op, onPatch }: { index: number; op: IntakeTransform; onPatch: (p: Record<string, unknown>) => void }) {
  const field = typeof op.params.field === 'string' ? op.params.field : '';
  const expr = typeof op.params.expr === 'string' ? op.params.expr : '';
  return (
    <div className="flex flex-wrap items-end gap-2">
      <label className="flex flex-col gap-1">
        <PickerLabel id="team_creation.intake.opChain.deriveField" defaultMessage="Tên cột mới" />
        <input
          className={INPUT_CLS}
          data-testid={`op-derive-field-${index}`}
          value={field}
          onChange={(e) => onPatch({ ...op.params, field: e.target.value })}
        />
      </label>
      <label className="flex flex-col gap-1 flex-1 min-w-[180px]">
        <PickerLabel id="team_creation.intake.opChain.rawExpr" defaultMessage="Biểu thức (nâng cao)" />
        <input
          className={INPUT_CLS}
          data-testid={`op-derive-expr-${index}`}
          value={expr}
          placeholder="Tien_BI - Tien_CQT"
          onChange={(e) => onPatch({ ...op.params, expr: e.target.value })}
        />
      </label>
    </div>
  );
}

