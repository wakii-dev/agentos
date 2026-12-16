/** The folder a shift waits for is asked for in front of the person (#3300). */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const ipc = vi.hoisted(() => ({
  deviceJobsWaiting: vi.fn(), deviceJobPickFolder: vi.fn(), deviceStatus: vi.fn(), onDeviceEvent: vi.fn(),
}));
vi.mock("../ipc", () => ipc);

import { FOLDER_POLL_MS, FolderPrompt } from "./FolderPrompt";

const job = (id: string, reason = "folder_needed", more = {}) => ({
  job_id: id, kind: "file_list", degrade_reason: reason, step_id: "s01", workflow_name: "Gửi hồ sơ", ...more,
});
const READY = { linked: true, local_runtime: true, status: "active" };
const waiting = (...items: unknown[]) => ipc.deviceJobsWaiting.mockResolvedValue({ items });
const settle = (ms = 0) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const dialog = () => screen.queryByTestId("folder-prompt");

beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
  waiting();
  ipc.deviceStatus.mockResolvedValue(READY);
  ipc.onDeviceEvent.mockResolvedValue(() => {});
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
    expect(box.textContent).toContain("Gửi hồ sơ: Cần anh chị chọn thư mục trên máy này");
    expect(box.textContent).toContain("bật quyền đọc, ghi và gửi tệp");
    expect(document.activeElement).toBe(box);  // not a button: a space typed elsewhere presses nothing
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
    ["revoked", { ...READY, status: "revoked" }], ["a phone", { ...READY, local_runtime: false }],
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
    expect(dialog()?.textContent).toContain("Việc khác");
  });
});
