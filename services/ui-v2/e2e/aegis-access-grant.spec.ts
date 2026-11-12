/**
 * SR-10.1 "Phân quyền Confluence, Jira, tailieu" qua Jira/Confluence của aegis (spec
 * mcp-aegis-jira-confluence R-8a · R-13d) — chạy ĐÚNG các bước của mục SR-10.1 trong
 * docs/guide/digital-worker-team-test-guide.html, qua Portal thật (ingress, Keycloak, SSE,
 * Temporal, DB) với 5 máy chủ mock aegis (`mcp-mock-{jira,confluence,jira-write,jira-admin,
 * confluence-admin}`).
 *
 *   1. Người xin quyền (finance.lead) mở "Kết nối của tôi": thấy "Jira", "Confluence" (không
 *      thấy mã máy chủ), đăng ký PAT GIẢ cho mỗi hệ thống.
 *   2. AMS (finance.approver) đăng ký PAT GIẢ của chính mình (bước cấp quyền chạy bằng PAT
 *      người duyệt).
 *   3. Người xin quyền gõ chat ở Hỏi đáp quy định → mở quy trình → điền form → Chạy.
 *   4. AMS mở Phiếu duyệt, xem bằng chứng, duyệt ⇒ Hoàn thành; mock ghi 1 thêm vai trò Jira,
 *      1 thêm group Confluence, 1 bình luận. Jira cũng cấp được theo GROUP (R-19, cùng form):
 *      chỉ group ⇒ 1 thêm group Jira + 1 bình luận. Sau mỗi lần cấp, nhân viên số ĐỌC LẠI để xác
 *      nhận (R-21): Hoàn thành = đã thấy quyền trên hệ thống (mock phản ánh lần ghi của chính
 *      lượt chạy vào lần đọc sau — các mock aegis phải cùng một tiến trình, xem handoff stage 6).
 *   Vế âm: AMS từ chối ⇒ 0 ghi · mã nhân viên chưa có trên Jira/Confluence (90099 — aegis trả
 *   lỗi 404 thật) ⇒ KHÔNG có phiếu duyệt, "Dừng có lý do" nêu mã + hệ thống · vai trò Jira
 *   không có trong project ⇒ không có phiếu, câu báo liệt kê vai trò có sẵn · đã thuộc group Jira
 *   được xin ⇒ không có phiếu, câu báo nêu group (R-19) · không xin hệ thống nào ⇒ không có
 *   phiếu, "Chưa cấp quyền nào…" (R-20) · cấp xong nhưng đọc lại chưa thấy (mock
 *   `not_reflected`) ⇒ 1 lần ghi, 0 bình luận, "Dừng có lý do" với câu R-21 · chỉ Jira, bỏ trống
 *   Group ⇒ chạy được · Tailieu chưa nối ở môi trường này (sổ kết nối hệ thống: `planned`) ⇒
 *   chưa chạy, câu báo bảo bỏ trống ô Group Tailieu · người xin quyền thu hồi PAT Jira ⇒ lượt
 *   chạy chờ, việc chờ có nút "Đăng ký PAT Jira"; đăng ký lại ⇒ tự chạy tiếp · AMS duyệt sau khi
 *   phiên của người chạy đã hết hạn (> 300 s) ⇒ bước bình luận CHỜ người chạy đăng nhập lại (không
 *   phải "không có quyền"); đăng nhập lại ⇒ tự chạy tiếp.
 *
 * Cần (B dựng sẵn trên kind, xem handoff stage 3 / 3b): thư viện + pack W1/W6 đã nạp, SR-10.1
 * 1.6.0 đã phát hành ở fptshop, mock aegis đang chạy. PAT trong lane là chuỗi giả rõ ràng
 * (`mock-pat-not-real-…`), KHÔNG BAO GIỜ là mã thật. Ảnh chụp (viewport 1440×900) vào
 * docs/guide/assets/aegis-access-grant/ khi đặt `E2E_GUIDE_SHOTS=1`.
 *
 * Chạy: `npx playwright test --project=aegis-access-grant`.
 */
import { mkdirSync } from "node:fs";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { apiCall } from "./helpers/api";
import {
  approvalButtonName, guideSession, mockCalls, mockControl, runOf, signIn, waitStatus,
  type PendingApproval,
} from "./helpers/guideRun";

