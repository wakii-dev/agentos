/**
 * Trang đăng nhập sau T-36 (ADR-0068).
 *
 * Khác với các test page khác, ở đây **KHÔNG** mock `@/lib/api`: thứ cần chứng
 * minh chính là đường đi thật từ form tới biên mạng — gọi `/bff/auth/login`,
 * không có token nào chạm trình duyệt — nên chỉ `fetch` bị stub. Mock `api` sẽ
 * làm test xanh kể cả khi đường đi sai.
 */
import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { ApiError } from "@/lib/http";
import { t } from "@/lib/i18n";
import { LoginPage, LOGIN_MISCONFIGURED_MESSAGE, loginErrorMessage, NO_TENANT_MESSAGE, RATE_LIMITED_MESSAGE, SSO_IDENTITY_MISMATCH_MESSAGE, ssoErrorMessage } from "@/pages/Login";

let fetchMock: ReturnType<typeof vi.fn>;

function response(body: unknown, status: number): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 200 ? "OK" : "ERR",
    headers: { get: () => "application/json" },
    json: async () => body,
    text: async () => JSON.stringify(body),
  } as unknown as Response;
}

/** Router thật (không stub) để khẳng định đích điều hướng sau khi đăng nhập. */
function renderLogin(url = "/login") {
  const router = createMemoryRouter(
    [
      { path: "/login", element: <LoginPage /> },
      { path: "/workflows", element: <div>trang-quy-trinh</div> },
      { path: "/runs/7", element: <div>trang-lan-chay-7</div> },
    ],
    { initialEntries: [url] },
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>);
  return router;
}

/**
 * Điền + gửi form mật khẩu. Form chỉ render sau khi danh sách IdP tải xong (rỗng/lỗi ⇒ hiện
 * ngay, có IdP ⇒ cần `?method=password` — spec login-sso-first), nên chờ ô xuất hiện.
 */
