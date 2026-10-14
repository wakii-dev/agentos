import type { SpecOperation } from '@/types/agent-spec';
import { asStringList } from '@/pages-next/teamCreation/pickerShared';

// ``column_map`` (BE-emitted output projection: {as, from}|{as, value}|{as, row_number},
// see services/runtime/ai/_intake_build_parts._output_projection + operations/report.py::
// apply_column_map) is carried through RAISE+LOWER unchanged so the deepEqual round-trip is
// byte-identical for a report that renames/creates output columns — otherwise the dropped key
// made such a report wrongly read-only (the ReportPicker already preserves it via `...op.params`).
export function raiseReport(op: SpecOperation): Record<string, unknown> {
  const p = (op.params ?? {}) as Record<string, unknown>;
  const out: Record<string, unknown> = {};
  if (p.columns !== undefined) out.columns = asStringList(p.columns);
  if (p.format !== undefined) out.format = p.format;
  if (p.filename !== undefined) out.filename = p.filename;
  if (p.deliverables !== undefined) out.deliverables = p.deliverables;
  if (p.language !== undefined) out.language = p.language;
  if (p.column_map !== undefined) out.column_map = p.column_map;
  return out;
}

export function lowerReport(params: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  if (params.columns !== undefined) out.columns = asStringList(params.columns);
  if (params.format !== undefined) out.format = params.format;
  if (params.filename !== undefined) out.filename = params.filename;
  if (params.deliverables !== undefined) out.deliverables = params.deliverables;
  if (params.language !== undefined) out.language = params.language;
  if (params.column_map !== undefined) out.column_map = params.column_map;
  return out;
}

export function raiseExtract(op: SpecOperation): Record<string, unknown> {
  const fields = ((op.params ?? {}) as Record<string, unknown>).fields;
  return { fields: Array.isArray(fields) ? fields : [] };
}

export function lowerExtract(params: Record<string, unknown>): Record<string, unknown> {
  return { fields: Array.isArray(params.fields) ? params.fields : [] };
}
