/**
 * The hand-entered assumption table (spec R-32, OQ-6): Live Mode shows N/A for the four numbers the
 * platform does not have (SLA target, delay rate per hour, cost per department, setup cost of one
 * digital worker) until an admin or an executive enters them in Settings. Pure: no network, no
 * storage access here (engine/storeRound3.ts reads and writes localStorage). The table never leaves
 * the browser, so Live Mode stays GET-only. Money is USD (R-29).
 *
 * Stage R3-0 wrote the contract (types, parser, versioning, applyAssumptions, provenance). Stage R3-1
 * "live" (T-11) owns the Settings section and extends this module; the shapes below are fixed.
 */
import {
  ASSUMABLE_FIELDS, isDepartmentId,
  type AssumptionSet, type DepartmentId, type FeedField, type Provenance, type WorkFeed,
} from "./types";

export type { AssumptionSet } from "./types";

/** localStorage: a JSON array of at most `ASSUMPTIONS_MAX` sets, newest last. */
export const ASSUMPTIONS_KEY = "le.assumptions.v1";
export const ASSUMPTIONS_MAX = 10;

/** What the user enters; the version and the date are given on save. */
export type AssumptionDraft = Omit<AssumptionSet, "version" | "savedAt">;

export interface StoredAssumptions {
  history: AssumptionSet[];
  /** The stored value was unreadable: the whole table is dropped, every cell is N/A, the UI says so in one line. */
  corrupt: boolean;
}

const HH_MM = /^([01]\d|2[0-3]):[0-5]\d$/;
const YYYY_MM_DD = /^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/;

const isMoney = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v) && v >= 0;
const isSla = (v: unknown): v is string => typeof v === "string" && HH_MM.test(v);
const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** A per-department column; null on any bad key or value. `null` cells are empty cells and are dropped. */
function column<T>(raw: unknown, ok: (v: unknown) => v is T): Partial<Record<DepartmentId, T>> | null {
  if (raw === undefined || raw === null) return {};
  if (!isRecord(raw)) return null;
  const out: Partial<Record<DepartmentId, T>> = {};
  for (const [k, v] of Object.entries(raw)) {
    if (!isDepartmentId(k)) return null;
    if (v === null) continue;
    if (!ok(v)) return null;
    out[k] = v;
  }
  return out;
}

function parseSet(raw: unknown): AssumptionSet | null {
  if (!isRecord(raw)) return null;
  const { version, savedAt, enteredByRole, setupCostUsdPerWorker } = raw;
  if (typeof version !== "number" || !Number.isInteger(version) || version < 1) return null;
  if (typeof savedAt !== "string" || !YYYY_MM_DD.test(savedAt)) return null;
  if (typeof enteredByRole !== "string" || enteredByRole.trim() === "") return null;
  const slaTarget = column(raw.slaTarget, isSla);
  const delayRatePerHourUsd = column(raw.delayRatePerHourUsd, isMoney);
  const teamCostUsdPerMonth = column(raw.teamCostUsdPerMonth, isMoney);
  if (!slaTarget || !delayRatePerHourUsd || !teamCostUsdPerMonth) return null;
  const setup = setupCostUsdPerWorker === undefined ? null : setupCostUsdPerWorker;
  if (setup !== null && !isMoney(setup)) return null;
  return { version, savedAt, enteredByRole: enteredByRole.trim(), slaTarget, delayRatePerHourUsd, teamCostUsdPerMonth, setupCostUsdPerWorker: setup };
}

/**
 * Reads the stored table. Nothing stored ⇒ empty, not corrupt. Anything malformed (bad JSON, a bad cell,
 * an unknown department, versions not strictly rising) ⇒ the whole table is dropped and `corrupt` is set:
 * a half-read table could show a number the user never entered. More than `ASSUMPTIONS_MAX` ⇒ the newest.
 */
