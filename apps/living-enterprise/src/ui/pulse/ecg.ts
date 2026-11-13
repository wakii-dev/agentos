/**
 * The heartbeat line (spec R-23): an ECG-style path for a pulse, as SVG path data. Pure: the same pulse and size give
 * the same line. The line is drawn two cycles long and scrolled by one cycle (SVG animateTransform in PulseCard), so
 * the beats move at the pace of the work: a beat takes `periodS` seconds to pass, whatever the width.
 *
 *   healthy · slow   one beat per period (bpm), the height of the spike follows the amplitude
 *   abnormal         the same five-beat pattern the light uses (engine/pulse.ts IRREGULAR_PATTERN): ±25 % spacing
 *   resting          a flat line with one small beat every 5 s
 *   unknown          a flat line: nothing is drawn that was not measured
 */
import { IRREGULAR_PATTERN, beatPeriodS, type Pulse } from "@/engine/pulse";

/** Pixels the line moves per second. A resting line moves slower: its single beat would otherwise leave the card. */
export const PX_PER_S = 56;
export const REST_PX_PER_S = 20;

export interface Ecg {
  /** Path data, two cycles long, in a box of `width` × `height`. */
  d: string;
  /** Width of one cycle: how far the line scrolls before it repeats. */
  cycleWidth: number;
  /** Seconds one cycle takes to scroll by; 0 = does not move. */
  cycleS: number;
  /** A flat line (unknown): drawn dashed and still. */
  flat: boolean;
}

const f = (n: number) => Math.round(n * 100) / 100;

/** One beat starting at `x0`, `w` wide: a small P wave, the spike (Q dip, R up, S dip), then the T wave. */
function beat(x0: number, w: number, base: number, up: number): string {
  const x = (u: number) => f(x0 + u * w);
  const y = (dy: number) => f(base - dy);
  return [
    `L${x(0.08)} ${y(0)}`, `L${x(0.14)} ${y(up * 0.12)}`, `L${x(0.2)} ${y(0)}`,
    `L${x(0.3)} ${y(-up * 0.1)}`, `L${x(0.36)} ${y(up)}`, `L${x(0.43)} ${y(-up * 0.22)}`, `L${x(0.5)} ${y(0)}`,
    `L${x(0.62)} ${y(up * 0.18)}`, `L${x(0.76)} ${y(0)}`,
  ].join(" ");
}

export function ecgOf(pulse: Pick<Pulse, "status" | "bpm" | "amplitude" | "rhythm">, width: number, height: number): Ecg {
  const base = height * 0.62;
  if (pulse.status === "unknown") return { d: `M0 ${f(base)} L${f(width)} ${f(base)}`, cycleWidth: width, cycleS: 0, flat: true };
  const resting = pulse.bpm === 0;
  const pxPerS = resting ? REST_PX_PER_S : PX_PER_S;
  const up = height * (resting ? 0.16 : 0.2 + 0.4 * pulse.amplitude);
  const base1 = beatPeriodS(pulse.bpm);
  const periods = pulse.rhythm === "regular" ? [base1] : IRREGULAR_PATTERN.map((k) => k * base1);
  // A regular line shows enough beats to fill the card in one cycle; an irregular one shows its whole pattern.
  const repeat = pulse.rhythm === "regular" ? Math.max(1, Math.ceil(width / (base1 * pxPerS))) : 1;
  const all = Array.from({ length: repeat }, () => periods).flat();
  const cycleWidth = all.reduce((a, p) => a + p * pxPerS, 0);
  let d = `M0 ${f(base)}`;
  let x = 0;
  for (let c = 0; c < 2; c++) {
    for (const p of all) {
      const w = p * pxPerS;
      d += ` ${beat(x, w, base, up)} L${f(x + w)} ${f(base)}`;
      x += w;
    }
  }
  return { d, cycleWidth: f(cycleWidth), cycleS: f(cycleWidth / pxPerS), flat: false };
}
