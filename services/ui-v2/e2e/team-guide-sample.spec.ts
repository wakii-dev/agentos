/**
 * Mẫu hướng dẫn kiểm thử cho đội (docs/guide/digital-worker-team-test-guide.html) — chạy ĐÚNG
 * như hướng dẫn, qua Portal thật (E2E-4): đăng nhập → gõ câu mẫu ở Hỏi đáp quy định → (chọn
 * việc nếu được hỏi lại) → mở quy trình để nhập → Chạy → người duyệt mở "Phiếu duyệt" và
 * duyệt → đọc trạng thái lượt chạy.
 *
 * Dữ liệu là ca "Đúng" của hướng dẫn (mock). Cần các pack đã nạp + kết nối chủ sở hữu đã gắn.
 * Mỗi ca ghi một dòng `[guide]` (bước nào khớp/lệch hướng dẫn) — đọc trong log của lane.
 */
import { expect, test, type Browser, type Page } from "@playwright/test";
import { apiCall } from "./helpers/api";

const PASSWORD = process.env.E2E_PASS || "demo";

interface Flow {
  id: string;
  requester: string;
  approver?: string;
  say: string;
  /** label (đúng chữ trên form) → giá trị */
  inputs: Record<string, string>;
  expect: string[];
}

const FLOWS: Flow[] = [
  {
    id: "wf_ams_inc_08_1", requester: "finance.lead",
    say: "hoàn tất đơn báo đã được ghi nhận thanh toán bằng phương thức đã chọn",
    inputs: { "Mã ticket Jira": "FADS-9202", "Project Jira": "FADS", "Loại ticket": "Incident",
              "Mã đơn hàng": "ORD-MOCK-0001", "PL do AMS kết luận": "ICT1" },
    expect: ["succeeded"],
  },
  {
    id: "wf_ams_inc_12_1", requester: "finance.lead",
    say: "giao dịch thu hộ đã có tiền nhưng chưa cập nhật trạng thái cuối",
    inputs: { "Mã ticket Jira": "FADS-9401", "Project Jira": "FADS", "Loại ticket": "Incident",
              "SĐT khách hàng": "090****123", "Mã giao dịch/đơn hàng": "ORD-MOCK-0101",
              "Ngày giao dịch": "2026-10-20", "Mã tệp ảnh trạng thái trên portal NCC": "9101",
              "Trạng thái trên portal NCC (đọc trên ảnh)": "pending", "PL do AMS kết luận": "PL1" },
    expect: ["succeeded"],
  },
  {
    id: "wf_ams_sr_12_1", requester: "finance.lead", approver: "finance.approver",
    say: "NCC chưa thấy được PO do chưa được phân quyền nhãn",
    inputs: { "Mã ticket Jira": "AMS-341", "Project Jira": "TADS", "Loại ticket": "Support Request",
              "Account NCC": "NCC-MAU-01", "Mã PO": "PO-MAU-0001", "SKU": "SKU-MOCK-1001" },
    expect: ["succeeded"],
  },
  {
    id: "wf_hr_14", requester: "hr.operator", approver: "hr.approver",
    say: "làm báo cáo nghỉ việc nhân sự Dược tháng này",
    inputs: { "Lấy ticket nghỉ việc cập nhật từ thời điểm (ISO 8601)": "2026-10-01T00:00:00+07:00" },
    expect: ["succeeded"],
  },
  {
    id: "wf_hr_12", requester: "hr.operator", approver: "hr.approver",
    say: "báo tăng giảm lao động BHXH tháng này",
    inputs: { "Kỳ biến động (YYYY-MM)": "2026-09" },
    expect: ["succeeded"],
  },
];

async function session(browser: Browser, user: string): Promise<Page> {
  const page = await (await browser.newContext()).newPage();
  await page.goto("/login");
  await page.getByLabel("Tài khoản", { exact: true }).fill(user);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await expect(page).not.toHaveURL(/\/login/, { timeout: 30_000 });
  return page;
}

async function runOf(page: Page, runId: string): Promise<{ status: string; error?: string }> {
  return (await apiCall<{ status: string; error?: string }>(page, `/runs/${runId}`)).body!;
}

async function waitStatus(page: Page, runId: string, done: (s: string) => boolean): Promise<string> {
  for (let i = 0; i < 90; i++) {
    const s = (await runOf(page, runId)).status;
    if (done(s)) return s;
    await page.waitForTimeout(3000);
  }
  return (await runOf(page, runId)).status;
}

