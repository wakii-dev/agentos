import { FormattedMessage } from 'react-intl';
import { AlertTriangle } from 'lucide-react';
import type {
  AgentSpec,
  SpecInput,
  SpecOutput,
  SpecOperation,
  SpecAcceptanceCriterion,
} from '@/types/agent-spec';

// Read-only "Đầu vào → Thao tác → Đầu ra" presentation of an agent spec (R-04/R-06).
// Editing lives in the Đặc tả tab (AgentSpecForm); this component never mutates.

function asString(v: unknown): string | undefined {
  if (v === undefined || v === null) return undefined;
  if (Array.isArray(v)) return v.map((x) => String(x)).join(', ');
  if (typeof v === 'object') return JSON.stringify(v);
  return String(v);
}

function asArray(v: unknown): unknown[] {
  return Array.isArray(v) ? v : [];
}

/** Summarize a transform op's rules into a readable Vietnamese phrase. */
function describeTransform(params: Record<string, unknown>): string {
  const rules = asArray(params.rules);
  const seen = new Set<string>();
  const out: string[] = [];
  const add = (s: string) => { if (!seen.has(s)) { seen.add(s); out.push(s); } };
  for (const r of rules) {
    const type = (r as Record<string, unknown>)?.type;
    switch (type) {
      case 'drop_rows':
      case 'keep_rows':
        add('Lọc bản ghi'); break;
      case 'rename':
        add('Đổi tên cột'); break;
      case 'cast':
        add('Chuyển kiểu'); break;
      case 'dedupe':
        add('Khử trùng lặp'); break;
      default:
        if (typeof type === 'string' && type) add(type);
    }
  }
  return out.length > 0 ? out.join(', ') : 'Biến đổi dữ liệu';
}

/** Generate a one-sentence Vietnamese description from an op kind + params
 *  (R-04 fallback when op.description is absent). */
export function describeOp(kind: string, params: Record<string, unknown> = {}): string {
  switch (kind) {
    case 'merge': {
      const parts = asString(params.expected_parts);
      const dedupe = params.dedupe_key;
      const keys = Array.isArray(dedupe) ? dedupe.join(', ') : asString(dedupe);
      const base = parts ? `Gộp ${parts} file` : 'Gộp nhiều file';
      return keys ? `${base}, khử trùng lặp theo ${keys}` : base;
    }
    case 'transform':
      return describeTransform(params);
    case 'reconcile': {
      const key = asString(params.key) ?? asString(params.on) ?? '—';
      return `Đối soát theo khóa ${key}`;
    }
    case 'detect': {
      const n = asArray(params.checks).length;
      return `Kiểm tra ${n} điều kiện`;
    }
    case 'report': {
      const fmt = asString(params.format) ?? 'báo cáo';
      return `Xuất báo cáo ${fmt}`;
    }
    case 'fetch': {
      const src = asString(params.source) ?? asString(params.url) ?? '—';
      return `Thu thập dữ liệu (${src})`;
    }
    case 'aggregate': {
      const g = asString(params.group_by) ?? '—';
      return `Tổng hợp theo ${g}`;
    }
    case 'pivot': {
      const idx = asString(params.index) ?? asString(params.columns) ?? '—';
      return `Xoay bảng chéo theo ${idx}`;
    }
    case 'unpivot': {
      // Show id_vars count + value_vars count (or "auto" when omitted) so a reader sees
      // the wide→long shape at a glance ("Bung 1 cột định danh × 7 cột thành hàng dọc").
      const idCount = asArray(params.id_vars).length;
      const vv = params.value_vars;
      const vvLabel = Array.isArray(vv) && vv.length > 0 ? `${vv.length} cột` : 'các cột còn lại';
      return `Bung bảng ngang thành dọc (${idCount} cột giữ, ${vvLabel} bung)`;
    }
    default:
      return kind;
  }
}

// Backend marks a "needs more detail" synthesis op by prefixing its description with the
// U+26A0 warning sign. Compared as an escaped codepoint (not a literal glyph) so the
// no-emoji-in-JSX gate stays clean while the data-protocol check is preserved.
const NEEDS_DETAIL_PREFIX = '\u26A0';

/** A detect op that is the synthesis "needs_detail" marker → render as a warning. */
function isNeedsDetail(op: SpecOperation): boolean {
  return (
    op.kind === 'detect' &&
    (op.id === 'op_needs_detail' || op.id === 'needs_detail' || !!op.description?.startsWith(NEEDS_DETAIL_PREFIX))
  );
}

function isMultiFile(type: string): boolean {
  const t = type.toLowerCase();
  return t.endsWith('[]') || t.includes('file[]') || t === 'files';
}

