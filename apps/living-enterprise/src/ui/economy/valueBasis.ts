/**
 * What a converted value is made of, so it can be challenged. The scripts carry a value, not a rate:
 * this works the hourly rate back from it, and only over the savings share, because revenue is not
 * paid for in hours. Pure, tested. Null means no hours to divide by.
 */
export interface ValueBasis {
  hours: number;
  savingsUsd: number;
  revenueUsd: number;
  /** Savings per hour saved: implied by the scenario, not a company rate. */
  ratePerHour: number | null;
}

export function valueBasis(hours: number, savingsUsd: number, revenueUsd = 0): ValueBasis {
  return { hours, savingsUsd, revenueUsd, ratePerHour: hours > 0 ? savingsUsd / hours : null };
}
