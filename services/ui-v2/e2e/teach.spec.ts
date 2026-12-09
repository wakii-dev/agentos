/**
 * Dạy việc — E2E Portal qua ingress THẬT (spec `docs/specs/v3-teach-byot.html`,
 * outcome **O-1 · O-2 · O-3 · O-7**).
 *
 * Lane này chạy trên cụm kind (`https://agentos.test:8443`) với **model thật của
 * cụm**, **đăng nhập thật** qua Keycloak và **dữ liệu thật** do chính test sinh —
 * đúng luật E2E của `rules.md §5.8`: KHÔNG `uvicorn`, KHÔNG dev-auth, KHÔNG mock.
 * Mọi thứ đi qua ingress → BFF → core, nên một lỗi ở ingress/SSE/BFF/auth làm lane
 * này đỏ chứ không lọt như test in-process.
 *
 * ## Vì sao `describe.serial` + một `page` dùng chung
 * Dạy việc là MỘT phiên liên tục (mô tả → file mẫu → dựng bước → chạy thử →
 * kích hoạt): output bước N là input bước N+1 (`rules.md §3.4` INV-1). Tách thành
 * các test độc lập sẽ phải dạy lại từ đầu mỗi lần — vài lượt LLM thật cho mỗi
 * test, và quan trọng hơn: không còn kiểm được tính "một phiên liền mạch". Nên
 * các bước của O-1/O-2 là các `test()` NỐI TIẾP trên cùng một trang; tên test vẫn
 * tách để báo cáo chỉ ra đúng bước gãy.
 *
 * ## Dữ liệu test
 * Tất cả mang tiền tố `e2e-ui-` (nhiều lát việc chạy chung cụm — không ai xoá
 * của ai). File mẫu là CSV TỔNG HỢP sinh tại chỗ, không lấy từ dữ liệu khách hàng.
 */
import { expect, test, type Browser, type Page } from "@playwright/test";
import { apiCall, laneMarkerAgeMs, retireWorkflows } from "./helpers/api";
import { AUTH_STATE } from "./helpers/kb";
import { draftPanel, openTeachStep, stepActions } from "./helpers/teach";

/** Một lượt hội thoại = một (hoặc nhiều) lượt LLM thật + vòng gọi công cụ. */
const TURN = 300_000;
/** Dựng đội = phân tích lại + chọn kỹ năng + wire DAG. */
const BUILD = 420_000;

/** Mốc duy nhất mỗi lần chạy ⇒ assertion không bao giờ bám dữ liệu của lát khác. */
const MARKER = `e2e-ui-${Date.now().toString(36)}`;

/**
 * Hai file mẫu TỔNG HỢP: sao kê ngân hàng ↔ sổ kế toán, khớp theo `ref`.
 * Dòng TX-1002 lệch 1.000đ có chủ đích — đúng ngưỡng người dùng kể trong hội
 * thoại, nên "hệ thống hiểu việc" có cái thật để bám vào.
 */
const SAMPLES = [
  {
    name: `${MARKER}-sao-ke.csv`,
    columns: ["ref", "ngay", "dien_giai", "so_tien"],
    body: [
      "ref,ngay,dien_giai,so_tien",
      "TX-1001,2026-10-01,Thu tien ban hang,15000000",
      "TX-1002,2026-10-01,Thu tien ban hang,7250000",
      "TX-1003,2026-10-02,Phi dich vu,-350000",
      "",
    ].join("\n"),
  },
  {
    name: `${MARKER}-so-ke-toan.csv`,
    columns: ["ref", "ngay_ghi", "tai_khoan", "so_tien_ghi"],
    body: [
      "ref,ngay_ghi,tai_khoan,so_tien_ghi",
      "TX-1001,2026-10-01,1121,15000000",
      "TX-1002,2026-10-01,1121,7249000",
      "TX-1003,2026-10-02,6427,-350000",
      "",
    ].join("\n"),
  },
] as const;

// ── Locator (role / label / aria-label — không bám class Tailwind) ────────────

