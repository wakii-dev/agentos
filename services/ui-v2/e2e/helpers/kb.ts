import { expect, type Locator, type Page } from "@playwright/test";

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
 * Các bóng chat CỦA TÍM. Lọc theo nhãn vai trò (`TIM.role`) vì lời chào cũng có
 * avatar Tím — nhãn "nhân viên số tra quy định" chỉ xuất hiện trên bóng trả lời.
 */
export function timBubbles(page: Page): Locator {
  return transcript(page).locator("> div").filter({ hasText: "nhân viên số tra quy định" });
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

export async function openAdminTab(page: Page, label: string): Promise<void> {
  await page.getByRole("tab", { name: label, exact: true }).click();
}

/** Bearer mà CHÍNH app đang dùng (`lib/authToken.ts`) — không mint token riêng. */
async function authBearer(page: Page): Promise<string> {
  const token = await page.evaluate(() => localStorage.getItem("agentos-v2.token"));
  expect(token, "chưa có token trong localStorage").toBeTruthy();
  return token as string;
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
  const headers = { Authorization: `Bearer ${await authBearer(page)}` };
  await expect(async () => {
    const res = await page.request.get(`/api/kb/faq?q=${encodeURIComponent(marker)}`, { headers });
    expect(res.ok(), `GET /kb/faq trả ${res.status()}`).toBeTruthy();
    const body = (await res.json()) as { faq?: unknown[] };
    expect(body.faq ?? [], "cổng chưa xuất bản FAQ nào cho văn bản này").not.toHaveLength(0);
  }).toPass({ timeout: INGEST_TIMEOUT, intervals: [2_000] });
}
