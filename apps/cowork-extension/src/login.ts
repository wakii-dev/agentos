/**
 * Is this still a signed-in session? (DE O-3, O-4)
 *
 * Moved out of `replay.ts` unchanged so the replay loop has room for the R-13
 * pause; `replay.ts` re-exports everything here, so existing imports keep
 * working.
 */
import { type CdpSession, evaluate } from "./cdp";

/** What a lapsed session looks like from the page. */
export type LoginCheck = {
  required: boolean;
  system?: string;
  /**
   * The page asks for a one-time code (or captcha) but shows no password field
   * and is not a sign-in address: the person is signed in and this is a step
   * INSIDE the flow (a confirm-by-OTP, a statement download). Not a lapsed
   * session, so it is a wait for the person, not `login_required`.
   */
  manualInput?: boolean;
};

/** URL fragments that mean "sign in here" on the portals in scope. */
export const LOGIN_URL_HINTS = ["/login", "/signin", "/sign-in", "/dang-nhap", "/auth/realms"];

/**
 * Decides whether a person has to sign in.
 *
 * Deliberately checks the DOM, not an HTTP status: a tax portal answers 200
 * with a login form when the session lapses, so a status check would read that
 * as success and the replay would click into an empty page.
 */
export async function detectLogin(session: CdpSession): Promise<LoginCheck> {
  const probe = await evaluate<{ password: boolean; otp: boolean; url: string; title: string }>(
    session,
    `(() => {
      const visible = (node) => !!node && !!(node.offsetWidth || node.offsetHeight
        || node.getClientRects().length);
      const password = Array.from(document.querySelectorAll('input[type="password"]')).some(visible);
      const otp = Array.from(document.querySelectorAll(
        'input[autocomplete="one-time-code"], input[name*="otp" i], input[id*="otp" i], input[name*="captcha" i]'
      )).some(visible);
      return { password, otp, url: location.href, title: document.title || "" };
    })()`,
  );
  if (!probe) {
    return { required: false };
  }
  const path = safePath(probe.url);
  const looksLikeLogin = LOGIN_URL_HINTS.some((hint) => path.includes(hint));
  if (probe.password || looksLikeLogin) {
    return { required: true, system: systemName(probe.title, probe.url) };
  }
  if (probe.otp) {
    return { required: false, manualInput: true, system: systemName(probe.title, probe.url) };
  }
  return { required: false };
}

/** The site's name for the notification, never the full URL (it can carry ids). */
export function systemName(title: string, url: string): string {
  const trimmed = (title || "").trim().replace(/\s+/g, " ").slice(0, 60);
  if (trimmed) {
    return trimmed;
  }
  try {
    return new URL(url).hostname;
  } catch {
    return "hệ thống";
  }
}

export async function siteName(session: CdpSession): Promise<string | undefined> {
  try {
    const probe = await evaluate<{ title: string; url: string }>(
      session,
      `({ title: document.title || "", url: location.href })`,
    );
    return probe ? systemName(probe.title, probe.url) : undefined;
  } catch {
    return undefined;
  }
}

/** Path + query only, so a hostname with an id in it is not logged. */
export function safePath(url: string): string {
  try {
    const parsed = new URL(url);
    return `${parsed.pathname}${parsed.search}`.toLowerCase();
  } catch {
    return (url || "").toLowerCase();
  }
}
