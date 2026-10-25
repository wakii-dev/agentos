import { expect, test, type Page, type Route } from "@playwright/test";

/**
 * R-5 – R-7 (spec cowork-chat-sessions, O-3) — stored conversations in Cowork.
 *
 * The shipped web bundle (`vite preview`) with the core faked at `/api` by
 * `page.route`, like layout.spec.ts. The fake keeps a small in-memory store and
 * speaks the contract shapes (`GET/PATCH /cowork/conversations…`, `/hide`,
 * `/cowork/my-work`, the AI-SDK SSE of `POST /chat`), so the UI goes through the
 * same transport → restore → task-block path as production. The real routes are
 * covered by the PG tests and the ingress E2E.
 */

interface Brief { conversation_id: string; title: string; updated_at: string; last_turn_at: string }
interface StoredTurn { turn_id: string; seq: number; role: "user" | "assistant" | "notice"; text: string; cards: unknown[]; answers_turn_id: string | null; created_at: string }

const DAY = 24 * 60 * 60 * 1000;
const iso = (msAgo: number) => new Date(Date.now() - msAgo).toISOString();

const sheetPreview = {
  card: "sheet_preview", attachment_id: "att_0123456789abcdef", filename: "List - Social post.xlsx",
  sheet: "Sheet1", sheets: ["Sheet1"], row_count: 5,
  columns: [{ name: "Link", kind: "url", filled: 5 }], link_column: "Link",
  sample_rows: [["https://www.tiktok.com/@a/video/1"]],
};
const runStatus = {
  card: "run_status", run_id: "run_5d0e7a21", workflow_id: "wf_social", phase: "running",
  step_index: 1, steps_total: 3, step_id: "read_pages", status_text: "Đang đọc các link…",
  degraded_reason: null, artifacts: [],
};

/** A long stored thread: 60 turns; the newest page (50) holds the task in its first turn. */
function longThread(): StoredTurn[] {
  const turns: StoredTurn[] = [];
  for (let seq = 1; seq <= 60; seq++) {
    const user = seq % 2 === 1;
    turns.push({
      turn_id: `ctu_${String(seq).padStart(16, "0")}`, seq, role: user ? "user" : "assistant",
      text: user ? `Câu hỏi cũ số ${seq}` : `Trả lời số ${seq}. ${"Nội dung đủ dài để có chiều cao. ".repeat(3)}`,
      cards: seq === 12 ? [sheetPreview, runStatus] : [], answers_turn_id: null, created_at: iso(3 * DAY),
    });
  }
  return turns;
}

interface Store {
  list: Brief[];
  threads: Record<string, StoredTurn[]>;
  calls: { method: string; path: string; query: string; body: unknown }[];
  /** When set, a thread read waits for it (an open still in flight). */
  hold?: Promise<void>;
}

function seed(): Store {
  return {
    list: [
      { conversation_id: "conv_00000000000a", title: "Cập nhật 5 link TikTok", updated_at: iso(60_000), last_turn_at: iso(60_000) },
      { conversation_id: "conv_00000000000b", title: "Nghỉ phép thứ 3", updated_at: iso(3 * DAY), last_turn_at: iso(3 * DAY) },
      { conversation_id: "conv_00000000000c", title: "Báo cáo tháng 8", updated_at: iso(40 * DAY), last_turn_at: iso(40 * DAY) },
    ],
    threads: { conv_00000000000a: longThread() },
    calls: [],
  };
}

const myWork = [
  { kind: "run", id: "run_a1b2c3d4", title: "Cập nhật chỉ số – links", status: "running", started_at: iso(60_000), finished_at: null, conversation_id: "conv_00000000000a" },
  { kind: "teach", id: "ts_1", title: "Dạy việc đối soát", status: "needs_me", started_at: iso(DAY), finished_at: null, conversation_id: null },
  { kind: "run", id: "run_f00dbeef", title: "Đối soát hoá đơn", status: "failed", started_at: iso(2 * DAY), finished_at: iso(2 * DAY), conversation_id: null },
];

