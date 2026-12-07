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
 * * **A read-back is marked by Alt/Option+click, and only its selectors are
 *   kept** (spec mcp-enablement R-8) — the gesture records a `read_text` step
 *   named `result_<n>` instead of a click. The element's text is the RESULT, so
 *   none of it is captured now: no label, no text-derived selector.
 */
import { type CdpSession, evaluate } from "./cdp";
import { LOGIN_PHASE_END, type Step } from "./steps";
import { SECRETS_GONE } from "./sensitive";
import { RECORDER_SOURCE, STEP_BINDING } from "./record-source";
import { classifyRecording, markNavigated, readReportedSignal, readReportedStep } from "./record-report";

export { classifyRecording, readReportedSignal, readReportedStep };
export { RECORDER_SOURCE, STEP_BINDING };

/**
 * Set on the step after which the page reported [`SECRETS_GONE`]. A symbol so
 * it rides along through `{...step}` copies (re-attach resumes) but never
 * reaches the wire — `JSON.stringify` skips symbol keys.
 */
export const LOGIN_ENDED_AFTER: unique symbol = Symbol("login_ended_after");

/** Most steps one recording may hold — the host refuses more than this too. */
export const MAX_STEPS = 2000;

/** A recording in progress. */
export type Recorder = {
  /** Steps captured so far, in order. */
  steps(): Step[];
  /**
   * Records a popup the page opened: its `page_index` is returned, its steps
   * carry it, and a `new_page` step with its address opens them.
   */
  addPage(popup: CdpSession): Promise<number>;
  /** The popup was closed: writes `close_page` (when it had been announced). */
  closePage(page: number): void;
  /** Stops listening and returns the finished recording. */
  stop(): Promise<Step[]>;
};

export type RecorderOptions = {
  /** Where to start. Omitted => record the page the person is already on. */
  startUrl?: string;
  /**
   * The tab was opened at `startUrl` already (a new recording tab): record it
   * as step 0 but do not navigate again — a second navigation would reload a
   * sign-in page the person may already be typing into.
   */
  openedAtStartUrl?: boolean;
  /**
   * Steps captured before the debugger was re-attached to the same tab: the
   * new recorder continues after them instead of starting from zero (R-5).
   */
  resumeFrom?: readonly Step[];
  /** Called as steps arrive, so a long recording can report progress. */
  onStep?: (step: Step) => void;
};

/**
 * The blank page a new recording tab opens on. It is where the person starts
 * typing an address, never something they did, so it is never a step.
 */
