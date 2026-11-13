import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * R-1 (spec cowork-chat-sessions, O-1) — the Cowork window never scrolls.
 *
 * Only the message list scrolls, the composer stays pinned at the bottom, and
 * the list follows new content only while the reader is already at the bottom.
 *
 * Runs the shipped web bundle (`vite preview`, same as golden2) with the core
 * faked at the `/api` boundary by `page.route`: this is a layout property of the
 * webview, so it must hold — and be checked — without a cluster. The fake speaks
 * the real wire (dev login + the AI-SDK SSE frames `api.ts` parses), so the
 * cards go through the same `isChatCard` → `CardView` path as production.
 */

const ROWS = 200;
const TURNS = 30;

const sheetPreview = {
  card: "sheet_preview",
  attachment_id: "att_0123456789abcdef",
  filename: "List - Social post.xlsx",
  sheet: "Sheet1",
  sheets: ["Sheet1"],
  row_count: ROWS,
  columns: [
    { name: "Tên bài", kind: "text", filled: ROWS },
    { name: "Link", kind: "url", filled: ROWS },
    { name: "Lượt reaction", kind: "number", filled: ROWS },
    { name: "Ghi chú", kind: "empty", filled: 0 },
  ],
  link_column: "Link",
  sample_rows: Array.from({ length: ROWS }, (_, i) => [
    `Bài ${i + 1}`, `https://www.facebook.com/p/${i + 1}`, String(i * 7), "",
  ]),
};

const runResult = {
  card: "run_result",
  run_id: "run_5d0e7a21",
  numbers: { counts: { ok: ROWS, failed: 0 }, rules: [] },
  narrative: null,
  narrative_status: "none",
  artifacts: [{ artifact_id: 41, name: "ket-qua.xlsx" }],
  summary: { ok: ROWS, partial: 0, failed: 0, total: ROWS },
  diff: Array.from({ length: ROWS }, (_, i) => ({
    row_key: `r${i + 2}`, label: `Dòng ${i + 2}`, field: "Lượt reaction",
    old: i, new: i + 10, approx: false, note: "",
  })),
};

/** SSE body of one turn: an answer text, then the cards (if any). */
function sse(text: string, cards: readonly unknown[]): string {
  const frames: unknown[] = [{ type: "text-delta", delta: text }];
  for (const data of cards) frames.push({ type: "data-chat_card", data });
  return `${frames.map((f) => `data: ${JSON.stringify(f)}\n\n`).join("")}data: [DONE]\n\n`;
}

/** Which cards a question gets: tables early, in the middle and at the end. */
function cardsFor(question: string): unknown[] {
  if (question.includes("[sheet]")) return [sheetPreview];
  // One run per result turn: a task block groups by run (R-2), so the same run id
  // on three turns would rightly be ONE block.
  if (question.includes("[result]")) return [{ ...runResult, run_id: `run_5d0e7a${question.replace(/\D/g, "")}` }];
  return [];
}

async function fakeCore(page: Page): Promise<void> {
  await page.route("**/api/**", async (route: Route) => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace(/^\/api/, "");
    if (path === "/auth/login") {
      return route.fulfill({ json: { access_token: "e2e-layout-token" } });
    }
    if (path === "/chat") {
      const body = route.request().postDataJSON() as { message: { text?: string } };
      const question = body.message.text ?? "";
      // "[slow]" answers arrive late, so a test can scroll up while one is on its way.
      if (question.includes("[slow]")) await new Promise((resolve) => setTimeout(resolve, 1500));
      const answer = `Trả lời cho “${question}”. ${"Nội dung giải thích khá dài để lượt chat có chiều cao thật. ".repeat(4)}`;
      return route.fulfill({
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
        body: sse(answer, cardsFor(question)),
      });
    }
    // Inbox / write confirmations: nothing pending.
    return route.fulfill({ json: path.startsWith("/approvals") ? [] : { items: [] } });
  });
}

async function signIn(page: Page): Promise<void> {
  await page.goto("/");
  await page.getByTestId("login-username").fill("finance.lead");
  await page.getByTestId("login-password").fill("demo");
  await page.getByTestId("login-submit").click();
  await expect(page.getByTestId("composer")).toBeVisible();
}

async function ask(page: Page, text: string, expectedAnswers: number): Promise<void> {
  await page.getByTestId("chat-input").fill(text);
  await page.getByTestId("chat-send").click();
  await expect(page.getByTestId("assistant-text")).toHaveCount(expectedAnswers);
  await expect(page.getByTestId("chat-send")).toBeDisabled(); // empty input, turn finished
}

/** Turn i's question: a 200-row table every few turns, the last one near the end. */
function question(i: number): string {
  if (i === 1 || i === 14 || i === TURNS - 1) return `Xem file ${i} [sheet]`;
  if (i === 2 || i === 15 || i === TURNS) return `Kết quả lượt ${i} [result]`;
  return `Câu hỏi số ${i}`;
}

