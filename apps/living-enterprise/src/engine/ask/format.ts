/**
 * An answer is stored in both languages at once (Answer.text is a Message), so its numbers are written the
 * way each language writes them, here, once. Money is USD through `fmt.usd` (R-29), the one money formatter;
 * no other currency format exists. Pure.
 */
import { COMMON, fmt, intlTag, type Locale, type Message } from "@/i18n";

const LOCALES: readonly Locale[] = ["vi", "en"];

/** A value a template takes: plain text, a number already in words, or a Message (resolved per language). */
export type Part = string | Message;

const isMessage = (p: Part): p is Message => typeof p === "object";
const partIn = (p: Part, l: Locale): string => (isMessage(p) ? p[l] : p);

/** Fill `{name}` placeholders of a message in each language. */
export function fill(msg: Message, values: Record<string, Part> = {}): Message {
  const out = { vi: "", en: "" };
  for (const l of LOCALES) out[l] = msg[l].replace(/\{(\w+)\}/g, (all, k: string) => (k in values ? partIn(values[k], l) : all));
  return out;
}

/** Both languages from one function of the locale. */
export function both(f: (l: Locale) => string): Message {
  return { vi: f("vi"), en: f("en") };
}

/** A number with at most `digits` decimals, in each language's own digits (2.000 / 2,000). */
export function num(n: number, digits = 0): Message {
  return both((l) => new Intl.NumberFormat(intlTag(l), { maximumFractionDigits: digits }).format(n));
}

/** A ratio as a percentage. */
export function pct(ratio: number): Message {
  return both((l) => `${new Intl.NumberFormat(intlTag(l), { maximumFractionDigits: 0 }).format(ratio * 100)}%`);
}

/** USD, the platform's unit, each language with its own separators (fmt.usd): cents below $1,000, whole dollars above. */
export function usd(n: number): Message {
  return both((l) => fmt.usd(n, Math.abs(n) >= 1000 ? 0 : 2, l));
}

/** A length of time, in words: "1 giờ 25 phút" / "1 h 25 min"; under a minute "dưới 1 phút" / "under 1 min". */
export function duration(ms: number): Message {
  const minutes = Math.floor(Math.max(0, ms) / 60_000);
  if (minutes < 1) return { vi: "dưới 1 phút", en: "under 1 min" };
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return both((l) => {
    const hs = h > 0 ? (l === "vi" ? `${h} giờ` : `${h} h`) : "";
    const ms2 = m > 0 ? (l === "vi" ? `${m} phút` : `${m} min`) : "";
    return [hs, ms2].filter(Boolean).join(" ");
  });
}

/** Hours with one decimal: "1,2 giờ" / "1.2 h". */
export function hours(h: number): Message {
  const n = num(h, 1);
  return { vi: `${n.vi} giờ`, en: `${n.en} h` };
}

/** "HH:mm" in Vietnam time (the office's clock, Demo and Live). */
export function clockVn(ms: number): string {
  return new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Ho_Chi_Minh" }).format(ms);
}

/** "dd/MM" in Vietnam time. */
export function dateVn(ms: number): string {
  return new Intl.DateTimeFormat("en-GB", { day: "2-digit", month: "2-digit", timeZone: "Asia/Ho_Chi_Minh" }).format(ms);
}

/** N/A, never a made-up number (R-28). */
export const NA: Message = COMMON.na;
