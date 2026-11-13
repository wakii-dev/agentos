/**
 * Money in the drawer and the HUD: decimals follow magnitude, so the eye gets one rule. Whole dollars
 * from $100 and for any round amount ("$46" beside "$114", no ".00" noise); cents otherwise, and never
 * more than two decimals ("$0,27", not "$0,2667"). An amount under half a cent says "<$0,01" rather
 * than rounding to a "$0,00" that reads as nothing.
 * Never three decimals: in the vi locale "$1,535" reads as fifteen hundred dollars beside "$1.812".
 * Same locale-aware path as the panels (`usd` in ui/charts).
 */
import { usd } from "@/ui/charts";

const HALF_CENT = 0.005;

export function money(v: number): string {
  const size = Math.abs(v);
  if (size === 0) return usd(0, 0);
  if (size < HALF_CENT) return `<${usd(0.01, 2)}`;
  if (size >= 100 || Math.round(size * 100) % 100 === 0) return usd(v, 0);
  return usd(v, 2);
}
