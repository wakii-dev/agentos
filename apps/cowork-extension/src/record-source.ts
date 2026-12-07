/**
 * The listener the recorder injects into every document of the recorded tab
 * (and of each popup), split out of `record.ts` to keep that file small.
 * `record.ts` re-exports both names, so importers are unchanged.
 */
import { PAGE_FIELD_SOURCE } from "./sensitive";

/** Binding the injected listener calls. Namespaced so a page cannot mistake it. */
export const STEP_BINDING = "__raiCoworkStep";

/**
 * The listener injected into every document of the recorded tab.
 *
 * One self-contained expression (no imports, no build step) because it is
 * evaluated inside the page, where this module's scope does not exist. It is
 * idempotent: a re-navigation evaluates it again and the guard keeps one set of
 * listeners.
 */
export const RECORDER_SOURCE = `(() => {
  const BINDING = ${JSON.stringify(STEP_BINDING)};
  if (window.__raiCoworkRecording) { return "already"; }
  window.__raiCoworkRecording = true;

  const text = (node) => (node.textContent || "").trim().replace(/\\s+/g, " ").slice(0, 80);

  const cssPath = (node) => {
    const parts = [];
    let current = node;
    while (current && current.nodeType === 1 && parts.length < 6) {
      let part = current.tagName.toLowerCase();
      if (current.id) { parts.unshift(part + "#" + CSS.escape(current.id)); break; }
      const parent = current.parentElement;
      if (parent) {
        const siblings = Array.prototype.filter.call(
          parent.children, (c) => c.tagName === current.tagName);
        if (siblings.length > 1) {
          part += ":nth-of-type(" + (Array.prototype.indexOf.call(siblings, current) + 1) + ")";
        }
      }
      parts.unshift(part);
      current = current.parentElement;
    }
    return parts.join(" > ");
  };

  const xPath = (node) => {
    const parts = [];
    let current = node;
    while (current && current.nodeType === 1) {
      const parent = current.parentElement;
      if (!parent) { parts.unshift(current.tagName.toLowerCase()); break; }
      const siblings = Array.prototype.filter.call(
        parent.children, (c) => c.tagName === current.tagName);
      const index = Array.prototype.indexOf.call(siblings, current) + 1;
      parts.unshift(current.tagName.toLowerCase() + "[" + index + "]");
      current = parent;
    }
    return "//" + parts.join("/");
  };

  // \`withText\` false (read_text): no selector or name taken from the text,
  // which is the very result the replay reads back.
  const selectorsFor = (node, withText = true) => {
    const out = [];
    const testid = node.getAttribute
      && (node.getAttribute("data-testid") || node.getAttribute("data-test-id"));
    if (testid) { out.push({ strategy: "data-testid", value: testid }); }
    const aria = node.getAttribute && node.getAttribute("aria-label");
    if (aria) { out.push({ strategy: "aria-label", value: aria }); }
    const role = node.getAttribute && (node.getAttribute("role") || node.tagName.toLowerCase());
    const name = aria || node.name || (withText ? text(node) : "");
    if (role && name) { out.push({ strategy: "role-name", value: role + "|" + name }); }
    const label = withText ? text(node) : "";
    if (label) { out.push({ strategy: "text", value: label }); }
    out.push({ strategy: "css", value: cssPath(node) });
    out.push({ strategy: "xpath", value: xPath(node) });
    return out;
  };

${PAGE_FIELD_SOURCE}
  // R-13 (AD-R13-1): the control that submits its form when clicked — a <button>
  // whose type is submit (the default inside a form) or an <input type=submit|image>.
  const submitControl = (node) => {
    const control = node.closest && node.closest("button, input");
    if (!control || !control.form) { return null; }
    const type = (control.getAttribute("type") || (control.tagName === "BUTTON" ? "submit" : ""))
      .toLowerCase();
    return type === "submit" || type === "image" ? control : null;
  };

  const report = (action, node, value, submits) => {
    try {
      const secret = node ? sensitive(node) : false;
      if (secret) { watch(node); }
      window[BINDING](JSON.stringify({
        action: action,
        selectors: node ? selectorsFor(node) : [],
        value: secret ? null : (value === undefined ? undefined : String(value).slice(0, 2000)),
        sensitive: secret ? true : undefined,
        description_auto: node
          ? (action + " " + (text(node) || node.tagName.toLowerCase()))
          : action,
        url: location.href,
        submits: submits === true ? true : undefined,
      }));
    } catch (error) {
      // A page that breaks our listener must not break the page.
    }
  };

  // Only what the PERSON did is a step (TD-1156): a click or key the page
  // dispatches itself (\`a.click()\` to start a download, isTrusted=false) is a
  // consequence of a recorded step, and replaying it would act twice or wait
  // for an element only that consequence creates. \`change\` is kept on
  // purpose: a date picker writes its input and fires a synthetic change after
  // the person's clicks, and that value is the replayable step.
  document.addEventListener("click", (event) => {
    if (event.isTrusted === false) { return; }
    const node = event.target;
    if (!node || node.nodeType !== 1) { return; }
    if (event.altKey) {
      // R-8 read-back gesture: the recorder's, not the page's — Chrome downloads
      // a link on Alt+click, so default and propagation are suppressed. A
      // secret field is never marked for reading back.
      event.preventDefault();
      event.stopImmediatePropagation();
      if (sensitive(node)) { return; }
      try {
        window[BINDING](JSON.stringify({
          action: "read_text", selectors: selectorsFor(node, false), url: location.href,
        }));
      } catch (error) {
        // A page that breaks our listener must not break the page.
      }
      return;
    }
    const control = submitControl(node);
    report("click", control || node, undefined, control !== null);
  }, true);

  // An Enter in a form field submits by activating the form's default button
  // (HTML implicit submission) — recorded as exactly that click, marked, so the
  // replay does what the page did and the machine pauses before it.
  document.addEventListener("keydown", (event) => {
    if (event.isTrusted === false) { return; }
    const node = event.target;
    if (event.key !== "Enter" || !node || node.nodeType !== 1 || !node.form) { return; }
    if (node.tagName.toLowerCase() === "textarea") { return; }
    const button = node.form.querySelector("button:not([type]), button[type=submit], input[type=submit], input[type=image]");
    if (!button) { return; }
    if (node.tagName.toLowerCase() === "input") {
      report("input", node, node.value);
      node.__raiEnterValue = node.value; // the change event that follows is this same step
    }
    report("click", button, undefined, true);
  }, true);

  document.addEventListener("change", (event) => {
    const node = event.target;
    if (!node || node.nodeType !== 1) { return; }
    const tag = node.tagName.toLowerCase();
    if (node.__raiEnterValue !== undefined && node.__raiEnterValue === node.value) {
      delete node.__raiEnterValue;
      return;
    }
    if (tag === "select") { report("select", node, node.value); return; }
    if (tag === "input" || tag === "textarea") { report("input", node, node.value); }
  }, true);

  return "installed";
})()`;
