/**
 * `probe.start {url}` — is the session at this origin still signed in? (spec
 * teach-recorded-workflow-e2e R-13, D-11: `session_probe`, L0, read only).
 *
 * Opens `url` in a NEW background tab of THIS browser profile (the host routed
 * the instruction to the profile the job names — R-20), waits for it to load,
 * runs the same [`detectLogin`] a replay runs before every step, and answers:
 *
 * * `{status: "ok"}` — signed in; the tab is closed again, nothing was clicked;
 * * `{status: "login_required", system}` — the tab is left open on the sign-in
 *   page, in front of nobody, for the person who is about to be told;
 * * `{status: "failed", reason}` — the probe itself could not run (a tab it opened
 *   is closed again).
 *
 * Nothing about the page leaves the extension except the site's display name.
 */
import { type CdpSession, attachTab, sleep } from "./cdp";
import { readStartUrl } from "./host-input";
import { detectLogin } from "./login";
import type { HostMessage } from "./native";
import { describe } from "./replay";

/** How long a probed page may take to finish loading. */
export const PROBE_LOAD_MS = 30_000;

/** Poll period while the probed tab loads. */
const PROBE_POLL_MS = 200;

export type ProbeOutcome =
  | { status: "ok" }
  | { status: "login_required"; system?: string }
  | { status: "failed"; reason: string };

/** Runs one probe. Never throws: every ending is one of the three answers. */
export async function runProbe(message: HostMessage): Promise<ProbeOutcome> {
  const url = readStartUrl(message.url);
  if (url === undefined || url === null) {
    return { status: "failed", reason: "invalid_probe_url" };
  }
  let tabId: number | undefined;
  let session: CdpSession | undefined;
  try {
    const tab = await chrome.tabs.create({ url, active: false });
    if (typeof tab.id !== "number") {
      return { status: "failed", reason: "tab_create_failed" };
    }
    tabId = tab.id;
    await settled(tabId);
    session = await attachTab(tabId);
    await session.send("Runtime.enable");
    const login = await detectLogin(session);
    await session.detach();
    session = undefined;
    if (login.required) {
      return { status: "login_required", system: login.system };
    }
    await chrome.tabs.remove(tabId);
    return { status: "ok" };
  } catch (error) {
    // Clean-up on the failure path only, best effort: the probe already answers
    // `failed` with the real reason, so a second error here must not replace it — and
    // a background tab nobody will look at is never left behind (review CW-6).
    await session?.detach().catch(() => undefined);
    if (tabId !== undefined) {
      await chrome.tabs.remove(tabId).catch(() => undefined);
    }
    return { status: "failed", reason: describe(error) };
  }
}

/** Waits (bounded) for the tab to stop loading; a slow page is probed as it is. */
async function settled(tabId: number): Promise<void> {
  const deadline = Date.now() + PROBE_LOAD_MS;
  while (Date.now() < deadline) {
    const tab = await chrome.tabs.get(tabId);
    if (tab.status !== "loading") {
      return;
    }
    await sleep(PROBE_POLL_MS);
  }
}
