import { expect, test, type Page } from "@playwright/test";

/**
 * Golden 2 — "Xin nghỉ phép" driven from the Cowork chat (plan §1, b1→b17).
 *
 * Two describes, on purpose:
 *
 * * **`shell`** needs only the served bundle, so it runs anywhere and guards the
 *   properties that must hold even before the backend lands: the login surface
 *   renders, and **no token is written to browser storage** (ADR-0059 §5).
 * * **`golden 2`** needs the live cluster *and* the `/chat` endpoint, the seeded
 *   KB pack and the seeded workflow — i.e. the other three Stage-1 slices. It is
 *   the Stage-2 gate, and it is skipped (not silently passed) when `/chat` is
 *   not reachable, so a missing backend reads as "not exercised" rather than
 *   "green".
 */

/** Demo credentials of the local roster (README; seed-local-users.py). */
const USER = { username: "finance.lead", password: "demo" };
const MANAGER = { username: "finance.approver", password: "demo" };

const QUESTION = "1 năm nghỉ phép bao nhiêu ngày?";
const REQUEST = "log giúp nghỉ phép thứ 3 tuần sau";

/** Today's date in the tenant timezone, as `YYYY-MM-DD`. */
function todayInTenantTz(): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Ho_Chi_Minh",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

/** Weekday index (0 = Sunday) of a `YYYY-MM-DD` date, read in UTC. */
function weekdayOf(isoDate: string): number {
  return new Date(`${isoDate}T00:00:00Z`).getUTCDay();
}

