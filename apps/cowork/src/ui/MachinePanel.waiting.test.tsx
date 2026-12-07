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
    onDeviceEvent: () => unlisten(),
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
  it("gives a missing folder grant its own words and buttons, not 'Tôi đã đăng nhập'", async () => {
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({
      items: [{ job_id: "ej_g", degrade_reason: "grant_miss", step_id: "s03_tai_bang_ke__device" }],
    });
    ipc.deviceJobRetry.mockResolvedValue({ ok: true });
    render(<MachinePanel />);

    await waitFor(() => expect(screen.getByTestId("waiting-ej_g")).toBeTruthy());
    const row = screen.getByTestId("waiting-ej_g").textContent ?? "";
    expect(row).toContain("Cần cấp quyền thư mục cho máy · bước s03_tai_bang_ke");
    expect(row).not.toContain("__device");
    expect(row).not.toContain("Tôi đã đăng nhập");

    fireEvent.click(screen.getByTestId("waiting-retry-ej_g-portal"));
    await waitFor(() => expect(ipc.portalOpen).toHaveBeenCalledWith("/devices"));
    expect(screen.getByTestId("waiting-retry-ej_g").textContent).toBe("Đã cấp quyền, chạy tiếp");
    fireEvent.click(screen.getByTestId("waiting-retry-ej_g"));
    await waitFor(() => expect(ipc.deviceJobRetry).toHaveBeenCalledWith("ej_g"));
    await waitFor(() => expect(screen.queryByTestId("waiting-ej_g")).toBeNull());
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
});
