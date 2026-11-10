/**
 * The 3D render quality the visitor picked, kept for the next visit (same pattern as engine/display.ts).
 * "smooth" (owner 2026-11-08, "Mượt": "khi chọn mọi thứ chạy mượt trên cả máy yếu") is a fixed light
 * profile that never adapts (src/scene/adaptiveQuality.ts renderProfile); "auto" adapts to the machine.
 */
import type { Quality } from "./store";

/** localStorage key of the visitor's quality choice. */
export const QUALITY_KEY = "living-enterprise.quality";

/** Every quality, in the order Settings lists them. */
export const QUALITY_IDS: readonly Quality[] = ["auto", "smooth", "high", "balanced", "low"];

/** A stored choice; anything missing or unknown is "auto". */
export function parseStoredQuality(raw: string | null): Quality {
  return raw && (QUALITY_IDS as readonly string[]).includes(raw) ? (raw as Quality) : "auto";
}

export function loadQuality(): Quality {
  try {
    return parseStoredQuality(typeof localStorage === "undefined" ? null : localStorage.getItem(QUALITY_KEY));
  } catch {
    return "auto";
  }
}

export function saveQuality(q: Quality): void {
  try {
    if (typeof localStorage !== "undefined") localStorage.setItem(QUALITY_KEY, q);
  } catch (err) {
    // Private mode or a full quota: the choice still applies for this visit.
    console.warn("quality: could not persist the quality choice", err);
  }
}
