/**
 * `capture_page` (spec cowork-sheet-row-enrich H1): the page is saved as an HTML
 * download through the replay's own download watcher, and a "capture-only"
 * recording is not stopped by a page that looks like a sign-in page.
 *
 * The in-page half is not stubbed: its expression runs here against a small
 * fake `document` (Node has `Blob` and `URL.createObjectURL`), so the size
 * check and the `<a download>` it clicks are the real code.
 */
import { resolveObjectURL } from "node:buffer";

import { describe, expect, it } from "vitest";

import { CAPTURED_URL_PREFIX, MAX_CAPTURE_BYTES, UNREACHABLE_PAGE_PROTOCOL } from "../src/capture";
import type { CompletedDownload, DownloadWatcher } from "../src/downloads";
import { DOWNLOAD_TIMEOUT_MS, replay } from "../src/replay";
import type { Step } from "../src/steps";
import { LOGIN_WANTED, fakeCdp, page } from "./fake-cdp";

const completed: CompletedDownload = { id: 9, path: "/Users/an/Downloads/page.html", bytes: 2048 };
const URL_ = "https://www.example.test/posts/123";
/** Where the page ended up after its redirects — what the first line must name. */
const FINAL_URL = "https://www.example.test/story.php?story_fbid=123&id=9";
/** The saved file's first line for `href` (the contract with the server, TD-1912). */
const line = (href: string) => `<!--cowork:captured-url ${href} -->\n`;

/** The bytes Chrome would write for the blob the page clicked. */
async function savedFile(clicked: Clicked[]): Promise<string> {
  const blob = resolveObjectURL(clicked[0].href);
  if (!blob) {
    throw new Error("the clicked blob URL resolves to nothing");
  }
  return blob.text();
}

/** A watcher that answers `done` and remembers the budget it was given. */
function watcher(done: CompletedDownload | null) {
  const waits: number[] = [];
  const port: DownloadWatcher = {
    async waitForCompleted(timeoutMs) {
      waits.push(timeoutMs);
      return done;
    },
  };
  return { port, waits };
}

type Clicked = { href: string; download: string };

/** Runs the capture expression against a fake page holding `html`, at `href`. */
function fakePage(html: string, clicked: Clicked[], href: string) {
  const location = new URL(href);
  const document = {
    documentElement: { outerHTML: html, appendChild: () => undefined },
    body: { appendChild: () => undefined },
    createElement: () => {
      const link = { href: "", download: "", style: {} as Record<string, string>, remove: () => undefined };
      return { ...link, click() { clicked.push({ href: this.href, download: this.download }); } };
    },
  };
  return (expression: string): unknown => {
    if (expression.includes("outerHTML")) {
      return new Function("document", "location", `return ${expression};`)(document, location);
    }
    if (expression.includes("revokeObjectURL")) {
      return true;
    }
    return undefined;
  };
}

/** A session whose page is `html` at `href`; `login` answers the sign-in probe. */
function session(html: string, clicked: Clicked[], login = page({}), href = FINAL_URL) {
  const inPage = fakePage(html, clicked, href);
  const cdp = fakeCdp({ evaluate: (expression) => inPage(expression) ?? login(expression) });
  // A navigation "loads" at once, so a replay does not sit out LOAD_TIMEOUT_MS.
  const send = cdp.send.bind(cdp);
  cdp.send = async (method, params) => {
    const answer = await send(method, params);
    if (method === "Page.navigate") {
      cdp.emit({ method: "Page.loadEventFired", params: {} });
    }
    return answer;
  };
  return cdp;
}

const expressions = (cdp: ReturnType<typeof fakeCdp>) =>
  cdp.sent
    .filter((call) => call.method === "Runtime.evaluate")
    .map((call) => String(call.params?.expression ?? ""));

const capture = (extra: Partial<Step> = {}): Step[] => [
  { seq: 0, action: "navigate", url: URL_ },
  { seq: 1, action: "capture_page", ...extra },
];

