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
  replayStartIndex,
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

/** Actions only the platform writes into a recording; a page reporting one is dropped. */
export const PLATFORM_ONLY_ACTIONS: readonly RecordedAction[] = ["capture_page", "screenshot"];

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
  // `capture_page` (H1) and `screenshot` (recording-screenshot-evidence R-1) are
  // never the page's to report: the platform writes them. Accepting one would let
  // a page make the replay save and upload its HTML or a picture of it.
  if (!isRecordedAction(source.action) || (PLATFORM_ONLY_ACTIONS as readonly string[]).includes(source.action)) {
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

/**
 * TD-0675 (C-2): the main frame committed a new document. When the last step is
 * a field (`input`/`select`) that change caused it — an auto-postback reloads
 * even the SAME url — so the field is marked as state-changing. Only the
 * recorder sets the flag; a page report can never carry it.
 */
export function markNavigated(steps: Step[]): void {
  const last = steps[steps.length - 1];
  if (last && (last.action === "input" || last.action === "select")) {
    last.navigates = true;
  }
}

/** TD-0674: what a recording does to the system it runs against. */
export type RecordingEffect = "read" | "write";

/**
 * The actions that make a recording produce something to read (spec
 * cowork-sheet-row-enrich H2, corrected): a file, a read-back, a saved page.
 */
export const ARTIFACT_ACTIONS: readonly RecordedAction[] = ["download", "read_text", "capture_page"];

/**
 * Classifies a recording (TD-0674, contract C-3; rule H2 of spec
 * cowork-sheet-row-enrich, R-5) — the ONE implementation — over the steps the
 * replay runs (`replayStartIndex`; no marker ⇒ all of them).
 *
 * `"read"` only when it produces something ([`ARTIFACT_ACTIONS`]: a download,
 * a read-back or a saved page), fills NOTHING in (no `input`/`select`) and
 * marks no step `submits`. Clicks, navigation, waits and hovers are allowed —
 * "Tải về" is a click. Anything else is ambiguous and so `"write"` (B
 * 2026-10-21: fail-closed): a filter or search box followed by "Xem"/"Tìm", or
 * fields + a SPA "Lưu" `type=button` + a receipt download, cannot be told apart
 * from a submit here — the teacher flips a real lookup to read in the Portal
 * ("Loại thao tác"). A recording that produces nothing is `"write"`.
 * A `read_text`-only recording is `"read"` (R-5: reading back is not a change).
 */
export function classifyRecording(recorded: readonly Step[]): RecordingEffect {
  // Only what the replay runs counts (after the first login marker): the
  // sign-in's own fields and submit never make a recording a write.
  const steps = recorded.slice(replayStartIndex(recorded));
  const produces = steps.some((step) => ARTIFACT_ACTIONS.includes(step.action));
  const fills = steps.some((step) => step.action === "input" || step.action === "select");
  const marked = steps.some((step) => step.submits === true);
  return produces && !fills && !marked ? "read" : "write";
}