const chatBox = (page: Page) => page.getByLabel("Mô tả việc cần làm");
const chatPanel = (page: Page) => page.locator('section[aria-label="Trò chuyện dạy việc"]');
const activatePanel = (page: Page) => page.locator('section[aria-label="Kích hoạt quy trình"]');
const samplePanel = (page: Page) => page.locator('section[aria-label="File mẫu"]');
/** Lượt của hệ thống = bóng bên trái (lượt người dùng căn phải). */
const assistantTurns = (page: Page) => chatPanel(page).locator("li.justify-start");
/** Khung "Hệ thống hỏi lại" — nhánh kết thúc `ask_user` của một lượt. */
const askBack = (page: Page) => chatPanel(page).getByText("Hệ thống hỏi lại");
/**
 * Hệ thống ĐÃ trả lời lượt vừa gửi. Một lượt kết thúc bằng `done` HOẶC `ask_user`
 * (xem hợp đồng SSE trong `src/lib/teachApi.ts`): nhánh `ask_user` không thêm bóng
 * chat nào (reducer bỏ lượt assistant rỗng) mà hiện khung hỏi lại. Chấp nhận CẢ
 * HAI là đúng hợp đồng — ghim một nhánh là test phụ thuộc may mắn của model. Một lượt
 * có thể hiện CẢ HAI (câu dẫn + khung hỏi lại) ⇒ `.first()` để strict mode không coi
 * "trả lời đủ cả hai" là lỗi.
 */
const systemAnswered = (page: Page) => assistantTurns(page).first().or(askBack(page)).first();

/**
 * Lượt đã KẾT THÚC khi ô nhập mở lại: `TeachChatPanel` vô hiệu hoá textarea suốt
 * `sending`, nên đây là tín hiệu "xong" chắc hơn chờ mất con trỏ nhấp nháy.
 */
async function waitForTurn(page: Page, timeout = TURN): Promise<void> {
  await expect(chatBox(page)).toBeEnabled({ timeout });
}

/**
 * Gửi một lượt rồi chờ nó kết thúc.
 *
 * Phải chờ bóng của CHÍNH người dùng xuất hiện TRƯỚC khi chờ "ô nhập mở lại":
 * `TURN_SENT` thêm bóng người dùng và bật `sending` trong CÙNG một dispatch, nên
 * "đã thấy bóng mới" chứng minh cú bấm đã vào reducer. Không có mốc đó, phép chờ
 * `toBeEnabled` có thể đọc trạng thái TRƯỚC khi React kịp vô hiệu hoá ô nhập và
 * trả về ngay — một lượt "xong" giả.
 */
async function say(page: Page, text: string, timeout = TURN): Promise<void> {
  const before = await chatPanel(page).locator("li").count();
  await chatBox(page).fill(text);
  await chatPanel(page).getByRole("button", { name: "Gửi", exact: true }).click();
  await expect
    .poll(() => chatPanel(page).locator("li").count(), { timeout: 30_000, intervals: [100, 250] })
    .toBeGreaterThan(before);
  await waitForTurn(page, timeout);
}

/** Số bước hiện trên khung bản nháp ("N bước"). Chỉ có ở tab ② ⇒ tự mở tab trước khi đọc (R-A1). */
async function stepCount(page: Page): Promise<number> {
  await openTeachStep(page, "Các bước");
  const text = (await draftPanel(page).getByText(/^\d+ bước$/).first().textContent()) ?? "";
  return Number.parseInt(text, 10) || 0;
}

