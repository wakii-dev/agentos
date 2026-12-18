/**
 * GitLab #2804: a login waiting for the browser can be cancelled. "Huỷ" is
 * shown only while waiting, asks the host to end the wait, and a
 * `login_cancelled` answer returns the card to idle without an error.
 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const ipc = vi.hoisted(() => ({
  authLogin: vi.fn(),
  authLoginCancel: vi.fn(),
  authProviders: vi.fn(),
}));
vi.mock("../ipc", async (importOriginal) => ({ ...(await importOriginal<object>()), ...ipc }));

import { LoginCard } from "./LoginCard";

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

/** A login the host has not answered yet; `settle` answers it. */
function pendingLogin() {
  let reject: (reason: unknown) => void = () => undefined;
  ipc.authLogin.mockReturnValue(new Promise((_, no) => { reject = no; }));
  return { reject: (reason: unknown) => reject(reason) };
}

function renderCard() {
  ipc.authProviders.mockResolvedValue([]);
  ipc.authLoginCancel.mockResolvedValue(undefined);
  const onDone = vi.fn();
  const onError = vi.fn();
  render(<LoginCard desktop onDone={onDone} onError={onError} />);
  return { onDone, onError };
}

describe("cancelling a login that waits for the browser", () => {
  it("shows Huỷ only while waiting, with an accessible name and a hint", async () => {
    pendingLogin();
    renderCard();
    expect(screen.queryByTestId("login-cancel")).toBeNull();

    fireEvent.click(screen.getByTestId("login-submit"));

    const cancel = await screen.findByRole("button", { name: "Huỷ lần đăng nhập đang chờ" });
    expect(cancel.tagName).toBe("BUTTON");
    expect((cancel as HTMLButtonElement).disabled).toBe(false);
    expect(screen.getByRole("status").textContent).toContain("bấm Huỷ rồi đăng nhập lại");
    expect((screen.getByTestId("login-submit") as HTMLButtonElement).disabled).toBe(true);
  });

  it("asks the host to cancel and goes back to idle without an error", async () => {
    const login = pendingLogin();
    const { onDone, onError } = renderCard();
    fireEvent.click(screen.getByTestId("login-submit"));

    fireEvent.click(await screen.findByTestId("login-cancel"));

    expect(ipc.authLoginCancel).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(screen.queryByTestId("login-cancel")).toBeNull());
    expect((screen.getByTestId("login-submit") as HTMLButtonElement).disabled).toBe(false);
    // The cancelled wait answers late: still no error, still idle.
    login.reject("login_cancelled");
    await new Promise((settled) => setTimeout(settled, 0));
    expect(onError).not.toHaveBeenCalled();
    expect(onDone).not.toHaveBeenCalled();
    expect((screen.getByTestId("login-submit") as HTMLButtonElement).disabled).toBe(false);
  });

  it("treats a login_cancelled answer as idle, not as a failure", async () => {
    const login = pendingLogin();
    const { onError } = renderCard();
    fireEvent.click(screen.getByTestId("login-submit"));
    await screen.findByTestId("login-cancel");

    login.reject("login_cancelled");

    await waitFor(() => expect((screen.getByTestId("login-submit") as HTMLButtonElement).disabled).toBe(false));
    expect(screen.queryByTestId("login-cancel")).toBeNull();
    expect(onError).not.toHaveBeenCalled();
  });

  it("still reports a real failure", async () => {
    const login = pendingLogin();
    const { onError } = renderCard();
    fireEvent.click(screen.getByTestId("login-submit"));
    await screen.findByTestId("login-cancel");

    login.reject("callback_timeout");

    await waitFor(() => expect(onError).toHaveBeenCalledTimes(1));
    expect(String(onError.mock.calls[0]?.[0])).toContain("callback_timeout");
  });
});

describe("the same ways in as the Portal's sign-in page (#3375)", () => {
  function renderWith(providers: { alias: string; label: string }[]) {
    ipc.authProviders.mockResolvedValue(providers);
    pendingLogin();
    render(<LoginCard desktop onDone={vi.fn()} onError={vi.fn()} />);
  }

  it("puts the company IdP first and the realm's own form behind the internal-account link", async () => {
    renderWith([{ alias: "frt-identity-lc", label: "FRT Identity LC" }]);

    const sso = await screen.findByRole("button", { name: "Đăng nhập FRT Identity LC" });
    expect(screen.getByRole("list", { name: "Đăng nhập bằng tài khoản công ty" })).toBeTruthy();
    const internal = screen.getByTestId("login-submit");
    expect(internal.textContent).toBe("Đăng nhập bằng tài khoản nội bộ");
    expect(screen.getByText("Chỉ dành cho tài khoản do quản trị AgentOS cấp.")).toBeTruthy();

    expect(screen.queryByText("Trình duyệt sẽ mở trang đăng nhập của công ty.")).toBeNull();

    fireEvent.click(sso);
    expect(ipc.authLogin).toHaveBeenCalledWith("frt-identity-lc");
    expect((internal as HTMLButtonElement).disabled).toBe(true);
  });

  it("opens the realm's own form, with no IdP hint, from the internal-account link", async () => {
    renderWith([{ alias: "frt-identity-lc", label: "FRT Identity LC" }]);
    await screen.findByRole("button", { name: "Đăng nhập FRT Identity LC" });

    fireEvent.click(screen.getByTestId("login-submit"));

    expect(ipc.authLogin).toHaveBeenCalledTimes(1);
    expect(ipc.authLogin).toHaveBeenCalledWith(undefined);
  });

  it("keeps one main button when the realm offers no company IdP", async () => {
    renderWith([]);
    await waitFor(() => expect(ipc.authProviders).toHaveBeenCalled());

    expect(screen.queryByRole("list", { name: "Đăng nhập bằng tài khoản công ty" })).toBeNull();
    expect(screen.getByTestId("login-submit").textContent).toBe("Đăng nhập bằng tài khoản công ty");
    fireEvent.click(screen.getByTestId("login-submit"));
    expect(ipc.authLogin).toHaveBeenCalledWith(undefined);
  });

  it("shows the Portal's AgentOS column and words", () => {
    renderWith([]);
    expect(screen.getByRole("heading", { name: "Chào mừng trở lại" })).toBeTruthy();
    expect(screen.getByText("Nhân viên số tự động hóa")).toBeTruthy();
    // The window header holds the one h1.
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
    expect(screen.getByText("Quy trình nhất quán qua mỗi ca làm")).toBeTruthy();
  });
});
