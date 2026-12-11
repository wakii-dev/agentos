/**
 * Helper của lane `kb-lifecycle` (spec kb-doc-faq-lifecycle **T-10**, UC1–UC13).
 *
 * Lane chạy trên kind QUA INGRESS với vai thật của realm `agentos` (nhóm
 * `kb/<phòng-ban>/<cấp>` do `infra/keycloak/provision-kb-groups.py` cấp — ADR-0097):
 * `hr.operator` = Cấp 1 phòng `hr`, `hr.lead` = Cấp 2 phòng `hr`, `finance.lead` = Cấp 2
 * phòng `finance-accounting`, `admin.platform` = quản trị chỉ xem (tenant khác).
 *
 * Ở đây chỉ có thứ lane khác KHÔNG có: văn bản tổng hợp theo mốc `KBLC…`, mở một dòng
 * của danh sách Văn bản / màn chi tiết văn bản / nhóm FAQ của một văn bản (v2 R-49, R-50 —
 * cây Văn bản → FAQ cũ đã bỏ), đọc trạng thái qua API (poll, KHÔNG thay assertion trên UI)
 * và chạy tay job ngày `KbLifecycleDailyWorkflow` qua Temporal của cụm kind.
 */
import { execFileSync } from "node:child_process";
import { expect, type Browser, type Page } from "@playwright/test";
import { api, businessDay, fillUploadRequired, INGEST_TIMEOUT, openTab, pickUploadScope } from "./kb";
import { dialMode, kubeContext } from "./target";

export const LC_PREFIX = "KBLC";

export function lcMarker(): string {
  return `${LC_PREFIX}${Date.now().toString(36).toUpperCase()}`;
}

export { businessDay } from "./kb";

export type UploadFile = { name: string; mimeType: string; buffer: Buffer };

/**
 * Văn bản Q&A đã soát ⇒ `faq_gen.qa_row_proposal` sinh FAQ TẤT ĐỊNH (không LLM) — để
 * "upload → có FAQ" không phập phù theo model. `amount` là con số duy nhất của văn bản.
 */
export function lcDoc(title: string, amount: number): {
  file: UploadFile; question: string; answer: string;
} {
  const question = `Phu cap theo quy dinh ${title} la bao nhieu?`;
  const answer = `Nhan vien theo quy dinh ${title} duoc phu cap ${amount} dong moi ca.`;
  const body = [
    `# Quy dinh ${title}`, "", `### Phu cap ${title}`, "",
    `- Câu hỏi: ${question}`, `- Trả lời: ${answer}`, "",
  ].join("\n");
  return {
    file: { name: `${title.toLowerCase()}.md`, mimeType: "text/markdown",
            buffer: Buffer.from(body, "utf-8") },
    question, answer,
  };
}

export interface LcDoc {
  id: number; title: string; status: string; lifecycle_status: string | null;
  serving: boolean; row_version: number; display_code: string | null;
  allowed_actions?: string[]; replace_confirmed?: boolean | null;
}
export interface LcFaq {
  id: number; status: string; review_state: string | null; row_version: number;
  origin_kind: string | null; allowed_actions?: string[]; revision?: number;
  answer: string; question: string; removal_code?: string | null;
  cancel_reason_code?: string | null; gate_override?: Record<string, unknown> | null;
}

/** Dòng văn bản theo ĐÚNG tiêu đề (mốc nằm trong tiêu đề). */
export async function docByTitle(page: Page, title: string): Promise<LcDoc | null> {
  const r = await api<{ documents?: LcDoc[] }>(
    page, "get", `/kb/documents?q=${encodeURIComponent(title)}&limit=20`);
  return (r.json?.documents ?? []).find((d) => d.title === title) ?? null;
}

export async function getDoc(page: Page, id: number): Promise<LcDoc> {
  const r = await api<LcDoc>(page, "get", `/kb/documents/${id}`);
  expect(r.status, `GET /kb/documents/${id}`).toBe(200);
  return r.json;
}

export async function faqsOf(page: Page, documentId: number): Promise<LcFaq[]> {
  const r = await api<{ faq?: LcFaq[] }>(page, "get", `/kb/faq?document_id=${documentId}&limit=50`);
  expect(r.status, `GET /kb/faq?document_id=${documentId}`).toBe(200);
  return r.json?.faq ?? [];
}

/**
 * Một FAQ: chi tiết (`GET /kb/faq/{id}` — revision, cờ vượt cổng, mã gỡ/huỷ) + trạng thái
 * duyệt (`review_state`, `allowed_actions`), thứ hợp đồng chỉ đặt trên hàng của danh sách
 * (`KbFaqListItem`), nên đọc từ danh sách FAQ của văn bản nguồn.
 */
