/**
 * Minimal user-agent parser.
 *
 * UI Parity Pass-1 §7.2 (D-Audit-context): plan calls for showing "IP +
 * parsed device on hover (popover)" in the audit timeline. A full UA parser
 * (e.g. ua-parser-js) would add ~20 KB; for our needs (audit event display)
 * a tiny heuristic suffices — we just need browser family + OS family for a
 * one-line description like "Chrome 120 · macOS".
 *
 * Returns null when the input doesn't look like a UA string (so callers can
 * skip rendering the row entirely).
 */
export interface ParsedUserAgent {
  browser: string;
  os: string;
  raw: string;
}

const BROWSER_RULES: Array<[RegExp, (m: RegExpMatchArray) => string]> = [
  // Order matters — Edge before Chrome, Opera before Chrome, etc.
  [/Edg\/(\d+)/, (m) => `Edge ${m[1]}`],
  [/OPR\/(\d+)/, (m) => `Opera ${m[1]}`],
  [/Firefox\/(\d+)/, (m) => `Firefox ${m[1]}`],
  [/Chrome\/(\d+)/, (m) => `Chrome ${m[1]}`],
  [/Version\/(\d+).*Safari/, (m) => `Safari ${m[1]}`],
  [/Safari\/(\d+)/, (m) => `Safari ${m[1]}`],
];

const OS_RULES: Array<[RegExp, (m: RegExpMatchArray) => string]> = [
  [/Windows NT 10\.0/, () => "Windows 10/11"],
  [/Windows NT 6\.3/, () => "Windows 8.1"],
  [/Windows NT 6\.[12]/, () => "Windows 7/8"],
  [/Windows NT (\d+\.\d+)/, (m) => `Windows ${m[1]}`],
  [/Mac OS X (\d+[._]\d+)/, (m) => `macOS ${m[1].replace(/_/g, ".")}`],
  [/Macintosh/, () => "macOS"],
  [/Android (\d+)/, (m) => `Android ${m[1]}`],
  [/iPhone OS (\d+)/, (m) => `iOS ${m[1]}`],
  [/iPad.*OS (\d+)/, (m) => `iPadOS ${m[1]}`],
  [/Linux/, () => "Linux"],
];

export function parseUserAgent(ua: string | null | undefined): ParsedUserAgent | null {
  if (!ua || typeof ua !== "string") return null;
  const trimmed = ua.trim();
  if (!trimmed) return null;

  let browser = "";
  for (const [rx, fmt] of BROWSER_RULES) {
    const m = trimmed.match(rx);
    if (m) {
      browser = fmt(m);
      break;
    }
  }

  let os = "";
  for (const [rx, fmt] of OS_RULES) {
    const m = trimmed.match(rx);
    if (m) {
      os = fmt(m);
      break;
    }
  }

  if (!browser && !os) return null;
  return { browser: browser || "Unknown", os: os || "Unknown", raw: trimmed };
}
