/**
 * E2E 2 — the extension replaying in a REAL browser, against a page that
 * behaves like a portal needing a sign-in.
 *
 * Spec `docs/specs/v3-device-execution.html` O-2/O-3 (the browser half).
 *
 * What is real here
 * -----------------
 * * a real Chromium (Playwright's Chrome for Testing) with the extension
 *   **loaded unpacked**, so MV3, the service worker and `chrome.debugger` are
 *   the real ones;
 * * the real production `replay()` over a real CDP session — the unit tests in
 *   `tests/*.test.ts` drive a fake CDP, which cannot prove that
 *   `Input.dispatchMouseEvent` or the selector resolver work against a live
 *   renderer, and which happily accepted `*.setDownloadBehavior` — the command
 *   a real browser refuses, which is why AD-1 exists;
 * * a real local HTTP portal with a session cookie, a login form that must be
 *   filled before the report is reachable, and a real file download;
 * * a real downloaded file on disk, which is what a `file_read`/`replay_web`
 *   job would then upload.
 *
 * What is NOT here, and why
 * -------------------------
 * The native-messaging leg (Chrome → `cowork` bridge → the running Tauri app
 * holding the device channel) needs a GUI app, the OS keychain and an
 * interactive PKCE sign-in. That is covered manually; see the handoff for the
 * exact steps and the evidence of the blocker. Everything between "a job says
 * replay these steps" and "a file is on disk" is covered here.
 *
 * The RECORD lane (spec cowork-recording-reliability T-4) lives in
 * `record-e2e.mjs` and runs in the same browser after the replay checks.
 *
 * Run: bash scripts/e2e/device_browser_e2e.sh
 */
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { runNativeCaptureScenario, runUnreachableCaptureScenario } from "./native-capture-e2e.mjs";
import { runRecordScenarios } from "./record-e2e.mjs";

/**
 * Playwright comes from the one install the repo already has
 * (`services/ui-v2/node_modules`), passed in as an absolute path by the runner.
 * ESM ignores `NODE_PATH`, so the import has to be dynamic and explicit rather
 * than a bare specifier — the alternative would be adding a second Playwright
 * (and a second browser download) as a dependency of this lane.
 */
const playwrightEntry = process.env.PLAYWRIGHT_MODULE;
if (!playwrightEntry) {
  console.error("error: PLAYWRIGHT_MODULE must point at playwright's index.js "
                + "(the runner script sets it)");
  process.exit(2);
}
const playwright = await import(playwrightEntry);
// Playwright ships CommonJS, so a dynamic import puts the exports under
// `default` on some Node versions and at the top level on others.
const chromium = playwright.chromium ?? playwright.default?.chromium;
if (!chromium) {
  console.error(`error: no chromium export in ${playwrightEntry}`);
  process.exit(2);
}

const PREFIX = "e2e-dev-";
const USER = "nguoi.dung";
const PASSWORD = "mat-khau-e2e-dev";
const FILE_NAME = `${PREFIX}bang-ke.csv`;
const FILE_BODY = "ma_hoa_don,so_tien\nHD-e2e-dev-1,1500000\n";
const SESSION_COOKIE = "e2e_dev_portal_session";
/** In the public page `capture_page` saves (H1); found again in the file on disk. */
const CAPTURE_MARKER = "e2e-dev-capture-marker-19-luot-chia-se";

const results = [];
const record = (name, ok, detail = "") => {
  results.push({ name, ok, detail });
  console.log(`  [${ok ? "PASS" : "FAIL"}] ${name}${detail ? ` — ${detail}` : ""}`);
  return ok;
};

/**
 * A portal that only hands over the file to a signed-in session.
 *
 * Deliberately cookie-gated rather than "always serves": the point of BYOT is
 * that the sign-in happens in the person's own browser, so a replay that could
 * fetch the file without the cookie would not be testing anything.
 */