function sse(text: string): string {
  return `data: ${JSON.stringify({ type: "text-delta", delta: text })}\n\ndata: [DONE]\n\n`;
}

async function fakeCore(page: Page, store: Store): Promise<void> {
  await page.route("**/api/**", async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/^\/api/, "");
    const method = request.method();
    const body = request.postData() ? (request.postDataJSON() as unknown) : null;
    store.calls.push({ method, path, query: url.search, body });
    if (path === "/auth/login") return route.fulfill({ json: { access_token: "e2e-sessions-token" } });
    if (path === "/chat") {
      const { conversation_id, message } = body as { conversation_id: string; message: { text?: string } };
      const now = new Date().toISOString();
      const known = store.list.find((c) => c.conversation_id === conversation_id);
      store.list = [
        { conversation_id, title: known?.title ?? (message.text ?? "").slice(0, 60), updated_at: now, last_turn_at: now },
        ...store.list.filter((c) => c.conversation_id !== conversation_id),
      ];
      return route.fulfill({ status: 200, headers: { "Content-Type": "text/event-stream" }, body: sse(`Đã nhận: ${message.text ?? ""}`) });
    }
    if (path === "/cowork/conversations" && method === "GET") {
      const q = (url.searchParams.get("q") ?? "").toLowerCase();
      const rows = store.list.filter((c) => !q || c.title.toLowerCase().includes(q));
      return route.fulfill({ json: { conversations: rows, next_cursor: null, has_more: false } });
    }
    const one = /^\/cowork\/conversations\/(conv_[0-9a-f]{12})(\/hide)?$/.exec(path);
    if (one) {
      const id = one[1]!;
      const brief = store.list.find((c) => c.conversation_id === id);
      if (!brief) return route.fulfill({ status: 404, json: { detail: { error: "CONVERSATION_NOT_FOUND" } } });
      if (one[2]) {
        store.list = store.list.filter((c) => c.conversation_id !== id);
        return route.fulfill({ json: { conversation_id: id, status: "hidden", changed: true } });
      }
      if (method === "PATCH") {
        brief.title = (body as { title: string }).title;
        return route.fulfill({ json: { conversation: { ...brief, title_source: "user" } } });
      }
      if (store.hold) await store.hold;
      const all = store.threads[id] ?? [];
      const before = Number(url.searchParams.get("before") ?? Infinity);
      const limit = Number(url.searchParams.get("limit") ?? 50);
      const older = all.filter((t) => t.seq < before);
      const page_ = older.slice(-limit);
      return route.fulfill({ json: {
        conversation: { ...brief, title_source: "auto", created_at: brief.updated_at },
        turns: page_, has_more: older.length > page_.length,
      } });
    }
    if (path === "/cowork/my-work") {
      const filter = url.searchParams.get("filter");
      return route.fulfill({ json: { items: myWork.filter((w) => !filter || w.status === filter), next_cursor: null, has_more: false } });
    }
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

test.describe("sidebar 1440×900", () => {
  test.use({ viewport: { width: 1440, height: 900 } });
  let store: Store;
  test.beforeEach(async ({ page }) => {
    store = seed();
    await fakeCore(page, store);
    await signIn(page);
  });

  test("danh sách theo nhóm thời gian, đổi tên, tìm, ẩn", async ({ page }) => {
    const sidebar = page.getByTestId("conversation-sidebar");
    await expect(sidebar).toHaveAttribute("data-open", "true");
    await expect(page.getByTestId("conversation-group-today")).toContainText("Hôm nay");
    await expect(page.getByTestId("conversation-group-week")).toContainText("7 ngày qua");
    await expect(page.getByTestId("conversation-group-older")).toContainText("Cũ hơn");
    await expect(page.getByTestId("conversation-item")).toHaveCount(3);

    // Rename (inline).
    const first = page.getByTestId("conversation-item").filter({ hasText: "Cập nhật 5 link TikTok" });
    await first.getByTestId("conversation-menu").click();
    await page.getByTestId("conversation-rename").click();
    await page.getByTestId("conversation-rename-input").fill("Việc TikTok tuần này");
    await page.getByTestId("conversation-rename-save").click();
    await expect(sidebar).toContainText("Việc TikTok tuần này");
    expect(store.calls.some((c) => c.method === "PATCH" && (c.body as { title?: string })?.title === "Việc TikTok tuần này")).toBe(true);

    // Search (server q, debounced).
    await page.getByTestId("conversation-search").fill("phép");
    await expect(page.getByTestId("conversation-item")).toHaveCount(1);
    await expect(sidebar).toContainText("Nghỉ phép thứ 3");
    expect(store.calls.some((c) => c.path === "/cowork/conversations" && c.query.includes("q="))).toBe(true);
    await page.getByTestId("conversation-search").fill("");
    await expect(page.getByTestId("conversation-item")).toHaveCount(3);

    // Hide (asks first, then gone).
    const leave = page.getByTestId("conversation-item").filter({ hasText: "Nghỉ phép thứ 3" });
    await leave.getByTestId("conversation-menu").click();
    await page.getByTestId("conversation-hide").click();
    await page.getByTestId("conversation-hide-yes").click();
    await expect(page.getByTestId("conversation-item")).toHaveCount(2);
    await expect(sidebar).not.toContainText("Nghỉ phép thứ 3");
    expect(store.calls.some((c) => c.method === "POST" && c.path.endsWith("/conv_00000000000b/hide"))).toBe(true);
  });

  test("mở lại hội thoại: chữ + khối việc, tải tin cũ giữ chỗ đọc, nhắn tiếp cùng hội thoại", async ({ page }) => {
    await page.getByTestId("conversation-open").filter({ hasText: "Cập nhật 5 link TikTok" }).click();
    await expect(page.getByTestId("chat-user").last()).toContainText("Câu hỏi cũ số 59");
    // Newest page = seq 11..60: the task (seq 12) is drawn as ONE block, in place.
    await expect(page.getByTestId("task-block")).toHaveCount(1);
    await expect(page.getByTestId("task-block").getByTestId("card-sheet_preview")).toHaveCount(1);
    await expect(page.getByTestId("conversation-open").filter({ hasText: "Cập nhật 5 link TikTok" })).toHaveAttribute("aria-current", "true");
    const feed = page.getByTestId("feed");
    await expect.poll(() => feed.evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight <= 2)).toBe(true);

    // Older page: `before` = the oldest seq shown; the reader stays on the same message.
    await feed.evaluate((el) => { el.scrollTop = 0; });
    const anchor = page.getByTestId("chat-user").filter({ hasText: "Câu hỏi cũ số 11" });
    const topBefore = await anchor.evaluate((el) => el.getBoundingClientRect().top);
    await page.getByTestId("feed-load-older").click();
    await expect(page.getByTestId("chat-user").first()).toContainText("Câu hỏi cũ số 1");
    await expect(page.getByTestId("feed-load-older")).toHaveCount(0);
    expect(store.calls.some((c) => c.path === "/cowork/conversations/conv_00000000000a" && c.query.includes("before=11"))).toBe(true);
    const topAfter = await anchor.evaluate((el) => el.getBoundingClientRect().top);
    expect(Math.abs(topAfter - topBefore)).toBeLessThan(60);
    await expect(page.getByTestId("feed-new-messages")).toBeHidden();

    // The next message continues THIS conversation; it stays on top of the list.
    await page.getByTestId("chat-input").fill("Làm tiếp giúp em");
    await page.getByTestId("chat-send").click();
    await expect(page.getByTestId("assistant-text").last()).toContainText("Đã nhận: Làm tiếp giúp em");
    const chat = store.calls.filter((c) => c.path === "/chat").at(-1);
    expect((chat?.body as { conversation_id?: string }).conversation_id).toBe("conv_00000000000a");
  });

  test("hội thoại mới xuất hiện đầu danh sách sau lượt đầu tiên", async ({ page }) => {
    await page.getByTestId("conversation-new").click();
    await page.getByTestId("chat-input").fill("Một việc hoàn toàn mới");
    await page.getByTestId("chat-send").click();
    await expect(page.getByTestId("assistant-text")).toHaveCount(1);
    await expect(page.getByTestId("conversation-item")).toHaveCount(4);
    await expect(page.getByTestId("conversation-item").first()).toContainText("Một việc hoàn toàn mới");
    await expect(page.getByTestId("conversation-item").first().getByTestId("conversation-open")).toHaveAttribute("aria-current", "true");
  });

  test("Việc của tôi: lọc theo trạng thái, mở hội thoại, không lộ mã", async ({ page }) => {
    await page.getByTestId("aside-tab-mine").click();
    await expect(page.getByTestId("my-work-item")).toHaveCount(3);
    await expect(page.getByTestId("my-work")).not.toContainText(/run_|ts_1|conv_/);
    await page.getByTestId("my-work-filter-failed").click();
    await expect(page.getByTestId("my-work-item")).toHaveCount(1);
    await expect(page.getByTestId("my-work-item")).toContainText("Đối soát hoá đơn");
    expect(store.calls.some((c) => c.path === "/cowork/my-work" && c.query.includes("filter=failed"))).toBe(true);
    await page.getByTestId("my-work-filter-running").click();
    await expect(page.getByTestId("my-work-item")).toHaveCount(1);
    await page.getByTestId("my-work-conversation").click();
    await expect(page.getByTestId("task-block")).toHaveCount(1);
    await expect(page.getByTestId("conversation-open").filter({ hasText: "Cập nhật 5 link TikTok" })).toHaveAttribute("aria-current", "true");
  });

  test("đăng xuất khi hội thoại đang mở dở ⇒ người đăng nhập sau không thấy nó", async ({ page }) => {
    let release = (): void => {};
    store.hold = new Promise<void>((resolve) => { release = resolve; });
    await page.getByTestId("conversation-open").filter({ hasText: "Cập nhật 5 link TikTok" }).click();
    await expect.poll(() => store.calls.some((c) => c.path === "/cowork/conversations/conv_00000000000a")).toBe(true);
    await page.getByTestId("sign-out").click();
    release();
    await page.waitForTimeout(300);   // the late answer lands while signed out
    // Same window, no reload (a reload would clear the state on its own).
    await page.getByTestId("login-username").fill("other.user");
    await page.getByTestId("login-password").fill("demo");
    await page.getByTestId("login-submit").click();
    await expect(page.getByTestId("composer")).toBeVisible();
    await expect(page.getByTestId("chat-user")).toHaveCount(0);
  });

  test("mã hội thoại không tồn tại ⇒ báo dễ hiểu, về hội thoại mới", async ({ page }) => {
    store.list.push({ conversation_id: "conv_00000000000d", title: "Đã bị xoá ở nơi khác", updated_at: iso(DAY * 2), last_turn_at: iso(DAY * 2) });
    await page.getByTestId("conversation-search").fill("xoá");
    await expect(page.getByTestId("conversation-item")).toHaveCount(1);
    store.list = store.list.filter((c) => c.conversation_id !== "conv_00000000000d");
    await page.getByTestId("conversation-open").click();
    await expect(page.getByTestId("conversation-error")).toContainText("Không mở được hội thoại này");
    await expect(page.getByTestId("chat-user")).toHaveCount(0);
  });
});

test.describe("sidebar 1100×800 (cửa sổ hẹp)", () => {
  test.use({ viewport: { width: 1100, height: 800 } });
  test("thu gọn mặc định, mở được, nhớ lựa chọn", async ({ page }) => {
    await fakeCore(page, seed());
    await signIn(page);
    const sidebar = page.getByTestId("conversation-sidebar");
    await expect(sidebar).toHaveAttribute("data-open", "false");
    await page.getByTestId("sidebar-toggle").click();
    await expect(sidebar).toHaveAttribute("data-open", "true");
    await expect(page.getByTestId("conversation-item")).toHaveCount(3);
    await page.reload();
    await signIn(page);
    await expect(page.getByTestId("conversation-sidebar")).toHaveAttribute("data-open", "true");
  });
});
