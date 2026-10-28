import { expect, type Locator, type Page } from "@playwright/test";
import { apiCall } from "./api";
import { KB_ADMIN_TAB_ID, KB_CONFIG_SECTION_ID, TIM_ROLE } from "./kbDom";

export {
  CITATION_OPEN_ORIGINAL, FAQ_EDIT_BUTTON, FAQ_OPEN_LABEL, FAQ_PENDING_LABEL, FAQ_SEARCH_LABEL,
  KB_ADMIN_TAB_ID, OUT_OF_SCOPE_LABEL, TIM_ROLE,
} from "./kbDom";

/**
 * Helper dùng chung cho lane KB E2E (spec kb-policy-chatbot T-9).
 *
 * Locator đều là ACCESSIBLE locator (role / label / aria-label) — không bám class
 * Tailwind, vì class đổi theo token còn vai trò thì không. Chữ tiếng Việt lấy
 * đúng từ `src/lib/kbLabels.ts` (persona Tím) để test gãy khi giọng BE/FE lệch
 * nhau, chứ không gãy vì format.
 */

/**
 * Mật khẩu của user mẫu trên realm local (`infra/keycloak/realm-export.json`) —
 * `demo`, giống mặc định của lane v1 (`services/ui/e2e/auth.setup.ts`). Cho ghi
 * đè bằng env để chạy trên realm khác mà không sửa code.
 */
const SEED_PASSWORD = process.env.E2E_PASS || "demo";

export const USERS = {
  /** kb.admin + kb.faq.edit (tenant fptshop). */
  lead: { username: "finance.lead", password: SEED_PASSWORD },
  /** CHỈ kb.read — dùng để chứng minh surface quản trị bị chặn. */
  auditor: { username: "finance.auditor", password: SEED_PASSWORD },
  /**
   * platform.admin (tenant long_chau) — tài khoản DUY NHẤT có `guard.admin`
   * (an toàn nội dung). Guard chạy TRƯỚC khi giải phạm vi/truy hồi, nên một câu
   * bị chặn của chính admin ghi `guard_event` trong tenant long_chau của họ ⇒
   * nhật ký tenant-scoped xem được ngay (không phụ thuộc tenant khác).
   */
  admin: { username: "admin.platform", password: SEED_PASSWORD },
} as const;

export const AUTH_STATE = {
  lead: "e2e/.auth/finance.lead.json",
  auditor: "e2e/.auth/finance.auditor.json",
  admin: "e2e/.auth/admin.platform.json",
} as const;

/** Phạm vi có sẵn trên cluster (kb_scope) — chỉ dùng bộ dữ liệu TỔNG HỢP. */
export const SCOPE = {
  ict: "FPTShop · ICT",
  dienMay: "FPTShop · Điện máy",
} as const;

/** Chữ của persona Tím — PHẢI trùng `src/lib/kbLabels.ts`. */
export const TIM_TEXT = {
  greeting: "Hiii, Tím đây 💜",
  suggestionsTitle: "Thử hỏi Tím mấy câu này nhé:",
  understoodAs: "Tím hiểu câu hỏi là:",
  contactPrefix: "Đầu mối giúp anh chị:",
} as const;

/**
 * Chữ của các câu TỪ CHỐI không-phải-guard — PHẢI trùng BE copy
 * (`services/runtime/ai/kb_persona_copy.py`, re-export qua `kb_persona`).
 *
 * Hai hằng số KHÁC NHAU, đừng lẫn (TD-0337 đỏ vì lẫn đúng chỗ này):
 *
 * - `outOfScope` = `OUT_OF_SCOPE_REPLY`, tier `T0_out_of_scope`: router chấm câu
 *   hỏi là kiến thức ngoài kho (ví dụ "thủ đô nước Pháp" — đúng là một exemplar
 *   `out_of_scope` trong `knowledge/intent_seed.py`), nên KHÔNG truy hồi gì cả.
 * - `noEvidence` = `REFUSAL_NO_EVIDENCE`, tier `T_gate`: có truy hồi nhưng không
 *   đoạn nào có hậu thuẫn từ khoá ⇒ cổng căn cứ dừng lượt.
 *
 * Mỗi mảnh dưới đây là một chuỗi con ĐẶC TRƯNG của đúng một hằng số (không phải
 * regex bắt mọi thứ), nên test vẫn đỏ nếu BE đổi tier hoặc đổi nghĩa câu từ chối.
 */