function SchemaFields({ schema }: { schema?: Record<string, string> }) {
  if (!schema || Object.keys(schema).length === 0) return null;
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {Object.entries(schema).map(([k, v]) => (
        <span key={k} className="rounded bg-paper px-1.5 py-0.5 text-[11px] font-mono text-muted-foreground border border-line-soft">
          {k}: {v}
        </span>
      ))}
    </div>
  );
}

function KindBadge({ kind }: { kind: string }) {
  return (
    <span className="rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-accent bg-accent-soft">
      {kind}
    </span>
  );
}

function BrChips({ ids }: { ids?: string[] }) {
  if (!ids || ids.length === 0) return null;
  return (
    <>
      {ids.map((br) => (
        <span key={br} className="rounded px-1.5 py-0.5 text-[10px] font-mono text-status-ok bg-status-ok-bg/30">
          {br}
        </span>
      ))}
    </>
  );
}

function SectionHeading({ id, defaultMessage }: { id: string; defaultMessage: string }) {
  return (
    <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-2">
      <FormattedMessage id={id} defaultMessage={defaultMessage} />
    </h4>
  );
}

function InputRow({ input, mergeOp }: { input: SpecInput; mergeOp?: SpecOperation }) {
  const multi = isMultiFile(input.type);
  const params = (mergeOp?.params ?? {}) as Record<string, unknown>;
  const expected = asString(params.expected_parts);
  const dedupe = params.dedupe_key;
  const dedupeKeys = Array.isArray(dedupe) ? dedupe.join(', ') : asString(dedupe);
  return (
    <div className="rounded-md border border-line-soft bg-surface-raised px-3 py-2">
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-sm font-medium text-ink">{input.name}</span>
        <span className="rounded bg-paper px-1.5 py-0.5 text-[11px] font-mono text-muted-foreground border border-line-soft">
          {input.type}
        </span>
        {multi && (
          <span className="rounded-full px-2 py-0.5 text-[11px] font-semibold text-accent bg-accent-soft">
            <FormattedMessage id="agent_io.multi_file" defaultMessage="Nhiều file" />
          </span>
        )}
        {input.source && (
          <span className="text-xs text-muted-foreground">
            <FormattedMessage id="agent_io.source" defaultMessage="nguồn" />: {input.source}
          </span>
        )}
      </div>
      {multi && (
        <p className="mt-1 text-xs text-muted-foreground">
          {expected ? (
            <FormattedMessage id="agent_io.merge_parts" defaultMessage="Gộp {n} file" values={{ n: expected }} />
          ) : (
            // No matching merge / count missing → show the generic phrase, never a wrong count.
            <FormattedMessage id="agent_io.merge_many" defaultMessage="Gộp nhiều file" />
          )}
          {dedupeKeys && (
            <>
              {' · '}
              <FormattedMessage id="agent_io.dedupe_by" defaultMessage="khử trùng lặp theo {keys}" values={{ keys: dedupeKeys }} />
            </>
          )}
        </p>
      )}
      <SchemaFields schema={input.schema} />
    </div>
  );
}

function OperationRow({ op, index }: { op: SpecOperation; index: number }) {
  // teams-unified-flow R-05 (OQ-5, HARD no-silent gate): an unrefined synthesized no-op
  // placeholder is no longer a soft amber hint — it is promoted to a VISIBLE, must-resolve
  // BLOCK state (error severity + an explicit "cần làm rõ — chưa thể kích hoạt" line) that
  // mirrors the backend NEEDS_REFINEMENT contract gate (contract_validator). The same op
  // BLOCKS activate server-side; surfacing it here as a hard state (not a quiet warning)
  // closes the audit-P2 "xanh-thầm-lặng rồi chạy ra rỗng" hole.
  const needsRefinement = isNeedsDetail(op);
  const text = op.description?.trim() || describeOp(op.kind, (op.params ?? {}) as Record<string, unknown>);
  return (
    <li
      data-testid={`io-op-${index}`}
      data-needs-refinement={needsRefinement ? 'true' : 'false'}
      className={`rounded-md border px-3 py-2 ${needsRefinement ? 'border-status-err-border bg-status-err-bg/20' : 'border-line-soft bg-surface-raised'}`}
    >
      <div className="flex items-start gap-2">
        <span className="text-xs font-semibold text-muted-foreground mt-0.5 w-5 shrink-0">{index + 1}.</span>
        <div className="flex-1 min-w-0">
          <p className={`text-sm flex items-start gap-1 ${needsRefinement ? 'text-status-err-text font-medium' : 'text-ink'}`}>
            {needsRefinement && <AlertTriangle className="h-3.5 w-3.5 mt-0.5 shrink-0" strokeWidth={1.75} aria-hidden />}
            <span>{text}</span>
          </p>
          {needsRefinement && (
            <p
              data-testid={`io-op-needs-refinement-${index}`}
              className="mt-1 text-xs font-medium text-status-err-text"
            >
              <FormattedMessage
                id="agent_io.needs_refinement"
                defaultMessage="Cần làm rõ — chưa thể kích hoạt: hãy mở bước này và điền điều kiện/cột cụ thể."
              />
            </p>
          )}
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <KindBadge kind={op.kind} />
            <BrChips ids={op.source_br} />
          </div>
        </div>
      </div>
    </li>
  );
}

