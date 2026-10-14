/**
 * Shared insight/value window presets (config-sot P5 — dedup).
 *
 * `WINDOW_DAYS` was previously declared IDENTICALLY in both ValueDashboard.tsx
 * and insights/Bottlenecks.tsx. Consolidated here so the trailing-window presets
 * stay in lock-step across the value + diagnosis surfaces.
 */

/** Trailing-window presets (days) offered by the value/diagnosis filters. */
export const WINDOW_DAYS = [7, 30, 90] as const;
