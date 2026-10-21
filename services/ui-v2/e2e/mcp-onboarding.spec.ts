/**
 * Dạy việc "Onboarding nhân sự mới" có bước hệ thống MCP — Portal qua ingress THẬT
 * (spec `docs/specs/mcp-enablement.html` T-8, R-4 · R-5 · R-8). Nửa API của lane là
 * `scripts/e2e/mcp_onboarding_e2e.py` (chạy thật trên mock + golden); nửa này kiểm cái
 * NGƯỜI DÙNG thấy trên bản nháp.
 *
 * ## Tất định — không phụ thuộc model
 * Phiên được mở bằng chat với nhãn ý định ghim sẵn (`intent_label: "teach"`), rồi phần
 * phân tích của model được THAY bằng bản phân tích mẫu của lane
 * (`scripts/e2e/fixtures/mcp_onboarding/analysis.json` — CÙNG một file với driver), đúng
 * cách `device_recon_e2e.py` làm. Từ đó trở đi mọi thứ là thật: propose, bản nháp do
 * server dựng, trang Dạy việc, cổng duyệt khi kích hoạt (R-5).
 *
 * ## Chuẩn bị (đảo được)
 * Quản trị viên làm mới danh mục từ cổng MCP và cho phép `new_hires` + `onboarding_update`
 * cho `fptshop` — idempotent, giống driver. Phiên nháp mang tiền tố `e2e-onb-ui-` và bị
 * xoá ở `afterAll`; một quy trình lỡ được kích hoạt (cổng hỏng) cũng bị thu hồi.
 */
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { apiCall, retireWorkflows } from "./helpers/api";
import { AUTH_STATE } from "./helpers/kb";

const TENANT = "fptshop";
const MARKER = `e2e-onb-ui-${Date.now().toString(36)}`;
const NEW_TOOLS = ["new_hires", "onboarding_update"];
const ANALYSIS = JSON.parse(
  readFileSync(new URL("../../../scripts/e2e/fixtures/mcp_onboarding/analysis.json", import.meta.url), "utf-8"),
) as Record<string, unknown>;
delete ANALYSIS._comment;

const draftPanel = (page: Page) => page.locator('section[aria-label="Bản nháp quy trình"]');
const devicePanel = (page: Page) => page.locator('section[aria-label="Bước làm trên máy"]');

/**
 * Ghi bản phân tích mẫu vào phiên — thao tác DUY NHẤT không đi qua API (giống driver:
 * `kubectl exec` vào Postgres của cụm `kind-agentos`, không bao giờ cổng 5433 của v2).
 */
function seedAnalysis(sessionId: string): void {
  if (!/^ts_[A-Za-z0-9_-]+$/.test(sessionId)) throw new Error(`mã phiên lạ: ${sessionId}`);
  const blob = JSON.stringify(ANALYSIS).replaceAll("'", "''");
  const sql =
    `UPDATE team_sessions SET data = data || jsonb_build_object('analysis', '${blob}'::jsonb), ` +
    `updated_at = NOW() WHERE id = '${sessionId}' AND tenant_id = '${TENANT}'`;
  execFileSync("kubectl", [
    "--context", "kind-agentos", "exec", "-n", "agentos-infra", "postgres-postgresql-0", "--",
    "env", "PGPASSWORD=agentos", "psql", "-U", "agentos", "-d", "agentos", "-t", "-A", "-c", sql,
  ], { stdio: "pipe" });
}

interface McpServerRow { server_key: string; allow_tools: string[] | null; tools: { tool_name: string }[] }

/** Quản trị: làm mới danh mục + cho phép công cụ onboarding cho tenant (idempotent). */
async function allowOnboardingTools(admin: Page): Promise<void> {
  await admin.goto("/admin/mcp-servers");
  const refreshed = await apiCall(admin, "/admin/mcp/refresh", { method: "POST", body: { tenant_id: TENANT } });
  expect(refreshed.status, refreshed.text).toBe(200);
  const listed = await apiCall<{ servers: McpServerRow[] }>(admin, `/admin/mcp/servers?tenant_id=${TENANT}`);
  const inside = listed.body?.servers.find((s) => s.server_key === "inside");
  expect(inside, listed.text).toBeTruthy();
  const current = inside?.allow_tools ?? inside?.tools.map((t) => t.tool_name) ?? [];
  const allowed = await apiCall(admin, "/admin/mcp/servers/inside/allow-tools", {
    method: "PUT",
    body: { tenant_id: TENANT, tools: [...new Set([...current, ...NEW_TOOLS])], reason: `${MARKER}: cho phép công cụ onboarding` },
  });
  expect(allowed.status, allowed.text).toBe(200);
}

