/**
 * "Ca làm đang chờ anh chị" (#2657): each waiting row says its reason in words and
 * offers the button for THAT reason — not "Tôi đã đăng nhập" for everything.
 * The host is mocked at the one door (`../ipc`), as in panels.test.tsx.
 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DeviceStatus } from "../ipc";
import { MachinePanel } from "./MachinePanel";

const LINKED: DeviceStatus = {
  linked: true,
  device_id: "dev_7c4ab9e1",
  status: "active",
  policy_version: 3,
  online: true,
  extension: true,
  jobs_in_flight: 0,
  local_runtime: false,
  last_error: null,
};

const ipc = vi.hoisted(() => ({
  deviceStatus: vi.fn(),
  deviceJobsWaiting: vi.fn(),
  deviceJobRetry: vi.fn(),
  deviceJobPickFolder: vi.fn(),
  companySignIn: vi.fn(() => Promise.resolve("usable")),
  companySignInAgain: vi.fn(() => Promise.resolve({})),
  // The "Việc trên máy này" card (QueueCard) reads the host's queue on mount.
  deviceQueue: vi.fn(() => Promise.resolve({ items: [] })),
  deviceJobContinue: vi.fn(),
  deviceLink: vi.fn(),
  deviceUnlink: vi.fn(),
  portalOpen: vi.fn(() => Promise.resolve()),
}));

vi.mock("../ipc", async () => {
  const unlisten = () => Promise.resolve(() => {});
  return {
    ...ipc,
    onDeviceEvent: () => unlisten(), onAuthEvent: () => unlisten(),
    onDeviceNotice: () => unlisten(),
    onRecordProgress: () => unlisten(),
  };
});

vi.mock("../ipcSiteGrant", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../ipcSiteGrant")>()),
  siteGrantsList: () => Promise.resolve([]),
}));

afterEach(cleanup);

describe("Máy này · ca làm đang chờ", () => {
  it("a machine linked to somebody else offers to link it, not to unlink theirs (#3346)", async () => {
    ipc.deviceStatus.mockResolvedValue({ ...LINKED, online: false, of_another: true });
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [] });
    render(<MachinePanel />);
    expect((await screen.findByTestId("device-headline")).textContent).toContain("tài khoản khác");
    expect(screen.getByTestId("device-link")).toBeTruthy();
    expect(screen.queryByTestId("device-unlink")).toBeNull();
  });

  it("gives a missing folder grant its own words and buttons, not 'Tôi đã đăng nhập'", async () => {
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({
      items: [{ job_id: "ej_g", degrade_reason: "grant_miss", step_id: "s03_tai_bang_ke__device", step_name: "Tải bảng kê" }],
    });
    ipc.deviceJobRetry.mockResolvedValue({ ok: true });
    render(<MachinePanel />);

    await waitFor(() => expect(screen.getByTestId("waiting-ej_g")).toBeTruthy());
    const row = screen.getByTestId("waiting-ej_g").textContent ?? "";
    expect(row).toContain("Cần cấp quyền thư mục cho máy · Tải bảng kê");
    expect(row).not.toContain("s03_tai_bang_ke");
    expect(row).not.toContain("Tôi đã đăng nhập");

    fireEvent.click(screen.getByTestId("waiting-retry-ej_g-portal"));
    await waitFor(() => expect(ipc.portalOpen).toHaveBeenCalledWith("/devices"));
    expect(screen.getByTestId("waiting-retry-ej_g").textContent).toBe("Đã cấp quyền, chạy tiếp");
    fireEvent.click(screen.getByTestId("waiting-retry-ej_g"));
    await waitFor(() => expect(ipc.deviceJobRetry).toHaveBeenCalledWith("ej_g"));
    await waitFor(() => expect(screen.queryByTestId("waiting-ej_g")).toBeNull());
  });

  it("asks for a folder, says what it will be used for, and waits on when none is chosen", async () => {
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({
      items: [{ job_id: "ej_f", kind: "file_list", degrade_reason: "folder_needed", step_id: "liet_ke__device" }],
    });
    ipc.deviceJobPickFolder.mockResolvedValueOnce(false).mockResolvedValueOnce(true);
    render(<MachinePanel />);

    await waitFor(() => expect(screen.getByTestId("waiting-ej_f")).toBeTruthy());
    expect(screen.getByTestId("waiting-ej_f").textContent).toContain("Cần anh chị chọn thư mục trên máy này");
    const hint = screen.getByTestId("waiting-hint-ej_f").textContent ?? "";
    for (const said of ["đọc tên", "gửi tệp", "chuyển tệp đã gửi", "không xoá"]) expect(hint).toContain(said);
    // A plain retry is refused by the server for this kind (409).
    expect(screen.queryByTestId("waiting-retry-ej_f")).toBeNull();

    const button = () => screen.getByTestId<HTMLButtonElement>("waiting-retry-ej_f-folder");
    fireEvent.click(button());
    await waitFor(() => expect(button().disabled).toBe(false));
    expect(screen.queryByTestId("waiting-ej_f")).not.toBeNull();

    fireEvent.click(button());
    await waitFor(() => expect(screen.queryByTestId("waiting-ej_f")).toBeNull());
    expect(ipc.deviceJobPickFolder).toHaveBeenLastCalledWith("ej_f");
  });

  it("lists a folder question of another machine, and lets the person take it over here (#3325)", async () => {
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [{
      job_id: "ej_w", kind: "file_list", degrade_reason: "folder_needed",
      device_id: "dev_windows", device_name: "LAPTOP-01", device_online: false,
    }] });
    ipc.deviceJobPickFolder.mockResolvedValue(true);
    render(<MachinePanel />);

    await waitFor(() => expect(screen.getByTestId("waiting-ej_w").textContent).toContain("trên máy LAPTOP-01"));
    expect(screen.getByTestId("waiting-hint-ej_w").textContent).toContain(
      "bấm chạy từ máy LAPTOP-01 (đang tắt hoặc mất kết nối)");
    const take = screen.getByTestId("waiting-retry-ej_w-folder");
    expect(take.textContent).toBe("Chọn thư mục trên máy này");
    fireEvent.click(take);
    await waitFor(() => expect(ipc.deviceJobPickFolder).toHaveBeenLastCalledWith("ej_w"));
  });

  it("sends the person to the machine that holds a step, instead of a button that would not help", async () => {
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [{
      job_id: "ej_l", kind: "replay_web", degrade_reason: "login_required", device_id: "dev_mac", device_name: "Máy macos",
    }] });
    render(<MachinePanel />);
    await waitFor(() => expect(screen.getByTestId("waiting-hint-ej_l").textContent).toContain("Việc này ở máy macos."));
    expect(screen.queryByTestId("waiting-retry-ej_l")).toBeNull();
  });

  it("asks to sign in first when the company sign-in has run out (#3301)", async () => {
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [{ job_id: "ej_s", kind: "file_list", degrade_reason: "folder_needed" }] });
    ipc.deviceJobPickFolder.mockClear();
    ipc.companySignIn.mockResolvedValueOnce("sign_in_again");
    render(<MachinePanel />);

    await waitFor(() => expect(screen.getByTestId("waiting-ej_s")).toBeTruthy());
    fireEvent.click(screen.getByTestId("waiting-retry-ej_s-folder"));
    fireEvent.click(await screen.findByTestId("company-sign-in-again"));
    await waitFor(() => expect(screen.queryByTestId("company-sign-in")).toBeNull());
    expect(ipc.deviceJobPickFolder).not.toHaveBeenCalled();
  });

  it("offers no retry for a reason the server will not re-queue", async () => {
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [{ job_id: "ej_x", degrade_reason: "extension_missing" }] });
    render(<MachinePanel />);

    await waitFor(() => expect(screen.getByTestId("waiting-ej_x")).toBeTruthy());
    expect(screen.queryByTestId("waiting-retry-ej_x")).toBeNull();
    expect(screen.getByTestId("waiting-hint-ej_x").textContent).toContain("tiện ích");
  });

  it("puts the last connection error into words, code kept for support", async () => {
    ipc.deviceStatus.mockResolvedValue({ ...LINKED, online: false, last_error: "policy_invalid:rollback" });
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [] });
    render(<MachinePanel />);

    await waitFor(() => expect(screen.getByTestId("device-last-error")).toBeTruthy());
    expect(screen.getByTestId("device-last-error").textContent).toBe(
      "Lần kết nối gần nhất lỗi: Chính sách của máy không hợp lệ. Cowork sẽ tự lấy lại khi kết nối. (mã: policy_invalid:rollback)",
    );
  });

  it("offers another folder when this one cannot be read, and says a refusal in words", async () => {
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({
      items: [{ job_id: "ej_n", kind: "file_list", degrade_reason: "too_many_files", step_id: "liet_ke" }],
    });
    ipc.deviceJobPickFolder.mockRejectedValue("invalid request: folder_name_unreadable");
    render(<MachinePanel />);

    await waitFor(() => expect(screen.getByTestId("waiting-ej_n").textContent).toContain("5.000"));
    expect(screen.getByTestId("waiting-hint-ej_n").textContent).toContain("bật quyền đọc, ghi và gửi tệp");
    fireEvent.click(screen.getByTestId("waiting-retry-ej_n-folder"));
    await waitFor(() => expect(screen.getByText(/Đổi tên thư mục rồi chọn lại/)).toBeTruthy());
  });

  it("finds a step that starts waiting while the tab is open", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      ipc.deviceStatus.mockResolvedValue(LINKED);
      ipc.deviceJobsWaiting.mockResolvedValue({ items: [] });
      render(<MachinePanel />);
      await waitFor(() => expect(screen.getByTestId("machine-panel")).toBeTruthy());
      ipc.deviceJobsWaiting.mockResolvedValue({
        items: [{ job_id: "ej_l", kind: "file_list", degrade_reason: "folder_needed", step_id: "liet_ke" }],
      });
      await vi.advanceTimersByTimeAsync(15_000);
      await waitFor(() => expect(screen.getByTestId("waiting-ej_l")).toBeTruthy());
    } finally {
      vi.useRealTimers();
    }
  });
});
