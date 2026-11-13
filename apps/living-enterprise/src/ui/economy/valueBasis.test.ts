import { describe, expect, it } from "vitest";
import { valueBasis } from "./valueBasis";

describe("valueBasis", () => {
  it("works the hourly rate back from savings", () => {
    expect(valueBasis(10, 500)).toEqual({ hours: 10, savingsUsd: 500, revenueUsd: 0, ratePerHour: 50 });
  });
  it("keeps revenue out of the rate: it is not paid for in hours", () => {
    expect(valueBasis(10, 700, 300).ratePerHour).toBe(70);
  });
  it("returns no rate instead of dividing by zero", () => {
    expect(valueBasis(0, 500).ratePerHour).toBeNull();
    expect(valueBasis(-1, 500).ratePerHour).toBeNull();
  });
});
