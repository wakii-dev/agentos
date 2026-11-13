/**
 * Bước dùng chung của các lane "chạy đúng như hướng dẫn kiểm thử" (docs/guide/
 * digital-worker-team-test-guide.html): đăng nhập bằng form `/login`, đọc trạng thái lượt
 * chạy, chờ lượt chạy rời một trạng thái, đọc sổ ghi của máy chủ mock trong cụm.
 *
 * Dùng chung cho `team-guide-sample.spec.ts` và `aegis-access-grant.spec.ts` (rules §6.4 DRY).
 */
import { execFileSync } from "node:child_process";
import { expect, type Browser, type Page } from "@playwright/test";
import { apiCall } from "./api";
import { account, kubeContext } from "./target";


/** Một phiên trình duyệt riêng cho `user`, đăng nhập qua form thật (cookie BFF). */
export async function guideSession(browser: Browser, user: string): Promise<Page> {
  const page = await (await browser.newContext()).newPage();
  await page.goto("/login?method=password");
  await signIn(page, user);
  return page;
}

/**
 * Điền form đăng nhập ĐANG MỞ (`/login`, có thể kèm `?next=`) rồi chờ rời trang. Đăng nhập
 * lại là lúc BFF lấy hồ sơ `/auth/me` bằng phiên mới — bước đang chờ phiên của người này chạy
 * tiếp (spec mcp-aegis-jira-confluence P1-1).
 */
export async function signIn(page: Page, user: string): Promise<void> {
  const acct = account(user);
  // Form mật khẩu chỉ hiện với `?method=password` khi có IdP SSO (spec login-sso-first) —
  // thêm vào URL đang mở (giữ `?next=`) nếu chưa có.
  const url = new URL(page.url());
  if (url.searchParams.get("method") !== "password") {
    url.searchParams.set("method", "password");
    await page.goto(url.toString());
  }
  await page.getByLabel("Tài khoản", { exact: true }).fill(acct.username);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(acct.password);
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await expect(page).not.toHaveURL(/\/login/, { timeout: 30_000 });
}

export interface GuideRun {
  status: string;
  error?: string | null;
  outcome?: string | null;
}

export async function runOf(page: Page, runId: string): Promise<GuideRun> {
  return (await apiCall<GuideRun>(page, `/runs/${runId}`)).body!;
}

/** Chờ tới khi `done(status)` (tối đa ~4,5 phút), trả trạng thái cuối cùng đọc được. */
export async function waitStatus(page: Page, runId: string, done: (s: string) => boolean): Promise<string> {
  for (let i = 0; i < 90; i++) {
    const s = (await runOf(page, runId)).status;
    if (done(s)) return s;
    await page.waitForTimeout(3000);
  }
  return (await runOf(page, runId)).status;
}

/** Một phiếu như `GET /approvals` trả về (chỉ các trường lane cần). */
export interface PendingApproval {
  approval_id: string;
  run_id: string;
  step_id: string;
  payload?: { title?: string; summary?: string };
}

/**
 * Tên nút "Mở phiếu duyệt: …" của `approval` theo ĐÚNG luật của Portal
 * (`src/lib/approvalsApi.approvalTitle`, R-13): `payload.title` → `payload.summary` →
 * "<tên quy trình> — cần anh/chị duyệt" (tên từ `GET /v2/runs/{run_id}`) → câu chung.
 * Không bao giờ là mã bước.
 */
export async function approvalButtonName(page: Page, approval: PendingApproval): Promise<string> {
  for (const own of [approval.payload?.title, approval.payload?.summary]) {
    if (typeof own === "string" && own.trim()) return `Mở phiếu duyệt: ${own.trim()}`;
  }
  const run = await apiCall<{ workflow_name?: string | null }>(page, `/v2/runs/${encodeURIComponent(approval.run_id)}`);
  const name = (run.body?.workflow_name ?? "").trim();
  return `Mở phiếu duyệt: ${name ? `${name} — cần anh/chị duyệt` : "Một ca làm cần anh/chị duyệt"}`;
}

export interface MockStats {
  calls: Record<string, number>;
  calls_by_run: Record<string, Record<string, number>>;
  writes: { tool?: string; arguments?: Record<string, unknown>; run_id?: string }[];
}

/**
 * `GET /__stats` của một Deployment mock (`mcp-mock-<server>`) — gọi TỪ pod worker vì mock
 * chỉ là ClusterIP, không có Ingress (infra/eks/mcp-mocks.yaml). `reset` xoá sổ trước ca;
 * `/__fixture` + `body` đặt một tool vào chế độ fixture có tên (`{"<server>.<tool>": "<mode>"}`,
 * tools/mcp_mock/fixtures — tên lạ bị mock từ chối 422, lệnh này ném lỗi).
 */
export function mockControl(server: string, path: "/__stats" | "/__reset" | "/__fixture",
  body?: Record<string, string>): MockStats {
  if (!/^[a-z0-9-]+$/.test(server)) throw new Error(`tên máy chủ mock lạ: ${server}`);
  const url = `http://mcp-mock-${server}.agentos.svc.cluster.local:8000${path}`;
  const method = path === "/__stats" ? "GET" : "POST";
  const payload = JSON.stringify(body ?? {});
  const code = "import sys,urllib.request as u;"
    + "r=u.Request(sys.argv[1],data=(sys.argv[3].encode() if sys.argv[2]=='POST' else None),"
    + "method=sys.argv[2],headers={'Content-Type':'application/json'});"
    + "print(u.urlopen(r,timeout=10).read().decode())";
  const out = execFileSync("kubectl", [
    "--context", kubeContext(), "exec", "-n", "agentos", "deploy/agentos-worker", "-c", "worker",
    "--", "python", "-c", code, url, method, payload,
  ], { stdio: "pipe" }).toString();
  return JSON.parse(out) as MockStats;
}

/** Số lời gọi `tool` của lượt `runId` trên máy chủ mock `server`. */
export function mockCalls(server: string, runId: string, tool: string): number {
  const byRun = mockControl(server, "/__stats").calls_by_run?.[runId] ?? {};
  return byRun[tool] ?? byRun[`${server}.${tool}`] ?? 0;
}
