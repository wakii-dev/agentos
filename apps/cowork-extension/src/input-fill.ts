/**
 * Filling a recorded `input` step and proving it took (TD-2192).
 *
 * Typing is not the same as the field holding the value: a date picker that
 * already shows a default date keeps it, or gets the new text appended, and
 * a replay that only typed would carry on to Search/Download with the wrong
 * date. So every `input` step here is clear → type → read back → verify:
 *
 * * **Cleared first**, so nothing typed is appended to what was there.
 * * **Read back** from the recorded element (the value of a form control,
 *   or the text of a contenteditable) after the change events.
 * * **Verified exactly.** A date is compared as a date (`dates.ts`, the same
 *   rule as the server replayer's TD-0237): the same day shown in another
 *   format passes; the picker's default date does not. If the value as given
 *   does not take, the same date is retried in the other formats. Free text
 *   must read back equal to what was typed (both trimmed).
 * * **Fail loud, never leave a wrong value behind.** No candidate took ⇒ the
 *   field is cleared and the step fails `step_<seq>_date_readback_mismatch`
 *   (a date) or `step_<seq>_input_readback_mismatch` (free text) — a code
 *   the host passes on (`test_replay.rs` `REASON_PREFIXES`: `step_`). The
 *   reason carries no value: a sensitive field is checked the same way and
 *   nothing about it leaves the extension.
 */
import { type CdpSession, evaluate } from "./cdp";
import { readbackIsDate, inputCandidates } from "./dates";
import { resolverSource } from "./locate";
import type { Selector } from "./steps";

/** Reason family of a date field that never showed the requested date. */
export const DATE_READBACK_MISMATCH = "date_readback_mismatch";
/** Reason family of a free-text field that does not hold what was typed. */
export const INPUT_READBACK_MISMATCH = "input_readback_mismatch";

/**
 * In-page: the editable control of the resolved node — the node itself when
 * it is an input/textarea/select or contenteditable, else the first input or
 * textarea inside it (a recorded wrapper around the real field).
 */
const CONTROL_OF = `(node) => {
  if (!node) { return null; }
  const tag = (node.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select" || node.isContentEditable) { return node; }
  return node.querySelector ? node.querySelector("input, textarea") : null;
}`;

/**
 * In-page: empties a control the way a framework notices — the native value
 * setter (React tracks it) plus `input`/`change` — and selects what is left,
 * so the next `Input.insertText` replaces instead of appends.
 */
const CLEAR_CONTROL = `(control, notify) => {
  if (!control) { return; }
  if (control.isContentEditable) {
    control.textContent = "";
  } else {
    const proto = Object.getPrototypeOf(control);
    const setter = Object.getOwnPropertyDescriptor(proto, "value");
    if (setter && setter.set) { setter.set.call(control, ""); } else { control.value = ""; }
  }
  if (notify) {
    control.dispatchEvent(new Event("input", { bubbles: true }));
    control.dispatchEvent(new Event("change", { bubbles: true }));
  }
}`;

/** Clears the recorded field and whatever the click focused (e.g. a picker's popup input). */
async function clearField(session: CdpSession, selectors: readonly Selector[]): Promise<void> {
  await evaluate<boolean>(
    session,
    `${resolverSource(selectors)}((node) => {
      /* input-fill:clear */
      const controlOf = ${CONTROL_OF};
      const clear = ${CLEAR_CONTROL};
      const target = controlOf(node);
      clear(target, true);
      const active = document.activeElement;
      if (active && active !== target && controlOf(active) === active) { clear(active, true); }
      const focused = active || target;
      if (focused && typeof focused.select === "function") { focused.select(); }
      return true;
    })`,
  );
}

/** What the recorded field holds now, or `null` when it is gone / has no readable value. */
async function readBack(session: CdpSession, selectors: readonly Selector[]): Promise<string | null> {
  const value = await evaluate<string | null>(
    session,
    `${resolverSource(selectors)}((node) => {
      /* input-fill:readback */
      const control = (${CONTROL_OF})(node);
      if (!control) { return null; }
      return control.isContentEditable ? String(control.innerText || "") : String(control.value ?? "");
    })`,
  );
  return typeof value === "string" ? value : null;
}

async function fireChange(session: CdpSession, selectors: readonly Selector[]): Promise<void> {
  await evaluate<boolean>(
    session,
    `${resolverSource(selectors)}((node) => {
      if (!node) { return false; }
      node.dispatchEvent(new Event("input", { bubbles: true }));
      node.dispatchEvent(new Event("change", { bubbles: true }));
      return true;
    })`,
  );
}

/**
 * Fills one `input` step with `value` and verifies it. `focus` performs the
 * trusted click that puts the caret in the field (it may open a picker).
 * Returns `null` when the field holds the value, else the failure reason.
 */
export async function fillInput(
  session: CdpSession,
  seq: number,
  selectors: readonly Selector[],
  value: string,
  focus: () => Promise<void>,
): Promise<string | null> {
  const { requested, candidates } = inputCandidates(value);
  for (const candidate of candidates) {
    await focus();
    await clearField(session, selectors);
    await session.send("Input.insertText", { text: candidate.text });
    await fireChange(session, selectors);
    const shown = await readBack(session, selectors);
    if (shown !== null) {
      const took = requested
        ? readbackIsDate(shown, requested, candidate.format)
        : shown.trim() === value.trim();
      if (took) {
        return null;
      }
    }
  }
  // Nothing took: leave the field empty rather than holding a value the page
  // rejected or a date nobody asked for — the step fails loud either way.
  await clearField(session, selectors);
  return `step_${seq}_${requested ? DATE_READBACK_MISMATCH : INPUT_READBACK_MISMATCH}`;
}