export function parseStoredAssumptions(raw: string | null): StoredAssumptions {
  if (raw === null || raw === "") return { history: [], corrupt: false };
  let v: unknown;
  try { v = JSON.parse(raw); } catch { return { history: [], corrupt: true }; }
  if (!Array.isArray(v)) return { history: [], corrupt: true };
  const history: AssumptionSet[] = [];
  for (const item of v) {
    const set = parseSet(item);
    if (!set) return { history: [], corrupt: true };
    const prev = history[history.length - 1];
    if (prev && set.version <= prev.version) return { history: [], corrupt: true };
    history.push(set);
  }
  return { history: history.slice(-ASSUMPTIONS_MAX), corrupt: false };
}

export function serializeAssumptions(history: readonly AssumptionSet[]): string {
  return JSON.stringify(history.slice(-ASSUMPTIONS_MAX));
}

/** Day of `ms` in Vietnam time, YYYY-MM-DD (the "ngày" of a saved version). */
export function vnDate(ms: number): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Ho_Chi_Minh", year: "numeric", month: "2-digit", day: "2-digit" }).format(ms);
}

/**
 * "Lưu bản mới": the next version (last + 1, or 1), dated today in Vietnam time. Null when the draft is not
 * saveable: the role is required, and every cell must pass the same checks as a stored one.
 */
export function nextAssumptionSet(history: readonly AssumptionSet[], draft: AssumptionDraft, nowMs: number): AssumptionSet | null {
  const version = (history[history.length - 1]?.version ?? 0) + 1;
  return parseSet({ ...draft, version, savedAt: vnDate(nowMs) });
}

/** The feed fields a set fills (a column with at least one cell, or a setup cost). */
export function assumedFields(set: AssumptionSet): ReadonlySet<FeedField> {
  const filled: Record<FeedField, boolean> = {
    slaTargets: Object.keys(set.slaTarget).length > 0,
    delayRates: Object.keys(set.delayRatePerHourUsd).length > 0,
    teamCost: Object.keys(set.teamCostUsdPerMonth).length > 0,
    setupCost: set.setupCostUsdPerWorker !== null,
    runs: false, approvals: false, summary: false, stream: false, waitData: false,
  };
  return new Set(ASSUMABLE_FIELDS.filter((f) => filled[f]));
}

/**
 * Demo ⇒ the feed unchanged (scripted numbers, never this table). Live: the set rides on the feed, and a
 * field with at least one number leaves `missing`; a department whose cell is empty stays N/A for that
 * department (the consumer reads the cell). Never mutates the input.
 */
export function applyAssumptions(feed: WorkFeed, set: AssumptionSet | null): WorkFeed {
  if (feed.mode === "demo") return feed;
  if (!set) return feed.assumptions === null ? feed : { ...feed, assumptions: null };
  const filled = assumedFields(set);
  const missing = new Set([...feed.missing].filter((f) => !filled.has(f)));
  return { ...feed, missing, assumptions: set };
}

/** Provenance of a result: "simulated" in Demo; "assumed" when any input came from the table; else "measured". */
export function provenanceOf(mode: WorkFeed["mode"], usedAssumption: boolean): Provenance {
  if (mode === "demo") return "simulated";
  return usedAssumption ? "assumed" : "measured";
}

// ── The Settings form (T-11): what is typed, cell by cell, and the draft it gives ──────────────────────

/** The three per-department columns of the table; the setup cost is one number for the company. */
export const ASSUMPTION_COLUMNS = ["slaTarget", "delayRatePerHourUsd", "teamCostUsdPerMonth"] as const;
export type AssumptionColumn = (typeof ASSUMPTION_COLUMNS)[number];

/** The form as typed: every cell a string, "" = empty (N/A). */
export interface AssumptionForm {
  enteredByRole: string;
  cells: Record<AssumptionColumn, Partial<Record<DepartmentId, string>>>;
  setupCostUsdPerWorker: string;
}

/** A cell that does not read: `"<column>.<department>"`, `"setupCostUsdPerWorker"` or `"enteredByRole"`. */
export type FormCell = `${AssumptionColumn}.${DepartmentId}` | "setupCostUsdPerWorker" | "enteredByRole";

