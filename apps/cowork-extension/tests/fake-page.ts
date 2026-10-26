/**
 * The protocol half of a page for `capture_page` over native messaging (R-18):
 * `Runtime.evaluate` BY REFERENCE, `Runtime.callFunctionOn` on that object and
 * `Runtime.releaseObject`. The in-page expressions and functions are not
 * stubbed: they run here against a small fake `document` / `location` (Node
 * has `Blob` and `String.prototype.toWellFormed`).
 *
 * Values answered BY VALUE go through `toWellFormed()`, as Chrome's UTF-8 JSON
 * transport turns a lone surrogate into U+FFFD — so a piece that splits a
 * surrogate pair is corrupted here exactly as it would be in Chrome.
 */
export type PageProtocol = {
  /** Answers a CDP command, or `undefined` for one this page does not handle. */
  answer(method: string, params?: Record<string, unknown>): Record<string, unknown> | undefined;
  /** Object ids released, in order. */
  readonly released: string[];
  /** `callFunctionOn` calls, in order. */
  readonly calls: Array<{ declaration: string; args: unknown[] }>;
};

/** What Chrome's transport does to a by-value string. */
function overTheWire(value: unknown): unknown {
  if (typeof value === "string") {
    return (value as unknown as { toWellFormed(): string }).toWellFormed();
  }
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value));
}

export function fakePageProtocol(html: string, href: string): PageProtocol {
  const location = new URL(href);
  // No `createElement`, no `body`: a capture that tried `<a download>` would throw.
  const document = { documentElement: { outerHTML: html } };
  const objects = new Map<string, unknown>();
  const released: string[] = [];
  const calls: Array<{ declaration: string; args: unknown[] }> = [];
  let next = 0;
  return {
    released,
    calls,
    answer(method, params) {
      if (method === "Runtime.evaluate" && params?.returnByValue === false) {
        const value = new Function("document", "location", `return ${String(params.expression)};`)(document, location);
        const objectId = `obj-${++next}`;
        objects.set(objectId, value);
        return { result: { type: "object", objectId } };
      }
      if (method === "Runtime.callFunctionOn") {
        const target = objects.get(String(params?.objectId));
        if (target === undefined) {
          return { exceptionDetails: { text: "Could not find object with given id" } };
        }
        const args = ((params?.arguments ?? []) as Array<{ value: unknown }>).map((arg) => arg.value);
        calls.push({ declaration: String(params?.functionDeclaration), args });
        const fn = new Function(`return (${String(params?.functionDeclaration)});`)() as (...a: unknown[]) => unknown;
        return { result: { value: overTheWire(fn.apply(target, args)) } };
      }
      if (method === "Runtime.releaseObject") {
        released.push(String(params?.objectId));
        objects.delete(String(params?.objectId));
        return {};
      }
      return undefined;
    },
  };
}