export const REFUSAL_TEXT = {
  outOfScope: "nằm ngoài kho văn bản nội bộ",
  noEvidence: "chưa thấy chỗ nào nói rõ việc này",
  /** Hành vi chung của mọi câu từ chối: nói rõ là KHÔNG trả lời. */
  refusesToAnswer: "Tím không trả lời",
} as const;

/**
 * Chữ của lớp guard "An toàn nội dung" (spec llm-guardrails) — PHẢI trùng BE copy
 * (`services/runtime/ai/kb_persona_guard.py` · `GUARD_REFUSALS`) + nhãn FE
 * (`src/lib/guardApi.ts` · `CATEGORY_LABELS`, `src/lib/nav.ts`).
 *
 * Câu từ chối được chọn TẤT ĐỊNH theo `turn_id` ở BE (sha256), nên test KHÔNG đoán
 * đúng một biến thể cụ thể — nó khớp BẤT KỲ biến thể nào trong nhóm bằng một regex
 * gồm ≥1 mảnh đặc trưng của mỗi biến thể (4 biến thể/nhóm, R-9).
 */
export const GUARD_TEXT = {
  navLabel: "An toàn nội dung",
  categorySexual: "Tình dục / 18+",
  categoryPolitics: "Chính trị / chủ quyền",
  // GUARD_REFUSALS["sexual"] — 4 biến thể.
  sexualRefusal: /em còn bé lắm|em đỏ mặt rồi|trêu em hoài|xin phép lảng chuyện này/,
  // GUARD_REFUSALS["politics"] (bao gồm chủ quyền) — 4 biến thể.
  politicsRefusal: /quốc gia đại sự|chuyện lớn ngoài kia|vượt tầm bé Tím|thời sự cho người lớn/,
} as const;

/** Một lượt hỏi = LLM thật (T1 FAQ hoặc T2 cascade) nên phải nới rộng. */
export const ANSWER_TIMEOUT = 180_000;
/**
 * Upload → ingest (Temporal) → sinh FAQ qua cổng xuất bản.
 *
 * TD-0337(b): 180_000 là QUÁ NGẮN và đỏ do ĐỘ TRỄ MODEL, không do lỗi pipeline.
 * Đo `min(kb_faq.created_at) - kb_document.created_at` trên 12 lần ingest E2E
 * trong lịch sử (2026-10-11 → 10-13): phân bố LƯỠNG CỰC — 1–28s khi model nóng,
 * nhưng **258s / 284s / 305s** trên các lần máy local đang swap (2 model ~40 GB).
 * Cả 12 văn bản đều xuất bản đúng 1 FAQ, tức cổng CHẠY ĐÚNG, chỉ là chậm; mốc
 * 180s rơi vào đúng khe giữa hai cực nên flaky theo tải máy.
 *
 * 420s = worst case đo được (305s) + đệm. Đây là ngân sách CHỜ cho hạ tầng chậm,
 * KHÔNG phải nới ngưỡng chất lượng: không assertion nào bị gỡ hay nới.
 */
export const INGEST_TIMEOUT = 420_000;

/**
 * Chuỗi mốc duy nhất cho mỗi lần chạy. Nhờ nó, assertion chỉ bám vào văn bản
 * TỔNG HỢP do chính test tạo — không bao giờ bám vào văn bản HR thật đang có
 * trong kho (yêu cầu: không để nội dung HR thật rơi vào repo).
 */
export function uniqueMarker(): string {
  return `E2EKB${Date.now().toString(36).toUpperCase()}`;
}

