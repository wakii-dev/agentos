/**
 * E2E 2, record lane — spec `docs/specs/cowork-recording-reliability.html` T-4.
 *
 * Drives the PRODUCTION service worker (`src/sw.ts`) the way the Cowork host
 * does: `record.start` / `record.stop` frames go in through its real
 * `handleHostMessage` (over the fake native port of `fake-host-port.ts`), and
 * every frame it posts back is kept — that list is what the host would see.
 * The browser, the new tab, `chrome.debugger` and the injected recorder are all
 * real; the person is played by Playwright typing into that tab.
 *
 * Scenarios (contract: docs/_handoff/cowork-recording-reliability.md)
 *   R1  record.start {new_tab} with no start_url ⇒ a NEW blank tab, attached
 *   R2  "the person types the address" ⇒ step 0 = navigate there, no about:blank
 *   R3  sign-in (user + password + OTP), 2 clicks after ⇒ record.stop: steps in
 *       order, secrets null + sensitive, secrets in NO frame
 *   R4  start_url, with chrome://version as the active tab ⇒ opened there,
 *       step 0 = navigate start_url, exactly one navigation
 *   R5  tab closed mid-recording ⇒ steps kept, notice tab_closed; closed before
 *       any step ⇒ failed tab_closed; busy while recording
 *   R7  (G-3) another extension's frame in the sign-in page — a password
 *       manager's autofill menu, `foreign-frame-ext/` — makes Chrome detach the
 *       recorder (`target_closed`, tab still open) and refuse re-attach while
 *       it is there, twice ⇒ the recording comes back by itself and every step
 *       after the sign-in is kept, numbered on
 *   R8  (R-6 / KB-2 F-1, F-2) sign-in in a MODAL dialog over XHR — the URL never
 *       changes — with a captcha image next to a text field whose id, name and
 *       placeholder say nothing about "captcha"; a wrong captcha first, an eye
 *       toggle, a misclick on "Quên mật khẩu", then the real submit closes the
 *       dialog ⇒ every captcha step value null + sensitive, no captcha literal
 *       in any frame; `__login_phase_end` after the LAST submit and before the
 *       first post-login step
 *   R9  (KB-2 F-1, structure captured from the live tax portal) the sign-in
 *       modal's captcha field reuses the id of a page form's field, so its
 *       `<label for>` resolves to the OTHER field ⇒ still sensitive, value null
 *
 * Not reachable from here: `canceled_by_user` (Chrome's debugging infobar has no
 * automation hook) — covered by `tests/detach.test.ts`.
 */
import { createServer } from "node:http";

const USER = "nguoi.ghi";
const PASSWORD = "mat-khau-ghi-e2e-dev";
const OTP = "468213";
const SESSION_COOKIE = "e2e_dev_record_session";