function portal() {
  const sessions = new Set();
  const server = createServer((req, res) => {
    const url = new URL(req.url, "http://127.0.0.1");
    const cookie = /(?:^|;\s*)e2e_dev_portal_session=([^;]+)/.exec(
      req.headers.cookie ?? "",
    )?.[1];
    const signedIn = cookie !== undefined && sessions.has(cookie);

    if (url.pathname === "/login" && req.method === "POST") {
      let body = "";
      req.on("data", (chunk) => { body += chunk; });
      req.on("end", () => {
        const form = new URLSearchParams(body);
        if (form.get("user") === USER && form.get("password") === PASSWORD) {
          const token = `sess-${Math.random().toString(36).slice(2)}`;
          sessions.add(token);
          res.writeHead(302, {
            "set-cookie": `${SESSION_COOKIE}=${token}; Path=/; HttpOnly`,
            location: "/report",
          });
        } else {
          res.writeHead(302, { location: "/login?error=1" });
        }
        res.end();
      });
      return;
    }

    // A public page that also shows a sign-in box (as a social site does to a
    // visitor): a capture-only replay must save it, not stop on the password field.
    if (url.pathname === "/post") {
      res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
      res.end(`<!doctype html><html lang="vi"><head><meta charset="utf-8">
<title>Bài viết công khai</title></head><body><p>${CAPTURE_MARKER}</p>
<form><input name="password" type="password"></form></body></html>`);
      return;
    }

    if (url.pathname === "/login" || url.pathname === "/") {
      res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
      res.end(`<!doctype html><html lang="vi"><head><meta charset="utf-8">
<title>Cổng thử e2e-dev — Đăng nhập</title></head><body>
<h1>Đăng nhập cổng</h1>
<form method="POST" action="/login">
  <label for="user">Tài khoản</label>
  <input id="user" name="user" data-testid="user">
  <label for="password">Mật khẩu</label>
  <input id="password" name="password" type="password" data-testid="password">
  <button type="submit" data-testid="submit">Đăng nhập</button>
</form></body></html>`);
      return;
    }

    // Everything past here needs the session. A lapsed session answers 200 with
    // the login form — exactly what a tax portal does, which is why
    // `detectLogin` reads the DOM rather than the status code. The password
    // field is what that DOM probe looks for, so it has to be here for the page
    // to behave like the thing being simulated.
    if (!signedIn) {
      res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
      res.end(`<!doctype html><html lang="vi"><head><meta charset="utf-8">
<title>Cổng thử e2e-dev — Phiên đã hết</title></head><body><h1>Đăng nhập</h1>
<form method="POST" action="/login">
  <label for="user">Tài khoản</label>
  <input id="user" name="user">
  <label for="password">Mật khẩu</label>
  <input id="password" name="password" type="password">
  <button type="submit">Đăng nhập</button>
</form></body></html>`);
      return;
    }

    if (url.pathname === "/report") {
      res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
      res.end(`<!doctype html><html lang="vi"><head><meta charset="utf-8">
<title>Báo cáo</title></head><body>
<h1>Bảng kê</h1>
<a id="tai-bao-cao" data-testid="tai-bao-cao" href="/download" download="${FILE_NAME}">Tải báo cáo</a>
</body></html>`);
      return;
    }

    if (url.pathname === "/download") {
      res.writeHead(200, {
        "content-type": "text/csv; charset=utf-8",
        "content-disposition": `attachment; filename="${FILE_NAME}"`,
      });
      res.end(FILE_BODY);
      return;
    }

    res.writeHead(404);
    res.end("not found");
  });
  return server;
}

const step = (seq, action, extra = {}) => ({ seq, action, ...extra });
const css = (value) => [{ strategy: "css", value }];

let replayCount = -1;