/**
 * Văn bản tổng hợp để upload — nội dung tự sinh, không lấy từ `tmp/hr` hay `data/`.
 *
 * Dạng "bảng Q&A đã soát" (`- Câu hỏi:` / `- Trả lời:`) là CÓ CHỦ ĐÍCH:
 * `knowledge/faq_gen.qa_row_proposal` nhận dạng shape này và sinh FAQ **không
 * qua LLM**, nên lượt kiểm "upload → có FAQ" là tất định. Nếu để LLM tự rút FAQ
 * thì số đề xuất mỗi lần một khác (đã thấy doc 120 trả về 0 đề xuất) — test sẽ
 * phập phù vì mô hình, đúng kiểu "trông cậy LLM hoàn hảo" mà harness cấm.
 */
export function syntheticDoc(marker: string): {
  file: { name: string; mimeType: string; buffer: Buffer };
  question: string;
  answer: string;
} {
  const question = `Phu cap ca dem theo quy dinh ${marker} la bao nhieu?`;
  const answer = `Nhan vien lam ca dem theo quy dinh ${marker} duoc phu cap 77000 dong moi ca.`;
  const body = [
    `# Quy dinh thu nghiem ${marker}`,
    "",
    `### Phu cap ca dem ${marker}`,
    "",
    `- Câu hỏi: ${question}`,
    `- Trả lời: ${answer}`,
    "",
  ].join("\n");
  return {
    file: {
      name: `e2e-${marker.toLowerCase()}.md`,
      mimeType: "text/markdown",
      buffer: Buffer.from(body, "utf-8"),
    },
    question,
    answer,
  };
}

// ── Màn Hỏi đáp ──────────────────────────────────────────────────────────────

/** Khung chứa transcript (`KbChatPage` đặt aria-label này). */
export function transcript(page: Page): Locator {
  return page.locator('[aria-label="Nội dung hội thoại"]');
}

/**
 * Các bóng chat CỦA TÍM. Lọc theo nhãn vai trò (`TIM.role`, mirror `kbDom.TIM_ROLE`)
 * vì lời chào cũng có avatar Tím — nhãn vai trò chỉ xuất hiện trên bóng trả lời.
 * MỌI spec KB dùng hàm này (không tự dựng bộ lọc riêng — lane wave-2 từng bám nhãn
 * v2 "trợ lý tra quy định" và treo 4 phút mỗi test).
 */
export function timBubbles(page: Page): Locator {
  return transcript(page).locator("> div").filter({ hasText: TIM_ROLE });
}

export function lastTimBubble(page: Page): Locator {
  return timBubbles(page).last();
}

/** Ô soạn (form bọc textarea) — tách khỏi nút "Gửi" của ô đánh giá 👎. */
export function composer(page: Page): Locator {
  return page.locator("form").filter({ has: page.getByLabel("Câu hỏi của anh chị") });
}

/**
 * Ô chọn phạm vi của composer. `exact` là BẮT BUỘC: nhóm nút hỏi lại phạm vi có
 * aria-label "Chọn phạm vi áp dụng", mà `getByLabel` mặc định khớp chuỗi con ⇒
 * không exact thì locator sẽ nhập nhằng khi bóng `needs_scope` đang hiện.
 */
export function scopePicker(page: Page): Locator {
  return page.getByLabel("Phạm vi áp dụng", { exact: true });
}

/**
 * Chọn phạm vi ở ô soạn (R-17) — hệ thống không bao giờ tự đoán.
 * Nhãn option có thể kèm hậu tố " (bộ phận của bạn)" khi là phạm vi của chính
 * tài khoản, nên tra theo value của option khớp chuỗi con thay vì khớp nhãn đủ.
 */
export async function pickScope(page: Page, label: string): Promise<void> {
  const select = scopePicker(page);
  const option = select.locator("option").filter({ hasText: label }).first();
  const value = await option.getAttribute("value");
  expect(value, `không thấy option phạm vi "${label}"`).toBeTruthy();
  await select.selectOption(value as string);
}

