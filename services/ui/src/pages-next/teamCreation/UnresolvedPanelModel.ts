import type { Unresolved } from '@/lib/api';

export function transformAt(
  intake: Record<string, unknown> | null,
  index: number,
): Record<string, unknown> {
  const transforms = intake && Array.isArray(
    (intake as { transforms?: unknown }).transforms,
  )
    ? (intake as { transforms: unknown[] }).transforms
    : [];
  const transform = transforms[index];
  return transform && typeof transform === 'object'
    ? transform as Record<string, unknown>
    : {};
}

export function sourceAt(
  intake: Record<string, unknown> | null,
  index: number,
): Record<string, unknown> {
  const sources = intake && Array.isArray((intake as { sources?: unknown }).sources)
    ? (intake as { sources: unknown[] }).sources
    : [];
  const source = index >= 0 ? sources[index] : undefined;
  return source && typeof source === 'object'
    ? source as Record<string, unknown>
    : {};
}

export function chosenSheets(source: Record<string, unknown>): string[] {
  return Array.isArray(source.sheets)
    ? source.sheets.filter((sheet): sheet is string => typeof sheet === 'string')
    : [];
}

export function gapFilled(
  unresolved: Unresolved,
  intake: Record<string, unknown> | null,
): boolean {
  const transform = transformAt(intake, unresolved.transform_index);
  if (unresolved.kind === 'source_choice') {
    return typeof transform.from_ref === 'string'
      && transform.from_ref.trim() !== '';
  }
  if (unresolved.kind === 'op_param') {
    const params = transform.params && typeof transform.params === 'object'
      ? transform.params as Record<string, unknown>
      : {};
    return Array.isArray(params.union_columns)
      && params.union_columns.length > 0;
  }
  if (unresolved.kind === 'join_inputs') {
    const left = typeof transform.left_ref === 'string'
      ? transform.left_ref.trim()
      : '';
    const right = typeof transform.right_ref === 'string'
      ? transform.right_ref.trim()
      : '';
    return left !== '' && right !== '' && left !== right;
  }
  if (unresolved.kind === 'sheet_choice') {
    const sheets = chosenSheets(sourceAt(intake, unresolved.source_index ?? -1));
    return sheets.length > 0 && sheets.every((sheet) => unresolved.options.includes(sheet));
  }
  return false;
}

export function allGapsFilled(
  unresolved: Unresolved[],
  intake: Record<string, unknown> | null,
): boolean {
  return unresolved.length > 0
    && unresolved.every((gap) => gapFilled(gap, intake));
}