export async function getFaq(page: Page, id: number): Promise<LcFaq> {
  const r = await api<LcFaq & { source_document_id: number }>(page, "get", `/kb/faq/${id}`);
  expect(r.status, `GET /kb/faq/${id}`).toBe(200);
  const item = (await faqsOf(page, r.json.source_document_id)).find((f) => f.id === id);
  return { ...r.json, review_state: item?.review_state ?? null,
           allowed_actions: item?.allowed_actions ?? [] };
}

/** Chờ tới khi văn bản thoả `ok` (bất đồng bộ: ingest, sinh FAQ, job). */
export async function waitDoc(page: Page, id: number, ok: (d: LcDoc) => boolean, what: string,
  timeout = 60_000): Promise<LcDoc> {
  let last: LcDoc | null = null;
  await expect(async () => {
    last = await getDoc(page, id);
    expect(ok(last), `${what} — đang là ${JSON.stringify(last && {
      status: last.status, lifecycle: last.lifecycle_status, serving: last.serving })}`).toBe(true);
  }).toPass({ timeout, intervals: [2_000] });
  return last as unknown as LcDoc;
}

/** Chờ FAQ của văn bản xuất hiện (cổng sinh FAQ chạy SAU ingest). */
export async function waitFaqs(page: Page, documentId: number, ok: (f: LcFaq[]) => boolean,
  what: string, timeout = INGEST_TIMEOUT): Promise<LcFaq[]> {
  let rows: LcFaq[] = [];
  await expect(async () => {
    rows = await faqsOf(page, documentId);
    expect(ok(rows), `${what} — FAQ: ${JSON.stringify(rows.map((f) => [f.id, f.status, f.review_state]))}`)
      .toBe(true);
  }).toPass({ timeout, intervals: [3_000] });
  return rows;
}

export interface UploadInput {
  file: UploadFile; title: string; docCode: string; categorySlug: string;
  /** Hiệu lực từ — BẮT BUỘC trên biểu mẫu v2 (R-28); thiếu ⇒ hôm nay. */
  from?: string; to?: string; replaces?: string;
}

/**
 * "Thêm văn bản" trên tab Văn bản — đúng biểu mẫu người dùng thấy. Danh mục chọn theo
 * `slug` (id đọc từ `GET /kb/categories`, không hardcode). Trả id văn bản.
 */
/** `findRow=false`: không chờ dòng văn bản (bản scan có thể lỗi xử lý mà không tạo dòng). */
export async function uploadDoc(page: Page, input: UploadInput, waitReady = true,
  findRow = true): Promise<number> {
  await openTab(page, "Văn bản");
  await page.getByRole("button", { name: "Thêm văn bản" }).click();
  await page.getByLabel("Tệp văn bản").setInputFiles(input.file);
  await page.getByLabel("Tiêu đề").fill(input.title);
  await page.getByLabel("Mã văn bản").fill(input.docCode);
  await fillUploadRequired(page, input.categorySlug, input.from ?? businessDay(0));
  if (input.to) await page.locator("#kb-eff-to").fill(input.to);
  if (input.replaces) {
    // combobox, không getByLabel: mô tả của lựa chọn "Liên kết QMS" cũng nhắc "văn bản thay thế".
    await page.getByRole("combobox", { name: "Thay cho văn bản" }).fill(input.replaces);
    await page.getByRole("listbox", { name: "Văn bản có thể bị thay" })
      .getByRole("option").filter({ hasText: input.replaces }).first().click();
  }
  await pickUploadScope(page);
  await page.getByRole("button", { name: "Tải lên" }).click();
  if (waitReady) {
    await expect(page.getByText("Đã xử lý xong — văn bản sẵn dùng."))
      .toBeVisible({ timeout: INGEST_TIMEOUT });
  }
  if (!findRow) return 0;
  let id = 0;
  await expect(async () => {
    const d = await docByTitle(page, input.title);
    expect(d, `văn bản ${input.title} chưa có trong kho`).toBeTruthy();
    id = (d as LcDoc).id;
  }).toPass({ timeout: INGEST_TIMEOUT, intervals: [3_000] });
  return id;
}

/**
 * Dòng của MỘT văn bản trên danh sách phẳng tab Văn bản (v2 R-49): lọc theo tiêu đề, trả
 * locator `doc-row-<id>` (cột Trạng thái = `doc-status-<id>`; nút Chi tiết / Đọc nội dung
 * để duyệt OCR / Xác nhận thay thế).
 */
