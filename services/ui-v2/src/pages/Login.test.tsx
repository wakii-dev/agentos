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

import { ApiError } from "@/lib/http";
import { LoginPage, loginErrorMessage } from "@/pages/Login";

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
  render(<RouterProvider router={router} />);
  return router;
}

function submit(username = "finance.lead", password = "demo") {
  fireEvent.change(screen.getByLabelText("Tài khoản"), { target: { value: username } });
  fireEvent.change(screen.getByLabelText("Mật khẩu"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Đăng nhập" }));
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

    submit();

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/bff/auth/login");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect((init.headers as Record<string, string>).Authorization).toBeUndefined();
    expect(init.body).toBe(JSON.stringify({ username: "finance.lead", password: "demo" }));
  });

  it("thành công ⇒ điều hướng tới ?next (replace, không để /login trong history)", async () => {
    const router = renderLogin("/login?next=%2Fruns%2F7");

    submit();

    expect(await screen.findByText("trang-lan-chay-7")).toBeTruthy();
    expect(router.state.location.pathname).toBe("/runs/7");
  });

  it("không có ?next ⇒ về /workflows", async () => {
    renderLogin();

    submit();

    expect(await screen.findByText("trang-quy-trinh")).toBeTruthy();
  });

  it("đăng nhập xong KHÔNG có token nào trong localStorage/sessionStorage", async () => {
    renderLogin();

    submit();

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

    submit();

    expect(await screen.findByText("Sai tài khoản hoặc mật khẩu.")).toBeTruthy();
    expect(router.state.location.pathname).toBe("/login");
  });

  it("403 ⇒ bảo tải lại trang (thử lại y nguyên sẽ fail tiếp)", async () => {
    fetchMock.mockResolvedValue(response({ error: "forbidden", reason: "origin_mismatch" }, 403));
    renderLogin();

    submit();

    expect(await screen.findByText("Yêu cầu đăng nhập bị từ chối. Tải lại trang rồi thử lại.")).toBeTruthy();
  });

  it("503 ⇒ chờ rồi thử lại", async () => {
    fetchMock.mockResolvedValue(response({ error: "core_unavailable" }, 503));
    renderLogin();

    submit();

    expect(await screen.findByText(/tạm thời không sẵn sàng/)).toBeTruthy();
  });

  it("không rò `reason` thô của BFF ra giao diện", async () => {
    fetchMock.mockResolvedValue(response({ error: "forbidden", reason: "origin_mismatch" }, 403));
    renderLogin();

    submit();

    await screen.findByText(/Tải lại trang/);
    expect(document.body.textContent).not.toContain("origin_mismatch");
  });

  it("nút mở lại được sau khi lỗi (không kẹt ở trạng thái đang gửi)", async () => {
    fetchMock.mockResolvedValue(response({ error: "invalid_credentials" }, 401));
    renderLogin();

    submit();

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

  it("lỗi không phải ApiError (mạng chết) ⇒ chỉ dẫn về mạng, không nói sai mật khẩu", () => {
    const msg = loginErrorMessage(new TypeError("Failed to fetch"));
    expect(msg).toMatch(/mạng/i);
    expect(msg).not.toMatch(/mật khẩu/i);
  });
});
