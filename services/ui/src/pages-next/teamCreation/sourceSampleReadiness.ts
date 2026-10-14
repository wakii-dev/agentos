import type { IntakeTransform, SourceSample } from '@/lib/api/intakeTypes';
import type { IntakeSourceContract } from './IntakeOpChainContainerDerivations';

export function sourceSampleReady(
  contract: IntakeSourceContract,
  sample?: SourceSample,
): boolean {
  if (contract.inputMode === 'url') return !!sample?.value?.trim();
  if (contract.inputMode === 'configured' && contract.contentKind !== 'table') return true;
  return !!sample?.files?.length;
}

export function sourceSampleLabel(sample?: SourceSample): string {
  if (sample?.files?.length) return sample.files.map((file) => file.filename).join(', ');
  return sample?.value ?? '';
}

/** Resolve a two-input operation only from its explicit intake source refs. */
export function joinSourceRefs(
  op: IntakeTransform,
  contracts: readonly IntakeSourceContract[],
  samples: Record<string, SourceSample>,
): { leftSource?: string; rightSource?: string; ready: boolean; revision: string } {
  const left = op.left_ref ?? op.params.left_ref;
  const right = op.right_ref ?? op.params.right_ref;
  const leftContract = contracts.find((contract) => contract.sourceName === left);
  const rightContract = contracts.find((contract) => contract.sourceName === right);
  return {
    leftSource: leftContract?.sourceName,
    rightSource: rightContract?.sourceName,
    revision: JSON.stringify([
      leftContract ? samples[leftContract.sourceName] ?? null : null,
      rightContract ? samples[rightContract.sourceName] ?? null : null,
    ]),
    ready: !!leftContract && !!rightContract
      && sourceSampleReady(leftContract, samples[leftContract.sourceName])
      && sourceSampleReady(rightContract, samples[rightContract.sourceName]),
  };
}
