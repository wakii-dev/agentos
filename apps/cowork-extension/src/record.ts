/**
 * Recording what the person does, in their own tab (DE O-2).
 *
 * The person signs in themselves — typing the OTP into their own browser — and
 * the recorder watches. What it keeps is deliberately thin: an action, the
 * selectors needed to find the element again, and the typed value *unless the
 * field was sensitive*. No page HTML, no cookies, no response bodies.
 *
 * ```text
 *   page  --__raiCoworkStep(json)-->  CDP binding  -->  Recorder.steps[]
 *   page  --Page.frameNavigated--------------------->  navigate step
 *   page  --Page.downloadWillBegin------------------->  download step
 * ```
 *
 * The listener is injected through CDP rather than a content script, so the
 * extension needs no `scripting` permission and nothing survives in the page
 * after `stop()`.
 *
 * Two rules that shape the output:
 *
 * * **A sensitive field's value is never recorded** — `value: null` plus
 *   `sensitive: true`, which is what makes the recording safe to store. The
 *   password and the OTP stay with the person.
 * * **The sign-in is marked, not hidden** — `stop()` inserts
 *   `__login_phase_end` after the last sign-in step, which is what lets replay
 *   skip the login instead of attempting it.
 */
import { type CdpSession, evaluate } from "./cdp";
import {
  LOGIN_PHASE_END,
  type RecordedAction,
  type Selector,
  type Step,
  isRecordedAction,
  isSelectorStrategy,
} from "./steps";

/** Binding the injected listener calls. Namespaced so a page cannot mistake it. */
export const STEP_BINDING = "__raiCoworkStep";