/** Mã phiên trên URL — thứ làm F5 / Back không mất việc đang dạy. */
function sessionIdFromUrl(page: Page): string {
  const match = /\/workflows\/new\/([^/?#]+)/.exec(page.url());
  return match ? decodeURIComponent(match[1]) : "";
}

// ── O-7 · tên đúng mô hình: /teams/* không còn là bề mặt người dùng ──────────

test.describe("O-7 · đường dẫn và điều hướng", () => {
  test.use({ storageState: AUTH_STATE.lead });

  test("nav có mục “Dạy việc” trỏ tới /workflows/new", async ({ page }) => {
    await page.goto("/overview");
    const nav = page.getByRole("navigation", { name: "Điều hướng chính" });
    const teach = nav.getByRole("link", { name: "Dạy việc" });
    await expect(teach).toBeVisible();
    await expect(teach).toHaveAttribute("href", "/workflows/new");
    await teach.click();
    await expect(page).toHaveURL(/\/workflows\/new$/);
    await expect(page.getByRole("heading", { name: "Dạy việc", level: 1 })).toBeVisible();
  });

  for (const legacy of ["/teams", "/teams/new"]) {
    test(`${legacy} chuyển hướng về /workflows/new`, async ({ page }) => {
      await page.goto(legacy);
      await expect(page).toHaveURL(/\/workflows\/new$/);
      await expect(page.getByRole("heading", { name: "Dạy việc", level: 1 })).toBeVisible();
    });
  }

  test("/teams/:sessionId giữ đúng phiên khi chuyển hướng", async ({ page }) => {
    await page.goto("/teams/ts_e2euicheck01");
    await expect(page).toHaveURL(/\/workflows\/new\/ts_e2euicheck01$/);
  });
});

// ── Khung chat giữ ô nhập trong màn hình khi hội thoại dài ───────────────────
// Lỗi cũ: cột trái `lg:overflow-hidden` nhưng khung chat không `h-full` ⇒ khung cao
// theo nội dung, tới lượt thứ 3 ô nhập bị cắt khỏi màn hình. Bố cục chỉ đo được
// trên trình duyệt thật (jsdom không tính layout) ⇒ test ở lane E2E này.

test.describe("Khung chat dạy việc sau nhiều lượt (model thật)", () => {
  test.use({ storageState: AUTH_STATE.lead, viewport: { width: 1440, height: 900 } });

  test("ô nhập vẫn nằm trọn trong màn hình, phần hội thoại tự cuộn", async ({ page }) => {
    await page.goto("/workflows/new");
    const turns = [
      `${MARKER} Mỗi sáng tôi đối soát sao kê ngân hàng với sổ kế toán nội bộ, khớp theo số tham chiếu.`,
      "Sao kê lấy từ file Excel ngân hàng gửi mỗi ngày, sổ kế toán xuất từ hệ thống nội bộ.",
      "Lệch quá 1.000 đồng thì gửi email cho trưởng phòng kế toán lúc 9 giờ sáng.",
      "Nếu không có dòng lệch nào thì vẫn gửi email báo là khớp hết.",
    ];
    // Đếm tin nhắn trong bản ghi hội thoại, KHÔNG đếm mọi `li` trong khung (như `say`)
    // — chip gợi ý ở chân khung cũng là `li`, số chip đổi theo lượt nên tổng có thể đứng yên.
    const messages = chatPanel(page).getByRole("log").locator(":scope > li");
    for (const text of turns) {
      const before = await messages.count();
      await chatBox(page).fill(text);
      await chatPanel(page).getByRole("button", { name: "Gửi", exact: true }).click();
      await expect.poll(() => messages.count(), { timeout: 30_000 }).toBeGreaterThan(before);
      await waitForTurn(page, TURN);
      await expect(chatBox(page)).toBeInViewport({ ratio: 1 });
    }
    // Hội thoại đã dài hơn khung ⇒ phần tin nhắn phải cuộn, không đẩy khung cao lên.
    const log = chatPanel(page).locator("div.overflow-y-auto").first();
    const { sh, ch } = await log.evaluate((el) => ({ sh: el.scrollHeight, ch: el.clientHeight }));
    expect(sh).toBeGreaterThan(ch);
  });
});

// ── O-1 + O-2 · dạy việc bằng hội thoại thật, trên MỘT phiên ─────────────────

test.describe.serial("O-1 · dạy quy trình đối soát bằng hội thoại (model thật)", () => {
  let page: Page;
  let sessionId = "";
  /** 5xx của core trong lúc dạy — lỗi sản phẩm, không phải "chưa tải xong". */
  const coreFailures: string[] = [];

  test.beforeAll(async ({ browser }: { browser: Browser }) => {
    const context = await browser.newContext({ storageState: AUTH_STATE.lead });
    page = await context.newPage();
    // Thu lại để test nào cũng tố được, kể cả khi giao diện vẫn trông ổn.
    page.on("response", (r) => {
      const url = r.url();
      if (url.includes("/bff/api/") && r.status() >= 500) {
        coreFailures.push(`${r.status()} ${new URL(url).pathname}`);
      }
    });
  });

  test.afterAll(async () => {
    // TD-0613: thu hồi quy trình lần chạy này đã kích hoạt (và phần lần chạy trước bỏ
    // lại > 1 giờ) ⇒ không còn là ứng viên định tuyến ý định của người đăng nhập.
    if (page) {
      const errors = await retireWorkflows(page, "e2e-ui-", (name) => {
        const age = laneMarkerAgeMs(name, "e2e-ui-");
        return name.startsWith(MARKER) || (age !== null && age > 3_600_000);
      });
      expect(errors, errors.join("; ")).toEqual([]);
    }
    await page?.context().close();
  });

  test("kể việc bằng lời ⇒ hệ thống tạo phiên và trả lời", async () => {
    await page.goto("/workflows/new");
    await expect(page.getByRole("heading", { name: "Dạy việc", level: 1 })).toBeVisible();
    // Chưa có gì ⇒ khung bản nháp nói thẳng là chưa có, không bịa.
    await openTeachStep(page, "Hiểu việc"); // R-A1: nội dung ① chỉ ở tab ①
    await expect(draftPanel(page).getByText("Chưa có gì — hãy mô tả việc bên trái")).toBeVisible();

    await say(
      page,
      "Mỗi sáng tôi đối soát sao kê ngân hàng với sổ kế toán nội bộ. " +
        "Khớp theo số tham chiếu, lệch quá 1.000 đồng thì báo cho tôi.",
    );

    // Phiên đã được tạo và ĐƯA LÊN URL (F5/Back không mất việc đang dạy).
    await expect(page).toHaveURL(/\/workflows\/new\/ts_[0-9a-f]+/, { timeout: TURN });
    sessionId = sessionIdFromUrl(page);
    expect(sessionId).toMatch(/^ts_[0-9a-f]+$/);

    // Lượt đầu kết thúc bằng câu trả lời HOẶC câu hỏi lại — cả hai đều đúng hợp
    // đồng. CỐ Ý không đòi bản nháp phải có nội dung ngay từ lượt đầu: hệ thống
    // được quyền hỏi cho rõ trước khi ghi nhận (và thường làm vậy).
    await expect(systemAnswered(page)).toBeVisible();
  });

  test("kéo 2 file mẫu vào ⇒ hiện ĐÚNG tên cột và dòng thật của file", async () => {
    await page.setInputFiles(
      "#teach-sample-files",
      SAMPLES.map((s) => ({ name: s.name, mimeType: "text/csv", buffer: Buffer.from(s.body, "utf-8") })),
    );

    for (const sample of SAMPLES) {
      const card = samplePanel(page).locator("article").filter({ hasText: sample.name });
      await expect(card).toBeVisible({ timeout: 120_000 });
      await expect(card.getByText(`${sample.columns.length} cột`)).toBeVisible();
      // R-A6: chip (nút) mở bảng xem trước; bảng nằm dưới hàng chip, ngoài article, và chỉ một
      // chip mở một lúc ⇒ bấm chip rồi kiểm bảng NGAY trong vòng lặp từng file.
      await card.getByRole("button").click();
      // Tên cột đọc từ CHÍNH file vừa thả — đây là chỗ chứng minh hệ thống đọc
      // được dữ liệu của người dùng, không phải tin lời hứa.
      for (const column of sample.columns) {
        await expect(samplePanel(page).getByRole("columnheader", { name: column, exact: true })).toBeVisible();
      }
      // Một giá trị thật của dòng đầu (trace dữ liệu xuyên biên upload → đọc cột → UI).
      await expect(samplePanel(page).getByRole("cell", { name: "TX-1001", exact: true })).toBeVisible();
    }
    expect(coreFailures, coreFailures.join(", ")).toEqual([]);
  });

  /**
   * O-5 — mở lại phiên (F5) vẫn thấy file mẫu.
   *
   * Đây là bằng chứng grounding không biến mất: `uploaded_samples` của
   * `GET /v2/setup/teach/{id}` được `teachReducer.hydratedSamples` nạp lại vào
   * `state.samples` khi `HYDRATE`. Trước T-6/T-7, F5 làm khung "File mẫu" trắng
   * trơn dù phiên trên server vẫn giữ file — người dùng tưởng mất việc.
   *
   * CỐ Ý **không** kiểm ô dữ liệu `TX-1001` sau reload: bản nháp KHÔNG mang `rows`
   * (hợp đồng `uploaded_samples` tước dòng xem trước — xem
   * `docs/_handoff/v3-stage3-unblock-T-6-7-done.md` §2), nên sau F5 thẻ chỉ còn
   * danh tính hiển thị: tên file + **tên cột thật**. Đòi dòng dữ liệu ở đây sẽ là
   * ghim một hành vi hợp đồng không hứa.
   */
  test("O-5 · F5 ⇒ 2 thẻ file mẫu còn nguyên với đúng tên cột thật", async () => {
    await page.reload();
    await expect(page.getByRole("heading", { name: "Dạy việc", level: 1 })).toBeVisible();
    // Vẫn ĐÚNG phiên vừa dạy (mã phiên trên URL là thứ làm F5 không mất việc).
    expect(sessionIdFromUrl(page)).toBe(sessionId);

    // Đúng 2 thẻ — không nhân đôi (hydrate merge theo slot, không append mù).
    await expect
      .poll(() => samplePanel(page).locator("article").count(), { timeout: 120_000, intervals: [1_000] })
      .toBe(SAMPLES.length);

    for (const sample of SAMPLES) {
      const card = samplePanel(page).locator("article").filter({ hasText: sample.name });
      await expect(card).toBeVisible({ timeout: 60_000 });
      await expect(card.getByText(`${sample.columns.length} cột`)).toBeVisible();
      // R-A6: bấm chip rồi kiểm bảng (ngoài article) ngay trong vòng lặp từng file.
      await card.getByRole("button").click();
      // Tên cột đọc từ file của người dùng, còn nguyên sau khi nạp lại từ server.
      for (const column of sample.columns) {
        await expect(samplePanel(page).getByRole("columnheader", { name: column, exact: true })).toBeVisible();
      }
    }
    expect(coreFailures, coreFailures.join(", ")).toEqual([]);
  });

  test("trả lời câu hỏi lại ⇒ hệ thống hiểu việc và dựng các bước", async () => {
    await say(
      page,
      `Sao kê là file ${SAMPLES[0].name}, sổ kế toán là file ${SAMPLES[1].name}. ` +
        "Khớp theo cột ref, so sánh so_tien với so_tien_ghi, lệch quá 1.000 đồng thì " +
        "lập báo cáo cho tôi. Dựng các bước giúp tôi.",
      BUILD,
    );

    // Hệ thống có quyền hỏi lại một vòng nữa trước khi dựng (nhánh `ask_user` là
    // hợp đồng, không phải lỗi). Người dùng thật sẽ xác nhận rồi mới có bước —
    // nên cho đúng MỘT vòng xác nhận, còn assertion cuối vẫn nguyên: ≥3 bước.
    // Bản nháp được nạp lại SAU khi lượt kết thúc ⇒ chờ nó một nhịp trước khi kết
    // luận "chưa có bước" (đọc ngay sẽ thấy 0 giả và gửi thừa một lượt).
    const built = await expect
      .poll(() => stepCount(page), { timeout: 20_000, intervals: [1_000] })
      .toBeGreaterThan(0)
      .then(() => true, () => false);
    if (!built) {
      await say(page, "Đúng như vậy. Dựng các bước đi.", BUILD);
    }

    await expect
      .poll(() => stepCount(page), { timeout: BUILD, intervals: [3_000] })
      .toBeGreaterThanOrEqual(3);
    // R-A1: article "Các bước sẽ làm" chỉ ở tab ② (stepCount đã mở sẵn).
    await openTeachStep(page, "Các bước");
    const steps = draftPanel(page).locator("article").filter({ hasText: "Các bước sẽ làm" });
    // Mỗi bước là một persona có tên và một nhãn loại việc tiếng Việt — KHÔNG
    // phải MỘT nhân viên số làm tất, cũng không phải thẻ "Bước chưa đặt tên".
    await expect(steps.locator("ol > li").first()).toBeVisible();
    await expect(steps.getByText("Bước chưa đặt tên")).toHaveCount(0);

    // Giờ bản nháp PHẢI nói được nó hiểu việc gì và dùng dữ liệu nào — nếu còn
    // "Chưa có gì" mà vẫn dựng được bước thì hệ thống đang dựng trên hư không.
    await openTeachStep(page, "Hiểu việc"); // R-A1: nội dung ① chỉ ở tab ①
    const understanding = draftPanel(page).locator("article").first();
    await expect(understanding.getByRole("heading", { name: "Hệ thống hiểu việc của bạn" })).toBeVisible();
    await expect(understanding.getByText("Chưa có gì — hãy mô tả việc bên trái")).toHaveCount(0);
    await expect(understanding.getByText("Dữ liệu dùng tới")).toBeVisible();
    expect(coreFailures, coreFailures.join(", ")).toEqual([]);
  });

  test("chạy thử ⇒ có phán quyết, và cổng kích hoạt nói rõ lý do khi chưa đạt", async () => {
    await openTeachStep(page, "Chạy thử"); // R-A1: kết quả chạy thử chỉ ở tab ③
    const trial = draftPanel(page).locator("article").filter({ hasText: "Kết quả chạy thử" });
    await expect(trial.getByText("Chưa chạy thử lần nào")).toBeVisible();

    // R-A4: nút "Chạy thử" nằm ở thanh dưới, không trong article.
    await stepActions(page).getByRole("button", { name: "Chạy thử", exact: true }).click();
    // Phán quyết là một trong các nhãn TẤT ĐỊNH của `teachDraftModel.trialView`
    // — không chấp nhận "im lặng không nói gì" (fail-loud, rules §0).
    const verdict = trial.getByText(
      /Chạy thử đạt|Chạy thử có bước lỗi|Chạy thử chưa dùng dữ liệu thật|Chạy thử chưa trọn vẹn|Chưa đủ điều kiện chạy thử/,
    );
    await expect(verdict).toBeVisible({ timeout: BUILD });
    await expect(trial.getByText("Chưa chạy thử lần nào")).toHaveCount(0);

    // Chưa đạt thì PHẢI nói rõ vướng gì + điều kiện kích hoạt còn thiếu gì
    // (degrade-to-resolvable, không bỏ người dùng tự đoán).
    const label = (await verdict.first().textContent())?.trim() ?? "";
    if (label !== "Chạy thử đạt") {
      await expect(stepActions(page).getByTestId("teach-readiness-reason")).not.toBeEmpty(); // R-A4: lý do ở thanh dưới
    }
  });

  test("kích hoạt BẮT BUỘC chọn nhân viên số chủ", async () => {
    await openTeachStep(page, "Kích hoạt"); // R-A1: ô tên / người phụ trách chỉ ở tab ④
    const panel = activatePanel(page);
    await expect(panel.getByText("Ai phụ trách quy trình này?")).toBeVisible();
    await expect(panel.getByRole("textbox", { name: "Tên quy trình" })).not.toHaveValue("");

    // Chưa chọn chủ ⇒ nút khoá VÀ nói đúng lý do (không để người dùng đoán).
    // R-A4: nút + lý do khoá nằm ở thanh dưới, ngoài activatePanel.
    const activate = stepActions(page).getByRole("button", { name: "Kích hoạt quy trình" });
    await expect(activate).toBeDisabled();
    await expect(stepActions(page).getByTestId("teach-activate-blocked")).toHaveText(
      "Hãy chọn nhân viên số phụ trách quy trình này.",
    );

    // Chọn một ứng viên thật từ `GET /workers` ⇒ lý do khoá KHÔNG còn là "chưa
    // chọn chủ" nữa (nó chuyển sang điều kiện chạy thử, hoặc nút mở ra).
    const owner = panel.locator('input[name="teach-owner"]').first();
    await expect(owner).toBeVisible({ timeout: 60_000 });
    await owner.check();
    // Hai nhánh đều đúng hợp đồng: còn khoá thì lý do PHẢI khác "chưa chọn chủ"; hết lý
    // do khoá thì nút PHẢI mở (dòng lý do biến mất cùng `!canActivate`).
    const blocked = stepActions(page).getByTestId("teach-activate-blocked");
    if ((await blocked.count()) > 0) {
      await expect(blocked).not.toHaveText("Hãy chọn nhân viên số phụ trách quy trình này.");
    } else {
      await expect(activate).toBeEnabled();
    }
  });

  // O-2 — wizard là biểu mẫu DỰ PHÒNG trên CÙNG phiên (không phải bề mặt thứ hai).
  test("O-2 · “Xem chi tiết” mở biểu mẫu trên cùng phiên rồi quay lại giữ nguyên bản nháp", async () => {
    const stepsBefore = await stepCount(page);
    expect(stepsBefore).toBeGreaterThanOrEqual(3);

    await openTeachStep(page, "Các bước"); // R-A1: "Xem chi tiết" chỉ ở tab ②
    await draftPanel(page).getByRole("button", { name: "Xem chi tiết" }).click();

    // Biểu mẫu mở là **wizard hiện có** (ui-v2 cố ý không có bề mặt sửa các bước
    // thứ hai — ADR `adr-v2-experience-layer-no-opchain-surface`), nhận ra bằng
    // chrome 5 bước của nó.
    const wizardSteps = page.getByRole("list", { name: "Các bước tạo quy trình" });
    await expect(wizardSteps).toBeVisible({ timeout: 120_000 });

    // Và nó mở trên CÙNG bản nháp: bước đang dở được suy trong state container của
    // phiên (`teachReducer.resumedStep`) và chỉ nhảy được tới bước 3+ khi bản nháp
    // ĐÃ có `team_proposal`/`current_graph` — thứ mà hội thoại vừa dựng. Nếu biểu mẫu
    // mở một phiên khác (hoặc phiên trắng) nó sẽ dừng ở "Cung cấp thông tin"/"Nhân
    // viên số đọc dữ liệu".
    await expect(wizardSteps.locator('li[aria-current="step"]')).toHaveText(
      /Dựng báo cáo & chạy thử|Xem lại & lịch chạy|Kích hoạt/,
    );
    // URL vẫn là URL của phiên đang dạy (biểu mẫu là một lớp trên cùng phiên,
    // không phải một trang khác).
    expect(sessionIdFromUrl(page)).toBe(sessionId);

    await page.getByRole("button", { name: "← Về danh sách" }).click();
    // Quay lại hội thoại, cùng phiên, bản nháp được nạp lại (không mất bước nào).
    await expect(page.getByRole("heading", { name: "Dạy việc", level: 1 })).toBeVisible();
    expect(sessionIdFromUrl(page)).toBe(sessionId);
    await expect.poll(() => stepCount(page), { timeout: 60_000 }).toBe(stepsBefore);
  });

  test("O-2 · hoàn tác một lượt hội thoại ⇒ bản nháp trả về trạng thái trước đó", async () => {
    // Một lượt làm ĐỔI bản nháp mới bật được nút hoàn tác (reducer chỉ ghi
    // `undoTurnId` khi lượt báo `analysis_changed`). Nếu lượt đầu chỉ là hỏi lại
    // thì xác nhận thêm một vòng — vẫn là hành vi người dùng thật, không nới
    // assertion nào.
    await say(page, "Thêm một bước gửi email thông báo cho tôi sau khi có báo cáo.", BUILD);
    const undo = chatPanel(page).getByRole("button", { name: "Hoàn tác thay đổi vừa rồi" });
    if ((await undo.count()) === 0) {
      await say(page, "Đúng rồi, thêm bước gửi email đó vào quy trình.", BUILD);
    }

    await expect(undo).toBeVisible({ timeout: BUILD });
    await openTeachStep(page, "Hiểu việc"); // R-A1: article.first() là khung ① (chỉ ở tab ①)
    const understandingBefore =
      (await draftPanel(page).locator("article").first().innerText()) ?? "";

    await undo.click();
    // Hoàn tác xong: nút biến mất (không hoàn tác hai lần cùng một lượt) và bản
    // nháp được nạp lại từ server (nguồn sự thật nằm ở phiên, không ở trình duyệt).
    await expect(undo).toHaveCount(0, { timeout: 120_000 });
    await expect
      .poll(async () => {
        await openTeachStep(page, "Hiểu việc");
        return (await draftPanel(page).locator("article").first().innerText()) !== understandingBefore;
      },
        { timeout: 120_000, intervals: [2_000] })
      .toBe(true);
    expect(coreFailures, coreFailures.join(", ")).toEqual([]);
  });

  /**
   * Đóng vòng O-1: sửa bằng lời ⇒ chạy thử ⇒ kích hoạt ⇒ quy trình có ở "Chạy quy trình".
   *
   * Composer chỉ dựng KHUNG cho bước kiểm tra (`detect` = `expr: True`) và cổng kích hoạt
   * chặn nó (`NEEDS_REFINEMENT`, đúng thiết kế — không kích hoạt một bước no-op). Người
   * dùng gỡ bằng ĐÚNG đường O-1 mô tả: nói điều kiện bằng lời, dùng tên cột thật của file.
   * Hai file đặt tên cột tiền khác nhau (`so_tien` ↔ `so_tien_ghi`) nên sau đối soát cả hai
   * cột cùng có mặt — điều kiện viết thẳng trên hai cột đó.
   */
  /**
   * O-1 (spec v3-stage3-unblock): người dùng chỉ nói luật bằng lời trong lúc dạy (“lệch quá
   * 1.000 đồng thì báo” ở lượt đầu). Hệ thống phải tự dựng bước kiểm tra CÓ điều kiện thật
   * (ngưỡng vào reconcile, ghép cột tiền khác tên) ⇒ chạy thử ⇒ kích hoạt được NGAY, không
   * cần thêm lượt sửa nào. Bản nháp lúc này là bản sau khi hoàn tác ở test trước.
   */
  test("O-1 · luật nói bằng lời ⇒ chạy thử ⇒ kích hoạt ⇒ quy trình có ở “Chạy quy trình”", async () => {
    // R-A4: bấm "Chạy thử" ở thanh dưới của tab ② ⇒ tự sang tab ③ xem kết quả.
    await openTeachStep(page, "Các bước");
    await stepActions(page).getByRole("button", { name: "Chạy thử", exact: true }).click();
    await openTeachStep(page, "Chạy thử");
    const trial = draftPanel(page).locator("article").filter({ hasText: "Kết quả chạy thử" });
    await expect(
      trial.getByText(/Chạy thử đạt|Chạy thử chưa dùng dữ liệu thật/),
    ).toBeVisible({ timeout: BUILD });

    await openTeachStep(page, "Kích hoạt"); // R-A1: ô tên / người phụ trách chỉ ở tab ④
    const panel = activatePanel(page);
    const workflowName = `${MARKER} Đối soát sao kê`;
    await panel.getByRole("textbox", { name: "Tên quy trình" }).fill(workflowName);
    await panel.locator('input[name="teach-owner"]').first().check();
    const activate = stepActions(page).getByRole("button", { name: "Kích hoạt quy trình" }); // R-A4: thanh dưới
    await expect(activate).toBeEnabled({ timeout: 60_000 });
    await activate.click();

    // Kích hoạt xong ⇒ sang trang quy trình vừa tạo (không phải ở lại với một lỗi).
    await expect(page).toHaveURL(/\/workflows\/(?!new)[^/]+$/, { timeout: BUILD });
    await page.goto("/workflows");
    await expect(page.getByText(workflowName).first()).toBeVisible({ timeout: 60_000 });
    expect(coreFailures, coreFailures.join(", ")).toEqual([]);
  });
});

// ── O-3 · nhân viên số có người được giao ────────────────────────────────────

test.describe.serial("O-3 · giao và thu hồi người được giao của nhân viên số", () => {
  /**
   * Nhân viên số RIÊNG của lần chạy này, do chính người đăng nhập tạo nên họ là
   * chủ (`owner_sub`) ⇒ backend trả `can_manage=true`. Không dùng nhân viên số
   * seed: chúng không có chủ nên KHÔNG ai sửa được danh sách thành viên (đã kiểm:
   * `GET /workers/wk_fs_recon/members` → `can_manage:false` với finance.lead), và
   * mượn dữ liệu seed cũng sẽ đụng lát việc khác đang chạy cùng cụm.
   *
   * Tên phải theo luật persona của registry ('An ' + 1..3 từ viết hoa) nên mốc
   * duy nhất được viết hoa thành một "từ" thay vì dùng tiền tố `e2e-ui-`.
   */
  const workerName = `An Uitest ${MARKER.replace(/[^a-z0-9]/gi, "").slice(-6).replace(/^./, (c) => c.toUpperCase())}`;
  let page: Page;
  let workerId = "";

  test.beforeAll(async ({ browser }: { browser: Browser }) => {
    const context = await browser.newContext({ storageState: AUTH_STATE.lead });
    page = await context.newPage();
    await page.goto("/workforce");
    const created = await apiCall<{ worker_id?: string }>(page, "/workers", {
      method: "POST",
      body: { display_name: workerName, visibility: "tenant" },
    });
    expect(created.status, created.text).toBe(201);
    workerId = String(created.body?.worker_id ?? "");
    expect(workerId).not.toBe("");
  });

  test.afterAll(async () => {
    // Dọn sạch phần của mình (soft-delete) — không chạm dữ liệu của lát khác.
    if (page && workerId) {
      await apiCall(page, `/workers/${workerId}/archive`, { method: "POST", body: {} });
    }
    await page?.context().close();
  });

  test("hồ sơ nhân viên số có mục “Người được giao”, ban đầu chưa giao cho ai", async () => {
    await page.goto(`/workforce/${workerId}`);
    await expect(page.getByRole("heading", { name: "Người được giao" })).toBeVisible({ timeout: 60_000 });
    await expect(page.getByText("Chưa giao cho ai")).toBeVisible();
    await expect(page.getByRole("alert")).toHaveCount(0);
  });

  test("thêm một người được giao ⇒ hiện trong danh sách với đúng vai trò", async () => {
    await page.goto(`/workforce/${workerId}`);
    await expect(page.getByRole("heading", { name: "Người được giao" })).toBeVisible({ timeout: 60_000 });

    await page.getByLabel("Tài khoản người dùng").fill("finance.auditor");
    await page.getByLabel("Vai trò").selectOption("approver");
    await page.getByRole("button", { name: "Giao việc" }).click();

    const row = page.locator("li").filter({ hasText: "finance.auditor" });
    await expect(row).toBeVisible({ timeout: 60_000 });
    await expect(row.getByText("Người duyệt")).toBeVisible();
    await expect(page.getByText("1 thành viên")).toBeVisible();
  });

  test("thu hồi ⇒ biến khỏi danh sách", async () => {
    await page.goto(`/workforce/${workerId}`);
    const row = page.locator("li").filter({ hasText: "finance.auditor" });
    await expect(row).toBeVisible({ timeout: 60_000 });

    await row.getByRole("button", { name: /^Thu hồi / }).click();
    // TD-0532: thu hồi hỏi lại trước — bấm nút trên hàng CHỈ mở hộp xác nhận.
    const dialog = page.getByRole("dialog", { name: "Thu hồi quyền" });
    await expect(dialog).toBeVisible();
    await dialog.getByRole("button", { name: "Thu hồi", exact: true }).click();
    await expect(page.locator("li").filter({ hasText: "finance.auditor" })).toHaveCount(0, {
      timeout: 60_000,
    });
    await expect(page.getByText("Chưa giao cho ai")).toBeVisible();
  });
});
