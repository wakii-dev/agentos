/**
 * The `capture_page` step (spec cowork-sheet-row-enrich H1): save the page the
 * replay is on as an HTML file, through the SAME download path as `download`.
 *
 * In the page: a `text/html` Blob of one first line naming the page's final
 * address (`<!--cowork:captured-url <location.href> -->`, see
 * [`CAPTURED_URL_PREFIX`]) followed by `document.documentElement.outerHTML`,
 * refused above [`MAX_CAPTURE_BYTES`]; otherwise a temporary `<a download>`
 * pointing at an object URL is clicked, so Chrome writes the file exactly as it
 * writes any other download. The replay's [`DownloadWatcher`] then reports it
 * (id + absolute path + size) and the host verifies, moves and uploads it to the
 * job's presigned PUT like every other download — no new host message.
 *
 * Why a download and not a value in the outcome: a page is megabytes, the
 * outcome is a native-messaging frame; and the file path already has the host's
 * checks (Downloads folder only, size, move into the granted folder). The page
 * content is never read or logged here — the server extracts the numbers.
 */
import { type CdpSession, evaluate } from "./cdp";
import type { CompletedDownload, DownloadWatcher } from "./downloads";
import { CAPTURE_DEFAULT_FILENAME, type Step } from "./steps";

/** Largest file a `capture_page` step saves: 12 MiB, first line included (H1). */
export const MAX_CAPTURE_BYTES = 12 * 1024 * 1024;

/**
 * Start of the saved file's first line, `<!--cowork:captured-url <URL> -->\n`
 * (TD-1912): `<URL>` is `location.href` when the page is saved — the address
 * AFTER redirects, which the server needs to tell which post the page is. A `-`
 * followed by another `-` is written `%2D`, so the URL can never close the
 * comment early. A page that is not http(s) gets no line at all.
 */
export const CAPTURED_URL_PREFIX = "<!--cowork:captured-url ";

/**
 * The scheme of the document Chromium (Chrome, Edge) shows in place of a page
 * it could not load — DNS failure, timeout, connection refused/reset, a VPN or
 * proxy block (`net::ERR_*`): `location.href` is `chrome-error://chromewebdata/`
 * while the tab's title still names the site (R-20). Saving that document would
 * hand the server a page with no data and the row would read "blocked or needs
 * a login" — the wrong cause.
 *
 * The rule is this ONE scheme, not "any non-http(s) page": `about:blank`,
 * `file:` and `data:` pages are captured as before (no first line); only the
 * browser's own error document is refused, as `step_<seq>_page_unreachable`.
 */
export const UNREACHABLE_PAGE_PROTOCOL = "chrome-error:";

/** The `capture_page` refusal code tail when the tab is on the browser's error page. */
export const PAGE_UNREACHABLE = "page_unreachable";

/**
 * In-page statements declaring `line`: the first line above for an http(s)
 * page, `""` otherwise — and `unreachable`: the page is the browser's network
 * error document ([`UNREACHABLE_PAGE_PROTOCOL`]). Shared by the download path
 * and the native-messaging path (`capture-native.ts`, R-18), so both save
 * byte-identical files and refuse the same pages, in the same evaluate that
 * reads the page.
 */
export const CAPTURED_LINE_SOURCE = `const href = String(location.href);
    const unreachable = location.protocol === ${JSON.stringify(UNREACHABLE_PAGE_PROTOCOL)};
    const web = location.protocol === "http:" || location.protocol === "https:";
    const line = web ? ${JSON.stringify(CAPTURED_URL_PREFIX)} + href.replace(/-(?=-)/g, "%2D") + " -->\\n" : "";`;

/** The page refused to be saved (`reason`), as opposed to a download that never came. */
export type CaptureRefused = { refused: string };

/**
 * Saves the page and waits for the file like a `download` step does: same
 * watcher, same `timeoutMs`. Returns the completed download, `null` when none
 * finished in the budget (the caller's `step_<seq>_download_timeout`), or
 * `{refused}` (`step_<seq>_page_unreachable` on the browser's error page — no
 * download started; `step_<seq>_capture_too_large`; or
 * `step_<seq>_capture_failed` when the page gave no answer at all). The object URL is revoked once
 * the wait is over, whichever way it ended.
 */
export async function capturePage(
  session: CdpSession,
  step: Step,
  watcher: DownloadWatcher,
  timeoutMs: number,
): Promise<CompletedDownload | null | CaptureRefused> {
  const saved = await evaluate<{ url?: string; bytes?: number; unreachable?: boolean }>(
    session, saveExpression(step),
  );
  if (saved?.unreachable === true) {
    return { refused: `step_${step.seq}_${PAGE_UNREACHABLE}` };
  }
  if (typeof saved?.url !== "string") {
    // Too large is the one refusal the page names; any other non-answer is a
    // failed step too, never a wait for a download nobody started.
    const tooLarge = typeof saved?.bytes === "number" && saved.bytes > MAX_CAPTURE_BYTES;
    return { refused: `step_${step.seq}_${tooLarge ? "capture_too_large" : "capture_failed"}` };
  }
  try {
    return await watcher.waitForCompleted(timeoutMs);
  } finally {
    await revoke(session, saved.url);
  }
}

/**
 * The in-page half: read the final URL, build the Blob (first line + page),
 * check its size, click a temporary link. One evaluate, so the URL and the HTML
 * are of the same page.
 */
function saveExpression(step: Step): string {
  const filename = step.filename ?? CAPTURE_DEFAULT_FILENAME;
  return `(() => {
    ${CAPTURED_LINE_SOURCE}
    if (unreachable) { return { unreachable: true }; }
    const blob = new Blob([line, document.documentElement.outerHTML], { type: "text/html" });
    if (blob.size > ${MAX_CAPTURE_BYTES}) { return { bytes: blob.size }; }
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = ${JSON.stringify(filename)};
    link.style.display = "none";
    (document.body || document.documentElement).appendChild(link);
    link.click();
    link.remove();
    return { url, bytes: blob.size };
  })()`;
}

/**
 * Releases the Blob. Best effort on purpose: the download has already been
 * decided by now, and a page that navigated away has dropped the URL itself, so
 * a failure here must not turn a saved page into a failed step.
 */
async function revoke(session: CdpSession, url: string): Promise<void> {
  try {
    await evaluate<boolean>(session, `(URL.revokeObjectURL(${JSON.stringify(url)}), true)`);
  } catch {
    // Cleanup only — see above.
  }
}