describe("capture_page saves the page through the download watcher", () => {
  it("saves a file exactly at MAX_CAPTURE_BYTES, first line included (the bound is inclusive)", async () => {
    const clicked: Clicked[] = [];
    const room = MAX_CAPTURE_BYTES - Buffer.byteLength(line(FINAL_URL));
    const cdp = session("x".repeat(room), clicked);
    const outcome = await replay(cdp, { steps: capture(), downloads: watcher(completed).port });
    expect(outcome).toMatchObject({ status: "success", download: completed });
    expect((await savedFile(clicked)).length).toBe(MAX_CAPTURE_BYTES);
  });

  it("counts the first line against MAX_CAPTURE_BYTES", async () => {
    // RED when the size check measures the page alone: the uploaded file would
    // be over the cap the host and server both enforce.
    const clicked: Clicked[] = [];
    const room = MAX_CAPTURE_BYTES - Buffer.byteLength(line(FINAL_URL));
    const cdp = session("x".repeat(room + 1), clicked);
    const outcome = await replay(cdp, { steps: capture(), downloads: watcher(completed).port });
    expect(outcome).toEqual({ status: "failed", reason: "step_1_capture_too_large", failed_step_seq: 1 });
    expect(clicked).toEqual([]);
  });

  it("starts the file with one line naming the page's final URL (TD-1912)", async () => {
    // RED when the line goes: the server cannot tell which post a redirected
    // page is, and matches the row to the wrong one.
    const clicked: Clicked[] = [];
    const html = "<html><body>19 lượt chia sẻ</body></html>";
    const cdp = session(html, clicked);
    await replay(cdp, { steps: capture(), downloads: watcher(completed).port });
    expect(CAPTURED_URL_PREFIX).toBe("<!--cowork:captured-url ");
    expect(await savedFile(clicked)).toBe(`${line(FINAL_URL)}${html}`);
  });

  it("writes every '-' that starts a '--' as %2D, so the URL cannot close the comment", async () => {
    const clicked: Clicked[] = [];
    const cdp = session("<html></html>", clicked, page({}), "https://a.example.test/p--x---y/-z-?q=--> -->#a--b");
    await replay(cdp, { steps: capture(), downloads: watcher(completed).port });
    const saved = await savedFile(clicked);
    const first = saved.slice(0, saved.indexOf("\n"));
    expect(first).toBe(
      "<!--cowork:captured-url https://a.example.test/p%2D-x%2D%2D-y/-z-?q=%2D-%3E%20%2D-%3E#a%2D-b -->",
    );
    // the comment closes exactly once, at the end of the first line
    expect(first.indexOf("--", 4)).toBe(first.length - 3);
    expect(saved.slice(first.length + 1)).toBe("<html></html>");
  });

  it.each(["about:blank", "file:///Users/an/page.html", "data:text/html,hi"])(
    "writes no first line for a page at %s",
    async (href) => {
      const clicked: Clicked[] = [];
      const cdp = session("<html></html>", clicked, page({}), href);
      await replay(cdp, { steps: capture(), downloads: watcher(completed).port });
      expect(await savedFile(clicked)).toBe("<html></html>");
    },
  );

  it("fails page_unreachable on the browser's network error page, starting no download (R-20)", async () => {
    // RED when the error page is saved: the row would read "no data (blocked or
    // sign-in)" instead of "could not open the page".
    const clicked: Clicked[] = [];
    const cdp = session("<html><title>www.example.test</title>ERR_TIMED_OUT</html>", clicked, page({}),
      "chrome-error://chromewebdata/");
    const downloads = watcher(completed);
    const outcome = await replay(cdp, { steps: capture(), downloads: downloads.port });
    expect(UNREACHABLE_PAGE_PROTOCOL).toBe("chrome-error:");
    expect(outcome).toEqual({ status: "failed", reason: "step_1_page_unreachable", failed_step_seq: 1 });
    expect(clicked).toEqual([]);
    expect(downloads.waits).toEqual([]);
  });

  it("clicks a temporary <a download> to a text/html blob and reports the file", async () => {
    // RED when capture_page is not replayable (`unsupported_action`) or does not
    // set `download`: the host would have nothing to upload.
    const clicked: Clicked[] = [];
    const cdp = session("<html><body>19 lượt chia sẻ</body></html>", clicked);
    const downloads = watcher(completed);
    const outcome = await replay(cdp, { steps: capture(), downloads: downloads.port });
    expect(outcome).toEqual({ status: "success", download: completed, steps_run: 2, steps_skipped: 0 });
    expect(clicked).toHaveLength(1);
    expect(clicked[0].download).toBe("page.html");
    expect(clicked[0].href).toMatch(/^blob:/);
    // Waited exactly like a `download` step, then the blob was released.
    expect(downloads.waits).toEqual([DOWNLOAD_TIMEOUT_MS]);
    const revoked = expressions(cdp).find((expression) => expression.includes("revokeObjectURL"));
    expect(revoked).toContain(JSON.stringify(clicked[0].href));
  });

  it("saves under the step's own filename when it names one", async () => {
    const clicked: Clicked[] = [];
    const cdp = session("<html></html>", clicked);
    await replay(cdp, { steps: capture({ filename: "bai-viet-r5.html" }), downloads: watcher(completed).port });
    expect(clicked.map((link) => link.download)).toEqual(["bai-viet-r5.html"]);
  });

  it("refuses a page above MAX_CAPTURE_BYTES without starting a download", async () => {
    // RED when the size check goes: a 12 MiB+ page would be pushed through
    // the host's upload instead of failing the row by name.
    const clicked: Clicked[] = [];
    // "đ" is 2 bytes in UTF-8: half as many characters, one byte over the bound.
    const cdp = session(`${"đ".repeat(MAX_CAPTURE_BYTES / 2)}x`, clicked);
    const downloads = watcher(completed);
    const outcome = await replay(cdp, { steps: capture(), downloads: downloads.port });
    expect(outcome).toEqual({ status: "failed", reason: "step_1_capture_too_large", failed_step_seq: 1 });
    expect(clicked).toEqual([]);
    expect(downloads.waits).toEqual([]);
  });

  it("fails as a download timeout when no file finishes, and still releases the blob", async () => {
    const clicked: Clicked[] = [];
    const cdp = session("<html></html>", clicked);
    const outcome = await replay(cdp, { steps: capture(), downloads: watcher(null).port });
    expect(outcome).toEqual({ status: "failed", reason: "step_1_download_timeout", failed_step_seq: 1 });
    expect(expressions(cdp).some((expression) => expression.includes("revokeObjectURL"))).toBe(true);
  });

  it("fails loudly with no watcher, before saving anything", async () => {
    const clicked: Clicked[] = [];
    const outcome = await replay(session("<html></html>", clicked), { steps: capture() });
    expect(outcome).toEqual({ status: "failed", reason: "download_watcher_missing", failed_step_seq: 1 });
    expect(clicked).toEqual([]);
  });
});