function daysBetween(from: string, to: string): number {
  const ms = Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`);
  return Math.round(ms / 86_400_000);
}

async function login(page: Page, who: { username: string; password: string }): Promise<void> {
  await page.goto("/");
  await page.getByTestId("login-username").fill(who.username);
  await page.getByTestId("login-password").fill(who.password);
  await page.getByTestId("login-submit").click();
  await expect(page.getByTestId("auth-status")).toContainText("Đã đăng nhập", {
    timeout: 60_000,
  });
}

async function ask(page: Page, text: string): Promise<void> {
  await page.getByTestId("chat-input").fill(text);
  await page.getByTestId("chat-send").click();
}

/** `true` when `POST /chat` exists on the cluster behind the proxy. */
async function chatEndpointLive(page: Page): Promise<boolean> {
  try {
    const response = await page.request.post("/api/chat", {
      data: {},
      failOnStatusCode: false,
    });
    // 404 ⇒ the route is not registered yet (Stage `integ` wires it). Anything
    // else (401/403/422) means the route is there and answering.
    return response.status() !== 404;
  } catch {
    // Proxy or cluster unreachable. Report it as "not exercised" — a skip — so
    // nobody reads a green run as evidence the flow works.
    return false;
  }
}

test.describe("shell", () => {
  test("renders the login surface of the shipped bundle", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "RAI Cowork" })).toBeVisible();
    await expect(page.getByTestId("login-submit")).toBeVisible();
    // The composer only appears once there is a session.
    await expect(page.getByTestId("composer")).toBeHidden();
  });

  test("writes no token to browser storage", async ({ page }) => {
    await page.goto("/");
    const stored = await page.evaluate(() => ({
      local: Object.keys(window.localStorage),
      session: Object.keys(window.sessionStorage),
    }));
    expect(stored.local).toEqual([]);
    expect(stored.session).toEqual([]);
  });

  test("labels every control for assistive tech", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByLabel("Tài khoản")).toBeVisible();
    await expect(page.getByLabel("Mật khẩu")).toBeVisible();
  });
});

/** The id a chip and a form carry on the wire IS the intent label (chat D1): the
 * client posts it back as `chosen_label` and the gateway re-checks it against the
 * caller's allowed set, so a tampered chip cannot widen access. The plan's
 * `leave_request` was an EXAMPLE value; the contract is the label. */
const LABEL = "workflow:wf_leave_request";

test.describe("golden 2", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/");
    test.skip(
      !(await chatEndpointLive(page)),
      "POST /api/chat chưa được đăng ký trên cụm — Stage `integ` wiring",
    );
  });

  test("b1–b4 · trả lời quy định nghỉ phép có trích dẫn và chip", async ({ page }) => {
    await login(page, USER);
    await ask(page, QUESTION);

    // The answer is held until the verifier passes, so the assertion is on the
    // released text — "12 ngày phép năm".
    await expect(page.getByTestId("assistant-text")).toContainText("12");
    await expect(page.getByTestId("card-citation")).toBeVisible();
    await expect(page.getByTestId("card-next_steps")).toBeVisible();
    await expect(page.getByTestId(`chip-${LABEL}`)).toBeVisible();
  });

  test("b5–b8 · chip/clarify → form typed → xác nhận bằng plan_hash → ca làm chạy", async ({
    page,
  }) => {
    await login(page, USER);
    await ask(page, QUESTION);
    await expect(page.getByTestId("card-next_steps")).toBeVisible();

    await ask(page, REQUEST);

    // Both branches must work (plan AD-6): T1 ON routes straight to the form,
    // T1 OFF asks first and the chip pins `chosen_label`.
    const form = page.getByTestId(`form-${LABEL}`);
    const clarify = page.getByTestId("card-clarify");
    await expect(form.or(clarify)).toBeVisible();
    if (await clarify.isVisible()) {
      await clarify.getByRole("button").first().click();
    }
    await expect(form).toBeVisible();

    // `start_date` is computed by code from the tenant timezone, not by the
    // model: it must be a Tuesday, in the future, within the next fortnight.
    const startDate = await page.getByTestId("field-start_date").inputValue();
    expect(startDate).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(weekdayOf(startDate), `${startDate} phải là thứ 3`).toBe(2);
    const offset = daysBetween(todayInTenantTz(), startDate);
    expect(offset).toBeGreaterThan(0);
    expect(offset).toBeLessThanOrEqual(14);
    await expect(page.getByTestId("field-days")).toHaveValue("1");

    await page.getByTestId("form-submit").click();

    const confirm = page.getByTestId("card-confirm");
    await expect(confirm).toBeVisible();
    // The confirmation is bound to a plan hash (plan §2.5 / B-P0-4).
    await expect(confirm).toHaveAttribute("data-plan-hash", /^sha256:/);

    await page.getByTestId("confirm-submit").click();
    await expect(page.getByTestId("card-run_status")).toBeVisible();
  });

  test("b12–b13 · phiếu duyệt tới quản lý và quản lý duyệt được", async ({ page }) => {
    await login(page, USER);
    await ask(page, QUESTION);
    await expect(page.getByTestId("card-next_steps")).toBeVisible();
    await ask(page, REQUEST);

    const form = page.getByTestId(`form-${LABEL}`);
    const clarify = page.getByTestId("card-clarify");
    await expect(form.or(clarify)).toBeVisible();
    if (await clarify.isVisible()) {
      await clarify.getByRole("button").first().click();
    }
    await page.getByTestId("form-submit").click();
    await page.getByTestId("confirm-submit").click();

    // The run parks on the approval barrier and the turn ends (plan §2.6).
    const run = page.getByTestId("card-run_status");
    await expect(run).toBeVisible();
    await expect(run).toHaveAttribute("data-phase", /awaiting_approval|running|pending/);

    // The requester does not hold `approvals.decide`; the manager does.
    const managerPage = await page.context().browser()!.newPage();
    try {
      await login(managerPage, MANAGER);
      await managerPage.getByTestId("inbox-refresh").click();
      const row = managerPage.locator('[data-testid^="inbox-row-"]').first();
      await expect(row).toBeVisible();
      const approvalId = await row.getAttribute("data-approval-id");
      expect(approvalId).toBeTruthy();
      await managerPage.getByTestId(`inbox-accept-${approvalId}`).click();
      // Re-reading the list is how the UI proves the decision landed.
      await expect(managerPage.getByTestId(`inbox-row-${approvalId}`)).toBeHidden();
    } finally {
      await managerPage.close();
    }
  });
});
