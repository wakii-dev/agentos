/**
 * The recorded-step format — one definition, used by the recorder and the
 * replayer.
 *
 * The shape is NOT invented here: it is
 * `services/runtime/skill_types/_schemas.py::RECORDED_STEP_SCHEMA`, which is
 * what `skill_recordings.recorded_steps` holds and what the server's own
 * browser produces. A recording made in the user's tab must be replayable by
 * the server (and vice versa), so there is exactly one format and this module
 * mirrors it. `tests/steps.test.ts` parses the Python source and fails when the
 * two drift.
 *
 * What this module deliberately does NOT do: capture page content. A step
 * carries selectors, an action and — unless the field was sensitive — the typed
 * value. No HTML, no cookies, no response bodies (SDD ch.4 §4.4). A `read_text`
 * step (spec mcp-enablement R-8) names an element and the `result_field` its
 * text is returned under at REPLAY time; the step itself carries no page text.
 * A `capture_page` step (spec cowork-sheet-row-enrich H1) carries only the
 * bare `filename` the page is saved under at REPLAY time — again no content.
 * A `screenshot` step (spec recording-screenshot-evidence R-1) is inserted by the
 * Recording Studio editor, never recorded here, and only the server's browser
 * replays it: this build refuses a job that carries one (R-9, `replay.ts`).
 */

/** `RECORDED_STEP_SCHEMA.properties.action.enum`, same order. */
export const RECORDED_ACTIONS = [
  "navigate",
  "click",
  "input",
  "select",
  "wait",
  "download",
  "wait_manual",
  "new_page",
  "close_page",
  "hover",
  "__login_phase_end",
  "read_text",
  "capture_page",
  "screenshot",
] as const;

/** `…selectors.items.properties.strategy.enum`, same order. */
export const SELECTOR_STRATEGIES = [
  "data-testid",
  "aria-label",
  "role-name",
  "text",
  "css",
  "xpath",
] as const;

export type RecordedAction = (typeof RECORDED_ACTIONS)[number];
export type SelectorStrategy = (typeof SELECTOR_STRATEGIES)[number];

export type Selector = {
  readonly strategy: SelectorStrategy;
  readonly value: string;
};

/**
 * One recorded step. Only `seq` and `action` are required, exactly as the
 * schema has it; everything else is optional so a step never carries a field
 * the schema would reject.
 */
export type Step = {
  seq: number;
  action: RecordedAction;
  selectors?: Selector[];
  /** Typed value, or `null` when the field was sensitive. */
  value?: string | null;
  url?: string;
  filename_pattern?: string;
  timeout_seconds?: number;
  dynamic?: boolean;
  sensitive?: boolean;
  description_auto?: string;
  description_user?: string;
  page_index?: number;
  /** `capture_page`: the bare name the page is saved under (H1); default [`CAPTURE_DEFAULT_FILENAME`]. */
  filename?: string;
  /** `read_text` only: the name the element's text is returned under (R-8). */
  result_field?: string;
  /** R-13: the recorder saw this step submit a form (AD-R13-1). */
  submits?: boolean;
  /**
   * TD-0675 (C-2): an `input`/`select` after which the main frame loaded a new
   * document — same URL included (an ASP.NET postback) — before the next step.
   */
  navigates?: boolean;
};

/** `RECORDED_STEP_SCHEMA.properties.result_field.pattern`. */
export const RESULT_FIELD_PATTERN = /^[a-z][a-z0-9_]{0,63}$/;

/** What a `capture_page` step without `filename` saves the page as (H1). */
export const CAPTURE_DEFAULT_FILENAME = "page.html";

/** `RECORDED_STEP_SCHEMA.properties.filename.maxLength` (code points, as jsonschema counts). */
export const FILENAME_MAX_CHARS = 200;

/**
 * `RECORDED_STEP_SCHEMA.properties.filename`: 1–200 characters, no `/` or `\`,
 * no leading dot — a bare name, so the saved file cannot be steered into a
 * folder or hidden.
 */
export function isBareFilename(value: unknown): value is string {
  if (typeof value !== "string") {
    return false;
  }
  const length = Array.from(value).length;
  return length >= 1 && length <= FILENAME_MAX_CHARS && !value.startsWith(".") && !/[/\\]/.test(value);
}

/** Marks the end of the login phase; steps up to it are the sign-in steps. */
export const LOGIN_PHASE_END: RecordedAction = "__login_phase_end";

/** Default per-step timeout, matching the schema's `timeout_seconds` default. */
export const DEFAULT_STEP_TIMEOUT_SECONDS = 30;