async function submit(username = "finance.lead", password = "demo") {
  fireEvent.change(await screen.findByLabelText("Tài khoản"), { target: { value: username } });
  fireEvent.change(screen.getByLabelText("Mật khẩu"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Đăng nhập" }));
}

/** Lời gọi tới một URL (trang còn gọi `/bff/auth/providers` lúc mount). */
function callTo(url: string): [string, RequestInit] {
  const hit = fetchMock.mock.calls.find((c) => c[0] === url);
  if (!hit) throw new Error(`không có lời gọi tới ${url}`);
  return hit as unknown as [string, RequestInit];
}

beforeEach(() => {
  fetchMock = vi.fn(async () => response({ user: { username: "finance.lead" } }, 200));
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "agentos_csrf=; Path=/; Max-Age=0";
  localStorage.clear();
  sessionStorage.clear();
});

describe("đăng nhập đi qua BFF", () => {
  it("POST /bff/auth/login kèm cookie, không gắn Authorization", async () => {
    renderLogin();

    await submit();

    await waitFor(() => expect(fetchMock.mock.calls.some((c) => c[0] === "/bff/auth/login")).toBe(true));
    const [url, init] = callTo("/bff/auth/login");
    expect(url).toBe("/bff/auth/login");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect((init.headers as Record<string, string>).Authorization).toBeUndefined();
    expect(init.body).toBe(JSON.stringify({ username: "finance.lead", password: "demo" }));
  });

  it("thành công ⇒ điều hướng tới ?next (replace, không để /login trong history)", async () => {
    const router = renderLogin("/login?next=%2Fruns%2F7");

    await submit();

    expect(await screen.findByText("trang-lan-chay-7")).toBeTruthy();
    expect(router.state.location.pathname).toBe("/runs/7");
  });

  it("không có ?next ⇒ về /workflows", async () => {
    renderLogin();

    await submit();

    expect(await screen.findByText("trang-quy-trinh")).toBeTruthy();
  });

  it("đăng nhập xong KHÔNG có token nào trong localStorage/sessionStorage", async () => {
    renderLogin();

    await submit();

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const harvest: string[] = [];
    for (const storage of [localStorage, sessionStorage]) {
      for (let i = 0; i < storage.length; i += 1) {
        const key = storage.key(i);
        if (key !== null) harvest.push(key, storage.getItem(key) ?? "");
      }
    }
    expect(harvest.join("\n")).not.toMatch(/token|bearer|eyJ/i);
  });
});

describe("lỗi hiện ra chữ làm được", () => {
  it("401 ⇒ sai tài khoản/mật khẩu, vẫn ở /login", async () => {
    fetchMock.mockResolvedValue(response({ error: "invalid_credentials" }, 401));
    const router = renderLogin();

    await submit();

    expect(await screen.findByText("Sai tài khoản hoặc mật khẩu.")).toBeTruthy();
    expect(router.state.location.pathname).toBe("/login");
  });

  it("403 ⇒ bảo tải lại trang (thử lại y nguyên sẽ fail tiếp)", async () => {
    fetchMock.mockResolvedValue(response({ error: "forbidden", reason: "origin_mismatch" }, 403));
    renderLogin();

    await submit();

    expect(await screen.findByText("Yêu cầu đăng nhập bị từ chối. Tải lại trang rồi thử lại.")).toBeTruthy();
  });

  it("429 rate_limited (core throttle, TD-0801) ⇒ bảo đợi, không nói sai mật khẩu", async () => {
    fetchMock.mockResolvedValue(response({ error: "rate_limited" }, 429));
    renderLogin();

    await submit();

    expect(await screen.findByText(t(RATE_LIMITED_MESSAGE))).toBeTruthy();
    expect(screen.queryByText("Sai tài khoản hoặc mật khẩu.")).toBeNull();
  });

  it("503 ⇒ chờ rồi thử lại", async () => {
    fetchMock.mockResolvedValue(response({ error: "core_unavailable" }, 503));
    renderLogin();

    await submit();

    expect(await screen.findByText(/tạm thời không sẵn sàng/)).toBeTruthy();
  });

  it("không rò `reason` thô của BFF ra giao diện", async () => {
    fetchMock.mockResolvedValue(response({ error: "forbidden", reason: "origin_mismatch" }, 403));
    renderLogin();

    await submit();

    await screen.findByText(/Tải lại trang/);
    expect(document.body.textContent).not.toContain("origin_mismatch");
  });

  it("nút mở lại được sau khi lỗi (không kẹt ở trạng thái đang gửi)", async () => {
    fetchMock.mockResolvedValue(response({ error: "invalid_credentials" }, 401));
    renderLogin();

    await submit();

    await screen.findByText("Sai tài khoản hoặc mật khẩu.");
    expect(screen.getByRole("button", { name: "Đăng nhập" }).hasAttribute("disabled")).toBe(false);
  });
});

describe("loginErrorMessage", () => {
  it("phủ đủ bộ trạng thái của BFF, mỗi nhóm một chỉ dẫn khác nhau", () => {
    const messages = [400, 401, 403, 502, 503, 500].map((s) => loginErrorMessage(new ApiError(s, "x", "")));
    expect(new Set(messages).size).toBe(5); // 502 và 503 cùng một câu
    expect(messages.every((m) => m.length > 0)).toBe(true);
  });

  it("503 login_misconfigured ⇒ 'liên hệ quản trị', KHÔNG phải 'sai mật khẩu' (sự cố CI ain-dev)", () => {
    const msg = loginErrorMessage(new ApiError(503, "x", JSON.stringify({ error: "login_misconfigured" })));
    expect(msg).toBe(t(LOGIN_MISCONFIGURED_MESSAGE));
    expect(msg).not.toMatch(/sai/i);
  });

  it("403 no_tenant (đăng nhập mật khẩu) ⇒ câu 'chưa được gán đơn vị'", () => {
    expect(loginErrorMessage(new ApiError(403, "x", JSON.stringify({ error: "no_tenant" })))).toBe(t(NO_TENANT_MESSAGE));
  });

  it("lỗi không phải ApiError (mạng chết) ⇒ chỉ dẫn về mạng, không nói sai mật khẩu", () => {
    const msg = loginErrorMessage(new TypeError("Failed to fetch"));
    expect(msg).toMatch(/mạng/i);
    expect(msg).not.toMatch(/mật khẩu/i);
  });
});

// ── SSO công ty (spec v3-sso-login R-2 / R-4) ───────────────────────────────

const PROVIDERS = { providers: [{ alias: "frt-identity", label: "FPTShop" }, { alias: "frt-identity-lc", label: "Long Châu" }] };

function routeFetch(providers: unknown, status = 200) {
  fetchMock.mockImplementation(async (url: string) =>
    url === "/bff/auth/providers" ? response(providers, status) : response({ user: { username: "finance.lead" } }, 200));
}

describe("nút SSO", () => {
  let assign: ReturnType<typeof vi.fn>;
  const original = window.location;
  beforeEach(() => {
    assign = vi.fn();
    Object.defineProperty(window, "location", { configurable: true, value: { ...original, assign } });
  });
  afterEach(() => {
    Object.defineProperty(window, "location", { configurable: true, value: original });
  });

  it("mỗi IdP từ /bff/auth/providers một nút, nhãn lấy từ API; form mật khẩu ẩn sau liên kết (#2005)", async () => {
    routeFetch(PROVIDERS);
    renderLogin();

    expect(await screen.findByRole("button", { name: "Đăng nhập FPTShop" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Đăng nhập Long Châu" })).toBeTruthy();
    expect(screen.queryByLabelText("Mật khẩu")).toBeNull();
    expect(screen.getByRole("button", { name: "Đăng nhập bằng tài khoản nội bộ" })).toBeTruthy();
    expect(callTo("/bff/auth/providers")[1].credentials).toBe("include");
  });

  it("bấm nút ⇒ chuyển cả trang tới BFF start kèm idp + next", async () => {
    routeFetch(PROVIDERS);
    renderLogin("/login?next=%2Fruns%2F7");

    fireEvent.click(await screen.findByRole("button", { name: "Đăng nhập Long Châu" }));

    expect(assign).toHaveBeenCalledWith("/bff/auth/oidc/start?idp=frt-identity-lc&next=%2Fruns%2F7");
  });

  it("next không phải path nội bộ ⇒ bỏ, chỉ gửi idp", async () => {
    routeFetch(PROVIDERS);
    renderLogin("/login?next=%2F%2Fevil.example");

    fireEvent.click(await screen.findByRole("button", { name: "Đăng nhập FPTShop" }));

    expect(assign).toHaveBeenCalledWith("/bff/auth/oidc/start?idp=frt-identity");
  });

  it("tải danh sách lỗi ⇒ không có nút SSO, form mật khẩu vẫn dùng được", async () => {
    routeFetch({ error: "core_unavailable" }, 503);
    renderLogin();

    await waitFor(() => expect(fetchMock.mock.calls.some((c) => c[0] === "/bff/auth/providers")).toBe(true));
    expect(await screen.findByRole("button", { name: "Đăng nhập" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Đăng nhập FPTShop/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Đăng nhập bằng tài khoản nội bộ" })).toBeNull();
  });
});

// ── Văn phòng số: next là app riêng cùng origin (spec living-enterprise R-33) ─────────

describe("đăng nhập mật khẩu với next là app riêng (Văn phòng số)", () => {
  let assign: ReturnType<typeof vi.fn>;
  const original = window.location;
  beforeEach(() => {
    assign = vi.fn();
    Object.defineProperty(window, "location", { configurable: true, value: { ...original, assign } });
  });
  afterEach(() => {
    Object.defineProperty(window, "location", { configurable: true, value: original });
  });

  it("next=/living-enterprise/office ⇒ chuyển CẢ TRANG (router portal không có route đó)", async () => {
    const router = renderLogin("/login?next=%2Fliving-enterprise%2Foffice%3Fa%3D1");

    await submit();

    await waitFor(() => expect(assign).toHaveBeenCalledWith("/living-enterprise/office?a=1"));
    expect(router.state.location.pathname).toBe("/login");
  });

  it.each([
    ["https://evil.example", "/"],
    ["//evil.example", "/"],
    ["/\\evil", "/"],
    ["javascript:alert(1)", "/"],
    ["/living-enterprise-fake", "/living-enterprise-fake"],
  ])("next=%s ⇒ không chuyển cả trang; router đi tới %s", async (next, landed) => {
    const router = renderLogin(`/login?next=${encodeURIComponent(next)}`);

    await submit();

    await waitFor(() => expect(router.state.location.pathname).toBe(landed));
    expect(assign).not.toHaveBeenCalled();
  });
});

describe("lỗi SSO từ ?error=", () => {
  it("no_tenant ⇒ báo chưa gán đơn vị", async () => {
    routeFetch(PROVIDERS);
    renderLogin("/login?error=no_tenant");

    expect(await screen.findByText(t(NO_TENANT_MESSAGE))).toBeTruthy();
    expect(t(NO_TENANT_MESSAGE)).toMatch(/chưa được gán pháp nhân/);
  });

  it("sso_identity_mismatch ⇒ báo phiên tài khoản khác đã đóng, bảo bấm lại", async () => {
    routeFetch(PROVIDERS);
    renderLogin("/login?error=sso_identity_mismatch");

    expect(await screen.findByText(t(SSO_IDENTITY_MISMATCH_MESSAGE))).toBeTruthy();
    expect(t(SSO_IDENTITY_MISMATCH_MESSAGE)).toMatch(/tài khoản khác/);
    expect(ssoErrorMessage("sso_identity_mismatch")).not.toBe(ssoErrorMessage("x"));
    expect(document.body.textContent).not.toContain("sso_identity_mismatch");
  });

  it("mã khác ⇒ câu chung, không in mã thô", async () => {
    routeFetch(PROVIDERS);
    renderLogin("/login?error=oidc_exchange_failed");

    expect(await screen.findByText(/không thành công/)).toBeTruthy();
    expect(document.body.textContent).not.toContain("oidc_exchange_failed");
  });

  it("ssoErrorMessage: không có mã ⇒ null; no_tenant khác câu chung", () => {
    expect(ssoErrorMessage(null)).toBeNull();
    expect(ssoErrorMessage("no_tenant")).not.toBe(ssoErrorMessage("x"));
  });
});

// ── Bố cục mobile (issue #1635) ─────────────────────────────────────────────
//
// Trên viewport hẹp (390×844) tác vụ chính — đăng nhập — phải nằm trong fold
// đầu: form đứng TRƯỚC khối giới thiệu. jsdom không tính layout thật, nên ta
// khẳng định cơ chế: hai `<section>` dùng `order` để đảo thứ tự ở mobile và
// `lg:order-none` để desktop giữ nguyên; khối giới thiệu chỉ ép chiều cao từ
// `lg` trở lên (không chiếm trọn fold mobile).

describe("bố cục mobile ưu tiên form (issue #1635)", () => {
  function sectionOf(el: Element | null): HTMLElement {
    const section = el?.closest("section");
    if (!section) throw new Error("không tìm thấy <section> bao quanh phần tử");
    return section;
  }

  it("form đứng trước khối giới thiệu ở mobile, trả về thứ tự DOM từ lg", async () => {
    routeFetch({ providers: [] });
    renderLogin();

    const formSection = sectionOf(await screen.findByRole("button", { name: "Đăng nhập" }));
    const heroSection = sectionOf(screen.getByText("Nhân viên số tự động hóa"));

    expect(formSection).not.toBe(heroSection);
    // Form order thấp hơn hero ⇒ hiện trước trên mobile.
    expect(formSection.className).toContain("order-1");
    expect(heroSection.className).toContain("order-2");
    // Desktop (lg) trả về thứ tự DOM — hero trái, form phải.
    expect(formSection.className).toContain("lg:order-none");
    expect(heroSection.className).toContain("lg:order-none");
  });

  it("khối giới thiệu chỉ ép chiều cao tối thiểu từ lg (không chiếm trọn fold mobile)", () => {
    routeFetch({ providers: [] });
    const { container } = render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <RouterProvider router={createMemoryRouter([{ path: "/login", element: <LoginPage /> }], { initialEntries: ["/login"] })} />
      </QueryClientProvider>,
    );
    // min-h chỉ áp ở lg: không có `min-h-80` trần, chỉ `lg:min-h-80`.
    const heroInner = container.querySelector(".lg\\:min-h-80");
    expect(heroInner).not.toBeNull();
    expect(container.querySelector(".min-h-80:not(.lg\\:min-h-80)")).toBeNull();
  });
});

// ── SSO-first: SSO là nút chính, form mật khẩu sau liên kết phụ (#2005, spec login-sso-first) ──

describe("SSO-first (#2005)", () => {
  const SHOW = "Đăng nhập bằng tài khoản nội bộ";
  const BACK = "Quay lại đăng nhập bằng tài khoản công ty";
  const primaryClass = "bg-gradient-ai";

  const primaries = () => screen.getAllByRole("button").filter((b) => b.className.includes(primaryClass));

  it("có IdP ⇒ chỉ các nút SSO là nút chính; không có ô tài khoản/mật khẩu trong DOM", async () => {
    routeFetch(PROVIDERS);
    renderLogin();

    await screen.findByRole("button", { name: "Đăng nhập FPTShop" });
    expect(primaries().map((b) => b.textContent)).toEqual(["Đăng nhập FPTShop", "Đăng nhập Long Châu"]);
    expect(screen.queryByLabelText("Tài khoản")).toBeNull();
    expect(screen.queryByRole("button", { name: "Đăng nhập" })).toBeNull();
    const toggle = screen.getByRole("button", { name: SHOW });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(toggle.getAttribute("aria-controls")).toBe("login-password-form");
    expect(toggle.className).not.toContain(primaryClass);
  });

  it("bấm liên kết ⇒ form hiện, URL thêm method=password (giữ next), focus ô Tài khoản, SSO lùi về nút phụ", async () => {
    routeFetch(PROVIDERS);
    const router = renderLogin("/login?next=%2Fruns%2F7");

    fireEvent.click(await screen.findByRole("button", { name: SHOW }));

    const user = await screen.findByLabelText("Tài khoản");
    await waitFor(() => expect(document.activeElement).toBe(user));
    const search = new URLSearchParams(router.state.location.search);
    expect(search.get("method")).toBe("password");
    expect(search.get("next")).toBe("/runs/7");
    expect(primaries().map((b) => b.textContent)).toEqual(["Đăng nhập"]);
    expect(screen.getByRole("button", { name: BACK })).toBeTruthy();
  });

  it("?method=password ⇒ form mở sẵn, đăng nhập xong về đúng next", async () => {
    routeFetch(PROVIDERS);
    renderLogin("/login?method=password&next=%2Fruns%2F7");

    await screen.findByRole("button", { name: "Đăng nhập FPTShop" });
    // AD-2: mở thẳng bằng URL thì không tự cướp focus (như trang cũ).
    expect(document.activeElement).not.toBe(screen.getByLabelText("Tài khoản"));
    await submit();

    expect(await screen.findByText("trang-lan-chay-7")).toBeTruthy();
  });

  it("Quay lại ⇒ bỏ method khỏi URL, form ẩn, focus về liên kết mở", async () => {
    routeFetch(PROVIDERS);
    const router = renderLogin("/login?method=password&next=%2Fruns%2F7");

    fireEvent.click(await screen.findByRole("button", { name: BACK }));

    await waitFor(() => expect(screen.queryByLabelText("Tài khoản")).toBeNull());
    const search = new URLSearchParams(router.state.location.search);
    expect(search.has("method")).toBe(false);
    expect(search.get("next")).toBe("/runs/7");
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: SHOW })));
  });

  it("method khác 'password' ⇒ bỏ qua, vẫn SSO-first", async () => {
    routeFetch(PROVIDERS);
    renderLogin("/login?method=sso");

    await screen.findByRole("button", { name: "Đăng nhập FPTShop" });
    expect(screen.queryByLabelText("Tài khoản")).toBeNull();
  });

  it("danh sách IdP rỗng ⇒ form hiện ngay như cũ, không có liên kết phụ", async () => {
    routeFetch({ providers: [] });
    renderLogin();

    expect(await screen.findByLabelText("Tài khoản")).toBeTruthy();
    expect(primaries().map((b) => b.textContent)).toEqual(["Đăng nhập"]);
    expect(screen.queryByRole("button", { name: SHOW })).toBeNull();
    expect(screen.queryByRole("button", { name: BACK })).toBeNull();
  });

  it("đang tải danh sách ⇒ chưa hiện form (không chớp), liên kết phụ vẫn bấm được", async () => {
    fetchMock.mockImplementation(() => new Promise<Response>(() => {}));
    renderLogin();

    expect(screen.getByRole("status")).toBeTruthy();
    expect(screen.queryByLabelText("Tài khoản")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: SHOW }));
    expect(await screen.findByLabelText("Tài khoản")).toBeTruthy();
  });

  it("?error= từ SSO ⇒ vẫn SSO-first (nút SSO chính, form ẩn)", async () => {
    routeFetch(PROVIDERS);
    renderLogin("/login?error=no_tenant");

    expect(await screen.findByText(t(NO_TENANT_MESSAGE))).toBeTruthy();
    expect((await screen.findByRole("button", { name: "Đăng nhập FPTShop" })).className).toContain(primaryClass);
    expect(screen.queryByLabelText("Tài khoản")).toBeNull();
  });
});
