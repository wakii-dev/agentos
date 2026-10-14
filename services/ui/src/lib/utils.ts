import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/**
 * Human-readable label for a machine identifier (`from_Date` → `From Date`).
 *
 * Splits on `_`/`-`/`.`/whitespace AND camelCase boundaries, then title-cases each
 * word. Used as a DISPLAY fallback so a run-form input with no i18n key + no
 * description never shows a raw id (or a `runNew.hint.<name>` message key) to the
 * user. This is presentation-only — it does NOT re-slug the id (the slug fix is a
 * separate lane); a mangled name still renders as a friendlier label.
 *
 * Mirrors the backend `humanize_param_name` in services/runtime/ai/spec_inputs.py.
 */
export function humanizeName(name: string): string {
  if (!name) return "";
  const spaced = name.replace(/([a-z0-9])([A-Z])/g, "$1 $2");
  const parts = spaced.split(/[\s_.\-]+/).filter(Boolean);
  return parts.map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ");
}