/** A portal with a sign-in that asks for a password AND a one-time code. */
function recordPortal() {
  const sessions = new Set();
  // The captcha the modal page shows right now. Read by the lane the way a
  // person reads the picture; never put in the page as text.
  const captcha = { code: "" };
  const newCaptcha = () => {
    captcha.code = Array.from({ length: 6 },
      () => "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"[Math.floor(Math.random() * 32)]).join("");
  };
  newCaptcha();
  const page = (title, body, attrs = "") => `<!doctype html><html lang="vi"${attrs}><head><meta charset="utf-8">
<title>${title}</title></head><body>${body}</body></html>`;
  const server = createServer((req, res) => {
    const url = new URL(req.url, "http://127.0.0.1");
    const cookie = new RegExp(`(?:^|;\\s*)${SESSION_COOKIE}=([^;]+)`)
      .exec(req.headers.cookie ?? "")?.[1];
    const signedIn = cookie !== undefined && sessions.has(cookie);
    const html = (status, body) => {
      res.writeHead(status, { "content-type": "text/html; charset=utf-8" });
      res.end(body);
    };

    if (url.pathname === "/login" && req.method === "POST") {
      let body = "";
      req.on("data", (chunk) => { body += chunk; });
      req.on("end", () => {
        const form = new URLSearchParams(body);
        const ok = form.get("user") === USER && form.get("password") === PASSWORD
          && form.get("otp") === OTP;
        if (ok) {
          const token = `sess-${Math.random().toString(36).slice(2)}`;
          sessions.add(token);
          res.writeHead(302, {
            "set-cookie": `${SESSION_COOKIE}=${token}; Path=/; HttpOnly`,
            location: "/home",
          });
        } else {
          res.writeHead(302, { location: "/login?error=1" });
        }
        res.end();
      });
      return;
    }
    if (url.pathname === "/captcha-img") {
      // A neutral path and no "captcha" anywhere the recorder can read: the
      // detection must come from the shape of the page, not from a name.
      res.writeHead(200, { "content-type": "image/svg+xml", "cache-control": "no-store" });
      res.end(`<svg xmlns="http://www.w3.org/2000/svg" width="120" height="40">
<rect width="120" height="40" fill="#eee"/><text x="10" y="28" font-size="22">${captcha.code}</text></svg>`);
      return;
    }
    if (url.pathname === "/api/authenticate" && req.method === "POST") {
      let body = "";
      req.on("data", (chunk) => { body += chunk; });
      req.on("end", () => {
        let form = {};
        try { form = JSON.parse(body); } catch { /* refused below */ }
        const ok = form.user === USER && form.password === PASSWORD && form.code === captcha.code;
        newCaptcha(); // every attempt burns the picture, as real portals do
        if (!ok) {
          res.writeHead(401, { "content-type": "application/json" });
          res.end(JSON.stringify({ error: "invalid" }));
          return;
        }
        const token = `sess-${Math.random().toString(36).slice(2)}`;
        sessions.add(token);
        res.writeHead(200, {
          "content-type": "application/json",
          "set-cookie": `${SESSION_COOKIE}=${token}; Path=/; HttpOnly`,
        });
        res.end(JSON.stringify({ ok: true }));
      });
      return;
    }
    if (url.pathname === "/portal") {
      // Sign-in in a modal over XHR: the address never changes on login.
      html(200, page("Cổng tra cứu e2e-dev", `<header>
  <button type="button" id="open-login"><span>Đăng nhập</span></button>
  <a href="/report" id="menu-lookup" data-testid="menu-lookup" hidden>Tra cứu</a>
</header>
<div id="login-dialog" role="dialog" aria-modal="true" style="display:none">
  <div class="field"><input id="username" placeholder="Mã số thuế"></div>
  <div class="field">
    <input id="password" type="password" placeholder="Mật khẩu">
    <svg id="eye" width="16" height="16" viewBox="0 0 16 16"><circle cx="8" cy="8" r="6"/></svg>
  </div>
  <div class="field">
    <div class="col"><input id="cvalue" placeholder="Nhập mã ở hình bên"></div>
    <div class="col"><img id="cimg" src="/captcha-img" width="120" height="40" alt=""></div>
  </div>
  <p id="login-error" hidden>Sai thông tin</p>
  <div id="forgot">Quên mật khẩu</div>
  <button type="button" id="submit-login">Đăng nhập</button>
</div>
<script>
  const dialog = document.getElementById("login-dialog");
  document.getElementById("open-login").onclick = () => { dialog.style.display = "block"; };
  document.getElementById("eye").onclick = () => {
    const p = document.getElementById("password");
    p.type = p.type === "password" ? "text" : "password";
  };
  document.getElementById("submit-login").onclick = async () => {
    const response = await fetch("/api/authenticate", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        user: document.getElementById("username").value,
        password: document.getElementById("password").value,
        code: document.getElementById("cvalue").value,
      }),
    });
    document.getElementById("cimg").src = "/captcha-img?t=" + Date.now();
    if (!response.ok) { document.getElementById("login-error").hidden = false; return; }
    dialog.style.display = "none";
    document.getElementById("open-login").hidden = true;
    document.getElementById("menu-lookup").hidden = false;
  };
</script>`));
      return;
    }
    if (url.pathname === "/portal-ant") {
      // R9 (KB-2 F-1, live): the tax portal's structure, captured from the real
      // page and stripped of data. The home page's lookup form and the sign-in
      // modal BOTH have `<label for="cvalue">` + `#cvalue`; the modal is
      // rendered at the end of <body> when opened (an Ant Design portal), so
      // `input.labels` of the modal's field is empty — `for=` resolves to the
      // FIRST #cvalue. Its captcha picture sits in the neighbouring form item,
      // 5 ancestors up, in a row that also holds the user and password fields.
      const item = (label, control) => `<div class="ant-col ant-col-12"><div class="ant-row ant-form-item">
<div class="ant-col ant-col-24 ant-form-item-label">${label}</div>
<div class="ant-col ant-col-24 ant-form-item-control-wrapper"><div class="ant-form-item-control">
<span class="ant-form-item-children">${control}</span></div></div></div></div>`;
      const picture = `<div class="Captcha__ImageWrapper"><img src="/captcha-img" alt="captcha"
  class="Captcha__Image" width="120" height="40"><button type="button" class="ant-btn ant-btn-icon-only">
<i class="anticon"><svg width="24" height="24" viewBox="0 0 24 24"></svg></i></button></div>`;
      const modal = `<div class="ant-modal-root"><div class="ant-modal-wrap ant-modal-centered" role="dialog">
<div role="document" class="ant-modal"><div class="ant-modal-content">
<div class="ant-modal-header"><div class="ant-modal-title"><span>Đăng nhập</span></div></div>
<div class="ant-modal-body"><form class="ant-form ant-form-horizontal home-tabs-login">
<div class="ant-row-flex ant-row-flex-center">
${item('<label for="username" title="Tên đăng nhập">Tên đăng nhập</label>',
    '<input maxlength="19" id="username" class="ant-input" type="text">')}
${item('<label for="password" title="Mật khẩu">Mật khẩu</label>',
    '<span class="ant-input-password ant-input-affix-wrapper"><input type="password" id="password" class="ant-input"></span>')}
${item('<label title="Mã captcha">Mã captcha</label>', picture)}
${item('<label for="cvalue" class="ant-form-item-required" title="Nhập mã captcha">Nhập mã captcha</label>',
    '<input id="cvalue" class="ant-input" type="text">')}
<div class="ant-col ant-col-24"><button type="button" class="ant-btn ant-btn-link"><span>Quên mật khẩu</span></button></div>
<div class="ant-col"><button type="submit" class="ant-btn ant-btn-primary"><span>Đăng nhập</span></button></div>
</div></form></div></div></div></div></div>`;
      html(200, page("Cổng tra cứu e2e-dev (Ant)", `<header>
  <button type="button" id="open-login-ant"><span>Đăng nhập</span></button>
</header>
<div role="tabpanel" class="ant-tabs-tabpane"><div class="ant-row"><div class="ant-col">
<form class="ant-form" id="lookup"><div class="ant-row-flex">
${item('<label for="nbmst">Mã số thuế người bán (*)</label>', '<input id="nbmst" class="ant-input" type="text">')}
${item('<label for="khhdon">Ký hiệu hóa đơn (*)</label>', '<input id="khhdon" class="ant-input" type="text">')}
<div class="ant-col"><div class="ant-row-flex">
${item('<label for="cvalue" class="ant-form-item-required">Nhập mã captcha  (*)</label>',
    '<input id="cvalue" class="ant-input" type="text">')}
<div class="ant-col">${picture}</div></div></div>
</div></form></div></div></div>
<script>
  document.getElementById("open-login-ant").onclick = () => {
    const holder = document.createElement("div");
    holder.innerHTML = ${JSON.stringify(modal)};
    document.body.appendChild(holder);
  };
  document.addEventListener("submit", (event) => event.preventDefault());
</script>`));
      return;
    }
    if (url.pathname === "/login") {
      html(200, page("Cổng ghi e2e-dev — Đăng nhập", `<h1 id="title">Đăng nhập cổng</h1>
<form method="POST" action="/login">
  <label for="user">Tài khoản</label><input id="user" name="user" data-testid="user">
  <label for="password">Mật khẩu</label>
  <input id="password" name="password" type="password" data-testid="password">
  <label for="otp">Mã OTP</label>
  <input id="otp" name="otp" autocomplete="one-time-code" inputmode="numeric" data-testid="otp">
  <button type="submit" data-testid="submit">Đăng nhập</button>
</form>`, url.searchParams.get("frame") === "on" ? ' data-foreign-frame="on"' : ""));
      return;
    }
    if (!signedIn) {
      res.writeHead(302, { location: "/login" });
      res.end();
      return;
    }
    if (url.pathname === "/home") {
      html(200, page("Trang chủ", `<h1>Trang chủ</h1>
<a href="/report" data-testid="menu-report">Bảng kê</a>`));
      return;
    }
    if (url.pathname === "/report") {
      html(200, page("Bảng kê", `<h1>Bảng kê</h1>
<button type="button" data-testid="filter" onclick="this.textContent='Đã lọc'">Lọc tháng này</button>`));
      return;
    }
    res.writeHead(404);
    res.end("not found");
  });
  return { server, captcha };
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Runs the record scenarios against an already-launched context.
 *
 * @param {object} args
 * @param {import("playwright").BrowserContext} args.context
 * @param {import("playwright").Worker} args.worker  the harness service worker
 * @param {(name: string, ok: boolean, detail?: string) => boolean} args.check
 */
export async function runRecordScenarios({ context, worker, check }) {
  const { server, captcha } = recordPortal();
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  console.log(`\n\u001b[2m── record lane · portal ${base}\u001b[0m`);

  let nextId = 1;
  const harness = (fn, arg) => worker.evaluate(fn, arg);
  const frameCount = () => harness(() => globalThis.__coworkHarness.host.frames.length);
  const framesFrom = (from) => harness((n) => globalThis.__coworkHarness.host.frames.slice(n), from);

  /** Sends one host frame; resolves with the `record.done` that answers it. */
  async function hostSends(type, body = {}) {
    const id = `e2e-rec-${nextId++}`;
    await harness((frame) => globalThis.__coworkHarness.host.send(frame),
                  { v: 1, id, type, ...body });
    const deadline = Date.now() + 15_000;
    while (Date.now() < deadline) {
      const done = await harness((wanted) => globalThis.__coworkHarness.host.frames
        .find((f) => f.id === wanted && f.type === "record.done"), id);
      if (done) return done;
      await sleep(50);
    }
    return null;
  }

  /** record.start, plus the Playwright page of the tab it opened. */
  async function start(body) {
    const tabsBefore = await harness(() => globalThis.__coworkHarness.tabCount());
    const opened = context.waitForEvent("page", { timeout: 10_000 }).catch(() => null);
    const ack = await hostSends("record.start", { new_tab: true, ...body });
    const page = ack?.status === "started" ? await opened : null;
    const tabsAfter = await harness(() => globalThis.__coworkHarness.tabCount());
    const attached = await harness(() => globalThis.__coworkHarness.attachedTabs());
    return { ack, page, tabsBefore, tabsAfter, attached };
  }

  const navigations = (steps) => steps.filter((s) => s.action === "navigate");
  const summary = (steps) => steps.map((s) => (s.action === "navigate"
    ? `navigate ${new URL(s.url).pathname}` : s.action)).join(" → ");

  try {
    // ── R1 — no start_url ⇒ a new blank tab, attached ─────────────────────
    const host = await harness(() => globalThis.__coworkHarness.host.connected());
    check("SW production gọi connectHost() và nối vào cổng host (giả lập native port)", host === true);

    const before = context.pages().find((p) => !p.isClosed());
    await before?.goto(`${base}/login`); // the tab in focus is NOT the one recorded
    const framesAtStart = await frameCount();
    const r1 = await start({});
    check("R1 record.start {new_tab} không start_url ⇒ ack started + tab_id + url about:blank",
          r1.ack?.status === "started" && typeof r1.ack.tab_id === "number"
          && r1.ack.url === "about:blank", JSON.stringify(r1.ack));
    check("R1 mở ĐÚNG một tab MỚI (số tab +1)", r1.tabsAfter === r1.tabsBefore + 1,
          `${r1.tabsBefore} → ${r1.tabsAfter}`);
    check("R1 debugger gắn vào CHÍNH tab mới (không phải tab đang mở trước đó)",
          r1.attached.length === 1 && r1.attached[0] === r1.ack?.tab_id,
          `attached=${JSON.stringify(r1.attached)} tab_id=${r1.ack?.tab_id}`);
    check("R1 tab mới đang trống (about:blank) để người dùng tự gõ địa chỉ",
          r1.page?.url() === "about:blank", r1.page?.url() ?? "(không thấy tab)");

    const busy = await hostSends("record.start", { new_tab: true });
    check("R1 record.start khi đang ghi ⇒ failed busy (không mở tab thứ hai)",
          busy?.status === "failed" && busy.reason === "busy", JSON.stringify(busy));

    // ── R2 + R3 — the person types the address, signs in, clicks ──────────
    const tab = r1.page;
    await tab.goto(`${base}/login`); // = typing the address in the omnibox
    await tab.locator("#user").pressSequentially(USER);
    await tab.locator("#password").pressSequentially(PASSWORD);
    await tab.locator("#otp").pressSequentially(OTP);
    await tab.click("[data-testid=submit]");
    await tab.waitForURL(`${base}/home`);
    await tab.click("[data-testid=menu-report]");
    await tab.waitForURL(`${base}/report`);
    await tab.click("[data-testid=filter]");
    await tab.waitForFunction(() => document.querySelector("[data-testid=filter]")
      ?.textContent === "Đã lọc");
    await sleep(300); // the last binding call is in flight to the worker

    const stop = await hostSends("record.stop");
    const steps = stop?.steps ?? [];
    check("R3 record.stop ⇒ success, có bước", stop?.status === "success" && steps.length > 0,
          `${stop?.status} · ${steps.length} bước`);
    check("R2 bước 0 = navigate tới đúng địa chỉ người dùng gõ",
          steps[0]?.action === "navigate" && steps[0]?.url === `${base}/login`,
          JSON.stringify(steps[0]));
    check("R2 không có bước about:blank nào",
          !steps.some((s) => String(s.url ?? "").startsWith("about:blank")));

    const find = (from, predicate) => {
      for (let i = from; i < steps.length; i += 1) if (predicate(steps[i])) return i;
      return -1;
    };
    const has = (s, testid) => s.selectors?.some((x) => x.strategy === "data-testid"
      && x.value === testid);
    const order = [];
    let at = 0;
    const expectations = [
      ["input user", (s) => s.action === "input" && has(s, "user")],
      ["input password", (s) => s.action === "input" && has(s, "password")],
      ["input otp", (s) => s.action === "input" && has(s, "otp")],
      ["click submit", (s) => s.action === "click" && has(s, "submit")],
      ["__login_phase_end", (s) => s.action === "__login_phase_end"],
      ["navigate /home", (s) => s.action === "navigate" && s.url === `${base}/home`],
      ["click menu", (s) => s.action === "click" && has(s, "menu-report")],
      ["navigate /report", (s) => s.action === "navigate" && s.url === `${base}/report`],
      ["click filter", (s) => s.action === "click" && has(s, "filter")],
    ];
    for (const [label, predicate] of expectations) {
      const index = find(at, predicate);
      order.push(`${label}@${index}`);
      if (index < 0) { at = -1; break; }
      at = index + 1;
    }
    check("R3 các bước đúng THỨ TỰ: user → password → OTP → đăng nhập → mốc login → /home → bấm menu → /report → bấm lọc",
          at > 0, `${order.join(" ")} · ${summary(steps)}`);
    check("R3 seq liên tục 0..n-1", steps.every((s, i) => s.seq === i));

    const userStep = steps.find((s) => s.action === "input" && has(s, "user"));
    check("R3 ô tài khoản ghi giá trị (không nhạy cảm)",
          userStep?.value === USER && userStep?.sensitive !== true, JSON.stringify(userStep?.value));
    const secretSteps = steps.filter((s) => s.action === "input"
      && (has(s, "password") || has(s, "otp")));
    check("R3 mật khẩu + OTP: value null + sensitive true",
          secretSteps.length === 2
          && secretSteps.every((s) => s.value === null && s.sensitive === true),
          JSON.stringify(secretSteps.map((s) => ({ value: s.value, sensitive: s.sensitive }))));

    const sentToHost = await framesFrom(framesAtStart);
    const wire = JSON.stringify(sentToHost);
    check("R3 mật khẩu và OTP KHÔNG xuất hiện trong BẤT KỲ frame nào gửi host",
          !wire.includes(PASSWORD) && !wire.includes(OTP),
          `${sentToHost.length} frame, ${wire.length} byte`);
    const events = sentToHost.filter((f) => f.type === "record.event");
    check("R3 mỗi bước báo record.event {seq, action} cho host (tiến độ)",
          events.length >= steps.length - 1
          && events.every((e) => Number.isInteger(e.seq) && typeof e.action === "string"
            && Object.keys(e).sort().join() === "action,id,seq,type,v"),
          `${events.length} event`);
    const detachedAfterStop = await harness(() => globalThis.__coworkHarness.attachedTabs());
    check("R3 sau record.stop debugger đã gỡ khỏi tab", detachedAfterStop.length === 0,
          JSON.stringify(detachedAfterStop));
    await tab.close();

    // ── R4 — start_url, with chrome://version as the active tab ────────────
    const chromePage = await context.newPage();
    let chromeUrl = "";
    try {
      await chromePage.goto("chrome://version");
      await chromePage.bringToFront();
      chromeUrl = chromePage.url();
    } catch (error) {
      chromeUrl = `goto lỗi: ${error.message.split("\n")[0]}`;
    }
    check("R4 tiền đề: tab đang mở là chrome://version", chromeUrl.startsWith("chrome://version"),
          chromeUrl);
    const startUrl = `${base}/login`;
    const r4 = await start({ start_url: startUrl });
    check("R4 start_url ⇒ ack started, url = start_url, tab MỚI (+1)",
          r4.ack?.status === "started" && r4.ack.url === startUrl
          && r4.tabsAfter === r4.tabsBefore + 1, `${JSON.stringify(r4.ack)} · ${r4.tabsBefore} → ${r4.tabsAfter}`);
    check("R4 debugger gắn vào tab mới, không phải tab chrome://",
          r4.attached.length === 1 && r4.attached[0] === r4.ack?.tab_id, JSON.stringify(r4.attached));
    await r4.page?.waitForURL(startUrl).catch(() => undefined);
    check("R4 tab mới mở THẲNG ở start_url", r4.page?.url() === startUrl, r4.page?.url() ?? "");
    await r4.page?.locator("#user").pressSequentially(USER);
    await r4.page?.click("#title");
    await sleep(300);
    const stop4 = await hostSends("record.stop");
    const steps4 = stop4?.steps ?? [];
    check("R4 bước 0 = navigate start_url", steps4[0]?.action === "navigate"
          && steps4[0]?.url === startUrl, summary(steps4));
    check("R4 đúng MỘT bước navigate (không navigate lại khi trang tải xong)",
          navigations(steps4).length === 1 && steps4.length >= 2, summary(steps4));
    await r4.page?.close();
    await chromePage.close();

    // ── R5 — the tab is closed under the recording ────────────────────────
    const r5 = await start({});
    await r5.page?.goto(`${base}/login`);
    await r5.page?.locator("#user").pressSequentially(USER);
    await r5.page?.click("#title");
    await sleep(300);
    await r5.page?.close();
    await sleep(800); // chrome.debugger.onDetach(target_closed) → reattach → tab gone
    const alive = await harness((id) => globalThis.__coworkHarness.tabAlive(id), r5.ack?.tab_id);
    const stop5 = await hostSends("record.stop");
    check("R5 đóng tab giữa chừng ⇒ record.stop success + notice tab_closed, GIỮ bước đã ghi",
          !alive && stop5?.status === "success" && stop5.notice === "tab_closed"
          && navigations(stop5.steps ?? []).length === 1
          && stop5.steps.some((s) => s.action === "input"),
          `${stop5?.status} · notice=${stop5?.notice} · ${summary(stop5?.steps ?? [])}`);

    const r6 = await start({});
    await r6.page?.close();
    await sleep(800);
    const stop6 = await hostSends("record.stop");
    check("R5 đóng tab trước khi có bước nào ⇒ failed tab_closed",
          stop6?.status === "failed" && stop6.reason === "tab_closed", JSON.stringify(stop6));

    const again = await start({});
    check("R5 sau khi phiên bị cắt, ghi lại được ngay (không kẹt busy)",
          again.ack?.status === "started", JSON.stringify(again.ack));
    await again.page?.goto(`${base}/login`);
    await sleep(300);
    const stopAgain = await hostSends("record.stop");
    check("R5 lần ghi sau trả bước bình thường, không mang notice cũ",
          stopAgain?.status === "success" && stopAgain.notice === undefined,
          `${stopAgain?.status} · notice=${stopAgain?.notice}`);
    await again.page?.close();

    // ── R7 (G-3) — another extension's frame cuts the session at sign-in ──
    const r7 = await start({});
    const t7 = r7.page;
    const tab7 = r7.ack?.tab_id;
    const detachesAt = (await harness(() => globalThis.__coworkHarness.detaches)).length;
    const frames7 = await frameCount();
    const signIn = `${base}/login?frame=on`;
    await t7.goto(signIn);
    await t7.locator("#user").pressSequentially(USER);
    await t7.click("#password"); // the foreign frame appears ⇒ Chrome detaches
    await t7.waitForSelector("#__e2e_foreign_menu", { state: "attached", timeout: 5_000 });
    await t7.locator("#password").pressSequentially(PASSWORD);
    await t7.click("#otp"); // the frame goes ⇒ re-attach becomes possible
    await t7.locator("#otp").pressSequentially(OTP);
    await sleep(1_500);
    await t7.click("#password"); // and once more, as a person correcting a typo does
    await sleep(300);
    await t7.click("#otp");
    await t7.click("[data-testid=submit]");
    await t7.waitForURL(`${base}/home`);
    // A person takes seconds to read the new page; the lane waits until the
    // recorder reports the page it is on (bounded — the old code never does).
    const deadline7 = Date.now() + 12_000;
    while (Date.now() < deadline7) {
      const seen = (await framesFrom(frames7)).some((f) => f.type === "record.event"
        && f.action === "navigate" && f.seq > 0);
      if (seen) break;
      await sleep(100);
    }
    await t7.click("[data-testid=menu-report]");
    await t7.waitForURL(`${base}/report`);
    await t7.click("[data-testid=filter]");
    await t7.waitForFunction(() => document.querySelector("[data-testid=filter]")
      ?.textContent === "Đã lọc");
    await sleep(300);
    const cut = (await harness(() => globalThis.__coworkHarness.detaches)).slice(detachesAt)
      .filter((d) => d === `${tab7} target_closed`);
    check("R7 tiền đề: frame của extension khác làm Chrome cắt phiên (target_closed, tab vẫn mở) ≥ 2 lần",
          cut.length >= 2, `${cut.length} lần · tab ${tab7}`);
    const stop7 = await hostSends("record.stop");
    const steps7 = stop7?.steps ?? [];
    check("R7 record.stop ⇒ success, KHÔNG notice (phiên tự gắn lại, không dừng sớm)",
          stop7?.status === "success" && stop7.notice === undefined,
          `${stop7?.status} · notice=${stop7?.notice ?? stop7?.reason} · ${summary(steps7)}`);
    const has7 = (s, testid) => s.selectors?.some((x) => x.strategy === "data-testid"
      && x.value === testid);
    let at7 = 0;
    const order7 = [];
    for (const [label, predicate] of [
      ["navigate /login", (s) => s.action === "navigate" && s.url === signIn],
      ["input user", (s) => s.action === "input" && has7(s, "user")],
      ["navigate /home", (s) => s.action === "navigate" && s.url === `${base}/home`],
      ["click menu", (s) => s.action === "click" && has7(s, "menu-report")],
      ["navigate /report", (s) => s.action === "navigate" && s.url === `${base}/report`],
      ["click filter", (s) => s.action === "click" && has7(s, "filter")],
    ]) {
      let found = -1;
      for (let i = at7; i < steps7.length; i += 1) if (predicate(steps7[i])) { found = i; break; }
      order7.push(`${label}@${found}`);
      if (found < 0) { at7 = -1; break; }
      at7 = found + 1;
    }
    check("R7 GIỮ mọi bước SAU đăng nhập, đúng thứ tự: /home → bấm menu → /report → bấm lọc",
          at7 > 0, `${order7.join(" ")} · ${summary(steps7)}`);
    check("R7 seq liên tục 0..n-1 qua các lần gắn lại", steps7.length > 0
          && steps7.every((s, i) => s.seq === i));
    const wire7 = JSON.stringify(await framesFrom(frames7));
    check("R7 mật khẩu và OTP KHÔNG xuất hiện trong frame nào gửi host",
          !wire7.includes(PASSWORD) && !wire7.includes(OTP));
    const held7 = await harness(() => globalThis.__coworkHarness.attachedTabs());
    check("R7 sau record.stop debugger đã gỡ, không gắn nhầm tab khác",
          held7.length === 0, JSON.stringify(held7));
    await t7.close();

    // ── R8 (R-6, KB-2 F-1/F-2) — modal sign-in over XHR with a captcha ─────
    const r8 = await start({});
    const t8 = r8.page;
    const frames8 = await frameCount();
    const portal = `${base}/portal`;
    await t8.goto(portal);
    await t8.click("#open-login span");
    await t8.waitForSelector("#login-dialog", { state: "visible" });
    await t8.locator("#username").pressSequentially(USER);
    await t8.locator("#password").pressSequentially(PASSWORD);
    await t8.click("#eye"); // shows the password: the field is type=text now
    const wrongCode = "WRONG9";
    await t8.locator("#cvalue").pressSequentially(wrongCode);
    await t8.click("#submit-login");
    await t8.waitForSelector("#login-error", { state: "visible" });
    await sleep(300);
    const codes = [wrongCode, captcha.code]; // the picture was renewed on the attempt
    await t8.locator("#cvalue").fill("");
    await t8.locator("#cvalue").pressSequentially(captcha.code);
    await t8.click("#forgot"); // a misclick inside the dialog
    await t8.click("#submit-login");
    await t8.waitForSelector("#login-dialog", { state: "hidden" });
    await sleep(800); // a person reads the page before the next click
    await t8.click("[data-testid=menu-lookup]");
    await t8.waitForURL(`${base}/report`);
    await t8.click("[data-testid=filter]");
    await t8.waitForFunction(() => document.querySelector("[data-testid=filter]")
      ?.textContent === "Đã lọc");
    await sleep(300);
    const stop8 = await hostSends("record.stop");
    const steps8 = stop8?.steps ?? [];
    check("R8 record.stop ⇒ success", stop8?.status === "success" && steps8.length > 0,
          `${stop8?.status} · ${summary(steps8)}`);
    const css = (s, value) => s.selectors?.some((x) => x.strategy === "css" && x.value === value);
    const captchaInputs = steps8.filter((s) => s.action === "input" && css(s, "input#cvalue"));
    check("R8 ô captcha (id/placeholder không nói 'captcha', cạnh ảnh): mọi bước input value null + sensitive true",
          captchaInputs.length >= 2
          && captchaInputs.every((s) => s.value === null && s.sensitive === true),
          JSON.stringify(captchaInputs.map((s) => ({ value: s.value === null ? null : "<giá trị>",
            sensitive: s.sensitive }))));
    const userInput = steps8.find((s) => s.action === "input" && css(s, "input#username"));
    check("R8 ô mã số thuế (cạnh không có ảnh) vẫn ghi giá trị — không bị coi là nhạy cảm",
          userInput?.value === USER && userInput?.sensitive !== true);
    const wire8 = JSON.stringify(await framesFrom(frames8));
    check("R8 mã captcha (sai + đúng) và mật khẩu KHÔNG xuất hiện trong frame nào gửi host",
          codes.every((c) => !wire8.includes(c)) && !wire8.includes(PASSWORD));
    const markers = steps8.map((s, i) => (s.action === "__login_phase_end" ? i : -1))
      .filter((i) => i >= 0);
    const submits = steps8.map((s, i) => (s.action === "click" && css(s, "button#submit-login")
      ? i : -1)).filter((i) => i >= 0);
    const forgot = steps8.findIndex((s) => s.action === "click" && css(s, "div#forgot"));
    const lastCaptcha = steps8.lastIndexOf(captchaInputs[captchaInputs.length - 1]);
    const firstAfter = steps8.findIndex((s) => s.action === "click"
      && s.selectors?.some((x) => x.strategy === "data-testid" && x.value === "menu-lookup"));
    const marker = markers[0] ?? -1;
    check("R8 đúng MỘT mốc __login_phase_end", markers.length === 1, JSON.stringify(markers));
    check("R8 mốc đặt SAU lần bấm Đăng nhập cuối (sau captcha + 'Quên mật khẩu') và TRƯỚC bước đầu sau đăng nhập",
          submits.length === 2 && marker > submits[1] && marker > lastCaptcha && marker > forgot
          && forgot >= 0 && firstAfter > marker
          && steps8.slice(submits[1] + 1, marker).length === 0,
          `marker@${marker} submits@${submits} captcha@${lastCaptcha} forgot@${forgot} `
          + `menu@${firstAfter} · ${summary(steps8)}`);
    await t8.close();

    // ── R9 (KB-2 F-1, live structure) — the modal reuses the page form's id ──
    const r9 = await start({});
    const t9 = r9.page;
    const frames9 = await frameCount();
    await t9.goto(`${base}/portal-ant`);
    await t9.click("#open-login-ant span");
    const modalCaptcha = t9.locator(".ant-modal-wrap #cvalue");
    await modalCaptcha.waitFor({ state: "visible" });
    const premise = await modalCaptcha.evaluate((el) => ({
      ids: document.querySelectorAll("[id=cvalue]").length, labels: el.labels.length }));
    check("R9 tiền đề: 2 ô #cvalue trên trang, ô trong hộp đăng nhập KHÔNG có input.labels",
          premise.ids === 2 && premise.labels === 0, JSON.stringify(premise));
    await t9.locator(".ant-modal-wrap #username").pressSequentially(USER);
    const code9 = `R9${captcha.code}`;
    await modalCaptcha.click();
    await modalCaptcha.pressSequentially(code9);
    await t9.keyboard.press("Tab"); // blur ⇒ change
    await sleep(300);
    const stop9 = await hostSends("record.stop");
    const steps9 = stop9?.steps ?? [];
    const captcha9 = steps9.filter((s) => css(s, "input#cvalue"));
    const captchaInput9 = captcha9.filter((s) => s.action === "input");
    check("R9 ô captcha trong hộp đăng nhập (label for= trùng id): bước click + input sensitive, input value null",
          captcha9.length >= 2 && captchaInput9.length === 1
          && captcha9.every((s) => s.sensitive === true)
          && captchaInput9.every((s) => s.value === null),
          JSON.stringify(captcha9.map((s) => ({ action: s.action,
            value: s.value == null ? s.value : "<giá trị>", sensitive: s.sensitive }))));
    const user9 = steps9.find((s) => s.action === "input" && css(s, "input#username"));
    check("R9 ô tên đăng nhập vẫn ghi giá trị", user9?.value === USER && user9?.sensitive !== true);
    const wire9 = JSON.stringify(await framesFrom(frames9));
    check("R9 mã captcha KHÔNG xuất hiện trong frame nào gửi host", !wire9.includes(code9));
    await t9.close();

    const idle = await hostSends("record.stop");
    check("record.stop khi không ghi ⇒ failed not_recording",
          idle?.status === "failed" && idle.reason === "not_recording", JSON.stringify(idle));
  } finally {
    server.close();
  }
}