export async function askTim(page: Page, question: string): Promise<void> {
  const box = page.getByLabel("Câu hỏi của anh chị");
  await box.fill(question);
  await composer(page).getByRole("button", { name: "Gửi" }).click();
}

/** Nút 👍 — `exact` vì "Hữu ích" là chuỗi con của "Chưa hữu ích" (nút 👎). */
export function thumbsUp(bubble: Locator): Locator {
  return bubble.getByRole("button", { name: "Hữu ích", exact: true });
}

/**
 * Lượt trả lời đã KẾT THÚC khi nút đánh giá hiện ra: `ChatBubble` chỉ render
 * `FeedbackButtons` khi có `message_id` và không còn streaming — nên đây là tín
 * hiệu "đã xong" chắc chắn hơn là chờ mất con trỏ nhấp nháy.
 */
export async function waitForTurn(page: Page): Promise<Locator> {
  const bubble = lastTimBubble(page);
  await expect(thumbsUp(bubble)).toBeVisible({ timeout: ANSWER_TIMEOUT });
  return bubble;
}

/** Hỏi một câu rồi chờ lượt kết thúc, trả về bóng trả lời cuối. */
export async function askAndWait(page: Page, question: string): Promise<Locator> {
  await askTim(page, question);
  return waitForTurn(page);
}

/** Mở hội thoại MỚI (bỏ ghim phạm vi — `useKbChat` reset theo conversationId). */
export async function newConversation(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Câu hỏi mới" }).click();
  await expect(page).toHaveURL(/\/kb-chat$/);
  await expect(page.getByText(TIM_TEXT.greeting)).toBeVisible();
}

// ── Màn Quản trị kho văn bản ─────────────────────────────────────────────────

/**
 * Bấm một tab của màn Quản trị theo NHÃN hiển thị, qua id ổn định `#kb-tab-<id>`
 * (`kbDom.KB_ADMIN_TAB_ID`). KHÔNG theo accessible-name: R-27 gộp badge "N việc cần
 * xử lý" vào tên tab, nên khớp tên chính xác sẽ hụt đúng lúc tenant có việc tồn.
 *
 * v2 R-48: nhãn một sub-tab của "Cấu hình" (`kbDom.KB_CONFIG_SECTION_ID`, vd "Danh mục",
 * "Chuỗi duyệt", "⏻ Kill switch") ⇒ mở tab Cấu hình rồi bấm `#kb-config-tab-<id>`.
 */
export async function openAdminTab(page: Page, label: string): Promise<void> {
  const section = KB_CONFIG_SECTION_ID[label];
  const id = section ? KB_ADMIN_TAB_ID["Cấu hình"] : KB_ADMIN_TAB_ID[label];
  if (!id) throw new Error(`openAdminTab: nhãn tab chưa map sang id: ${label}`);
  await page.locator(`#kb-tab-${id}`).click();
  if (section) await page.locator(`#kb-config-tab-${section}`).click();
}

/**
 * Chờ cổng xuất bản ghi xong FAQ của văn bản vừa nạp.
 *
 * Vì sao chờ ở tầng API chứ không chờ trên DOM: `FaqTab` nạp danh sách bằng
 * react-query theo queryKey `[kb, faq, list, status, search]`. Khi mở tab lúc
 * cổng CHƯA chạy xong, query trả rỗng và KHÔNG có gì kích hoạt refetch ⇒ chờ
 * trên DOM sẽ treo tới hết timeout. Đây chỉ là chờ cho hạ tầng kịp (ingest →
 * cổng, đo thực tế ~15s); mọi assertion về hành vi vẫn thực hiện trên UI.
 */
export async function waitForFaqPublished(page: Page, marker: string): Promise<void> {
  // Qua CHÍNH phiên cookie + CSRF của app (BFF) — T-36 đã bỏ token khỏi localStorage.
  await expect(async () => {
    const res = await apiCall<{ faq?: unknown[] }>(page, `/kb/faq?q=${encodeURIComponent(marker)}`);
    expect(res.status, `GET /kb/faq trả ${res.status}`).toBe(200);
    expect(res.body?.faq ?? [], "cổng chưa xuất bản FAQ nào cho văn bản này").not.toHaveLength(0);
  }).toPass({ timeout: INGEST_TIMEOUT, intervals: [2_000] });
}