const RUNNER = "finance.lead";
const ADMIN = "admin.platform"; // mcp.admin: sổ "Kết nối hệ thống" theo môi trường
const APPROVER = "finance.approver";
const WORKFLOW = "wf_ams_sr_10_1.fptshop";
const AEGIS = ["jira", "confluence", "jira-write", "jira-admin", "confluence-admin"];
const SYSTEMS = ["Jira", "Confluence"] as const;
const SHOTS = process.env.E2E_GUIDE_SHOTS === "1"
  ? new URL("../../../docs/guide/assets/aegis-access-grant/", import.meta.url).pathname : "";

/** Form của hướng dẫn (đúng chữ trên form) — ca "cả Jira và Confluence". */
const TICKET = "Mã ticket Jira (để trống khi AMS chủ động cấp)";
const FORM: Record<string, string> = {
  [TICKET]: "TADS-9001",
  "Project Jira": "TADS",
  "Loại ticket": "Support Request",
  "Tài khoản Jira/Confluence (FRT: mã số, vd 31184 · FSO: username, vd DatNM11)": "90001",
  "Link/space/project cần phân quyền": "Jira project TADS (Developers) + Confluence space MAUSPACE",
  "Group cần add (Confluence)": "tads-space-readers",
  "Space Confluence cần phân quyền": "MAUSPACE",
  "Project Jira cần cấp quyền": "TADS",
  "Vai trò trong project Jira (vd: Users, Developers)": "Developers",
};
const USER = "Tài khoản Jira/Confluence (FRT: mã số, vd 31184 · FSO: username, vd DatNM11)";
const ROLE = "Vai trò trong project Jira (vd: Users, Developers)";
const JIRA_PROJECT = "Project Jira cần cấp quyền";
const JIRA_GROUP = "Group Jira cần add";
/** Ca "chỉ Jira": bỏ trống mọi ô Confluence (Group nay chỉ bắt buộc khi có Space — R-15). */
const JIRA_ONLY: Record<string, string> = Object.fromEntries(Object.entries(FORM).filter(([k]) =>
  !["Group cần add (Confluence)", "Space Confluence cần phân quyền"].includes(k)));
/** Ca "AMS chủ động cấp, không ticket" (R-18): bỏ trống 3 ô của ticket. */
const NO_TICKET: Record<string, string> = Object.fromEntries(Object.entries(FORM).filter(([k]) =>
  ![TICKET, "Project Jira", "Loại ticket"].includes(k)));
/** Ca "không xin gì" (R-20): ticket + mã nhân viên + mô tả; không Jira, Confluence, Tailieu. */
const NOTHING_ASKED: Record<string, string> = Object.fromEntries(Object.entries(JIRA_ONLY).filter(([k]) =>
  ![JIRA_PROJECT, ROLE].includes(k)));
/** Ca "Jira theo group" (R-19): chỉ Group Jira — group mà 90001 của mock CHƯA thuộc. */
const GROUP_ONLY: Record<string, string> = { ...NOTHING_ASKED, [JIRA_GROUP]: "dx-members" };
const CHAT = "phân quyền Confluence space cho user mới";
const PAT_MISSING = "chưa đăng ký PAT Jira";
const NOT_FOUND = "Không tìm thấy tài khoản 90099 trên Jira. Người này cần đăng nhập Jira một lần rồi gửi lại yêu cầu.";
const NO_ROLE = "Project TADS không có vai trò 'Testers'. Các vai trò có sẵn: Administrators, Developers, Project Developers, Users.";
const NOTHING = "Chưa cấp quyền nào: yêu cầu chưa nêu group Jira, project Jira, space Confluence hay group Tailieu.";
/** R-21: the grant was sent but the read-back did not see it (pack `cases[].reason`, group path). */
const NOT_SEEN = "Đã gửi lệnh cấp quyền nhưng chưa thấy group 'dx-members' trên Jira; nhờ AMS kiểm trực tiếp.";
const SESSION_EXPIRED = `Phiên đăng nhập của anh/chị ${RUNNER} đã hết hạn. Đăng nhập lại Portal/Cowork để quy trình chạy tiếp từ bước này.`;
/** Lâu hơn tuổi phiên của người chạy trên kind (Keycloak `accessTokenLifespan` 300 s). */
const SESSION_OUTLIVED_MS = 330_000;
const TAILIEU_OFF = "Tailieu (thư viện tài liệu nội bộ) chưa được nối ở môi trường này. Bỏ trống ô «Group Tailieu cần add» để chạy phần còn lại của yêu cầu.";