export interface FormCheck {
  /** Null while any cell is invalid. */
  draft: AssumptionDraft | null;
  invalid: FormCell[];
}

/** Role length cap: a job title, not a note. */
export const ROLE_MAX = 80;

/**
 * USD with at most two decimals and a dot: "42", "42.5", "1250.00". "" ⇒ null (empty cell).
 * Rejected, so a misread can never be saved: a comma ("42,5"), a sign, thousands separators ("1.000" has three
 * decimals, which money never has), anything not a plain number.
 */
const MONEY_INPUT = /^\d{1,12}(\.\d{1,2})?$/;

export function parseMoneyInput(raw: string): number | null | "invalid" {
  const s = raw.trim();
  if (s === "") return null;
  return MONEY_INPUT.test(s) ? Number(s) : "invalid";
}

/** "HH:mm" in Vietnam time (a time input gives exactly this). "" ⇒ null. */
export function parseSlaInput(raw: string): string | null | "invalid" {
  const s = raw.trim();
  if (s === "") return null;
  return HH_MM.test(s) ? s : "invalid";
}

/** Money as typed back into the form: the shortest exact text ("42.5", "1250"). */
const moneyText = (n: number | undefined | null): string => (n === undefined || n === null ? "" : String(n));

/** The form showing a saved set (or an empty form). */
export function formOf(set: AssumptionSet | null): AssumptionForm {
  const cells: AssumptionForm["cells"] = { slaTarget: {}, delayRatePerHourUsd: {}, teamCostUsdPerMonth: {} };
  if (set) {
    for (const [d, v] of Object.entries(set.slaTarget)) cells.slaTarget[d as DepartmentId] = v;
    for (const [d, v] of Object.entries(set.delayRatePerHourUsd)) cells.delayRatePerHourUsd[d as DepartmentId] = moneyText(v);
    for (const [d, v] of Object.entries(set.teamCostUsdPerMonth)) cells.teamCostUsdPerMonth[d as DepartmentId] = moneyText(v);
  }
  return { enteredByRole: set?.enteredByRole ?? "", cells, setupCostUsdPerWorker: moneyText(set?.setupCostUsdPerWorker) };
}

/**
 * Reads the form. Every invalid cell is listed (the UI marks each one); the role is required. Empty cells are
 * dropped (N/A for that department). A valid draft goes to `saveAssumptions`, which numbers and dates it.
 */
export function draftOf(form: AssumptionForm): FormCheck {
  const invalid: FormCell[] = [];
  const role = form.enteredByRole.trim();
  if (role === "" || role.length > ROLE_MAX) invalid.push("enteredByRole");
  const slaTarget: Partial<Record<DepartmentId, string>> = {};
  const delayRatePerHourUsd: Partial<Record<DepartmentId, number>> = {};
  const teamCostUsdPerMonth: Partial<Record<DepartmentId, number>> = {};
  for (const col of ASSUMPTION_COLUMNS) {
    for (const [d, raw] of Object.entries(form.cells[col])) {
      if (!isDepartmentId(d) || raw === undefined) continue;
      const v = col === "slaTarget" ? parseSlaInput(raw) : parseMoneyInput(raw);
      if (v === "invalid") { invalid.push(`${col}.${d}`); continue; }
      if (v === null) continue;
      if (col === "slaTarget") slaTarget[d] = v as string;
      else if (col === "delayRatePerHourUsd") delayRatePerHourUsd[d] = v as number;
      else teamCostUsdPerMonth[d] = v as number;
    }
  }
  const setup = parseMoneyInput(form.setupCostUsdPerWorker);
  if (setup === "invalid") invalid.push("setupCostUsdPerWorker");
  if (invalid.length > 0 || setup === "invalid") return { draft: null, invalid };
  return { draft: { enteredByRole: role, slaTarget, delayRatePerHourUsd, teamCostUsdPerMonth, setupCostUsdPerWorker: setup }, invalid };
}