describe("a capture-only recording and the sign-in check", () => {
  it("is not stopped by a password field: the server checks the saved page", async () => {
    // RED when the exemption goes: every row whose page shows a login box
    // would park the whole job as login_required instead of a per-row reason.
    const clicked: Clicked[] = [];
    const cdp = session("<html></html>", clicked, page({ login: LOGIN_WANTED }));
    const outcome = await replay(cdp, { steps: capture(), downloads: watcher(completed).port });
    expect(outcome).toMatchObject({ status: "success", download: completed });
  });

  it("still stops a recording that clicks", async () => {
    const clicked: Clicked[] = [];
    const cdp = session("<html></html>", clicked, page({ login: LOGIN_WANTED }));
    const steps: Step[] = [
      { seq: 0, action: "click", selectors: [{ strategy: "css", value: "#xem" }] },
      { seq: 1, action: "capture_page" },
    ];
    const outcome = await replay(cdp, { steps, downloads: watcher(completed).port });
    expect(outcome).toEqual({ status: "login_required", system: "Hoá đơn điện tử", at_seq: 0 });
    expect(clicked).toEqual([]);
  });

  it("still stops a navigation that saves nothing", async () => {
    const cdp = session("<html></html>", [], page({ login: LOGIN_WANTED }));
    const outcome = await replay(cdp, { steps: [{ seq: 0, action: "navigate", url: URL_ }] });
    expect(outcome).toEqual({ status: "login_required", system: "Hoá đơn điện tử", at_seq: 0 });
  });
});
