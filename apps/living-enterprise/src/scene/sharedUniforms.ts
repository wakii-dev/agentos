/**
 * Uniforms shared by many materials (spec §Design R-22, R-23, R-24): one object each, so a feature
 * changes the whole office with one write per frame and no new draw call. Materials take the object
 * itself (`shader.uniforms.uXray = SHARED_UNIFORMS.uXray`), never a copy.
 *
 *   uPulse    0..1  heartbeat envelope on pods and the building crown (R-23, the life layer writes it)
 *   uXray     0..1  see-through amount of walls and glass: 0 office, 1 X-Ray (R-24, the xray layer writes it)
 *   uDayHour  0..24 hour of the day for sky and lights (R-22, the life layer writes it; 17.5 = today's fixed look, Saigon at dusk)
 *
 * The colour scales are the CSS tokens of src/styles.css (`--color-xray-*`, `--color-pulse-*`) as hex,
 * because three.js cannot read CSS; sharedUniforms.test.ts keeps both tables equal.
 */
import type { PulseStatus, XrayLens } from "@/domain/types";

export interface SharedUniforms {
  uPulse: { value: number };
  uXray: { value: number };
  uDayHour: { value: number };
}

export const SHARED_UNIFORMS: SharedUniforms = {
  uPulse: { value: 0 },
  uXray: { value: 0 },
  uDayHour: { value: 17.5 },
};

/** X-Ray scale, one hue, 5 steps, low → high (--color-xray-1 … 5): wip, backlog, overload, cost. */
export const XRAY_SCALE_HEX = ["#16324d", "#1d5582", "#237db3", "#3ca6dc", "#8fd6ff"] as const;
/** Bottleneck lens (R-21): warm, 5 steps by hours waited (--color-xray-warm-1 … 5). */
export const XRAY_WARM_HEX = ["#3d2417", "#6e3516", "#a64d18", "#dc7424", "#ffb067"] as const;
/** A department with no value (null): neutral with an N/A label, never a scale colour (--color-xray-na). */
export const XRAY_NA_HEX = "#4b5568";

/** Which scale a lens draws with. */
export function xrayScaleOf(lens: XrayLens): readonly string[] {
  return lens === "bottleneck" ? XRAY_WARM_HEX : XRAY_SCALE_HEX;
}

export type { PulseStatus };

/** Heartbeat status colours (--color-pulse-*). Status is also always written as text (R-23: never colour alone). */
export const PULSE_HEX: Record<PulseStatus, string> = {
  healthy: "#34d399",
  slow: "#fbbf24",
  abnormal: "#fb7185",
  resting: "#94a3b8",
  unknown: "#64748b",
};