async function main() {
  const here = new URL(".", import.meta.url).pathname;
  const extension = join(here, "dist-harness");
  // A second, test-only extension: plays another extension's in-page frame (a
  // password manager's autofill menu) for the record lane R7. Opt-in per page.
  const foreign = join(here, "foreign-frame-ext");
  const profile = await mkdtemp(join(tmpdir(), "e2e-dev-profile-"));
  const downloads = await mkdtemp(join(tmpdir(), "e2e-dev-downloads-"));

  const server = portal();
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  console.log(`\n\u001b[2mportal ${base} · downloads ${downloads}\u001b[0m`);

  const context = await chromium.launchPersistentContext(profile, {
    // Headed is not a preference, it is a requirement: with `headless: true`
    // this Chromium loads no extension at all — `context.serviceWorkers()`
    // stays empty and the `serviceworker` event never fires (measured, see the
    // handoff). Headed, the MV3 worker registers immediately. A machine with no
    // display must therefore run this under a virtual one.
    headless: false,
    // Downloads stay enabled. Playwright files them under its own artifacts
    // directory with a GUID basename, so the portal's filename and the bytes
    // are read from the `download` event rather than from the folder — see
    // `captured` below. Turning interception off instead makes Chrome *deny*
    // the download (measured: `step_3_download_timeout`), which would test
    // nothing.
    acceptDownloads: true,
    // No viewport emulation: headed, Playwright fits EVERY new window to the
    // emulated viewport (CDP `Browser.setWindowBounds`), and on X11 that
    // restores a window the extension created minimized — scenario D's job
    // window read `normal` for the whole job on the in-cluster runner (Xvfb +
    // openbox) while production had asked for, and got, `minimized` (#1567,
    // probe: same Chromium + WM, `viewport: null` ⇒ minimized and stays). The
    // harness must not move the windows whose state the lane checks.
    viewport: null,
    args: [
      `--disable-extensions-except=${extension},${foreign}`,
      `--load-extension=${extension},${foreign}`,
      // The *browser's* download directory — the user's own setting, which is
      // where an extension-triggered download lands. Set here only so the test
      // can read the bytes back; the extension is not told about it.
      `--download-default-directory=${downloads}`,
    ],
  });

  try {
    // ── the extension really loaded ───────────────────────────────────────
    // The harness is the only extension with a service worker (the fixture in
    // `foreign-frame-ext/` has none), but pick it by name rather than by order.
    const isHarness = (w) => w.url().endsWith("/sw.js");
    let worker = context.serviceWorkers().find(isHarness);
    if (!worker) {
      worker = await context.waitForEvent("serviceworker",
        { predicate: isHarness, timeout: 30_000 });
    }
    record("extension nạp được vào Chromium thật (MV3 service worker chạy)",
           Boolean(worker), worker?.url()?.slice(0, 60) ?? "");

    const ready = await worker.evaluate(
      () => typeof globalThis.__coworkHarness?.replayOn === "function");
    record("service worker dùng ĐÚNG module replay của production", ready === true);

    // ── a real sign-in happens in the person's own browser ────────────────
    const page = await context.newPage();
    await page.goto(`${base}/login`);
    await page.fill("#user", USER);
    await page.fill("#password", PASSWORD);
    await page.click("[data-testid=submit]");
    await page.waitForURL(`${base}/report`);
    const cookies = await context.cookies(base);
    record("người dùng tự đăng nhập trong tab của mình, cổng cấp cookie phiên",
           cookies.some((c) => c.name === SESSION_COOKIE),
           cookies.map((c) => c.name).join(","));
    record("cookie phiên là HttpOnly (trang không đọc được bằng JS)",
           cookies.find((c) => c.name === SESSION_COOKIE)?.httpOnly === true);

    // ── the real replay, over real CDP, in that signed-in session ─────────
    const tabId = await worker.evaluate(() => globalThis.__coworkHarness.activeTab());
    const steps = [
      step(1, "navigate", { url: `${base}/report` }),
      step(2, "click", { selectors: css("#tai-bao-cao") }),
      step(3, "download", { filename_pattern: FILE_NAME }),
    ];

    // Scenario A — the job the extension completes. The browser writes to its
    // own download directory (pointed at `downloads` by a launch flag, which is
    // the user's setting, not something the server chose) and the extension
    // reports the `DownloadItem` the host will verify and move (AD-1).
    // Registered before the replay: a fast download would otherwise finish
    // between the click and the start of the wait.
    const captured = page.waitForEvent("download", { timeout: 60_000 })
      .catch(() => null);
    const outcome = await worker.evaluate(
      async ([id, plan]) => await globalThis.__coworkHarness.replayOn(id, plan),
      [tabId, steps]);
    record("replay THẬT qua CDP: outcome success",
           outcome?.status === "success" && outcome?.steps_run === 3,
           JSON.stringify(outcome));
    const report = outcome?.download;
    record("replay quan sát được download hoàn tất qua chrome.downloads THẬT",
           typeof report === "object" && report !== null
           && typeof report.id === "number" && report.id > 0,
           `download=${JSON.stringify(report)}`);
    // The three members the host needs to accept the file: an ABSOLUTE path
    // (DownloadItem.filename), the size on disk, and the id. Without all three
    // `downloads::accept_downloaded` refuses, so this is the contract itself.
    //
    // Asserted by READING THE REPORTED PATH BACK, which is exactly what the
    // host does — stronger than checking the base name, and necessary here:
    // Playwright intercepts downloads and files them under its own artifacts
    // directory with a GUID base name (see `acceptDownloads` above), so the
    // name Chrome reports in this harness is Playwright's, not the portal's.
    // That is a harness artefact, not a product one: the uploaded object's key
    // is minted server-side (E2E 1 shows `object_key` = the portal's name), and
    // the host derives the local name from the resolved file.
    let reportedBytes = null;
    try {
      reportedBytes = await readFile(report?.path ?? "", "utf-8");
    } catch {
      reportedBytes = null;
    }
    record("đường dẫn báo về là TUYỆT ĐỐI và mở ra ĐÚNG tệp vừa tải (host đọc lại được)",
           typeof report?.path === "string" && report.path.startsWith("/")
           && reportedBytes === FILE_BODY,
           `path=${report?.path} · đọc lại ${reportedBytes === null ? "KHÔNG ĐƯỢC" : `${reportedBytes.length} byte`}`);
    record("báo về host số byte khớp nội dung cổng trả về (host sẽ đối chiếu)",
           report?.bytes === FILE_BODY.length,
           `bytes=${report?.bytes} vs ${FILE_BODY.length}`);

    const sent = await worker.evaluate(() => globalThis.__coworkHarness.sent);
    record("replay dùng CDP thật (Page/Runtime/Input), không phải giả lập",
           sent.includes("Page.enable") && sent.includes("Runtime.enable")
           && sent.some((m) => m.startsWith("Input.")),
           sent.slice(0, 8).join(" → "));

    // ── the file really exists, with the portal's name and bytes ─────────
    const download = await captured;
    record("trình duyệt tải thật một tệp, đúng TÊN cổng đặt",
           download?.suggestedFilename() === FILE_NAME,
           download ? download.suggestedFilename() : "(không có download)");
    if (download) {
      const onDisk = await download.path();
      const body = await readFile(onDisk, "utf-8");
      record("nội dung tệp đúng byte do cổng trả về (đọc từ đĩa)",
             body === FILE_BODY, `${body.length} byte`);
    }

    // ── the cookie never leaves the browser ───────────────────────────────
    const token = cookies.find((c) => c.name === SESSION_COOKIE)?.value ?? "";
    record("cookie KHÔNG xuất hiện trong outcome gửi về host/server",
           token.length > 0 && !JSON.stringify(outcome ?? {}).includes(token));
    const stepsJson = JSON.stringify(steps);
    record("các bước replay không mang mật khẩu hay cookie",
           !stepsJson.includes(PASSWORD) && !stepsJson.includes(token));

    // ── Scenario B — the fix: no folder is chosen, so nothing is refused ──
    // This replaced the pinned defect. It used to assert
    // `download_dir_refused`, because the replay was handed the server's folder
    // and tried to point Chrome at it. AD-1 removed that step entirely: the
    // file lands in the person's own download folder and the HOST verifies it
    // (inside Downloads, size matches) and moves it into the granted folder.
    const capturedAgain = page.waitForEvent("download", { timeout: 60_000 })
      .catch(() => null);
    const again = await worker.evaluate(
      async ([id, plan]) => await globalThis.__coworkHarness.replayOn(id, plan),
      [tabId, steps]);
    record("job có download_dir của server ⇒ replay vẫn CHẠY XONG (không còn download_dir_refused)",
           again?.status === "success"
           && typeof again?.download?.path === "string"
           && again.download.bytes === FILE_BODY.length,
           JSON.stringify(again));
    await capturedAgain;
    const asked = await worker.evaluate(() => globalThis.__coworkHarness.sent);
    record("replay KHÔNG còn gọi *.setDownloadBehavior lần nào",
           !asked.some((method) => method.endsWith("setDownloadBehavior")),
           asked.filter((m) => m.startsWith("Browser.") || m.startsWith("Page.")).join(" → "));
    // The measurement that forced the redesign, kept as evidence it is still
    // true on this browser: were either command to become reachable, the old
    // design would be viable again and this line would say so.
    const probes = await worker.evaluate(async (id) => {
      await chrome.debugger.attach({ tabId: id }, "1.3");
      const probe = async (method, params) => {
        try {
          await chrome.debugger.sendCommand({ tabId: id }, method, params);
          return `${method}: OK`;
        } catch (e) { return `${method}: ${e?.message ?? String(e)}`; }
      };
      const out = [
        await probe("Browser.setDownloadBehavior",
                    { behavior: "allow", downloadPath: "/tmp", eventsEnabled: true }),
        await probe("Page.setDownloadBehavior",
                    { behavior: "allow", downloadPath: "/tmp" }),
      ];
      await chrome.debugger.detach({ tabId: id });
      return out;
    }, tabId);
    record("lý do của AD-1 vẫn đúng: cả hai lệnh CDP đều không dùng được",
           probes.every((line) => !line.endsWith("OK")), probes.join(" | "));

    // ── a lapsed session is reported, not guessed ─────────────────────────
    await context.clearCookies();
    const afterLogout = await worker.evaluate(
      async ([id, plan]) => await globalThis.__coworkHarness.replayOn(id, plan),
      [tabId, steps]);
    record("mất phiên giữa replay ⇒ báo login_required (không bịa kết quả)",
           afterLogout?.status === "login_required",
           JSON.stringify(afterLogout));

    // ── Scenario C — capture_page (spec cowork-sheet-row-enrich H1) ───────
    // navigate + capture_page on a page with a password field: saved through
    // the same download watcher, not stopped as login_required. After the
    // lapsed-session check on purpose: that check must find ITS sign-in form,
    // not this page's; `/post` is public, so the cleared cookies do not matter.
    const capturedPage = page.waitForEvent("download", { timeout: 60_000 }).catch(() => null);
    const saved = await worker.evaluate(
      async ([id, plan]) => await globalThis.__coworkHarness.replayOn(id, plan),
      [tabId, [step(1, "navigate", { url: `${base}/post` }),
               step(2, "capture_page", { filename: `${PREFIX}post.html` })]]);
    const pageFile = await capturedPage;
    record("capture_page: trình duyệt tải tệp với ĐÚNG tên bước đặt (filename)",
           pageFile?.suggestedFilename() === `${PREFIX}post.html`,
           pageFile ? pageFile.suggestedFilename() : "(không có download)");
    let savedHtml = null;
    try {
      savedHtml = await readFile(saved?.download?.path ?? "", "utf-8");
    } catch {
      savedHtml = null;
    }
    record("capture_page: trang có ô mật khẩu vẫn LƯU được (capture-only không dừng login)",
           saved?.status === "success" && saved?.steps_run === 2, JSON.stringify(saved));
    record("capture_page: tệp HTML trên đĩa chứa đúng nội dung trang (marker)",
           typeof savedHtml === "string" && savedHtml.includes(CAPTURE_MARKER)
           && saved?.download?.bytes === Buffer.byteLength(savedHtml),
           `path=${saved?.download?.path} · ${savedHtml === null ? "KHÔNG đọc được" : `${savedHtml.length} ký tự`}`);

    record("capture_page (không cờ capture): replay.done mang download, không capture",
           typeof saved?.download === "object" && !("capture" in (saved ?? {})),
           `keys=${Object.keys(saved ?? {}).join(",")}`);

    // ── Scenario D — native capture (spec cowork-sheet-row-enrich R-17/R-18)
    // The same capture_page, but through the production service worker with
    // `capture:"native"` and a dedicated (minimized) window: chunks over the
    // native channel, no Chrome download. See native-capture-e2e.mjs.
    await runNativeCaptureScenario({ context, worker, check: record, downloadsDir: downloads });

    // ── Scenario E — a link that never opens (R-20): Chrome's error page is
    // refused as step_<seq>_page_unreachable on both capture paths.
    await runUnreachableCaptureScenario({ worker, check: record, downloadsDir: downloads });

    // ── Record lane (spec cowork-recording-reliability T-4) ──────────────
    // After replay on purpose: the replay checks use "the active tab", and the
    // record lane opens and closes tabs of its own.
    replayCount = results.length;
    await runRecordScenarios({ context, worker, check: record });
  } finally {
    await context.close();
    server.close();
    await rm(profile, { recursive: true, force: true });
  }

  const failed = results.filter((r) => !r.ok);
  console.log(`\n${"─".repeat(70)}`);
  const lane = (rows) => `${rows.filter((r) => r.ok).length}/${rows.length}`;
  if (replayCount >= 0) {
    console.log(`replay ${lane(results.slice(0, replayCount))} · `
                + `record ${lane(results.slice(replayCount))}`);
  }
  console.log(`${results.length - failed.length}/${results.length} checks passed`);
  for (const row of failed) console.log(`  FAIL ${row.name} — ${row.detail}`);
  return failed.length === 0 ? 0 : 1;
}

main().then((code) => process.exit(code), (error) => {
  console.error(error);
  process.exit(1);
});