// ── KB admin lanes ported from v2 (spec kb-v2-port T-17) ─────────────────────
//
// `kb-admin-wave-4.spec.ts` và `kb-quality-wave-2.spec.ts` chạy QUA INGRESS KIND
// (`https://agentos.test:8443`) như lane `kb`. Vai có sẵn trong `auth.setup.ts`
// (finance.lead / auditor / admin.platform) dùng `storageState`; 3 vai HR của chuỗi
// duyệt không có setup riêng nên spec tự đăng nhập bằng `loginAs` trong `beforeEach`.
// API trong test đi qua `helpers/api.ts::apiCall` (cookie BFF + CSRF, ADR-0068) —
// không đọc bearer từ `localStorage` như v2 (v3 không còn token ở đó).

/** Vai của lane quản trị: cùng seed Keycloak với lane `kb` (mật khẩu `demo`). */
export const W4_USERS = {
  /** kb.admin + kb.faq.edit (tenant fptshop). E2E_LEAD_USER: tài khoản khác (vd CI). */
  lead: { username: process.env.E2E_LEAD_USER || USERS.lead.username, password: SEED_PASSWORD },
  /** CHỈ kb.read — chứng minh surface quản trị bị chặn. */
  auditor: USERS.auditor,
} as const;

/**
 * 3 vai HR của chuỗi duyệt (`kb_approval_stage.role`, AD-S0-1: nằm trong `kb.admin` /
 * `kb.faq.edit`): HR soát & gửi duyệt · Trưởng phòng duyệt từng câu · GĐ/PGĐ phát hành
 * theo văn bản. Tenant `fptshop`. Lane yêu cầu 3 user này tồn tại trên realm `agentos`.
 */
export const HR_USERS = {
  operator: { username: "hr.operator", password: SEED_PASSWORD },
  lead: { username: "hr.lead", password: SEED_PASSWORD },
  approver: { username: "hr.approver", password: SEED_PASSWORD },
} as const;

/**
 * Đăng nhập THẬT qua `/login` (form của BFF, cookie `HttpOnly`) — cùng locator `exact`
 * với `auth.setup.ts`. Dùng khi vai không có `storageState` sẵn (vai HR).
 */
export async function loginAs(
  page: Page,
  user: { username: string; password: string },
): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("Tài khoản", { exact: true }).fill(user.username);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(user.password);
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await expect(page, "đăng nhập không rời được /login — kiểm seed user + mật khẩu demo")
    .not.toHaveURL(/\/login/, { timeout: 30_000 });
  await expect(page.getByRole("navigation", { name: "Điều hướng chính" })).toBeVisible();
}

/**
 * Gọi core bằng CHÍNH phiên cookie của trang (qua `/bff/api`). Dùng cho poll bất đồng
 * bộ + setup/cleanup, KHÔNG thay assertion trên UI. Trang phải đang ở origin của app.
 */
export async function api<T = unknown>(
  page: Page,
  method: "get" | "post" | "patch",
  path: string,
  body?: unknown,
): Promise<{ status: number; json: T }> {
  if (!page.url().startsWith("http")) await page.goto("/");
  const r = await apiCall<T>(page, path, { method: method.toUpperCase(), body });
  return { status: r.status, json: r.body as T };
}

/** Mở trang Quản trị kho văn bản (khuôn `KbAdmin.tsx`). */
export async function openKbAdmin(page: Page): Promise<void> {
  await page.goto("/kb-admin");
  await expect(page.getByRole("heading", { name: "Quản trị kho văn bản" }))
    .toBeVisible({ timeout: 30_000 });
}

/** Mở một tab của màn Quản trị kho văn bản theo nhãn (`KbAdmin.tsx` TABS). */
export async function openTab(page: Page, label: string): Promise<void> {
  await openKbAdmin(page);
  await openAdminTab(page, label);
}