/** Mở phiên Dạy việc bằng chat (nhãn ghim) → mã phiên `ts_…` từ thẻ liên kết. */
async function openTeachSession(page: Page): Promise<string> {
  const chat = await apiCall(page, "/kb/chat", {
    method: "POST",
    body: { message: `${MARKER} dạy em quy trình onboarding nhân sự mới`, intent_label: "teach" },
  });
  expect(chat.status, chat.text.slice(0, 300)).toBe(200);
  const done = chat.text.split("event: done").at(1)?.split("\n").find((l) => l.startsWith("data:"));
  const frame = JSON.parse(done?.slice(5) ?? "{}") as { cards?: { options?: { kind?: string; id?: string }[] }[] };
  const link = frame.cards?.flatMap((c) => c.options ?? []).find((o) => o.kind === "link")?.id ?? "";
  const sessionId = link.split("/").at(-1) ?? "";
  expect(sessionId, chat.text.slice(-400)).toMatch(/^ts_/);
  return sessionId;
}

test.describe.serial("T-8 · Dạy việc onboarding có bước hệ thống (MCP) + bước máy + duyệt", () => {
  let page: Page;
  let sessionId = "";

  test.beforeAll(async ({ browser }: { browser: Browser }) => {
    const adminContext = await browser.newContext({ storageState: AUTH_STATE.admin });
    await allowOnboardingTools(await adminContext.newPage());
    await adminContext.close();
    page = await (await browser.newContext({ storageState: AUTH_STATE.lead })).newPage();
    await page.goto("/workflows/new");
    sessionId = await openTeachSession(page);
    seedAnalysis(sessionId);
    const proposed = await apiCall(page, `/teach/${sessionId}/propose`, { method: "POST" });
    expect(proposed.status, proposed.text.slice(0, 400)).toBe(200);
  });

  test.afterAll(async () => {
    if (page) {
      const errors = await retireWorkflows(page, "e2e-onb-ui-", (name) => name.startsWith(MARKER));
      if (sessionId) await apiCall(page, `/teach/${sessionId}`, { method: "DELETE" });
      expect(errors, errors.join("; ")).toEqual([]);
    }
    await page?.context().close();
  });

  test("bản nháp hiện bước đọc / ghi hệ thống kèm nhãn, bước duyệt và bước PPX ghi trên Cowork", async () => {
    await page.goto(`/workflows/new/${sessionId}`);
    const draft = draftPanel(page);
    const read = draft.locator('[data-step-system="read"]');
    await expect(read).toContainText("Hệ thống: inside · new_hires");
    await expect(read).toContainText("Chỉ đọc");
    const write = draft.locator('[data-step-system="write"]');
    await expect(write).toContainText("Hệ thống: inside · onboarding_update");
    await expect(write).toContainText("Ghi — cần duyệt trước");
    await expect(draft.getByText("Chờ duyệt", { exact: true })).toHaveCount(1);
    // Thứ tự đọc → duyệt → ghi → báo: bước ghi đứng SAU bước duyệt trong danh sách.
    const kinds = await draft.locator("ol > li").allTextContents();
    const at = (needle: string) => kinds.findIndex((text) => text.includes(needle));
    expect(at("inside · new_hires")).toBeLessThan(at("Chờ duyệt"));
    expect(at("Chờ duyệt")).toBeLessThan(at("inside · onboarding_update"));

    const ppx = devicePanel(page).getByTestId("device-step").filter({ hasText: "Tạo tài khoản PPX" });
    await expect(ppx).toHaveCount(1);
    await expect(ppx.getByRole("button", { name: /Ghi (lại )?trên Cowork/ })).toBeVisible();
  });

  test("bỏ bước duyệt ⇒ bản nháp không còn duyệt và kích hoạt bị chặn (R-5)", async () => {
    const removed = await apiCall(page, `/teach/${sessionId}/graph/operations`, {
      method: "POST",
      body: { operations: [{ type: "remove_skill", skill_id: "gate_0_approval", reconnect: true }] },
    });
    expect(removed.status, removed.text.slice(0, 300)).toBe(200);
    await page.reload();
    await expect(draftPanel(page).locator('[data-step-system="write"]')).toBeVisible();
    await expect(draftPanel(page).getByText("Chờ duyệt", { exact: true })).toHaveCount(0);

    const activated = await apiCall(page, `/teach/${sessionId}/activate`, {
      method: "POST",
      body: { worker_id: "wk_device_sample_v1", schedule_mode: "manual", workflow_name: `${MARKER}-no-approval` },
    });
    expect(activated.status, activated.text.slice(0, 400)).toBe(422);
    expect(activated.text).toContain("ERR_MCP_APPROVAL_REQUIRED");
  });
});
