import type {
  IntakeMapped,
  IntakeTransform,
  SampleColumnsResponse,
  SourceSample,
  Unresolved,
} from '@/lib/api';

export interface OpChainEditorProps {
  sessionId: string;
  transforms: IntakeTransform[];
  intake?: Record<string, unknown>;
  mapped?: IntakeMapped;
  sampleColumns?: Record<string, SampleColumnsResponse>;
  sourceSamples?: Record<string, SourceSample>;
  onConfirmed?: (
    built: boolean,
    issues: string[],
    definition?: Record<string, unknown>,
    unresolved?: Unresolved[],
    // SoT: the server's persisted (grounded) intake from this confirm, so the controller
    // adopts it as the single working copy (prevents a stale copy overwriting the op-chain).
    intake?: Record<string, unknown>,
  ) => void;
  onMappedChange?: (mapped: IntakeMapped) => void;
  onSampleColumnsChange?: (key: string, slot: SampleColumnsResponse | null) => void;
  onSourceSamplesChange?: (samples?: Record<string, SourceSample>) => Promise<void>;
  opIssues?: { op_index: number; message: string }[];
  stepNumberOffset?: number;
}