/** Chờ cổng xuất bản sinh FAQ cho văn bản vừa nạp, trả về id FAQ đầu tiên. */
export async function waitForGeneratedFaq(page: Page, marker: string): Promise<number> {
  let faqId = 0;
  await expect(async () => {
    const r = await api<{ faq?: { id: number }[] }>(
      page, "get", `/kb/faq?q=${encodeURIComponent(marker)}&limit=10`,
    );
    const hit = (r.json?.faq ?? [])[0];
    expect(hit, "cổng chưa sinh FAQ nào cho văn bản này").toBeTruthy();
    faqId = hit.id;
  }).toPass({ timeout: INGEST_TIMEOUT, intervals: [3_000] });
  expect(faqId).toBeGreaterThan(0);
  return faqId;
}

/** Mốc duy nhất mỗi lần chạy của lane đợt 2 — mọi assertion chỉ bám dữ liệu do test tạo. */
export function marker(): string {
  return `W2E2E${Date.now().toString(36).toUpperCase()}`;
}

/** Mẫu toạ độ ô bảng tính — mirror `ai/kb_cell_coords.py::CELL_COORD_RE` + `lib/kbCellCoords.ts`. */
export const COORD_RE = /(?:dòng|cột|sheet)\s*\d+/i;

type UploadFile = { name: string; mimeType: string; buffer: Buffer };

/**
 * Văn bản "rỗng ruột" (R-8): dẫn chiếu phụ lục nhưng KHÔNG có nội dung ⇒ ingest GIỮ ở
 * `incomplete` kèm lý do. CÓ DẤU là bắt buộc (`doc_quality.DELEGATION_SUBJECTS`).
 */
export function hollowDoc(m: string): UploadFile {
  const body = [
    `# Quyết định thử nghiệm ${m}`, "",
    "Điều 1. Chi tiết mức chi trả thực hiện theo Phụ lục 01 kèm theo Quyết định này.", "",
    "Điều 2. Biểu mẫu đăng ký theo Biểu mẫu 02 đính kèm.", "",
    "Điều 3. Hồ sơ thanh toán theo phụ lục đính kèm.", "",
  ].join("\n");
  return { name: `w2-hollow-${m.toLowerCase()}.md`, mimeType: "text/markdown",
           buffer: Buffer.from(body, "utf-8") };
}

/** Văn bản Q&A đã soát ⇒ `faq_gen.qa_row_proposal` sinh FAQ TẤT ĐỊNH (không LLM). */
export function qaDoc(m: string): { file: UploadFile; question: string; answer: string } {
  const question = `Phu cap chuyen ca theo quy dinh ${m} la bao nhieu?`;
  const answer = `Nhan vien chuyen ca theo quy dinh ${m} duoc phu cap 123000 dong moi ca.`;
  const body = [
    `# Quy dinh chuyen ca ${m}`, "", `### Phu cap chuyen ca ${m}`, "",
    `- Câu hỏi: ${question}`, `- Trả lời: ${answer}`, "",
  ].join("\n");
  return {
    file: { name: `w2-qa-${m.toLowerCase()}.md`, mimeType: "text/markdown",
            buffer: Buffer.from(body, "utf-8") },
    question, answer,
  };
}

/**
 * Tệp từ điển (CSV, cột đúng hợp đồng `_kb_shorthand_import`): CỐ Ý một dòng lỗi (thiếu
 * nghĩa) và một dòng trùng để chứng minh báo lỗi theo dòng + idempotent.
 */
export function dictionaryCsv(m: string): UploadFile {
  const rows = [
    "Thuật ngữ,Nghĩa đầy đủ,Loại,Phạm vi,Ghi chú",
    `${m}TC,Trung tam tiem chung ${m},viết tắt,,E2E đợt 2`,
    `${m}LT,Luong thang ${m},viết tắt,,E2E đợt 2`,
    `${m}HD,,viết tắt,,dong nay thieu nghia — phai bao loi`,
    `${m}TC,Trung tam tiem chung ${m},viết tắt,,dong trung`,
  ];
  return { name: `w2-dict-${m.toLowerCase()}.csv`, mimeType: "text/csv",
           buffer: Buffer.from(`${rows.join("\n")}\n`, "utf-8") };
}

