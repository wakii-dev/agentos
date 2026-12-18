/** The folder a shift waits for is asked for in front of the person (#3300). */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const ipc = vi.hoisted(() => ({
  deviceJobsWaiting: vi.fn(), deviceJobPickFolder: vi.fn(), deviceStatus: vi.fn(), onDeviceEvent: vi.fn(),
  companySignIn: vi.fn(), companySignInAgain: vi.fn(), authLoginCancel: vi.fn(), onAuthEvent: vi.fn(),
  isLoginCancelled: (e: unknown) => String(e) === "login_cancelled",
}));
vi.mock("../ipc", () => ipc);

import { FOLDER_POLL_MS, FolderPrompt } from "./FolderPrompt";

const job = (id: string, reason = "folder_needed", more = {}) => ({
  job_id: id, kind: "file_list", degrade_reason: reason, step_id: "s01", workflow_name: "Gửi hồ sơ", ...more,
});
const READY = { linked: true, local_runtime: true, status: "active", device_id: "dev_here", name: "LAPTOP-01" };
const waiting = (...items: unknown[]) => ipc.deviceJobsWaiting.mockResolvedValue({ items });
const settle = (ms = 0) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const dialog = () => screen.queryByTestId("folder-prompt");

beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
  waiting();
  ipc.deviceStatus.mockResolvedValue(READY);
  ipc.onDeviceEvent.mockResolvedValue(() => {});
  ipc.companySignIn.mockResolvedValue("usable");
  ipc.authLoginCancel.mockResolvedValue(undefined);
  ipc.onAuthEvent.mockResolvedValue(() => {});
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("FolderPrompt", () => {
  it("asks as soon as the app opens, with the process and what will be read", async () => {
    waiting(job("ej_1"));
    render(<FolderPrompt />);
    await settle();
    const box = screen.getByRole("dialog");
    expect(box.textContent).toContain("Gửi hồ sơ: Cần anh chị chọn thư mục trên máy LAPTOP-01");
    expect(box.textContent).toContain("bật quyền đọc, ghi và gửi tệp");
    expect(document.activeElement).toBe(box);  // not a button: a space typed elsewhere presses nothing
  });

  it("asks only on the machine the run was started on, or on every one when none is named (#3325)", async () => {
    waiting(job("ej_mac", "folder_needed", { device_id: "dev_mac", device_name: "Máy macos" }));
    render(<FolderPrompt />);
    await settle();
    expect(dialog()).toBeNull();

    waiting(job("ej_here", "folder_needed", { device_id: "dev_here", device_name: "LAPTOP-01", step_name: "Đọc tên file" }));
    await settle(FOLDER_POLL_MS);
    expect(dialog()?.dataset.jobId).toBe("ej_here");
    expect(dialog()?.textContent).toContain("Bước: Đọc tên file");

    waiting(job("ej_any", "folder_needed", { device_id: null }));
    await settle(FOLDER_POLL_MS);
    expect(dialog()?.dataset.jobId).toBe("ej_any");
  });

  it("waits behind another question, and comes after it", async () => {
    waiting(job("ej_1"));
    const view = render(<FolderPrompt hold />);
    await settle();
    expect(dialog()).toBeNull();
    view.rerender(<FolderPrompt />);
    expect(dialog()).not.toBeNull();
  });

  it("appears by itself for a shift that starts later, without a notice", async () => {
    render(<FolderPrompt />);
    await settle();
    expect(dialog()).toBeNull();
    waiting(job("ej_1", "folder_needed", { workflow_name: undefined }));
    await settle(FOLDER_POLL_MS);
    expect(dialog()?.textContent).toContain("Cần anh chị chọn thư mục");
  });

  it("stays away from work a folder does not unblock", async () => {
    waiting({ job_id: "ej_l", kind: "replay_web", degrade_reason: "login_required" },
      { job_id: "ej_g", kind: "file_write", degrade_reason: "grant_miss" });
    render(<FolderPrompt />);
    await settle();
    expect(dialog()).toBeNull();
  });

  it("opens the system's dialog, and closes only once a folder was chosen", async () => {
    waiting(job("ej_1"));
    ipc.deviceJobPickFolder.mockResolvedValueOnce(false).mockResolvedValueOnce(true);
    render(<FolderPrompt />);
    await settle();
    await act(async () => { fireEvent.click(screen.getByTestId("folder-prompt-pick")); });
    expect(dialog()).not.toBeNull();
    await act(async () => { fireEvent.click(screen.getByTestId("folder-prompt-pick")); });
    expect(ipc.deviceJobPickFolder).toHaveBeenLastCalledWith("ej_1");
    expect(dialog()).toBeNull();
    await settle(FOLDER_POLL_MS);  // still waiting after that: the server asks again
    expect(dialog()).not.toBeNull();
  });

  it("ignores a list that was asked for before the folder was chosen", async () => {
    waiting(job("ej_1"));
    render(<FolderPrompt />);
    await settle();
    let answer = (_: unknown) => {};
    ipc.deviceJobsWaiting.mockReturnValueOnce(new Promise((done) => { answer = done; }));
    await settle(FOLDER_POLL_MS);
    ipc.deviceJobPickFolder.mockResolvedValue(true);
    await act(async () => { fireEvent.click(screen.getByTestId("folder-prompt-pick")); });
    await act(async () => answer({ items: [job("ej_1")] }));
    expect(dialog()).toBeNull();
  });

  it("never swaps the open question for a newer one", async () => {
    waiting(job("ej_1"));
    render(<FolderPrompt />);
    await settle();
    waiting(job("ej_2", "folder_needed", { workflow_name: "Việc khác" }), job("ej_1"));
    await settle(FOLDER_POLL_MS);
    expect(dialog()?.getAttribute("data-job-id")).toBe("ej_1");
    waiting(job("ej_2", "folder_needed", { workflow_name: "Việc khác" }));  // answered elsewhere
    await settle(FOLDER_POLL_MS);
    expect(dialog()?.getAttribute("data-job-id")).toBe("ej_2");
  });

  it("does not open the next question with the error of the last one", async () => {
    waiting(job("ej_1"));
    ipc.deviceJobPickFolder.mockRejectedValue("invalid request: folder_not_local");
    render(<FolderPrompt />);
    await settle();
    await act(async () => { fireEvent.click(screen.getByTestId("folder-prompt-pick")); });
    waiting(job("ej_2"));
    await settle(FOLDER_POLL_MS);
    expect(dialog()?.getAttribute("data-job-id")).toBe("ej_2");
    expect(dialog()?.textContent).not.toContain("Chọn một thư mục nằm trên máy này.");
  });

  it("goes away when the machine is unlinked meanwhile", async () => {
    waiting(job("ej_1"));
    render(<FolderPrompt />);
    await settle();
    ipc.deviceStatus.mockResolvedValue({ ...READY, linked: false });
    await settle(FOLDER_POLL_MS);
    expect(dialog()).toBeNull();
  });

  it("does not ask the server while the window is hidden, and does when it is back", async () => {
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    waiting(job("ej_1"));
    render(<FolderPrompt />);
    await settle(FOLDER_POLL_MS);
    expect(ipc.deviceJobsWaiting).not.toHaveBeenCalled();
    hidden.mockReturnValue(false);
    await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
    expect(dialog()).not.toBeNull();
    hidden.mockRestore();
  });

  it("leaves the keys to a forced update on top of it", async () => {
    waiting(job("ej_1"));
    render(<><div role="alertdialog" /><FolderPrompt /></>);
    await settle();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(dialog()).not.toBeNull();
  });

  it.each([
    ["not linked", { ...READY, linked: false }], ["not approved yet", { ...READY, status: "pending" }],
    ["revoked", { ...READY, status: "revoked" }], ["somebody else's", { ...READY, of_another: true }], ["a phone", { ...READY, local_runtime: false }],
  ])("asks nothing on a machine that cannot choose a folder (%s)", async (_name, status) => {
    waiting(job("ej_1"));
    ipc.deviceStatus.mockResolvedValue(status);
    render(<FolderPrompt />);
    await settle(FOLDER_POLL_MS);
    expect(dialog()).toBeNull();
    expect(ipc.deviceJobsWaiting).not.toHaveBeenCalled();
  });

  it("says why a folder was refused and lets the person choose again", async () => {
    waiting(job("ej_1"));
    ipc.deviceJobPickFolder.mockRejectedValue("invalid request: folder_not_local");
    render(<FolderPrompt />);
    await settle();
    await act(async () => { fireEvent.click(screen.getByTestId("folder-prompt-pick")); });
    expect(dialog()?.textContent).toContain("Chọn một thư mục nằm trên máy này.");
    expect(screen.getByTestId("folder-prompt-pick")).toHaveProperty("disabled", false);
  });

  it("never shows the server's 404 as it is (#3346)", async () => {
    waiting(job("ej_1"));
    ipc.deviceJobPickFolder.mockRejectedValue("status_404:Not Found");
    render(<FolderPrompt />);
    await settle();
    await act(async () => { fireEvent.click(screen.getByTestId("folder-prompt-pick")); });
    expect(dialog()?.textContent).toContain("cho tài khoản đang đăng nhập");
    expect(dialog()?.textContent).not.toContain("404");
  });

  it.each(["button", "Escape"])("leaves the work in Máy này on Để sau (%s), and asks again for a new reason", async (how) => {
    waiting(job("ej_1"));
    render(<FolderPrompt />);
    await settle();
    if (how === "button") fireEvent.click(screen.getByTestId("folder-prompt-later"));
    else fireEvent.keyDown(document, { key: "Escape" });
    expect(dialog()).toBeNull();
    await settle(FOLDER_POLL_MS);
    expect(dialog()).toBeNull();
    waiting(job("ej_1", "folder_unreadable"));
    await settle(FOLDER_POLL_MS);
    expect(dialog()?.textContent).toContain("Không đọc được thư mục đã chọn");
  });

  it("asks one at a time and keeps the focus inside", async () => {
    waiting(job("ej_1"), job("ej_2", "folder_needed", { workflow_name: "Việc khác" }));
    render(<><button type="button">ngoài</button><FolderPrompt /></>);
    await settle();
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
    const pick = screen.getByTestId("folder-prompt-pick");
    const later = screen.getByTestId("folder-prompt-later");
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(pick);
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(later);
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(pick);
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(later);
    fireEvent.click(later);
    await settle();
    expect(dialog()?.textContent).toContain("Việc khác");
  });
});

