import { describe, expect, it } from "vitest";
import type { MissionEconomy } from "@/domain/economics";
import { setLocale } from "@/i18n";
import { multipleText, valueMultiple } from "./RevealHeadline";

const econ = (valueUsd: number, totalCostUsd: number): MissionEconomy => ({
  llmCostUsd: 0, infraCostUsd: totalCostUsd, totalCostUsd, tokens: { input: 0, output: 0, cached: 0 }, totalTokens: 0,
  completedSteps: 6, totalSteps: 6, valueUsd, timeSavedHours: 1, valuePer1kTokens: null, valueByWorker: {},
} as unknown as MissionEconomy);

describe("valueMultiple", () => {
  it("is the value over the cost when there is a cost and the value is at least twice it", () => {
    expect(valueMultiple(econ(640, 1.6))).toBeCloseTo(400);
    expect(valueMultiple(econ(5, 2))).toBeCloseTo(2.5);
  });
  it("is hidden for a free run, for no value, and under ×2", () => {
    expect(valueMultiple(econ(640, 0))).toBeNull();
    expect(valueMultiple(econ(0, 1.6))).toBeNull();
    expect(valueMultiple(econ(3, 2))).toBeNull();
  });
  it("prints whole numbers from ten up and one decimal below, in the locale", () => {
    setLocale("vi");
    expect(multipleText(400)).toBe("×400");
    expect(multipleText(2.5)).toBe("×2,5");
    expect(multipleText(1234.6)).toBe("×1.235");
    setLocale("en");
    expect(multipleText(2.5)).toBe("×2.5");
    setLocale("vi");
  });
});