async function shot(page: Page, name: string, focus?: Locator): Promise<void> {
  if (!SHOTS) return;
  mkdirSync(SHOTS, { recursive: true });
  // a settled page, from the top (or around `focus`, e.g. a note under the form)
  await expect(page.getByText(/^Đang tải/)).toHaveCount(0, { timeout: 30_000 });
  if (focus) await focus.scrollIntoViewIfNeeded();
  else await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: `${SHOTS}${name}.png`, animations: "disabled" });
}

interface Cred { id: string; server_key: string; status: string; credential_system?: string | null }
interface SessionTask { title: string; source_system?: string | null; input_fields?: { target_url?: string }[] | null }

/** Thu hồi mọi PAT Jira/Confluence của người đang đăng nhập (dọn trước/sau lane). */
async function revokeAtlassianPats(page: Page): Promise<void> {
  await page.goto("/my-connections");
  const mine = await apiCall<{ items: Cred[] }>(page, "/mcp/credentials");
  for (const c of mine.body?.items ?? []) {
    if (c.status === "active" && AEGIS.includes(c.server_key)) {
      const r = await apiCall(page, `/mcp/credentials/${c.id}`, { method: "DELETE" });
      expect(r.status, r.text).toBeLessThan(300);
    }
  }
}

/** Hướng dẫn bước 1/2: Kết nối của tôi → Đăng ký kết nối mới cho `system`. */
async function registerPat(page: Page, system: (typeof SYSTEMS)[number], who: string): Promise<void> {
  const form = page.getByRole("form", { name: "Đăng ký kết nối" });
  await form.getByLabel("Hệ thống", { exact: true }).selectOption({ label: system });
  await form.getByLabel("Tên gợi nhớ").fill(`${system} của tôi`);
  const pat = `mock-pat-not-real-${system.toLowerCase()}-${who}`;
  await form.getByLabel("Mã truy cập cá nhân (PAT)").fill(pat);
  await form.locator("#cred-consent").check();
  const [resp] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith("/mcp/credentials") && r.request().method() === "POST"),
    form.getByRole("button", { name: "Lưu kết nối" }).click(),
  ]);
  expect(resp.status(), await resp.text()).toBe(201);
  expect(await resp.text()).not.toContain(pat);
  await expect(page.getByText(`Đã lưu kết nối “${system} của tôi”. Mã truy cập không hiển thị lại.`)).toBeVisible();
  expect(await page.content()).not.toContain(pat);
}

async function openMyConnections(page: Page): Promise<void> {
  await page.goto("/runs");
  await page.getByRole("link", { name: "Kết nối của tôi" }).click();
  await expect(page).toHaveURL(/\/my-connections$/);
}

/**
 * Người chạy đăng nhập lại ngay trước khi chạy. Phiên (JWT, kind: 300 s) được giữ cho lượt chạy
 * lúc bấm Chạy và bước sau phiếu duyệt dùng lại nó; BFF chỉ làm mới khi còn < 60 s, nên một
 * phiên cũ có thể hết hạn giữa chừng ⇒ lượt chạy CHỜ đăng nhập lại (ca riêng cuối file). Các ca
 * khác bắt đầu từ phiên mới để kiểm đúng điều chúng nêu.
 */
async function freshRunner(page: Page): Promise<void> {
  await page.goto("/login?method=password");
  await signIn(page, RUNNER);
}

/** Hướng dẫn bước 3 (Cách 1 — chat). Trả mã lượt chạy. */
async function askInChat(page: Page, inputs: Record<string, string>, shots = false): Promise<string> {
  await freshRunner(page);
  await page.goto("/kb-chat");
  await page.getByLabel("Câu hỏi của anh chị").fill(CHAT);
  await page.getByRole("button", { name: "Gửi" }).click();
  const open = page.getByRole("link", { name: /để nhập thông tin/ });
  const clarify = page.getByRole("group", { name: /Chọn việc/ });
  await expect(open.or(clarify).first()).toBeVisible({ timeout: 120_000 });
  if (await clarify.isVisible()) {
    await clarify.getByRole("button", { name: /Phân quyền Confluence, Jira, tailieu/ }).first().click();
    await expect(open).toBeVisible({ timeout: 120_000 });
  }
  if (shots) await shot(page, "03-chat");
  await open.click();
  return runFromForm(page, inputs, shots);
}