/**
 * Schemes a `navigate` step may be replayed against.
 *
 * `navigate` is the only recorded field that is *executed* as a URL
 * (`Page.navigate` in the person's signed-in tab), and the signed pack's
 * `allowlist.origins` does not cover it — the host checks `payload.origin`, not
 * the steps. So `javascript:` here would be script execution in that session,
 * `file:` a local read and `data:` an attacker-authored document. The host
 * refuses the same shapes (`jobs::NAVIGABLE_SCHEMES`); both sides check,
 * because either side alone is one refactor away from being the only one.
 */
export const NAVIGABLE_SCHEMES = ["http:", "https:"] as const;

/** `true` when `raw` is a URL a `navigate` step may be replayed against. */
export function isNavigableUrl(raw: string): boolean {
  try {
    return (NAVIGABLE_SCHEMES as readonly string[]).includes(new URL(raw).protocol);
  } catch {
    return false;
  }
}

/** Upper bound for a step's wait, so one bad step cannot hold a job forever. */
export const MAX_STEP_TIMEOUT_SECONDS = 300;

export function isRecordedAction(value: unknown): value is RecordedAction {
  return typeof value === "string" && (RECORDED_ACTIONS as readonly string[]).includes(value);
}

export function isSelectorStrategy(value: unknown): value is SelectorStrategy {
  return typeof value === "string" && (SELECTOR_STRATEGIES as readonly string[]).includes(value);
}

/**
 * Validates and normalises steps handed over by the host for replay.
 *
 * Throws rather than skipping: a step the extension does not understand means
 * the recording and this build disagree, and clicking "the rest of it" on a tax
 * portal is worse than stopping with a named reason.
 */
export function parseSteps(raw: unknown): Step[] {
  if (!Array.isArray(raw)) {
    throw new StepError("steps_not_array");
  }
  if (raw.length === 0) {
    throw new StepError("steps_empty");
  }
  return raw.map((item, index) => parseStep(item, index));
}

function parseStep(raw: unknown, index: number): Step {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) {
    throw new StepError(`step_${index}_not_object`);
  }
  const source = raw as Record<string, unknown>;
  if (typeof source.seq !== "number" || !Number.isInteger(source.seq) || source.seq < 0) {
    throw new StepError(`step_${index}_seq`);
  }
  if (!isRecordedAction(source.action)) {
    throw new StepError(`step_${index}_action:${String(source.action)}`);
  }
  const step: Step = { seq: source.seq, action: source.action };
  if (source.selectors !== undefined) {
    if (!Array.isArray(source.selectors)) {
      throw new StepError(`step_${index}_selectors`);
    }
    step.selectors = source.selectors.map((selector, position) => {
      const candidate = selector as Record<string, unknown>;
      if (!isSelectorStrategy(candidate?.strategy) || typeof candidate?.value !== "string") {
        throw new StepError(`step_${index}_selector_${position}`);
      }
      return { strategy: candidate.strategy, value: candidate.value };
    });
  }
  if (typeof source.value === "string" || source.value === null) {
    step.value = source.value;
  }
  if (typeof source.url === "string") {
    step.url = source.url;
  }
  // `navigate` is the one URL this build acts on, so it is checked here rather
  // than at the moment it is handed to `Page.navigate` — see NAVIGABLE_SCHEMES.
  // Other actions keep `url` as provenance and are not held to it.
  if (step.action === "navigate" && !isNavigableUrl(step.url ?? "")) {
    throw new StepError(`step_${index}_url_scheme`);
  }
  if (source.filename !== undefined) {
    if (!isBareFilename(source.filename)) {
      throw new StepError(`step_${index}_filename`);
    }
    step.filename = source.filename;
  }
  if (typeof source.filename_pattern === "string") {
    step.filename_pattern = source.filename_pattern;
  }
  if (typeof source.timeout_seconds === "number" && source.timeout_seconds > 0) {
    step.timeout_seconds = Math.min(Math.trunc(source.timeout_seconds), MAX_STEP_TIMEOUT_SECONDS);
  }
  for (const flag of ["dynamic", "sensitive", "submits", "navigates"] as const) {
    if (typeof source[flag] === "boolean") {
      step[flag] = source[flag] as boolean;
    }
  }
  if (typeof source.page_index === "number" && source.page_index >= 0) {
    step.page_index = Math.trunc(source.page_index);
  }
  if (source.result_field !== undefined) {
    if (typeof source.result_field !== "string" || !RESULT_FIELD_PATTERN.test(source.result_field)) {
      throw new StepError(`step_${index}_result_field`);
    }
    step.result_field = source.result_field;
  }
  // The schema's `if action == read_text then required [result_field, selectors]`.
  // An empty selector list is refused too: it satisfies `required` but names
  // no element, and reading "something" is not what was recorded.
  if (step.action === "read_text") {
    if (step.result_field === undefined) {
      throw new StepError(`step_${index}_result_field_missing`);
    }
    if (!step.selectors || step.selectors.length === 0) {
      throw new StepError(`step_${index}_selectors_missing`);
    }
  }
  return step;
}

