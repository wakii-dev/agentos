import enMessages from '@/i18n/en.json';
import type { IntakeMapped, IntakeTransform } from '@/lib/api';

const USER_INSERTED_STEP_RATIONALE =
  enMessages['team_creation.intake.opChain.userInsertedRationale'];

export type IntakeEditorKind =
  | 'join'
  | 'union'
  | 'group'
  | 'filter'
  | 'derive'
  | 'pivot'
  | 'unpivot'
  | 'reconcile'
  | 'normalize'
  | 'extract'
  | 'other';

export function intakeEditorKind(
  op: string,
  params?: Record<string, unknown>,
): IntakeEditorKind {
  const value = (op || '').toLowerCase();
  if (value === 'union') return 'union';
  if (value === 'merge' && params && params.mode === 'union') return 'union';
  if (value === 'join' || value === 'merge' || value === 'vlookup') return 'join';
  if (value === 'group' || value === 'aggregate' || value === 'groupby' || value === 'group_by') return 'group';
  if (value === 'filter') return 'filter';
  if (value === 'derive' || value === 'derive_column') return 'derive';
  if (value === 'pivot' || value === 'pivot_table' || value === 'crosstab') return 'pivot';
  if (value === 'unpivot' || value === 'melt') return 'unpivot';
  if (value === 'reconcile') return 'reconcile';
  if (value === 'normalize' || value === 'clean' || value === 'standardize') return 'normalize';
  if (value === 'extract') return 'extract';
  return 'other';
}

export function reindexMappedAfterRemoval(
  mapped: IntakeMapped,
  removed: number,
): IntakeMapped {
  const next = (mapped.mapped ?? []).flatMap((entry) => {
    const match = /^transforms\[(\d+)\]$/.exec(entry.element_ref ?? '');
    if (!match) return [entry];
    const index = Number(match[1]);
    if (index === removed) return [];
    if (index > removed) return [{ ...entry, element_ref: `transforms[${index - 1}]` }];
    return [entry];
  });
  return { ...mapped, mapped: next };
}

export function reindexMappedAfterMove(
  mapped: IntakeMapped,
  from: number,
  to: number,
): IntakeMapped {
  if (from === to) return mapped;
  const moved = (index: number): number => {
    if (index === from) return to;
    if (from < to && index > from && index <= to) return index - 1;
    if (to < from && index >= to && index < from) return index + 1;
    return index;
  };
  return {
    ...mapped,
    mapped: (mapped.mapped ?? []).map((entry) => {
      const match = /^transforms\[(\d+)\]$/.exec(entry.element_ref ?? '');
      return match
        ? { ...entry, element_ref: `transforms[${moved(Number(match[1]))}]` }
        : entry;
    }),
  };
}

const INSERTED_OP_PRIMITIVE: Record<string, string> = {
  filter: 'transform',
  normalize: 'transform',
  join: 'merge',
  merge: 'merge',
  group: 'aggregate',
  derive: 'derive_column',
  reconcile: 'reconcile',
  pivot: 'pivot',
  unpivot: 'unpivot',
};

export function appendMappedForInsertedOp(
  mapped: IntakeMapped,
  index: number,
  op: IntakeTransform,
): IntakeMapped {
  const primitive = INSERTED_OP_PRIMITIVE[op.op];
  if (!primitive) return mapped;
  const elementRef = `transforms[${index}]`;
  return {
    ...mapped,
    mapped: [
      ...(mapped.mapped ?? []).filter((entry) => entry.element_ref !== elementRef),
      {
        element_ref: elementRef,
        primitive_kind: 'transform',
        primitive,
        confidence: 1,
        rationale: USER_INSERTED_STEP_RATIONALE.replace('{op}', () => `'${op.op}'`),
        unknown: false,
      },
    ],
  };
}
