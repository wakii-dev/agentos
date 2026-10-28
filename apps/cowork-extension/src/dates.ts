/**
 * Reading a date out of what a field shows (TD-2192) — the extension's port of
 * the server replayer's `services/runtime/replay/dates.py` (TD-0237), so both
 * replayers decide "is this the requested date?" the same way: semantically,
 * not textually. A picker may show the typed date in its own format (typed
 * ISO, shown dd/mm/yyyy); a picker that kept its pre-filled default shows a
 * DIFFERENT date, and that is never a success.
 *
 * Pure functions only: nothing here touches a page.
 */

/** One textual date format: the order of its day/month/year parts and the separator. */
export type DateFormat = {
  readonly name: string;
  readonly order: readonly ("d" | "m" | "y")[];
  readonly sep: "/" | "-";
};

const fmt = (name: string, order: DateFormat["order"], sep: DateFormat["sep"]): DateFormat => ({ name, order, sep });

/** Formats a requested value may arrive in — VN portals dd/mm/yyyy first (`_DATE_PARSE_FORMATS`). */
export const DATE_PARSE_FORMATS: readonly DateFormat[] = [
  fmt("dd/mm/yyyy", ["d", "m", "y"], "/"),
  fmt("yyyy-mm-dd", ["y", "m", "d"], "-"),
  fmt("dd-mm-yyyy", ["d", "m", "y"], "-"),
  fmt("yyyy/mm/dd", ["y", "m", "d"], "/"),
  fmt("mm/dd/yyyy", ["m", "d", "y"], "/"),
];

/**
 * Order to re-render a requested date when the field does not take the format
 * it came in (`_DATE_RENDER_FORMATS`): ISO first — many pickers parse only it.
 */
export const DATE_RENDER_FORMATS: readonly DateFormat[] = [
  DATE_PARSE_FORMATS[1],
  DATE_PARSE_FORMATS[0],
  DATE_PARSE_FORMATS[2],
  DATE_PARSE_FORMATS[3],
];

/** A calendar date, no time, no zone. */
export type CalendarDate = { readonly y: number; readonly m: number; readonly d: number };

/** `text` read in exactly `format`, or `null` (a day that does not exist is `null`). */
export function parseDateAs(text: string, format: DateFormat): CalendarDate | null {
  const parts = text.trim().split(format.sep);
  if (parts.length !== 3) {
    return null;
  }
  const value: Record<string, number> = {};
  for (let index = 0; index < 3; index += 1) {
    const part = parts[index];
    const key = format.order[index];
    if (!(key === "y" ? /^\d{4}$/ : /^\d{1,2}$/).test(part)) {
      return null;
    }
    value[key] = Number(part);
  }
  const { y, m, d } = value;
  const probe = new Date(Date.UTC(y, m - 1, d));
  if (probe.getUTCFullYear() !== y || probe.getUTCMonth() !== m - 1 || probe.getUTCDate() !== d) {
    return null;
  }
  return { y, m, d };
}

/** The first parse format `text` reads in, with the date — or `null`: a free-text value. */
export function parseDate(text: string): { date: CalendarDate; format: DateFormat } | null {
  for (const format of DATE_PARSE_FORMATS) {
    const date = parseDateAs(text, format);
    if (date) {
      return { date, format };
    }
  }
  return null;
}

/** `date` written in `format`, zero-padded. */
export function renderDate(date: CalendarDate, format: DateFormat): string {
  const text = { y: String(date.y).padStart(4, "0"), m: String(date.m).padStart(2, "0"), d: String(date.d).padStart(2, "0") };
  return format.order.map((key) => text[key]).join(format.sep);
}

function sameDate(a: CalendarDate, b: CalendarDate): boolean {
  return a.y === b.y && a.m === b.m && a.d === b.d;
}

/**
 * True when what the field shows IS `requested` (`_readback_is_date`). The
 * format that was TYPED is tried first — it settles dd/mm vs mm/dd — then the
 * parse order above. A datetime picker's trailing time (`2026-06-30 00:00`) is
 * ignored. Empty, unparseable or another date: false — never "non-empty = ok".
 */
export function readbackIsDate(readBack: string, requested: CalendarDate, typed: DateFormat | null): boolean {
  const shown = readBack.trim();
  if (!shown) {
    return false;
  }
  for (const text of new Set([shown, shown.split(/\s+/)[0]])) {
    const asTyped = typed ? parseDateAs(text, typed) : null;
    if (asTyped) {
      return sameDate(asTyped, requested);
    }
    const parsed = parseDate(text);
    if (parsed) {
      return sameDate(parsed.date, requested);
    }
  }
  return false;
}

/** One string to type into a date field, and the format it is written in. */
export type DateCandidate = { readonly text: string; readonly format: DateFormat };

/**
 * What to type into a field asked for `value`, in order (`_date_candidates`):
 * the value as given first, then the same date in each render format. A
 * free-text value is typed as it is — one candidate, `format: null`.
 */
export function inputCandidates(value: string): { requested: CalendarDate | null; candidates: Array<{ text: string; format: DateFormat | null }> } {
  const parsed = parseDate(value);
  if (!parsed) {
    return { requested: null, candidates: [{ text: value, format: null }] };
  }
  const candidates: DateCandidate[] = [{ text: value, format: parsed.format }];
  for (const format of DATE_RENDER_FORMATS) {
    const text = renderDate(parsed.date, format);
    if (!candidates.some((seen) => seen.text === text)) {
      candidates.push({ text, format });
    }
  }
  return { requested: parsed.date, candidates };
}
