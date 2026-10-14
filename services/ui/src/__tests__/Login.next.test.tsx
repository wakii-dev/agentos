import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { IntlProvider } from "react-intl";
import Login from "@/pages-next/Login";
import viMessages from "@/i18n/vi.json";

// ─── Mocks ───────────────────────────────────────────────────────────────────

const mockNavigate = vi.fn();
vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => mockNavigate };
});

vi.mock("@/lib/api", () => ({
  api: {
    login: vi.fn(),
  },
}));

import { api } from "@/lib/api";

// ─── Helpers ─────────────────────────────────────────────────────────────────

function renderLogin(initialPath: string) {
  return render(
    <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
      <MemoryRouter initialEntries={[initialPath]}>
        <Login />
      </MemoryRouter>
    </IntlProvider>,
  );
}

// ─── Tests ───────────────────────────────────────────────────────────────────

describe("pages-next/Login (session expiry + next-redirect)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockNavigate.mockReset();
    (api.login as ReturnType<typeof vi.fn>).mockReset();
  });

  it("renders expired-session banner when ?reason=expired", () => {
    renderLogin("/login?reason=expired");

    expect(
      screen.getByText("Phiên đăng nhập đã hết hạn"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Vui lòng đăng nhập lại để tiếp tục."),
    ).toBeInTheDocument();
  });

  it("does NOT render banner when no reason param", () => {
    renderLogin("/login");

    expect(
      screen.queryByText("Phiên đăng nhập đã hết hạn"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("Vui lòng đăng nhập lại để tiếp tục."),
    ).not.toBeInTheDocument();
  });

  it("honors safe ?next=/runs → navigates to /runs after login", async () => {
    const user = userEvent.setup();
    (api.login as ReturnType<typeof vi.fn>).mockResolvedValue({
      access_token: "tok",
      user: { username: "finance.lead" },
    });
    renderLogin("/login?next=/runs");

    const submit = screen.getByRole("button", { name: "Đăng nhập" });
    await user.click(submit);

    await waitFor(() => {
      expect(api.login).toHaveBeenCalled();
    });
    await waitFor(() => {
      expect(mockNavigate).toHaveBeenCalledWith("/runs", { replace: true });
    });
  });

  it("rejects absolute-URL ?next=https://evil.com/x → falls back to /dashboard", async () => {
    const user = userEvent.setup();
    (api.login as ReturnType<typeof vi.fn>).mockResolvedValue({
      access_token: "tok",
      user: { username: "finance.lead" },
    });
    renderLogin("/login?next=https://evil.com/x");

    const submit = screen.getByRole("button", { name: "Đăng nhập" });
    await user.click(submit);

    await waitFor(() => {
      expect(mockNavigate).toHaveBeenCalledWith("/dashboard", { replace: true });
    });
    expect(mockNavigate).not.toHaveBeenCalledWith(
      "https://evil.com/x",
      expect.anything(),
    );
  });

  it("rejects protocol-relative ?next=//evil.com → falls back to /dashboard", async () => {
    const user = userEvent.setup();
    (api.login as ReturnType<typeof vi.fn>).mockResolvedValue({
      access_token: "tok",
      user: { username: "finance.lead" },
    });
    renderLogin("/login?next=//evil.com");

    const submit = screen.getByRole("button", { name: "Đăng nhập" });
    await user.click(submit);

    await waitFor(() => {
      expect(mockNavigate).toHaveBeenCalledWith("/dashboard", { replace: true });
    });
    expect(mockNavigate).not.toHaveBeenCalledWith(
      "//evil.com",
      expect.anything(),
    );
  });

  it("rejects backslash bypass ?next=/\\evil.com → falls back to /dashboard", async () => {
    // WHATWG URL normalizes "/\\evil.com" → "//evil.com" → http://evil.com/
    // so the simple `!startsWith("//")` check is insufficient defence.
    const user = userEvent.setup();
    (api.login as ReturnType<typeof vi.fn>).mockResolvedValue({
      access_token: "tok",
      user: { username: "finance.lead" },
    });
    renderLogin("/login?next=/\\evil.com");

    const submit = screen.getByRole("button", { name: "Đăng nhập" });
    await user.click(submit);

    await waitFor(() => {
      expect(mockNavigate).toHaveBeenCalledWith("/dashboard", { replace: true });
    });
    expect(mockNavigate).not.toHaveBeenCalledWith(
      "/\\evil.com",
      expect.anything(),
    );
  });

  it("rejects mixed-slash bypass ?next=/\\/evil.com → falls back to /dashboard", async () => {
    const user = userEvent.setup();
    (api.login as ReturnType<typeof vi.fn>).mockResolvedValue({
      access_token: "tok",
      user: { username: "finance.lead" },
    });
    renderLogin("/login?next=/\\/evil.com");

    const submit = screen.getByRole("button", { name: "Đăng nhập" });
    await user.click(submit);

    await waitFor(() => {
      expect(mockNavigate).toHaveBeenCalledWith("/dashboard", { replace: true });
    });
    expect(mockNavigate).not.toHaveBeenCalledWith(
      "/\\/evil.com",
      expect.anything(),
    );
  });
});