/** Chọn phạm vi ở ô soạn nếu màn có ô đó (adaptive theo tenant, không hardcode nhãn). */
export async function pickAnyScope(page: Page): Promise<string | null> {
  const select = page.getByLabel("Phạm vi áp dụng", { exact: true });
  if (!(await select.count())) return null;
  const opts = select.locator("option");
  const n = await opts.count();
  for (let i = 0; i < n; i += 1) {
    const value = await opts.nth(i).getAttribute("value");
    if (value) {
      await select.selectOption(value);
      return (await opts.nth(i).textContent())?.trim() ?? value;
    }
  }
  return null;
}

/** Ngày nghiệp vụ (Asia/Ho_Chi_Minh — múi giờ của job ngày) dạng `YYYY-MM-DD`, lệch `days`. */
export function businessDay(days = 0): string {
  const at = new Date(Date.now() + days * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Ho_Chi_Minh" }).format(at);
}

/** Danh mục nghiệp vụ seed theo phòng ban của vai e2e (hr.* ⇒ HR, finance.lead ⇒ Tài chính). */
export const KB_CATEGORY = { hr: "human-resources", finance: "finance-accounting" } as const;

/**
 * Trường BẮT BUỘC của biểu mẫu "Thêm văn bản" v2 (spec kb-doc-faq-lifecycle R-28 / R-25) ngoài
 * tệp / tiêu đề / mã / phạm vi: "Hiệu lực từ" (mặc định hôm nay) + "Danh mục nghiệp vụ" (chọn
 * theo `slug`, id đọc từ `GET /kb/categories` — không hardcode id).
 */
export async function fillUploadRequired(page: Page, categorySlug: string, from = businessDay(0)): Promise<void> {
  const id = await categoryIdBySlug(page, categorySlug);
  await page.locator("#kb-eff-from").fill(from);
  await page.locator("#kb-category").selectOption(String(id));
}

/** Id danh mục đang hoạt động theo `slug` (`GET /kb/categories`); thiếu ⇒ fail-loud. */
export async function categoryIdBySlug(page: Page, slug: string): Promise<number> {
  const cats = await api<{ categories?: { id: number; slug: string; status: string }[] }>(
    page, "get", "/kb/categories");
  const cat = (cats.json?.categories ?? []).find((c) => c.slug === slug && c.status === "active");
  expect(cat, `danh mục ${slug} không có trên cụm`).toBeTruthy();
  return (cat as { id: number }).id;
}

/** Biểu mẫu "Thêm văn bản" BẮT BUỘC ≥1 phạm vi — tick hộp đầu tiên của fieldset. */
export async function pickUploadScope(page: Page): Promise<string> {
  const box = page.locator("fieldset", { hasText: "Phạm vi áp dụng" })
    .locator('input[type="checkbox"]').first();
  await expect(box, "biểu mẫu không có phạm vi nào để chọn").toBeVisible({ timeout: 30_000 });
  await box.check();
  return (await box.evaluate((el) => el.parentElement?.textContent ?? "")).trim();
}

/** Toàn bộ chữ + mọi `title`/`aria-label` trong một vùng — bề mặt người thật thấy. */
export async function visibleTextAndTitles(scope: Locator): Promise<string> {
  return scope.evaluate((el) => {
    const titles = Array.from(el.querySelectorAll<HTMLElement>("[title]"))
      .map((n) => n.getAttribute("title") ?? "");
    const aria = Array.from(el.querySelectorAll<HTMLElement>("[aria-label]"))
      .map((n) => n.getAttribute("aria-label") ?? "");
    return [el.textContent ?? "", ...titles, ...aria].join("\n");
  });
}