export function isBlankUrl(url: string): boolean {
  return /^about:blank([?#]|$)/.test(url);
}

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
  const steps: Step[] = (options.resumeFrom ?? []).map((step) => ({ ...step }));
  let lastUrl = [...steps].reverse().find((step) => step.action === "navigate")?.url ?? "";

  // Whether the main frame is on the blank page right now. A new recording tab
  // opened without a start address starts there; every main-frame navigation
  // updates it. Nothing the person does on the blank page is a step — a click
  // there (focusing the address bar's page) would replay against no page at
  // all (TD-0606), so the rule covers every action, not only `navigate`.
  const startsBlank =
    options.startUrl !== undefined
      ? isBlankUrl(options.startUrl)
      : options.openedAtStartUrl === true && !options.resumeFrom;
  let onBlankPage = startsBlank;

  // Popups the page opened (page 0 is the tab the recording started in). A
  // popup's steps carry its `page_index`; they start once its `new_page` step —
  // with the address it settled on — has been written, because the replay needs
  // that address to know where the popup may go.
  const popups = new Map<number, { lastUrl: string; announced: boolean }>();
  let nextPage = 1;

  const push = (step: Omit<Step, "seq">, page = 0) => {
    if (steps.length >= MAX_STEPS) {
      return;
    }
    const popup = page === 0 ? undefined : popups.get(page);
    if (page !== 0 && !popup) {
      return; // a popup that is already closed
    }
    if (page === 0 && onBlankPage) {
      return;
    }
    if (popup && !popup.announced && step.action !== "new_page") {
      return;
    }
    if (step.action === "navigate" && typeof step.url === "string" && isBlankUrl(step.url)) {
      return;
    }
    const complete: Step = { seq: steps.length, ...step, ...(page === 0 ? {} : { page_index: page }) };
    if (complete.action === "read_text") {
      // Named here, not by the page: result_1, result_2 … across resumes.
      const n = steps.filter((done) => done.action === "read_text").length + 1;
      complete.result_field = `result_${n}`;
      complete.description_auto = `read_text result_${n}`;
    }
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
      if (readReportedSignal(params.payload) === SECRETS_GONE) {
        const last = steps[steps.length - 1] as MarkedStep | undefined;
        if (last) {
          last[LOGIN_ENDED_AFTER] = true;
        }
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
      onBlankPage = isBlankUrl(frame.url);
      markNavigated(steps); // a new document, even at the same url (TD-0675)
      if (frame.url === lastUrl || onBlankPage) {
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

  if (options.resumeFrom) {
    // Chrome cut the session and the page may have moved on meanwhile (the
    // sign-in submitted, the portal went to its home page): no
    // `frameNavigated` was seen for that, so the page the tab is on now is
    // recorded, or the steps after it would replay on the wrong page (G-3).
    try {
      const tree = (await session.send("Page.getFrameTree")) as {
        frameTree?: { frame?: { url?: string } };
      };
      const url = tree.frameTree?.frame?.url;
      if (typeof url === "string") {
        onBlankPage = isBlankUrl(url);
      }
      if (typeof url === "string" && url !== lastUrl && !isBlankUrl(url)) {
        lastUrl = url;
        push({ action: "navigate", url, description_auto: `navigate ${url}` });
      }
    } catch (error) {
      // The page is mid-navigation: its `frameNavigated` follows and is recorded.
      console.warn("[cowork] could not read the page after re-attach", error);
    }
  }

  const startUrl =
    options.startUrl && !isBlankUrl(options.startUrl) ? options.startUrl : undefined;
  if (startUrl) {
    lastUrl = startUrl;
    push({ action: "navigate", url: startUrl, description_auto: `navigate ${startUrl}` });
  }
  if (startUrl && !options.openedAtStartUrl) {
    await session.send("Page.navigate", { url: startUrl });
  } else if (options.openedAtStartUrl || options.resumeFrom) {
    // A tab we just opened (or re-attached to) may still be loading, so the
    // document in it can be replaced while this runs. That document is then
    // covered by the new-document script installed above; a failure here is
    // not a lost listener and must not end the recording.
    try {
      await evaluate<string>(session, RECORDER_SOURCE);
    } catch (error) {
      console.warn("[cowork] recorder not installed in the loading document", error);
    }
  } else {
    // Install into the document that is already open.
    await evaluate<string>(session, RECORDER_SOURCE);
  }

  const popupOff: Array<() => void> = [];

  /** Writes the `new_page` step for a popup once its address is known. */
  const announce = (page: number, url: string) => {
    const state = popups.get(page);
    if (!state || state.announced || isBlankUrl(url)) {
      return;
    }
    state.announced = true;
    state.lastUrl = url;
    push({ action: "new_page", url, description_auto: `new_page ${url}` }, page);
  };

  const watchPopup = (popup: CdpSession, page: number): (() => void) =>
    popup.on((event) => {
      const state = popups.get(page);
      if (!state) {
        return;
      }
      if (event.method === "Runtime.bindingCalled") {
        const params = event.params as { name?: string; payload?: string };
        if (params.name !== STEP_BINDING || typeof params.payload !== "string") {
          return;
        }
        if (readReportedSignal(params.payload) !== null) {
          return; // the sign-in evidence is tracked on the first tab only
        }
        const step = readReportedStep(params.payload);
        if (step) {
          push(step, page);
        }
        return;
      }
      if (event.method === "Page.frameNavigated") {
        const frame = (event.params as { frame?: { url?: string; parentId?: string } }).frame;
        if (!frame || frame.parentId || typeof frame.url !== "string") {
          return;
        }
        if (!state.announced) {
          announce(page, frame.url);
          return;
        }
        markNavigated(steps);
        if (frame.url === state.lastUrl || isBlankUrl(frame.url)) {
          return;
        }
        state.lastUrl = frame.url;
        push({ action: "navigate", url: frame.url, description_auto: `navigate ${frame.url}` }, page);
        return;
      }
      if (event.method === "Page.downloadWillBegin") {
        const params = event.params as { suggestedFilename?: string };
        push(
          {
            action: "download",
            filename_pattern: filenamePattern(params.suggestedFilename ?? ""),
            description_auto: `download ${params.suggestedFilename ?? ""}`,
          },
          page,
        );
      }
    });

  return {
    steps: () => steps.slice(),
    async addPage(popup: CdpSession): Promise<number> {
      const page = nextPage;
      nextPage += 1;
      popups.set(page, { lastUrl: "", announced: false });
      await popup.send("Page.enable");
      await popup.send("Runtime.enable");
      await popup.send("Runtime.addBinding", { name: STEP_BINDING });
      await popup.send("Page.addScriptToEvaluateOnNewDocument", { source: RECORDER_SOURCE });
      popupOff.push(watchPopup(popup, page));
      try {
        // The popup may have settled before the debugger got there.
        const tree = (await popup.send("Page.getFrameTree")) as { frameTree?: { frame?: { url?: string } } };
        const url = tree.frameTree?.frame?.url;
        if (typeof url === "string") {
          announce(page, url);
        }
      } catch (error) {
        console.warn("[cowork] could not read the popup address", error);
      }
      try {
        await evaluate<string>(popup, RECORDER_SOURCE);
      } catch (error) {
        console.warn("[cowork] recorder not installed in the popup", error);
      }
      return page;
    },
    closePage(page: number): void {
      const state = popups.get(page);
      if (!state) {
        return;
      }
      if (state.announced) {
        push({ action: "close_page", description_auto: "close_page" }, page);
      }
      popups.delete(page);
    },
    async stop() {
      unsubscribe();
      for (const off of popupOff) {
        off();
      }
      try {
        await session.send("Runtime.removeBinding", { name: STEP_BINDING });
      } catch {
        // The tab may have gone; the recording is still what it is.
      }
      return withLoginPhaseMarker(steps);
    },
  };
}

/** A step that may carry the in-page "sign-in ended here" evidence. */
type MarkedStep = Step & { [LOGIN_ENDED_AFTER]?: true };

/**
 * Inserts `__login_phase_end` after the sign-in (F-2).
 *
 * The sign-in runs up to the last step that touched a secret field (password,
 * OTP, captcha — R-6) and then on until the first evidence that it SUCCEEDED:
 *
 * * a main-frame navigation after that step ⇒ the marker goes just before it
 *   (classic form post, redirect to the home page);
 * * the page reported every secret field gone (`LOGIN_ENDED_AFTER`, a modal
 *   closed after its XHR — the address never changes) ⇒ the marker goes just
 *   after the step it was reported behind.
 *
 * So a failed attempt (the dialog stays, the person retypes the captcha), a
 * misclick inside the dialog and the final submit all fall before the marker,
 * and nothing after the dialog closed does. With no evidence the old rule
 * stands: after the last secret step, plus the click that follows it. With no
 * secret step there was no sign-in and nothing is inserted — replay then runs
 * everything, which is the safe direction to be wrong in.
 */
export function withLoginPhaseMarker(steps: readonly Step[]): Step[] {
  const plain = (step: Step, seq: number): Step => {
    const { [LOGIN_ENDED_AFTER]: _evidence, ...rest } = step as MarkedStep;
    return { ...rest, seq };
  };
  // The sign-in is the FIRST run of secret fields, up to the first navigation
  // after one (the page the sign-in led to). A later secret
  // field — a one-time code the portal asks for in the middle of the work,
  // before a statement download — is part of the flow, not of the sign-in:
  // taking it for the sign-in moved the marker past everything before it and
  // the replay skipped the whole flow. At replay such a field is left to the
  // person (`replay.ts`: needPerson).
  let lastSensitive = steps.findIndex((step) => step.sensitive === true);
  for (let index = lastSensitive + 1; lastSensitive >= 0 && index < steps.length; index += 1) {
    if (steps[index].action === "navigate") {
      break;
    }
    if (steps[index].sensitive === true) {
      lastSensitive = index;
    }
  }
  if (lastSensitive < 0) {
    return steps.map((step, index) => plain(step, index));
  }
  let boundary = -1;
  for (let index = lastSensitive; index < steps.length && boundary < 0; index += 1) {
    if (index > lastSensitive && steps[index].action === "navigate") {
      boundary = index - 1;
    } else if ((steps[index] as MarkedStep)[LOGIN_ENDED_AFTER] === true) {
      boundary = index;
    }
  }
  if (boundary < 0) {
    boundary = steps[lastSensitive + 1]?.action === "click" ? lastSensitive + 1 : lastSensitive;
  }
  const out: Step[] = [];
  steps.forEach((step, index) => {
    out.push(plain(step, out.length));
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