function OutputRow({ output }: { output: SpecOutput }) {
  return (
    <div className="rounded-md border border-line-soft bg-surface-raised px-3 py-2">
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-sm font-medium text-ink">{output.name}</span>
        <span className="rounded bg-paper px-1.5 py-0.5 text-[11px] font-mono text-muted-foreground border border-line-soft">
          {output.type}
        </span>
      </div>
      <SchemaFields schema={output.schema} />
    </div>
  );
}

function AcceptanceRow({ ac }: { ac: SpecAcceptanceCriterion }) {
  return (
    <li className="text-xs text-muted-foreground flex flex-wrap items-center gap-1.5">
      <span className="font-mono text-ink">{ac.id}</span>
      {ac.expect && <span>— {ac.expect}</span>}
      <BrChips ids={ac.source_br} />
    </li>
  );
}

/** R-06: find the merge op that operates on a SPECIFIC input (by input_ref),
 *  not just any merge op. Handles multiple file[] inputs each with their own merge.
 *  Falls back to a sole unambiguous merge op only when none reference the input. */
function findMergeForInput(spec: AgentSpec, inputName: string): SpecOperation | undefined {
  const merges = (spec.operations ?? []).filter((o) => o.kind === 'merge');
  // input_ref may be a single ref or a LIST of refs (a multi-source merge that
  // concatenates several declared inputs) — match either form.
  const refsOf = (o: SpecOperation): string[] =>
    Array.isArray(o.input_ref) ? o.input_ref : o.input_ref != null ? [o.input_ref] : [];
  const byRef = merges.find((o) => refsOf(o).includes(inputName));
  if (byRef) return byRef;
  // No op names this input. Only attribute a merge when it's unambiguous (one
  // file[] input + one merge with no/unmatched ref) — otherwise show no count.
  const fileInputs = (spec.inputs ?? []).filter((i) => isMultiFile(i.type));
  if (merges.length === 1 && fileInputs.length === 1) return merges[0];
  return undefined;
}

export function AgentIOFlow({ spec }: { spec: AgentSpec }) {
  // Defensive: a served spec MAY omit an array — a sparse agent_spec can arrive with NO
  // `acceptance_criteria` (or without inputs/outputs). Reading `.length`/`.map` on undefined
  // here would white-screen the panel (ErrorBoundary).
  const inputs = spec.inputs ?? [];
  const operations = spec.operations ?? [];
  const outputs = spec.outputs ?? [];
  const acceptance = spec.acceptance_criteria ?? [];
  return (
    <div data-testid="agent-io-flow" className="space-y-5">
      {/* Đầu vào */}
      <section>
        <SectionHeading id="agent_io.inputs" defaultMessage="Đầu vào" />
        {inputs.length === 0 ? (
          <p className="text-xs text-muted-foreground"><FormattedMessage id="agent_io.empty" defaultMessage="Chưa có" /></p>
        ) : (
          <div className="space-y-2">
            {inputs.map((inp, i) => (
              <InputRow key={i} input={inp} mergeOp={isMultiFile(inp.type) ? findMergeForInput(spec, inp.name) : undefined} />
            ))}
          </div>
        )}
      </section>

      {/* Thao tác */}
      <section>
        <SectionHeading id="agent_io.operations" defaultMessage="Thao tác" />
        {operations.length === 0 ? (
          <p className="text-xs text-muted-foreground"><FormattedMessage id="agent_io.empty" defaultMessage="Chưa có" /></p>
        ) : (
          <ol className="space-y-2">
            {operations.map((op, i) => (
              <OperationRow key={op.id || i} op={op} index={i} />
            ))}
          </ol>
        )}
      </section>

      {/* Đầu ra */}
      <section>
        <SectionHeading id="agent_io.outputs" defaultMessage="Đầu ra" />
        {outputs.length === 0 ? (
          <p className="text-xs text-muted-foreground"><FormattedMessage id="agent_io.empty" defaultMessage="Chưa có" /></p>
        ) : (
          <div className="space-y-2">
            {outputs.map((out, i) => (
              <OutputRow key={i} output={out} />
            ))}
          </div>
        )}
      </section>

      {/* Tiêu chí nghiệm thu */}
      {acceptance.length > 0 && (
        <section>
          <SectionHeading id="agent_io.acceptance" defaultMessage="Tiêu chí nghiệm thu" />
          <ul className="space-y-1">
            {acceptance.map((ac, i) => (
              <AcceptanceRow key={ac.id || i} ac={ac} />
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
