import type { DeriveResponse, DescribeColumn, OutputConfig } from "@/lib/types";

export interface V2SetupState {
  step?: number;
  columns?: DescribeColumn[];
  /** §j: durable user-owned report delivery choice, restored on resume before build. */
  output_config?: OutputConfig;
  built?: DeriveResponse;
}

export const STEP_PHASE = {
  2: "propose",
  3: "orchestrate",
  4: "trial",
  5: "activate",
} as const;

/** Restore the v2 step without trusting a historically stale phase field alone. */
export function resumeWizardStep(draft: Record<string, unknown>): number {
  if (draft.activation) return 5;
  const v2 = (draft.v2_setup ?? {}) as V2SetupState;
  const phaseStep: Record<string, number> = {
    recruit: 2, propose: 2, orchestrate: 3, trial: 4, activate: 5,
  };
  const stored = phaseStep[String(draft.phase ?? "")] ?? 2;
  const v2Step = typeof v2.step === "number" && v2.step >= 2 && v2.step <= 5 ? v2.step : 2;
  // Legacy v2 drafts never persisted phase, but a built graph proves step 3 was reached.
  const dataStep = draft.current_graph || draft.team_proposal ? 3 : 2;
  return Math.max(stored, v2Step, dataStep);
}

export function persistedV2Setup(intakeResponse: Record<string, unknown> | undefined): V2SetupState {
  const data = (intakeResponse?.data ?? intakeResponse) as Record<string, unknown> | undefined;
  return ((data?.v2_setup ?? {}) as V2SetupState);
}

/** Durable intake sample slots replace ephemeral browser File objects on resume. */
export function sampleSlotSelection(intakeResponse: Record<string, unknown> | undefined): {
  inputSlots: string[]; expectedSlot: string;
} {
  const data = (intakeResponse?.data ?? intakeResponse) as Record<string, unknown> | undefined;
  const samples = (data?.sample_columns ?? {}) as Record<string, unknown>;
  const keys = Object.keys(samples);
  return {
    inputSlots: keys.filter((key) => key !== "expected"),
    expectedSlot: keys.includes("expected") ? "expected" : "",
  };
}