/** Cách 2 — menu: mở thẳng trang quy trình. */
async function runFromMenu(page: Page, inputs: Record<string, string>): Promise<string> {
  await freshRunner(page);
  await page.goto(`/workflows/${WORKFLOW}`);
  return runFromForm(page, inputs, false);
}

async function runFromForm(page: Page, inputs: Record<string, string>, shots: boolean): Promise<string> {
  await expect(page).toHaveURL(new RegExp(`/workflows/${WORKFLOW.replace(".", "\\.")}`));
  await page.getByRole("button", { name: "Chạy quy trình" }).click();
  for (const [label, value] of Object.entries(inputs)) {
    await page.getByLabel(label, { exact: true }).fill(value);
  }
  if (shots) await shot(page, "04-form");
  await page.getByRole("button", { name: "Chạy", exact: true }).click();
  await expect(page).toHaveURL(/\/runs\/[^/]+$/, { timeout: 60_000 });
  return page.url().split("/runs/")[1];
}

/** Số phiếu duyệt đang chờ của lượt `runId` (ca dừng trước duyệt: 0). */
async function pendingApprovals(approver: Page, runId: string): Promise<number> {
  const all = (await apiCall<{ run_id: string }[]>(approver, "/approvals?status=pending")).body ?? [];
  return all.filter((a) => a.run_id === runId).length;
}

/** Sổ "Kết nối hệ thống" (admin, mcp.admin): đặt trạng thái của Tailieu ở môi trường ci. */
async function tailieuEndpoint(admin: Page, status: "planned" | "ready"): Promise<void> {
  const body = status === "planned"
    ? { status, reason: "E2E: Tailieu chưa lên aegis ở môi trường này" }
    : { status, base_url: "http://mcp-mock.agentos.svc.cluster.local:8000/doc-library",
        auth_method: "pat", reason: "E2E: trả lại trạng thái sẵn sàng (mock trên kind)" };
  const r = await apiCall(admin, "/admin/mcp/endpoints/doc-library/ci", { method: "PUT", body });
  expect(r.status, r.text).toBeLessThan(300);
}

/** Hướng dẫn bước 4: AMS mở Phiếu duyệt → xem bằng chứng → duyệt / từ chối. */
async function decide(approver: Page, runId: string, decision: "approve" | "reject", shots = false): Promise<void> {
  await approver.goto("/login?method=password");  // a fresh phiên: it is kept at Duyệt for the grant steps
  await signIn(approver, APPROVER);
  await approver.goto("/approvals");
  const pending = (await apiCall<PendingApproval[]>(approver, "/approvals?status=pending")).body!
    .filter((a) => a.run_id === runId);
  expect(pending.length, `${APPROVER} không thấy phiếu của ${runId}`).toBeGreaterThan(0);
  // Same title rule as the Portal (`approvalsApi.approvalTitle`), never the step id.
  const name = await approvalButtonName(approver, pending[0]);
  await approver.getByRole("button", { name }).first().click();
  const dialog = approver.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText(runId)).toBeVisible();
  if (shots) await shot(approver, "06-approval");
  await approver.getByLabel("Nhóm lý do").selectOption({ index: 1 });
  await approver.getByLabel("Ghi chú lý do").fill(
    decision === "approve" ? "Đã đối chiếu ticket, đồng ý cấp quyền" : "Ticket chưa đủ thông tin, từ chối");
  await approver.getByRole("button", { name: decision === "approve" ? "Đồng ý duyệt" : "Từ chối" }).click();
  await expect(dialog).toBeHidden({ timeout: 30_000 });
}

const writes = (runId: string) => ({
  role: mockCalls("jira-admin", runId, "jira_add_user_to_project_role"),
  jiraGroup: mockCalls("jira-admin", runId, "jira_add_user_to_group"),
  group: mockCalls("confluence-admin", runId, "confluence_add_user_to_group"),
  comment: mockCalls("jira-write", runId, "jira_add_comment"),
});

