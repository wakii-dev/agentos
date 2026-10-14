import { describe, expect, it } from "vitest";
import { resumeWizardStep, sampleSlotSelection } from "@/components/wizard/wizardResume";

describe("portal v2 wizard resume", () => {
  it("self-heals a legacy recruit phase when a proposal already exists", () => {
    expect(resumeWizardStep({ phase: "recruit", team_proposal: { agents: [] } })).toBe(3);
  });

  it("prefers the durable v2 step", () => {
    expect(resumeWizardStep({ phase: "recruit", v2_setup: { step: 4 } })).toBe(4);
  });

  it("does not let older step-3 data override a later persisted phase", () => {
    expect(resumeWizardStep({ phase: "trial", v2_setup: { step: 3 } })).toBe(4);
  });

  it("restores input and expected slots from persisted intake samples", () => {
    expect(sampleSlotSelection({
      data: { sample_columns: { upload_1: {}, portal_sales: {}, expected: {} } },
    })).toEqual({
      inputSlots: ["upload_1", "portal_sales"],
      expectedSlot: "expected",
    });
  });
});
