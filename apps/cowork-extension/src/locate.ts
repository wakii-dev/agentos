/**
 * Finding a recorded element in the page — moved out of `replay.ts` unchanged
 * so the replay loop has room for the R-13 pause; `replay.ts` re-exports
 * [`resolverSource`].
 */
import { type CdpSession, evaluate, sleep } from "./cdp";
import type { Selector } from "./steps";

/**
 * Finds the element and returns a click point, polling until the budget runs
 * out — portals render late, and "not found" on the first look is normal.
 */
export async function locate(
  session: CdpSession,
  selectors: readonly Selector[],
  timeoutMs: number,
): Promise<{ x: number; y: number } | null> {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const box = await evaluate<{ x: number; y: number } | null>(
      session,
      `${resolverSource(selectors)}((node) => {
        if (!node) { return null; }
        node.scrollIntoView({ block: "center", inline: "center" });
        const rect = node.getBoundingClientRect();
        if (rect.width === 0 && rect.height === 0) { return null; }
        return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
      })`,
    );
    if (box) {
      return box;
    }
    if (Date.now() >= deadline) {
      return null;
    }
    await sleep(250);
  }
}

/**
 * Builds a page expression that resolves the first selector that matches and
 * hands the node to a callback.
 *
 * The strategies are tried in the order the recording lists them, which is
 * most-stable-first (`data-testid` before a positional `css` path), so a
 * cosmetic DOM change does not break a replay that could still have worked.
 */
export function resolverSource(selectors: readonly Selector[]): string {
  const encoded = JSON.stringify(
    selectors.map((selector) => ({ strategy: selector.strategy, value: selector.value })),
  );
  return `((candidates) => (use) => {
    const byText = (value) => {
      const all = document.querySelectorAll("a, button, [role], input, select, textarea, label, span, div");
      for (const node of all) {
        const text = (node.textContent || "").trim().replace(/\\s+/g, " ");
        if (text === value) { return node; }
      }
      return null;
    };
    const resolve = (candidate) => {
      try {
        switch (candidate.strategy) {
          case "data-testid":
            return document.querySelector('[data-testid="' + CSS.escape(candidate.value) + '"]')
              || document.querySelector('[data-test-id="' + CSS.escape(candidate.value) + '"]');
          case "aria-label":
            return document.querySelector('[aria-label="' + CSS.escape(candidate.value) + '"]');
          case "role-name": {
            const parts = candidate.value.split("|");
            const role = parts[0];
            const name = parts.slice(1).join("|");
            const nodes = document.querySelectorAll('[role="' + CSS.escape(role) + '"], ' + role);
            for (const node of nodes) {
              const label = node.getAttribute("aria-label") || node.name
                || (node.textContent || "").trim().replace(/\\s+/g, " ");
              if (label === name) { return node; }
            }
            return null;
          }
          case "text":
            return byText(candidate.value);
          case "css":
            return document.querySelector(candidate.value);
          case "xpath": {
            const found = document.evaluate(
              candidate.value, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null);
            return found.singleNodeValue;
          }
          default:
            return null;
        }
      } catch (error) {
        return null;
      }
    };
    for (const candidate of candidates) {
      const node = resolve(candidate);
      if (node) { return use(node); }
    }
    return use(null);
  })(${encoded})`;
}

/**
 * The visible text of a recorded element: `value` for a form control,
 * `innerText` otherwise, capped at 64 KiB before it crosses CDP. `null` when
 * the element is not there. Shared by `read_text` (R-8 of mcp-enablement) and
 * the account check (R-8 of teach-recorded-workflow-e2e), so both read a page
 * the same way.
 */
export async function readElementText(
  session: CdpSession,
  selectors: readonly Selector[],
  timeoutMs: number,
): Promise<string | null> {
  const box = await locate(session, selectors, timeoutMs);
  if (!box) {
    return null;
  }
  const raw = await evaluate<string | null>(
    session,
    `${resolverSource(selectors)}((node) => {
      if (!node) { return null; }
      const tag = (node.tagName || "").toLowerCase();
      const text = (tag === "input" || tag === "textarea" || tag === "select")
        ? String(node.value || "") : String(node.innerText || node.textContent || "");
      return text.slice(0, 65536);
    })`,
  );
  return typeof raw === "string" ? raw : null;
}
