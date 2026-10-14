import type {
  IntakeDryRunOpResult,
  IntakeTransform,
} from '@/lib/api';
import type { CoreOp } from './OpChainEditorCore';
import { columnSuggestions } from './opChainHelpers';
import { intakeEditorKind } from './IntakeOpChainContainerMapping';

export function initializeIntakeOps(
  transforms: IntakeTransform[],
  intake?: Record<string, unknown>,
): IntakeTransform[] {
  const raw = Array.isArray(intake?.transforms) ? intake.transforms : [];
  return transforms.map((transform, index) => {
    const source = raw[index] && typeof raw[index] === 'object'
      ? raw[index] as Record<string, unknown>
      : {};
    return {
      ...transform,
      from_ref: transform.from_ref ?? (typeof source.from_ref === 'string' ? source.from_ref : undefined),
      left_ref: transform.left_ref ?? (typeof source.left_ref === 'string' ? source.left_ref : undefined),
      right_ref: transform.right_ref ?? (typeof source.right_ref === 'string' ? source.right_ref : undefined),
      params: { ...transform.params },
    };
  });
}

export function intakeSourceNames(intake?: Record<string, unknown>): Set<string> {
  const sources = Array.isArray(intake?.sources) ? intake.sources : [];
  return new Set(sources.flatMap((raw) => {
    if (!raw || typeof raw !== 'object') return [];
    const source = raw as Record<string, unknown>;
    const name = source.name ?? source.label ?? source.id;
    return typeof name === 'string' && name.trim() ? [name.trim()] : [];
  }));
}

export function intakeOpSourceNames(
  ops: IntakeTransform[],
  sourceNames: Set<string>,
): Array<string | undefined> {
  return ops.map((op) => {
    const params = op.params || {};
    const refs = [
      op.from_ref,
      op.left_ref,
      op.right_ref,
      params.from_ref,
      params.left_ref,
      params.right_ref,
    ];
    return refs.find((ref): ref is string =>
      typeof ref === 'string' && sourceNames.has(ref.trim()))?.trim();
  });
}

export interface IntakeSourceContract {
  sourceName: string;
  contentKind: 'table' | 'document';
  inputMode: 'upload' | 'url' | 'configured';
  url?: string;
}

/** Resolve the sources consumed by each intake op from the intake contract.
 *
 * Explicit refs are intentional fan-in and retain their ref order. Missing refs are
 * deliberately fail-closed; a sole input is the only safe implicit binding.
 */
export function resolveIntakeSourceContracts(
  ops: IntakeTransform[],
  intake?: Record<string, unknown>,
): IntakeSourceContract[][] {
  const sources = Array.isArray(intake?.sources) ? intake.sources : [];
  const inputs = sources.flatMap((raw) => {
    if (!raw || typeof raw !== 'object') return [];
    const source = raw as Record<string, unknown>;
    const name = typeof source.name === 'string' ? source.name.trim() : '';
    // Legacy intake payloads omitted role for inputs; only an explicit output is
    // excluded. This preserves the established table path while keeping outputs out.
    if (source.role === 'output' || !name) return [];
    return [{
      sourceName: name,
      contentKind: source.content_kind === 'document' ? 'document' as const : 'table' as const,
      inputMode: source.kind === 'file' || source.kind === 'folder'
        ? 'upload' as const
        : source.kind === 'api' && source.content_kind === 'document'
          && source.access_method !== 'live'
          ? 'url' as const
          : 'configured' as const,
      url: typeof source.url === 'string' ? source.url : undefined,
    }];
  });
  const byName = new Map(inputs.map((source) => [source.sourceName, source]));

  return ops.map((op) => {
    const params = op.params || {};
    const refs = [op.from_ref, op.left_ref, op.right_ref,
      params.from_ref, params.left_ref, params.right_ref];
    const matches = refs.flatMap((ref) => {
      if (typeof ref !== 'string') return [];
      const source = byName.get(ref.trim());
      return source ? [source] : [];
    });
    const unique = [...new Map(matches.map((source) => [source.sourceName, source])).values()];
    if (unique.length > 0) return unique;
    return inputs.length === 1 ? [inputs[0]] : [];
  });
}

/** Assign each source uploader to its first consuming operation in the chain. */
export function firstConsumerSourceContracts(
  sourceContracts: readonly (readonly IntakeSourceContract[])[],
): IntakeSourceContract[][] {
  const seen = new Set<string>();
  return sourceContracts.map((contracts) => contracts.filter((contract) => {
    if (seen.has(contract.sourceName)) return false;
    seen.add(contract.sourceName);
    return true;
  }));
}

export function intakeOpIssueMessages(
  opIssues?: { op_index: number; message: string }[],
): Map<number, string[]> {
  const messages = new Map<number, string[]>();
  for (const issue of opIssues ?? []) {
    if (typeof issue?.op_index !== 'number' || !issue.message) continue;
    messages.set(issue.op_index, [
      ...(messages.get(issue.op_index) ?? []),
      issue.message,
    ]);
  }
  return messages;
}

export function intakeCoreOps(
  ops: IntakeTransform[],
  sampleColumns: string[],
  perOp?: IntakeDryRunOpResult[],
): CoreOp[] {
  return ops.map((op, index) => ({
    key: `${op.op}-${index}`,
    verb: intakeEditorKind(op.op, op.params),
    params: op.params,
    description: op.description,
    badge: op.op,
    editable: true,
    columns: columnSuggestions(sampleColumns, perOp, index, ops),
  }));
}