/** Most steps one recording may hold — the host refuses more than this too. */
export const MAX_STEPS = 2000;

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

  const selectorsFor = (node) => {
    const out = [];
    const testid = node.getAttribute
      && (node.getAttribute("data-testid") || node.getAttribute("data-test-id"));
    if (testid) { out.push({ strategy: "data-testid", value: testid }); }
    const aria = node.getAttribute && node.getAttribute("aria-label");
    if (aria) { out.push({ strategy: "aria-label", value: aria }); }
    const role = node.getAttribute && (node.getAttribute("role") || node.tagName.toLowerCase());
    const name = aria || node.name || text(node);
    if (role && name) { out.push({ strategy: "role-name", value: role + "|" + name }); }
    const label = text(node);
    if (label) { out.push({ strategy: "text", value: label }); }
    out.push({ strategy: "css", value: cssPath(node) });
    out.push({ strategy: "xpath", value: xPath(node) });
    return out;
  };

  const sensitive = (node) => {
    const type = (node.type || "").toLowerCase();
    const hints = ((node.autocomplete || "") + " " + (node.name || "") + " "
      + (node.id || "")).toLowerCase();
    return type === "password"
      || hints.indexOf("otp") >= 0
      || hints.indexOf("one-time-code") >= 0
      || hints.indexOf("captcha") >= 0
      || hints.indexOf("password") >= 0;
  };

  const report = (action, node, value) => {
    try {
      const secret = node ? sensitive(node) : false;
      window[BINDING](JSON.stringify({
        action: action,
        selectors: node ? selectorsFor(node) : [],
        value: secret ? null : (value === undefined ? undefined : String(value).slice(0, 2000)),
        sensitive: secret ? true : undefined,
        description_auto: node
          ? (action + " " + (text(node) || node.tagName.toLowerCase()))
          : action,
        url: location.href,
      }));
    } catch (error) {
      // A page that breaks our listener must not break the page.
    }
  };

  document.addEventListener("click", (event) => {
    const node = event.target;
    if (node && node.nodeType === 1) { report("click", node); }
  }, true);

  document.addEventListener("change", (event) => {
    const node = event.target;
    if (!node || node.nodeType !== 1) { return; }
    const tag = node.tagName.toLowerCase();
    if (tag === "select") { report("select", node, node.value); return; }
    if (tag === "input" || tag === "textarea") { report("input", node, node.value); }
  }, true);

  return "installed";
})()`;

/** A recording in progress. */
export type Recorder = {
  /** Steps captured so far, in order. */
  steps(): Step[];
  /** Stops listening and returns the finished recording. */
  stop(): Promise<Step[]>;
};

export type RecorderOptions = {
  /** Where to start. Omitted => record the page the person is already on. */
  startUrl?: string;
  /** Called as steps arrive, so a long recording can report progress. */
  onStep?: (step: Step) => void;
};

/**
 * Starts recording the attached tab.
 *
 * The listener is installed for *future* documents and evaluated once in the
 * current one, so recording works whether the person navigates first or starts
 * on the page.
 */
export async function startRecording(
  session: CdpSession,
  options: RecorderOptions = {},
): Promise<Recorder> {
  const steps: Step[] = [];
  let lastUrl = "";

  const push = (step: Omit<Step, "seq">) => {
    if (steps.length >= MAX_STEPS) {
      return;
    }
    const complete: Step = { seq: steps.length, ...step };
    steps.push(complete);
    options.onStep?.(complete);
  };

  await session.send("Page.enable");
  await session.send("Runtime.enable");
  await session.send("Runtime.addBinding", { name: STEP_BINDING });
  await session.send("Page.addScriptToEvaluateOnNewDocument", { source: RECORDER_SOURCE });

  const unsubscribe = session.on((event) => {
    if (event.method === "Runtime.bindingCalled") {
      const params = event.params as { name?: string; payload?: string };
      if (params.name !== STEP_BINDING || typeof params.payload !== "string") {
        return;
      }
      const step = readReportedStep(params.payload);
      if (step) {
        push(step);
      }
      return;
    }
    if (event.method === "Page.frameNavigated") {
      const frame = (event.params as { frame?: { url?: string; parentId?: string } }).frame;
      // Main frame only: an advert iframe navigating is not a step.
      if (!frame || frame.parentId || typeof frame.url !== "string") {
        return;
      }
      if (frame.url === lastUrl || frame.url === "about:blank") {
        return;
      }
      lastUrl = frame.url;
      push({ action: "navigate", url: frame.url, description_auto: `navigate ${frame.url}` });
      return;
    }
    if (event.method === "Page.downloadWillBegin") {
      const params = event.params as { suggestedFilename?: string };
      push({
        action: "download",
        filename_pattern: filenamePattern(params.suggestedFilename ?? ""),
        description_auto: `download ${params.suggestedFilename ?? ""}`,
      });
    }
  });

  if (options.startUrl) {
    lastUrl = options.startUrl;
    push({
      action: "navigate",
      url: options.startUrl,
      description_auto: `navigate ${options.startUrl}`,
    });
    await session.send("Page.navigate", { url: options.startUrl });
  } else {
    // Install into the document that is already open.
    await evaluate<string>(session, RECORDER_SOURCE);
  }

  return {
    steps: () => steps.slice(),
    async stop() {
      unsubscribe();
      try {
        await session.send("Runtime.removeBinding", { name: STEP_BINDING });
      } catch {
        // The tab may have gone; the recording is still what it is.
      }
      return withLoginPhaseMarker(steps);
    },
  };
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
  return step;
}

/**
 * Inserts `__login_phase_end` after the sign-in.
 *
 * A conservative heuristic: the marker goes after the last step that touched a
 * sensitive field (the password or the OTP), plus the submit click that follows
 * it. With no sensitive step there was no sign-in to skip and nothing is
 * inserted — replay then runs everything, which is the safe direction to be
 * wrong in.
 */
export function withLoginPhaseMarker(steps: readonly Step[]): Step[] {
  let lastSensitive = -1;
  steps.forEach((step, index) => {
    if (step.sensitive === true) {
      lastSensitive = index;
    }
  });
  if (lastSensitive < 0) {
    return steps.map((step, index) => ({ ...step, seq: index }));
  }
  const boundary = steps[lastSensitive + 1]?.action === "click" ? lastSensitive + 1 : lastSensitive;
  const out: Step[] = [];
  steps.forEach((step, index) => {
    out.push({ ...step, seq: out.length });
    if (index === boundary) {
      out.push({
        seq: out.length,
        action: LOGIN_PHASE_END,
        description_auto: "hết phần đăng nhập",
      });
    }
  });
  return out;
}

/**
 * Turns a downloaded name into a pattern, because the date in it changes every
 * run: `bang-ke-2026-10-17.xlsx` becomes `bang-ke-*.xlsx`.
 */
export function filenamePattern(filename: string): string {
  if (!filename) {
    return "*";
  }
  const dot = filename.lastIndexOf(".");
  const stem = dot > 0 ? filename.slice(0, dot) : filename;
  const extension = dot > 0 ? filename.slice(dot) : "";
  const generalised = stem.replace(/[0-9][0-9_.-]*[0-9]|[0-9]/g, "*").replace(/\*{2,}/g, "*");
  return `${generalised}${extension}`;
}
