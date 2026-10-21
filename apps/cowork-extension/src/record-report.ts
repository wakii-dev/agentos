/**
 * Reading what the injected recorder reports (split from `record.ts`).
 *
 * The page is untrusted: every payload is parsed defensively and anything that
 * is not a recorded step (or a known signal) is dropped, never guessed at.
 */
import {
  type RecordedAction,
  type Selector,
  type Step,
  isRecordedAction,
  isSelectorStrategy,
} from "./steps";

/** Reads an in-page signal (not a step); `null` for anything else. */
export function readReportedSignal(payload: string): string | null {
  try {
    const parsed = JSON.parse(payload) as { signal?: unknown } | null;
    return parsed && typeof parsed.signal === "string" ? parsed.signal : null;
  } catch {
    return null;
  }
}

/** Reads one reported interaction, dropping anything that is not a step. */
export function readReportedStep(payload: string): Omit<Step, "seq"> | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(payload);
  } catch {
    return null;
  }
  if (typeof parsed !== "object" || parsed === null) {
    return null;
  }
  const source = parsed as Record<string, unknown>;
  if (!isRecordedAction(source.action)) {
    return null;
  }
  const step: Omit<Step, "seq"> = { action: source.action as RecordedAction };
  if (Array.isArray(source.selectors)) {
    const selectors = source.selectors
      .filter((candidate): candidate is Selector => {
        const item = candidate as Record<string, unknown>;
        return isSelectorStrategy(item?.strategy) && typeof item?.value === "string";
      })
      .filter((selector) => selector.value.length > 0);
    if (selectors.length > 0) {
      step.selectors = selectors;
    }
  }
  if (step.action === "read_text") {
    // Selectors only (R-8): no value, no label, and no selector at all is no
    // step — reading "something" back is not what was recorded.
    return step.selectors ? { action: step.action, selectors: step.selectors, ...urlOf(source) } : null;
  }
  if (source.sensitive === true) {
    step.sensitive = true;
    // Belt and braces: the page said the field was sensitive, so the value is
    // dropped here too, even if the injected listener ever sent one.
    step.value = null;
  } else if (typeof source.value === "string" || source.value === null) {
    step.value = source.value as string | null;
  }
  if (typeof source.url === "string") {
    step.url = source.url;
  }
  if (typeof source.description_auto === "string") {
    step.description_auto = source.description_auto.slice(0, 200);
  }
  if (source.submits === true && step.action === "click") {
    step.submits = true; // R-13: only a click can carry the submit marker
  }
  return step;
}

function urlOf(source: Record<string, unknown>): { url?: string } {
  return typeof source.url === "string" ? { url: source.url } : {};
}
