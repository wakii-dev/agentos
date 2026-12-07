/**
 * What one replayed step does to the page: read an element's text, type, select,
 * click, hover. Split out of `replay.ts` (size budget); `replay.ts` re-exports
 * [`normalizeReadText`], [`MAX_READ_TEXT_CHARS`] and [`describe`], so imports
 * of `./replay` keep working.
 */
import { CdpError, type CdpSession, evaluate } from "./cdp";
import { type PageActivity, waitActionable } from "./actionable";
import { fillInput } from "./input-fill";
import { readElementText, resolverSource } from "./locate";
import { siteName } from "./login";
import type { ReplayOutcome } from "./replay";
import { type Step, StepError, resolveValue, stepTimeoutMs } from "./steps";

/** Most characters (code points) one `read_text` value may carry. */
export const MAX_READ_TEXT_CHARS = 2000;
/**
 * Reads the visible text of a recorded element (R-8): `value` for a form
 * control, `innerText` otherwise. Returns the normalised text, or the outcome
 * that ends the replay — an element that is not there, or one with no text, is
 * a failed step rather than an empty answer the server would have to guess at.
 */
export async function readText(session: CdpSession, step: Step): Promise<string | ReplayOutcome> {
  const selectors = step.selectors ?? [];
  if (selectors.length === 0 || !step.result_field) {
    return { status: "failed", reason: `step_${step.seq}_no_selector` };
  }
  const raw = await readElementText(session, selectors, stepTimeoutMs(step));
  if (raw === null) {
    return { status: "failed", reason: `step_${step.seq}_element_not_found` };
  }
  const text = normalizeReadText(raw);
  return text ? text : { status: "failed", reason: `step_${step.seq}_result_empty` };
}

/**
 * Collapses whitespace, trims, and caps at [`MAX_READ_TEXT_CHARS`] code points —
 * by code point, so a cut never leaves half a surrogate pair (which the host's
 * JSON parser would refuse).
 */
export function normalizeReadText(raw: string): string {
  const collapsed = raw.replace(/\s+/g, " ").trim();
  return Array.from(collapsed).slice(0, MAX_READ_TEXT_CHARS).join("").trim();
}

/** Performs one element interaction. `null` means "it worked, carry on". */
export async function act(
  session: CdpSession,
  step: Step,
  params: Readonly<Record<string, string>>,
  activity: PageActivity,
): Promise<ReplayOutcome | null> {
  const selectors = step.selectors ?? [];
  if (selectors.length === 0) {
    return { status: "failed", reason: `step_${step.seq}_no_selector` };
  }
  // Found is not clickable: wait, in the step's budget, until it can be acted on.
  const requireEnabled = step.action !== "hover";
  const box = await waitActionable(session, selectors, stepTimeoutMs(step), activity, { requireEnabled });
  if ("failed" in box) {
    return { status: "failed", reason: `step_${step.seq}_${box.failed}` };
  }

  switch (step.action) {
    case "hover":
      await session.send("Input.dispatchMouseEvent", {
        type: "mouseMoved",
        x: box.x,
        y: box.y,
        buttons: 0,
      });
      return null;
    case "click":
      await click(session, box);
      return null;
    case "input": {
      let value: string;
      try {
        value = resolveValue(step.value, params);
      } catch (error) {
        return { status: "failed", reason: describe(error) };
      }
      if (step.sensitive === true && value.length === 0) {
        // A sensitive field with nothing to type is the lapsed-session case:
        // the recording deliberately kept no password, so a person must act.
        return { status: "login_required", system: await siteName(session) };
      }
      // TD-2211: clear → type → read back → verify; a wrong value fails the step.
      const refused = await fillInput(session, step.seq, selectors, value, () => click(session, box));
      return refused === null ? null : { status: "failed", reason: refused };
    }
    case "select": {
      const value = resolveValue(step.value, params);
      const applied = await evaluate<boolean>(
        session,
        `${resolverSource(selectors)}((node) => {
          if (!node) { return false; }
          node.value = ${JSON.stringify(value)};
          node.dispatchEvent(new Event("input", { bubbles: true }));
          node.dispatchEvent(new Event("change", { bubbles: true }));
          return true;
        })`,
      );
      return applied ? null : { status: "failed", reason: `step_${step.seq}_select_failed` };
    }
    default:
      return { status: "failed", reason: `unsupported_action:${step.action}` };
  }
}

/** A real mouse press/release at the element's centre — a trusted gesture. */
async function click(session: CdpSession, box: { x: number; y: number }): Promise<void> {
  const common = { x: box.x, y: box.y, button: "left", clickCount: 1 };
  await session.send("Input.dispatchMouseEvent", { type: "mousePressed", buttons: 1, ...common });
  await session.send("Input.dispatchMouseEvent", { type: "mouseReleased", buttons: 0, ...common });
}

/** A short, content-free description of a failure. */
export function describe(error: unknown): string {
  if (error instanceof StepError || error instanceof CdpError) {
    return error.message;
  }
  if (error instanceof Error) {
    return error.name;
  }
  return "unknown";
}