describe("FolderPrompt when the company sign-in has run out (#3301)", () => {
  const again = () => screen.queryByTestId("company-sign-in-again");
  const pick = () => screen.queryByTestId("folder-prompt-pick");

  it("asks to sign in first, then for the folder", async () => {
    waiting(job("ej_1"));
    ipc.companySignIn.mockResolvedValue("sign_in_again");
    ipc.companySignInAgain.mockResolvedValue({});
    render(<FolderPrompt />);
    await settle();
    expect(screen.getByRole("dialog").textContent).toContain("Đăng nhập lại để chạy tiếp");
    expect(pick()).toBeNull();
    fireEvent.click(again()!);
    await settle();
    expect(pick()).not.toBeNull();
    expect(again()).toBeNull();
  });

  it("asks nothing when that cannot be found out", async () => {
    waiting(job("ej_1"));
    ipc.companySignIn.mockRejectedValue("token_endpoint:timeout");
    render(<FolderPrompt />);
    await settle();
    expect(pick()).not.toBeNull();
  });

  it("asks again when the dialog stayed open until it ran out", async () => {
    waiting(job("ej_1"));
    render(<FolderPrompt />);
    await settle();
    ipc.companySignIn.mockResolvedValue("sign_in_again");
    fireEvent.click(pick()!);
    await settle();
    expect(ipc.deviceJobPickFolder).not.toHaveBeenCalled();
    expect(again()).not.toBeNull();
  });

  it("stops asking once the person signed in from another place", async () => {
    waiting(job("ej_1"));
    ipc.companySignIn.mockResolvedValue("sign_in_again");
    render(<FolderPrompt />);
    await settle();
    const tell = ipc.onAuthEvent.mock.calls[0]![0] as (e: unknown) => void;
    // The keeper renewing this app's own session changes nothing about the company's.
    act(() => tell({ event: "renew", status: { authenticated: true }, error: null }));
    expect(again()).not.toBeNull();
    act(() => tell({ event: "sign_in_again", status: { authenticated: true }, error: null }));
    expect(pick()).not.toBeNull();
  });

  it("lets go of a sign-in that was cancelled or put off, and says why one failed", async () => {
    waiting(job("ej_1"));
    ipc.companySignIn.mockResolvedValue("sign_in_again");
    let fail: (e: unknown) => void = () => {};
    ipc.companySignInAgain.mockImplementation(() => new Promise((_, reject) => { fail = reject; }));
    render(<FolderPrompt />);
    await settle();
    fireEvent.click(again()!);
    await settle();
    expect(again()).toBeNull();
    fireEvent.click(screen.getByTestId("company-sign-in-cancel"));
    fail("login_cancelled");
    await settle();
    expect(ipc.authLoginCancel).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("alert")).toBeNull();

    fireEvent.click(again()!);
    fail("browser_dns:kc.example.com:unresolvable");
    await settle();
    expect(dialog()?.textContent).toContain("kc.example.com");

    fireEvent.click(again()!);
    fireEvent.click(screen.getByTestId("folder-prompt-later"));
    await settle();
    expect(ipc.authLoginCancel).toHaveBeenCalledTimes(2);
    expect(dialog()).toBeNull();
  });
});
