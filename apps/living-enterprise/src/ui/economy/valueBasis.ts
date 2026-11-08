/**
 * What a converted value is made of, so it can be challenged. The scripts carry a value, not a rate:
 * the hourly rate is worked back from it by domain/economics.ts `impliedRatePerHourUsd` (the one formula,
 * R-29), over the savings share only, because revenue is not paid for in hours. Null means no hours to divide by.
 */
import { impliedRatePerHourUsd } from "@/domain/economics";

export interface ValueBasis {
  hours: number;
  savingsUsd: number;
  revenueUsd: number;
  /** Savings per hour saved: implied by the scenario, not a company rate. */
  ratePerHour: number | null;
}

export function valueBasis(hours: number, savingsUsd: number, revenueUsd = 0): ValueBasis {
  return { hours, savingsUsd, revenueUsd, ratePerHour: impliedRatePerHourUsd([{ savingsUsd, timeSavedHours: hours }]) };
}