for (const flow of FLOWS) {
  test(`hướng dẫn: ${flow.id}`, async ({ browser }) => {
    test.setTimeout(600_000);
    const notes: string[] = [];
    const page = await session(browser, flow.requester);
    // Cách 1 — bằng câu chat (Hỏi đáp quy định, trợ lý Tím)
    await page.goto("/kb-chat");
    await page.getByLabel("Câu hỏi của anh chị").fill(flow.say);
    await page.getByRole("button", { name: "Gửi" }).click();
    const open = page.getByRole("link", { name: /để nhập thông tin/ });
    const clarify = page.getByRole("group", { name: /Chọn việc/ });
    const confirm = page.getByRole("button", { name: /^Đồng ý: / });
    const reply = page.getByText(/em cần thêm|lượt chạy gần nhất|Xác nhận/).last();
    await expect(open.or(clarify).or(confirm).or(reply).first()).toBeVisible({ timeout: 120_000 });
    if (await clarify.isVisible()) {
      const options = clarify.getByRole("button");
      const titles = await options.allInnerTexts();
      notes.push(`chat: hỏi lại ${JSON.stringify(titles)}`);
      const wf = (await apiCall<{ name: string }>(page, `/workflows/${flow.id}.fptshop`)).body;
      const pick = titles.findIndex((t) => !!wf?.name && t.includes(wf.name.slice(0, 20)));
      expect(pick, `không có lựa chọn cho ${flow.id}: ${titles.join(" | ")}`).toBeGreaterThanOrEqual(0);
      await options.nth(pick).click();
      await expect(open.or(confirm).first()).toBeVisible({ timeout: 120_000 });
    }
    let runId = "";
    if (await confirm.isVisible()) {
      // the Portal parks a run whose inputs are all known (or optional) behind a confirm card
      notes.push("chat: thẻ xác nhận ngay, không có form");
      await confirm.click();
      const runLink = page.getByRole("link", { name: /lượt chạy/i }).last();
      await expect(runLink).toBeVisible({ timeout: 60_000 });
      runId = ((await runLink.getAttribute("href")) || "").split("/runs/")[1] || "";
    } else {
      if (await open.isVisible()) {
        notes.push("chat: link «Mở … để nhập thông tin» (không có form trong chat)");
        await open.click();
      } else {
        notes.push(`chat: KHÔNG có link/thẻ — trả lời: ${(await reply.innerText()).slice(0, 120)}; dùng Cách 2 (menu)`);
        await page.goto(`/workflows/${flow.id}.fptshop`);
      }
      await expect(page).toHaveURL(new RegExp(`/workflows/${flow.id}`));
      await page.getByRole("button", { name: "Chạy quy trình" }).click();
      for (const [label, value] of Object.entries(flow.inputs)) {
        await page.getByLabel(label, { exact: true }).fill(value);
      }
      await page.getByRole("button", { name: "Chạy", exact: true }).click();
      await expect(page).toHaveURL(/\/runs\/[^/]+$/, { timeout: 60_000 });
      runId = page.url().split("/runs/")[1];
    }
    expect(runId, `${flow.id}: không lấy được mã lượt chạy`).toBeTruthy();
    notes.push(`run=${runId}`);
    let status = await waitStatus(page, runId, (s) => s !== "running" && s !== "queued" && s !== "pending");
    if (flow.approver) {
      expect(status, `${flow.id} không dừng ở phiếu duyệt`).toBe("awaiting_approval");
      const approver = await session(browser, flow.approver);
      for (let round = 0; round < 4 && status === "awaiting_approval"; round++) {
        await approver.goto("/approvals");
        const pending = (await apiCall<{ approval_id: string; run_id: string; step_id: string;
          payload?: { title?: string } }[]>(approver, "/approvals?status=pending")).body!
          .filter((a) => a.run_id === runId);
        expect(pending.length, `${flow.approver} không thấy phiếu của ${runId}`).toBeGreaterThan(0);
        const a = pending[0];
        const title = (a.payload?.title || "").trim()
          || a.step_id.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
        await approver.getByRole("button", { name: `Mở phiếu duyệt: ${title}` }).first().click();
        await approver.getByLabel("Nhóm lý do").selectOption({ index: 1 });
        await approver.getByLabel("Ghi chú lý do").fill("E2E-4 kiểm theo hướng dẫn đội");
        await approver.getByRole("button", { name: "Đồng ý duyệt" }).click();
        await expect(approver.getByRole("dialog")).toBeHidden({ timeout: 30_000 });
        notes.push(`duyệt ${a.step_id}`);
        // the decision lands through Temporal: wait until this approval is gone
        for (let i = 0; i < 60; i++) {
          const left = (await apiCall<{ approval_id: string; run_id: string }[]>(
            approver, "/approvals?status=pending")).body!.filter((x) => x.approval_id === a.approval_id);
          status = (await runOf(page, runId)).status;
          if (!left.length && status !== "running") break;
          await page.waitForTimeout(3000);
        }
        status = await waitStatus(page, runId, (s) => s !== "running" && s !== "queued");
      }
    }
    const final = await runOf(page, runId);
    console.log(`[guide] ${flow.id} status=${final.status} ${final.error ? `error=${final.error.slice(0, 200)}` : ""} :: ${notes.join(" · ")}`);
    expect(flow.expect).toContain(final.status);
  });
}