test.describe.serial("SR-10.1 qua aegis — đúng hướng dẫn", () => {
  test.setTimeout(600_000);
  let runner: Page;
  let approver: Page;

  test.beforeAll(async ({ browser }) => {
    runner = await guideSession(browser, RUNNER);
    approver = await guideSession(browser, APPROVER);
    await revokeAtlassianPats(runner);
    await revokeAtlassianPats(approver);
    for (const server of AEGIS) mockControl(server, "/__reset");
  });

  test.afterAll(async () => {
    await revokeAtlassianPats(runner);
    await revokeAtlassianPats(approver);
  });

  test("1. người xin quyền: Kết nối của tôi hiện Jira, Confluence — đăng ký PAT", async () => {
    await openMyConnections(runner);
    await expect(runner.locator("#cred-server option", { hasText: "Jira" }).first()).toBeAttached({ timeout: 60_000 });
    const options = await runner.locator("#cred-server option").allInnerTexts();
    for (const system of SYSTEMS) expect(options).toContain(system);
    for (const key of ["jira-admin", "jira-write", "confluence-admin"]) {
      expect(options.join(" | ")).not.toContain(key);
    }
    await runner.getByLabel("Hệ thống", { exact: true }).selectOption({ label: "Jira" });
    await shot(runner, "01-my-connections");
    for (const system of SYSTEMS) await registerPat(runner, system, "runner");
    await expect(runner.getByText("Đã lưu kết nối “Confluence của tôi”. Mã truy cập không hiển thị lại.")).toBeVisible();
    await shot(runner, "02-registered");
  });

  test("2. AMS: đăng ký PAT Jira, Confluence của chính mình", async () => {
    await openMyConnections(approver);
    for (const system of SYSTEMS) await registerPat(approver, system, "approver");
  });

  test("3–4. chat → form → AMS duyệt ⇒ Hoàn thành, cấp vai trò + group + 1 bình luận", async () => {
    const runId = await askInChat(runner, FORM, true);
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "pending"].includes(s)))
      .toBe("awaiting_approval");
    await runner.reload();
    await expect(runner.getByText("Chờ duyệt").first()).toBeVisible();
    await shot(runner, "05-run-awaiting-approval");
    expect(writes(runId)).toEqual({ role: 0, jiraGroup: 0, group: 0, comment: 0 });
    await decide(approver, runId, "approve", true);
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "awaiting_approval"].includes(s)))
      .toBe("succeeded");
    await runner.goto(`/runs/${runId}`);
    await expect(runner.getByText("Hoàn thành").first()).toBeVisible();
    await shot(runner, "07-run-done");
    expect(writes(runId)).toEqual({ role: 1, jiraGroup: 0, group: 1, comment: 1 });
    const comment = mockControl("jira-write", "/__stats").writes
      .find((w) => w.run_id === runId || JSON.stringify(w).includes(runId));
    console.log(`[guide] happy run=${runId} writes=${JSON.stringify(writes(runId))} comment=${JSON.stringify(comment)?.slice(0, 300)}`);
  });

  test("vế âm: AMS từ chối ⇒ không ghi gì", async () => {
    const runId = await runFromMenu(runner, FORM);
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "pending"].includes(s)))
      .toBe("awaiting_approval");
    await decide(approver, runId, "reject");
    const status = await waitStatus(runner, runId, (s) => !["running", "queued", "awaiting_approval"].includes(s));
    const run = await runOf(runner, runId);
    console.log(`[guide] reject run=${runId} status=${status} outcome=${run.outcome}`);
    expect(run.outcome).toBe("rejected");
    await runner.goto(`/runs/${runId}`);
    await expect(runner.getByText("Bị từ chối duyệt").first()).toBeVisible();
    expect(writes(runId)).toEqual({ role: 0, jiraGroup: 0, group: 0, comment: 0 });
  });

  test("vế âm: mã nhân viên chưa có trên Jira/Confluence (90099) ⇒ không phiếu duyệt, Dừng có lý do", async () => {
    const runId = await runFromMenu(runner, { ...FORM, [USER]: "90099" });
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "pending"].includes(s)))
      .toBe("degraded");
    expect(await pendingApprovals(approver, runId)).toBe(0);
    await runner.goto(`/runs/${runId}`);
    await expect(runner.getByText("Dừng có lý do").first()).toBeVisible();
    await expect(runner.getByRole("status").filter({ hasText: NOT_FOUND })).toBeVisible();
    await shot(runner, "09-run-stopped-user-not-found");
    console.log(`[guide] user-missing run=${runId} error=${(await runOf(runner, runId)).error}`);
    expect(writes(runId)).toEqual({ role: 0, jiraGroup: 0, group: 0, comment: 0 });
  });

  test("vế âm: vai trò Jira không có trong project ⇒ không phiếu duyệt, câu báo liệt kê vai trò", async () => {
    const runId = await runFromMenu(runner, { ...JIRA_ONLY, [ROLE]: "Testers" });
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "pending"].includes(s)))
      .toBe("degraded");
    expect(await pendingApprovals(approver, runId)).toBe(0);
    await runner.goto(`/runs/${runId}`);
    await expect(runner.getByRole("status").filter({ hasText: NO_ROLE })).toBeVisible();
    await shot(runner, "10-run-stopped-role-not-found");
    expect(writes(runId)).toEqual({ role: 0, jiraGroup: 0, group: 0, comment: 0 });
  });

  test("Jira theo group (R-19) ⇒ AMS duyệt ⇒ add group Jira + bình luận, không cấp vai trò", async () => {
    const runId = await runFromMenu(runner, GROUP_ONLY);
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "pending"].includes(s)))
      .toBe("awaiting_approval");
    expect(writes(runId)).toEqual({ role: 0, jiraGroup: 0, group: 0, comment: 0 });
    await decide(approver, runId, "approve");
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "awaiting_approval"].includes(s)))
      .toBe("succeeded");
    expect(writes(runId)).toEqual({ role: 0, jiraGroup: 1, group: 0, comment: 1 });
  });

  test("vế âm (R-21): cấp group Jira xong nhưng đọc lại chưa thấy ⇒ 1 lần ghi, 0 bình luận, Dừng có lý do", async () => {
    // the mock ACCEPTS the write (answered, counted, ledgered) but never shows it to a later read
    mockControl("jira-admin", "/__fixture", { "jira-admin.jira_add_user_to_group": "not_reflected" });
    try {
      const runId = await runFromMenu(runner, GROUP_ONLY);
      expect(await waitStatus(runner, runId, (s) => !["running", "queued", "pending"].includes(s)))
        .toBe("awaiting_approval");
      await decide(approver, runId, "approve");
      expect(await waitStatus(runner, runId, (s) => !["running", "queued", "awaiting_approval"].includes(s)))
        .toBe("degraded");
      await runner.goto(`/runs/${runId}`);
      await expect(runner.getByText("Dừng có lý do").first()).toBeVisible();
      await expect(runner.getByRole("status").filter({ hasText: NOT_SEEN })).toBeVisible();
      await shot(runner, "10d-run-stopped-grant-not-seen");
      // the grant went out, the read-back ran, the ticket got NO "đã phân quyền" comment
      expect(writes(runId)).toEqual({ role: 0, jiraGroup: 1, group: 0, comment: 0 });
      expect(mockCalls("jira", runId, "jira_get_user_access")).toBe(2);
    } finally {
      mockControl("jira-admin", "/__reset");  // back to the reflecting default for the next cases
    }
  });

  // SR-10.1 1.9.0 (spec access-request-chat-self-service R-9): đã có quyền ⇒ Hoàn thành, không phiếu.
  test("đã thuộc group Jira được xin ⇒ không phiếu duyệt, Hoàn thành (đã có quyền)", async () => {
    const runId = await runFromMenu(runner, { ...GROUP_ONLY, [JIRA_GROUP]: "tads-members" });
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "pending"].includes(s)))
      .toBe("succeeded");
    expect(await pendingApprovals(approver, runId)).toBe(0);
    await runner.goto(`/runs/${runId}`);
    await expect(runner.getByText("Hoàn thành").first()).toBeVisible();
    await shot(runner, "10b-run-already-in-group");
    expect(writes(runId)).toEqual({ role: 0, jiraGroup: 0, group: 0, comment: 0 });
  });

  test("vế âm: không xin hệ thống nào ⇒ không phiếu duyệt, Chưa cấp quyền nào", async () => {
    const runId = await runFromMenu(runner, NOTHING_ASKED);
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "pending"].includes(s)))
      .toBe("degraded");
    expect(await pendingApprovals(approver, runId)).toBe(0);
    await runner.goto(`/runs/${runId}`);
    await expect(runner.getByText("Dừng có lý do").first()).toBeVisible();
    await expect(runner.getByRole("status").filter({ hasText: NOTHING })).toBeVisible();
    await shot(runner, "10c-run-stopped-nothing-requested");
    expect(writes(runId)).toEqual({ role: 0, jiraGroup: 0, group: 0, comment: 0 });
  });

  test("chỉ Jira, bỏ trống Group ⇒ chạy được; AMS duyệt ⇒ cấp vai trò + bình luận", async () => {
    const runId = await runFromMenu(runner, JIRA_ONLY);
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "pending"].includes(s)))
      .toBe("awaiting_approval");
    await decide(approver, runId, "approve");
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "awaiting_approval"].includes(s)))
      .toBe("succeeded");
    expect(writes(runId)).toEqual({ role: 1, jiraGroup: 0, group: 0, comment: 1 });
  });

  test("AMS chủ động cấp, không ticket ⇒ AMS khác duyệt ⇒ cấp vai trò + group, không bình luận, Hoàn thành", async () => {
    const runId = await runFromMenu(runner, NO_TICKET);
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "pending"].includes(s)))
      .toBe("awaiting_approval");
    expect(writes(runId)).toEqual({ role: 0, jiraGroup: 0, group: 0, comment: 0 });
    await decide(approver, runId, "approve");
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "awaiting_approval"].includes(s)))
      .toBe("succeeded");
    await runner.goto(`/runs/${runId}`);
    await expect(runner.getByText("Hoàn thành").first()).toBeVisible();
    expect(writes(runId)).toEqual({ role: 1, jiraGroup: 0, group: 1, comment: 0 });
  });

  test("vế âm: Tailieu chưa nối ở môi trường này ⇒ chưa chạy, câu báo bảo bỏ trống Group Tailieu", async ({ browser }) => {
    const admin = await guideSession(browser, ADMIN);
    await tailieuEndpoint(admin, "planned");
    try {
      await runner.goto(`/workflows/${WORKFLOW}`);
      await runner.getByRole("button", { name: "Chạy quy trình" }).click();
      for (const [label, value] of Object.entries({ ...JIRA_ONLY, "Group Tailieu cần add": "doc-mau-xem" })) {
        await runner.getByLabel(label, { exact: true }).fill(value);
      }
      const [resp] = await Promise.all([
        runner.waitForResponse((r) => r.request().method() === "POST" && /\/run$/.test(r.url())),
        runner.getByRole("button", { name: "Chạy", exact: true }).click(),
      ]);
      expect(resp.status()).toBe(409);  // refused before any run row exists
      const refusal = runner.getByText(TAILIEU_OFF);
      await expect(refusal).toBeVisible();
      await expect(runner).toHaveURL(new RegExp(`/workflows/${WORKFLOW.replace(".", "\\.")}`));
      await shot(runner, "11-run-refused-tailieu-not-connected", refusal);
    } finally {
      await tailieuEndpoint(admin, "ready");
    }
  });

  test("vế âm: AMS chưa có PAT Jira ⇒ bước cấp quyền chờ AMS; AMS đăng ký ⇒ Hoàn thành", async () => {
    await openMyConnections(approver);
    await approver.getByRole("button", { name: "Thu hồi Jira của tôi" }).click();
    await approver.getByRole("button", { name: "Xác nhận thu hồi Jira của tôi" }).click();
    await expect(approver.getByText(/^Đã thu hồi “Jira của tôi” và gỡ khỏi/)).toBeVisible();
    const runId = await runFromMenu(runner, FORM);
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "pending"].includes(s)))
      .toBe("awaiting_approval");
    await decide(approver, runId, "approve");
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "awaiting_approval"].includes(s)))
      .toBe("awaiting_login");
    expect((await runOf(runner, runId)).error ?? "").toContain(`${APPROVER} ${PAT_MISSING}`);
    expect(writes(runId)).toEqual({ role: 0, jiraGroup: 0, group: 0, comment: 0 });
    await openMyConnections(approver);
    await registerPat(approver, "Jira", "approver");
    expect(await waitStatus(runner, runId, (s) => s !== "awaiting_login" && s !== "running"))
      .toBe("succeeded");
    expect(writes(runId)).toEqual({ role: 1, jiraGroup: 0, group: 1, comment: 1 });
  });

  test("vế âm: thu hồi PAT Jira ⇒ lượt chạy chờ với câu hướng dẫn; đăng ký lại ⇒ chạy tiếp", async () => {
    await openMyConnections(runner);
    await runner.getByRole("button", { name: "Thu hồi Jira của tôi" }).click();
    await runner.getByRole("button", { name: "Xác nhận thu hồi Jira của tôi" }).click();
    await expect(runner.getByText(/^Đã thu hồi “Jira của tôi” và gỡ khỏi/)).toBeVisible();
    const runId = await runFromMenu(runner, FORM);
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "pending"].includes(s)))
      .toBe("awaiting_login");
    expect((await runOf(runner, runId)).error ?? "").toContain(PAT_MISSING);
    await runner.goto(`/runs/${runId}`);
    await expect(runner.getByText("Chờ đăng nhập").first()).toBeVisible();
    await expect(runner.getByRole("status").filter({ hasText: PAT_MISSING })).toBeVisible();
    await shot(runner, "08-run-waiting-pat");
    await runner.getByRole("link", { name: "Việc chờ tôi" }).click();
    await expect(runner.getByText(PAT_MISSING).first()).toBeVisible();
    await shot(runner, "08b-task-register-pat");
    // the task is ONE action: it opens Kết nối của tôi with Jira already chosen
    await runner.getByRole("button", { name: "Đăng ký PAT Jira" }).first().click();
    await expect(runner).toHaveURL(/\/my-connections\?system=jira$/);
    await registerPat(runner, "Jira", "runner");
    expect(await waitStatus(runner, runId, (s) => s !== "awaiting_login" && s !== "running"))
      .toBe("awaiting_approval");
    await decide(approver, runId, "reject");
  });

  test("vế âm: AMS duyệt sau khi phiên người chạy hết hạn ⇒ bình luận chờ người chạy đăng nhập lại; đăng nhập lại ⇒ Hoàn thành", async () => {
    test.setTimeout(900_000);
    const runId = await runFromMenu(runner, FORM);
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "pending"].includes(s)))
      .toBe("awaiting_approval");
    await runner.waitForTimeout(SESSION_OUTLIVED_MS);  // the phiên kept at Chạy is now dead
    await decide(approver, runId, "approve");
    expect(await waitStatus(runner, runId, (s) => !["running", "queued", "awaiting_approval"].includes(s)))
      .toBe("awaiting_login");
    // grants ran as AMS (their phiên was kept at Duyệt); only the runner's comment waits —
    // with the session sentence, never "không có quyền"
    const waiting = await runOf(runner, runId);
    expect(waiting.error ?? "").toContain(SESSION_EXPIRED);
    expect(waiting.error ?? "").not.toContain("không có quyền");
    expect(writes(runId)).toEqual({ role: 1, jiraGroup: 0, group: 1, comment: 0 });
    // the Việc chờ tôi task (read without opening a Portal page: any Portal load is a sign-in
    // moment and would already resume it): ONE action, to the sign-in page, back to the run
    const tasks = async () => ((await apiCall<SessionTask[]>(runner, "/tasks/pending")).body ?? [])
      .filter((t) => t.source_system === "mcp-session");
    const [task] = await tasks();
    expect(task?.title).toBe("Cần đăng nhập lại để quy trình chạy tiếp");
    expect(task?.input_fields?.[0]?.target_url).toBe(`/login?next=/runs/${runId}`);
    await runner.goto(task!.input_fields![0].target_url!);
    await runner.waitForTimeout(3000);
    expect((await runOf(runner, runId)).status).toBe("awaiting_login");  // not before signing in
    await signIn(runner, RUNNER);
    await expect(runner).toHaveURL(new RegExp(`/runs/${runId}$`));
    expect(await waitStatus(runner, runId, (s) => s !== "awaiting_login" && s !== "running"))
      .toBe("succeeded");
    expect(writes(runId)).toEqual({ role: 1, jiraGroup: 0, group: 1, comment: 1 });
    expect(await tasks()).toEqual([]);
  });
});
