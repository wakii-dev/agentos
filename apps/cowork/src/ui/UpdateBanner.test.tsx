/**
 * The update banner and the forced-update layer (spec cowork-appcenter-distribution
 * R-7): "Có bản mới" is a banner; a forced build is an alertdialog that cannot be
 * closed, keeps focus, and only offers "Cập nhật" — which asks the HOST to open
 * the link (the webview never receives one).
 */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { UpdateStatus } from "../ipcUpdate";
import { UpdateBanner } from "./UpdateBanner";

const host = vi.hoisted(() => ({
  listener: null as ((s: UpdateStatus) => void) | null,
  updateStatus: vi.fn(),
  updateInstall: vi.fn(),
  onUpdateEvent: vi.fn(),
}));
vi.mock("../ipcUpdate", () => ({
  updateStatus: host.updateStatus,
  updateInstall: host.updateInstall,
  onUpdateEvent: host.onUpdateEvent,
}));

function status(patch: Partial<UpdateStatus>): UpdateStatus {
  return {
    stage: "idle", current_version: "1.0.2", available_version: null,
    notes: null, detail: null, checked: true, ...patch,
  };
}

function mount(initial: UpdateStatus) {
  host.updateStatus.mockResolvedValue(initial);
  host.onUpdateEvent.mockImplementation((handler: (s: UpdateStatus) => void) => {
    host.listener = handler;
    return Promise.resolve(() => undefined);
  });
  return render(<UpdateBanner />);
}

afterEach(() => {
  cleanup();
  host.listener = null;
  vi.clearAllMocks();
});

describe("UpdateBanner", () => {
  it("renders nothing while the app is current", async () => {
    mount(status({ stage: "idle" }));
    await waitFor(() => expect(host.updateStatus).toHaveBeenCalled());
    expect(screen.queryByTestId("update-banner")).toBeNull();
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("shows 'Có bản mới' and asks the host to open the link", async () => {
    host.updateInstall.mockResolvedValue("1.0.3");
    mount(status({ stage: "available", available_version: "1.0.3" }));
    await screen.findByText(/Có bản mới 1\.0\.3/);
    expect(screen.queryByRole("alertdialog")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Cập nhật" }));

    expect(host.updateInstall).toHaveBeenCalledWith();
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Đã mở link tải bản 1.0.3"));
  });

  it("shows the host's refusal code when the link could not be opened", async () => {
    host.updateInstall.mockRejectedValue("update_link_rejected:scheme");
    mount(status({ stage: "available", available_version: "1.0.3" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cập nhật" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("update_link_rejected:scheme"));
  });

  it("covers the app with an un-closable alertdialog for a forced build", async () => {
    host.updateInstall.mockResolvedValue("1.0.3");
    mount(status({ stage: "required", available_version: "1.0.3", notes: "Sửa lỗi\n<b>x</b>" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    const buttons = screen.getAllByRole("button");
    expect(buttons.map((b) => b.textContent)).toEqual(["Cập nhật"]);
    // Release notes are text, never markup.
    expect(screen.getByTestId("update-notes").textContent).toBe("Sửa lỗi\n<b>x</b>");
    expect(dialog.querySelector("b")).toBeNull();

    const update = buttons[0];
    expect(document.activeElement).toBe(update);
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(update);
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(update);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.getByRole("alertdialog")).toBeTruthy();

    fireEvent.click(update);
    expect(host.updateInstall).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("1.0.3"));
    // Opening the link does not lift the lock: only the new build running does.
    expect(screen.getByRole("alertdialog")).toBeTruthy();
  });

  it("a failed check can be put away, and only that one stays away", async () => {
    mount(status({ stage: "error", detail: "update_check_failed:status_503" }));
    fireEvent.click(await screen.findByRole("button", { name: "Đóng thông báo" }));
    expect(screen.queryByTestId("update-banner")).toBeNull();
    act(() => host.listener?.(status({ stage: "error", detail: "update_check_failed:status_503" })));
    expect(screen.queryByTestId("update-banner")).toBeNull();
    act(() => host.listener?.(status({ stage: "error", detail: "update_check_failed:tls" })));
    expect(await screen.findByTestId("update-banner")).toBeTruthy();
  });

  it("follows the host's events: an offer turned forced, then withdrawn", async () => {
    mount(status({ stage: "available", available_version: "1.0.3" }));
    await screen.findByTestId("update-banner");
    act(() => host.listener?.(status({ stage: "required", available_version: "1.0.4" })));
    expect(await screen.findByRole("alertdialog")).toBeTruthy();
    act(() => host.listener?.(status({ stage: "idle" })));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  });
});