/** A step the extension will not act on. Named, never silent. */
export class StepError extends Error {
  constructor(detail: string) {
    super(detail);
    this.name = "StepError";
  }
}

/**
 * Where replay should start.
 *
 * In the user's own session the sign-in has already happened, so the steps up
 * to and including `__login_phase_end` are not replayed — that is exactly what
 * "bring your own tab" buys. Without the marker everything is replayed.
 */
export function replayStartIndex(steps: readonly Step[]): number {
  const marker = steps.findIndex((step) => step.action === LOGIN_PHASE_END);
  return marker < 0 ? 0 : marker + 1;
}

/** What a "capture-only" recording may replay, besides at least one `capture_page`. */
export const CAPTURE_ONLY_ACTIONS = ["navigate", "wait", "capture_page"] as const;

/**
 * `true` for a "capture-only" recording (spec cowork-sheet-row-enrich H1): the
 * steps the replay runs (after the login marker, [`replayStartIndex`]) are all
 * `navigate` / `wait` / `capture_page`, with at least one `capture_page`.
 *
 * Such a replay does NOT stop when the page looks like a sign-in page: it
 * types, clicks and submits nothing, so there is nothing to protect by
 * stopping, and the server checks the saved HTML itself (a login wall is a
 * per-row reason there, H3). Every other recording keeps the login stop.
 * Requiring a `capture_page` keeps a recording that saves nothing out of the
 * exemption — there would be no server check to stand in for the stop.
 */
export function isCaptureOnly(steps: readonly Step[]): boolean {
  const replayed = steps.slice(replayStartIndex(steps));
  return (
    replayed.some((step) => step.action === "capture_page") &&
    replayed.every((step) => (CAPTURE_ONLY_ACTIONS as readonly string[]).includes(step.action))
  );
}

/**
 * The first step a run starting at `from` would reach whose action is not in
 * `replayable`, or `null` — so a job this build cannot finish is refused before
 * it acts (R-9). With `stopBeforeSeq` (a test replay's stop point) the steps
 * from that seq on are never reached and do not count.
 */
export function firstUnreplayable(
  steps: readonly Step[],
  from: number,
  replayable: readonly string[],
  stopBeforeSeq?: number,
): Step | null {
  for (const step of steps.slice(from)) {
    if (stopBeforeSeq !== undefined && step.seq >= stopBeforeSeq) {
      return null;
    }
    if (!replayable.includes(step.action)) {
      return step;
    }
  }
  return null;
}

/**
 * Origins a popup (`new_page`) may open on: those of the replayed `navigate` /
 * `new_page` steps, `${X}` resolved the way the replay resolves them. The host
 * checks the same URLs against the pack's allowlist before the job starts
 * (`web_scope.rs`), so this is the host's decision carried to the tab: a popup
 * that lands anywhere else — a redirect, an advert — is refused, never driven.
 * A URL that does not resolve or parse contributes nothing.
 */
export function allowedPageOrigins(
  steps: readonly Step[],
  params: Readonly<Record<string, string>>,
): Set<string> {
  const origins = new Set<string>();
  for (const step of steps.slice(replayStartIndex(steps))) {
    if ((step.action !== "navigate" && step.action !== "new_page") || !step.url) {
      continue;
    }
    try {
      const url = new URL(resolveValue(step.url, params));
      if ((NAVIGABLE_SCHEMES as readonly string[]).includes(url.protocol)) {
        origins.add(url.origin);
      }
    } catch {
      // Not a URL once resolved: it allows nothing.
    }
  }
  return origins;
}

/** Milliseconds a step may take, bounded. */
export function stepTimeoutMs(step: Step): number {
  const seconds = Math.min(
    step.timeout_seconds ?? DEFAULT_STEP_TIMEOUT_SECONDS,
    MAX_STEP_TIMEOUT_SECONDS,
  );
  return seconds * 1000;
}

/**
 * Substitutes `${name}` placeholders with the values the server resolved.
 *
 * A placeholder with no value is an error rather than an empty string: typing
 * "" into a date field on a tax portal silently downloads the wrong report.
 */
export function resolveValue(
  value: string | null | undefined,
  params: Readonly<Record<string, string>>,
): string {
  if (value === null || value === undefined) {
    return "";
  }
  return value.replace(/\$\{([a-zA-Z0-9_.-]+)\}/g, (_match, name: string) => {
    const resolved = params[name];
    if (resolved === undefined) {
      throw new StepError(`dynamic_param_missing:${name}`);
    }
    return resolved;
  });
}