interface Measure {
  docScroll: number;
  docClient: number;
  inner: number;
  composerTop: number;
  composerBottom: number;
  feedScroll: number;
  feedClient: number;
}

async function measure(page: Page): Promise<Measure> {
  return page.evaluate(() => {
    const doc = document.scrollingElement as HTMLElement;
    const input = document.querySelector('[data-testid="chat-input"]') as HTMLElement;
    const feed = document.querySelector('[data-testid="feed"]') as HTMLElement;
    const box = input.getBoundingClientRect();
    return {
      docScroll: doc.scrollHeight,
      docClient: doc.clientHeight,
      inner: window.innerHeight,
      composerTop: box.top,
      composerBottom: box.bottom,
      feedScroll: feed.scrollHeight,
      feedClient: feed.clientHeight,
    };
  });
}

const VIEWPORTS = [
  { width: 1280, height: 800 },
  { width: 1920, height: 1080 },
] as const;

for (const viewport of VIEWPORTS) {
  test.describe(`layout ${viewport.width}×${viewport.height}`, () => {
    test.use({ viewport });

    test.beforeEach(async ({ page }) => {
      await fakeCore(page);
      await signIn(page);
    });

    test("30 lượt có bảng 200 dòng: cửa sổ không cuộn, ô nhập ở đáy", async ({ page }) => {
      for (let i = 1; i <= TURNS; i++) await ask(page, question(i), i);
      // Every table-bearing turn rendered (as a task block, R-2). The 200-row result
      // diff is NOT in the chat any more (R-3: summary only; the table lives in
      // "Lượt chạy"), so the tall content here is the file previews and the answers.
      await expect(page.getByTestId("card-sheet_preview")).toHaveCount(3);
      await expect(page.getByTestId("run-result-summary")).toHaveCount(3);
      await expect(page.locator('[data-testid="feed"] [data-testid="run-result-diff"]')).toHaveCount(0);

      const m = await measure(page);
      console.log(`[layout ${viewport.width}x${viewport.height}] ${JSON.stringify(m)}`);
      test.info().annotations.push({ type: "measure", description: JSON.stringify(m) });

      // The window itself never scrolls…
      expect(m.docScroll, "document.scrollingElement.scrollHeight").toBeLessThanOrEqual(m.inner + 1);
      // …the composer is fully on screen…
      expect(m.composerTop).toBeGreaterThanOrEqual(0);
      expect(m.composerBottom).toBeLessThanOrEqual(m.inner + 1);
      // …and the message list is what holds (and scrolls) the content.
      expect(m.feedScroll).toBeGreaterThan(m.feedClient);
      // Scrolling the page programmatically must not move anything either.
      await page.evaluate(() => window.scrollTo(0, 100_000));
      expect(await page.evaluate(() => window.scrollY)).toBe(0);
    });

    test("bám đáy có điều kiện: đang đọc phía trên ⇒ giữ chỗ + nút “Tin mới”", async ({ page }) => {
      for (let i = 1; i <= 8; i++) await ask(page, `Câu hỏi số ${i}`, i);
      const feed = page.getByTestId("feed");
      // At the bottom ⇒ follows new content; no "new messages" button.
      const atBottom = () => feed.evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight <= 2);
      await expect.poll(atBottom).toBe(true);
      await expect(page.getByTestId("feed-new-messages")).toBeHidden();

      // Reader scrolls up while an answer is on its way ⇒ the answer does NOT move the list.
      await page.getByTestId("chat-input").fill("[slow] Câu hỏi trả lời chậm");
      await page.getByTestId("chat-send").click();
      await expect(page.getByTestId("chat-user")).toHaveCount(9);
      await feed.evaluate((el) => { el.scrollTop = 0; });
      await expect(page.getByTestId("assistant-text")).toHaveCount(9);
      expect(await feed.evaluate((el) => el.scrollTop)).toBe(0);
      const jump = page.getByRole("button", { name: /Tin mới/ });
      await expect(jump).toBeVisible();

      // The button jumps to the bottom and goes away.
      await jump.click();
      await expect.poll(atBottom).toBe(true);
      await expect(page.getByTestId("feed-new-messages")).toBeHidden();
    });

    test("tự gửi tin khi đang đọc phía trên ⇒ về đáy để thấy lượt của mình", async ({ page }) => {
      for (let i = 1; i <= 8; i++) await ask(page, `Câu hỏi số ${i}`, i);
      const feed = page.getByTestId("feed");
      await feed.evaluate((el) => { el.scrollTop = 0; });
      await ask(page, "Tin của chính tôi", 9);
      await expect.poll(() => feed.evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight <= 2)).toBe(true);
      await expect(page.getByTestId("feed-new-messages")).toBeHidden();
    });
  });
}