export async function openDocRow(page: Page, title: string, id: number) {
  await openTab(page, "Văn bản");
  // Ô tìm có debounce: chờ ĐÚNG lượt tải danh sách đã lọc, nếu không danh sách sẽ tải lại
  // (và dựng lại các hàng) ngay sau thao tác đầu tiên của test — mất thông báo đang hiện.
  const filtered = page.waitForResponse((r) => r.url().includes("/kb/documents?")
    && r.url().includes(`q=${encodeURIComponent(title)}`));
  await page.getByLabel("Tìm văn bản").fill(title);
  await filtered;
  const row = page.getByTestId(`doc-row-${id}`);
  await expect(row).toBeVisible({ timeout: 30_000 });
  return row;
}

/**
 * Màn chi tiết một văn bản (`?tab=documents&doc=<id>&doc_view=<view>`, v2 R-49 / R-30) —
 * nơi có Sửa ngày hiệu lực / Tải lại tệp / Gỡ văn bản / Thêm FAQ vào văn bản; duyệt / từ chối
 * OCR CHỈ ở `view="content"` (Nội dung đã trích). Trả vùng thao tác `doc-lifecycle-actions-<id>`.
 */
export async function openDocDetail(page: Page, id: number, view: "info" | "source" | "content" = "info") {
  await page.goto(`/kb-admin?tab=documents&doc=${id}&doc_view=${view}`);
  await expect(page.locator(`#kb-doc-tab-${view}`)).toHaveAttribute("aria-selected", "true", { timeout: 30_000 });
  const actions = page.getByTestId(`doc-lifecycle-actions-${id}`);
  await expect(actions).toBeVisible({ timeout: 30_000 });
  return actions;
}

/**
 * Nhóm FAQ của MỘT văn bản trên tab FAQ (v2 R-50): lọc "Văn bản nguồn" theo tiêu đề, trạng thái
 * "Mọi trạng thái" (mặc định "Còn hoạt động" = Mở + Chờ duyệt — ẩn Đã duyệt / Huỷ / Đã gỡ) và tab
 * con "Tất cả" (mặc định là tab con theo cấp của người xem). Trả `faq-group-doc-<id>`.
 */
export async function openDocFaqs(page: Page, title: string, id: number) {
  await openTab(page, "FAQ");
  await expect(page.getByTestId("faq-filters")).toBeVisible({ timeout: 30_000 });
  await page.getByLabel("Văn bản nguồn").fill(title);
  await page.getByRole("listbox", { name: "Kết quả tìm văn bản" })
    .getByRole("option").filter({ hasText: title }).first().click();
  await page.getByTestId("faq-filters").getByLabel("Trạng thái", { exact: true }).selectOption("");
  await page.getByTestId("faq-sub-all").click();
  const group = page.getByTestId(`faq-group-doc-${id}`);
  await expect(group).toBeVisible({ timeout: 30_000 });
  return group;
}

/** Một hàng FAQ trên tab FAQ (`FaqListRow`). */
export function faqRow(page: Page, faqId: number) {
  return page.getByTestId(`faq-row-${faqId}`);
}

/** Một trang đăng nhập sẵn bằng `storageState` của vai (context riêng mỗi vai). Chỉ mở Portal
 *  (không mock site tự ký) ⇒ bỏ kiểm chứng chỉ chỉ khi dial `nginx` (spec e2e-public-dial). */
export async function pageAs(browser: Browser, storageState: string): Promise<Page> {
  const ctx = await browser.newContext({ storageState, ignoreHTTPSErrors: dialMode() === "nginx" });
  const page = await ctx.newPage();
  await page.goto("/");
  return page;
}


/**
 * Chạy tay MỘT lượt job ngày (D-8) trên Temporal của cụm dev EKS, với ngày nghiệp vụ `day`
 * (payload `{"day"}` của `kb_lifecycle_plan`) — đúng workflow mà Schedule
 * `kb-lifecycle-daily` khởi chạy, chờ tới khi xong và trả kết quả của workflow.
 * Chỉ trỏ vào context sandbox `eks-agentos-dev` (`kubeContext()`, không bao giờ cụm v2).
 */
export function runDailyJob(day: string): Record<string, unknown> {
  const out = execFileSync("kubectl", [
    "--context", kubeContext(), "exec", "-n", "agentos-infra", "deploy/temporal-admintools", "--",
    "temporal", "workflow", "execute", "--namespace", "default",
    "--type", "KbLifecycleDailyWorkflow", "--task-queue", "agentos-default",
    "--workflow-id", `kb-lifecycle-e2e-${day}-${Date.now()}`,
    "--input", JSON.stringify({ day }), "--output", "json",
  ], { encoding: "utf-8", timeout: 600_000 });
  const parsed = JSON.parse(out) as { result?: Record<string, unknown>; status?: string };
  expect(String(parsed.status ?? ""), `job ngày không COMPLETED: ${out.slice(0, 400)}`)
    .toMatch(/COMPLETED/i);
  return parsed.result ?? {};
}
