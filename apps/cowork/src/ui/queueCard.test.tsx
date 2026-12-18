/**
 * "Việc trên máy này": the line the host keeps for the machine's browser, and the
 * one button a person presses after typing the code a page asked for.
 *
 * The host is mocked at its one door (`../ipc`). What is asserted is what a
 * person can see and press: who is running, who waits and in what place, that
 * "Tôi đã nhập xong" exists only for a job stopped on a code, and that the
 * banner and the waiting list say the right thing for each reason.
 */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DeviceNotice, DeviceStatus } from "../ipc";
import {
  describeQueueCounts,
  describeQueueState,
  waitingAction,
  describeWaiting,
  readQueue,
} from "../machine";
import { LoginPrompt } from "./LoginPrompt";
import { MachinePanel } from "./MachinePanel";
import { QUEUE_POLL_MS, QueueCard } from "./QueueCard";

const LINKED: DeviceStatus = {
  linked: true,
  device_id: "dev_7c4ab9e1",
  status: "active",
  policy_version: 3,
  online: true,
  extension: true,
  jobs_in_flight: 1,
  local_runtime: false,
  last_error: null,
};

const handlers: { notice?: (notice: DeviceNotice) => void } = {};

const ipc = vi.hoisted(() => ({
  deviceStatus: vi.fn(),
  deviceJobsWaiting: vi.fn(),
  deviceJobRetry: vi.fn(),
  deviceQueue: vi.fn(),
  deviceJobContinue: vi.fn(),
}));

vi.mock("../ipc", async () => {
  const unlisten = () => Promise.resolve(() => {});
  return {
    ...ipc,
    onDeviceEvent: () => unlisten(), onAuthEvent: () => unlisten(),
    onDeviceNotice: (handler: (notice: DeviceNotice) => void) => {
      handlers.notice = handler;
      return unlisten();
    },
    onRecordProgress: () => unlisten(),
  };
});

const ROWS = [
  { job_id: "ej_run", label: "doc-sao-ke", site: "online.bank.test", state: "running", position: null, waiting_for_person: false },
  { job_id: "ej_w1", label: "tra-cuu-don", site: "ecom.test", state: "waiting", position: 1, waiting_for_person: false },
  { job_id: "ej_w2", label: "cap-nhat-so-lieu", site: null, state: "waiting", position: 2, waiting_for_person: false },
];

beforeEach(() => {
  ipc.deviceStatus.mockResolvedValue(LINKED);
  ipc.deviceJobsWaiting.mockResolvedValue({ items: [] });
  ipc.deviceQueue.mockResolvedValue({ items: ROWS });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe("reading the host's queue", () => {
  it("keeps well-formed rows, drops rows it cannot place, and accepts a bare array", () => {
    expect(readQueue({ items: ROWS })).toHaveLength(3);
    expect(readQueue(ROWS)).toHaveLength(3);
    expect(
      readQueue({ items: [{ label: "x", state: "running" }, { job_id: "ej_x", state: "sleeping" }, null] }),
    ).toEqual([]);
    expect(readQueue({ items: "nope" })).toEqual([]);
    expect(readQueue(undefined)).toEqual([]);
  });

  it("says who is doing what", () => {
    const [run, first, second] = readQueue({ items: ROWS });
    expect(describeQueueState(run)).toBe("Đang làm");
    expect(describeQueueState(first)).toBe("Chờ #1");
    expect(describeQueueState(second)).toBe("Chờ #2");
    expect(describeQueueState({ ...run, waiting_for_person: true })).toBe("Chờ anh chị nhập mã");
    expect(describeQueueCounts([run, first, second])).toBe("1 đang làm · 2 đang chờ");
    expect(describeQueueCounts([first])).toBe("1 đang chờ");
  });

  it.each([
    ["login_required", "Tôi đã đăng nhập"],
    ["manual_input_required", "Chạy lại"],
    ["queue_timeout", "Chạy lại"],
    ["queue_full", "Chạy lại"],
  ])("labels the button of a %s shift %s", (reason, label) => {
    // RED when every reason says "đăng nhập": a person who never logged out would
    // be told to confirm a login they did not do.
    expect(waitingAction({ job_id: "ej_1", degrade_reason: reason }).resume).toBe(label);
    expect(describeWaiting({ job_id: "ej_1", degrade_reason: reason, step_name: "Tải bảng kê" })).toContain("Tải bảng kê");
  });
});

describe("the card", () => {
  it("draws nothing while the machine has nothing in line", async () => {
    ipc.deviceQueue.mockResolvedValue({ items: [] });
    render(<QueueCard />);
    await waitFor(() => expect(ipc.deviceQueue).toHaveBeenCalled());
    expect(screen.queryByTestId("queue-card")).toBeNull();
  });

  it("shows the running job and the line, in order", async () => {
    render(<QueueCard />);
    await waitFor(() => expect(screen.getByTestId("queue-card")).toBeTruthy());
    expect(screen.getByTestId("queue-counts").textContent).toBe("1 đang làm · 2 đang chờ");
    expect(screen.getByTestId("queue-ej_run").getAttribute("data-state")).toBe("running");
    expect(screen.getByTestId("queue-ej_w1").textContent).toContain("Chờ #1");
    expect(screen.getByTestId("queue-ej_w2").textContent).toContain("Chờ #2");
    // No job is stopped on a code, so no "Tôi đã nhập xong" anywhere.
    expect(screen.queryByTestId("queue-continue-ej_run")).toBeNull();
  });

  it("re-reads on its own, and stops when it is gone", async () => {
    vi.useFakeTimers();
    const { unmount } = render(<QueueCard />);
    await vi.advanceTimersByTimeAsync(0);
    const first = ipc.deviceQueue.mock.calls.length;
    await vi.advanceTimersByTimeAsync(QUEUE_POLL_MS);
    expect(ipc.deviceQueue.mock.calls.length).toBeGreaterThan(first);

    unmount();
    const after = ipc.deviceQueue.mock.calls.length;
    await vi.advanceTimersByTimeAsync(QUEUE_POLL_MS * 3);
    expect(ipc.deviceQueue.mock.calls.length).toBe(after);
  });

  it("lets the person say the code is typed — only for the job that stopped on it", async () => {
    ipc.deviceQueue.mockResolvedValue({
      items: [{ ...ROWS[0], waiting_for_person: true }, ROWS[1]],
    });
    ipc.deviceJobContinue.mockResolvedValue({ status: "continued" });
    const continued: string[] = [];
    render(<QueueCard onContinued={(jobId) => continued.push(jobId)} />);
    await waitFor(() => expect(screen.getByTestId("queue-continue-ej_run")).toBeTruthy());
    expect(screen.getByTestId("queue-ej_run").textContent).toContain("Cowork không đọc, không lưu mã");
    expect(screen.queryByTestId("queue-continue-ej_w1")).toBeNull();

    fireEvent.click(screen.getByTestId("queue-continue-ej_run"));
    await waitFor(() => expect(ipc.deviceJobContinue).toHaveBeenCalledWith("ej_run"));
    await waitFor(() => expect(continued).toEqual(["ej_run"]));
  });

  it("reports a refused continue instead of looking done", async () => {
    ipc.deviceQueue.mockResolvedValue({ items: [{ ...ROWS[0], waiting_for_person: true }] });
    ipc.deviceJobContinue.mockRejectedValue("invalid_request:continue_failed:not_waiting");
    const errors: string[] = [];
    const continued: string[] = [];
    render(<QueueCard onError={(message) => errors.push(message)} onContinued={(id) => continued.push(id)} />);
    await waitFor(() => expect(screen.getByTestId("queue-continue-ej_run")).toBeTruthy());
    fireEvent.click(screen.getByTestId("queue-continue-ej_run"));
    await waitFor(() => expect(errors).toEqual(["invalid_request:continue_failed:not_waiting"]));
    expect(continued).toEqual([]);
  });
});

describe("in the Máy này panel", () => {
  it("sits under the device card of a linked machine, and not for an unlinked one", async () => {
    render(<MachinePanel />);
    await waitFor(() => expect(screen.getByTestId("queue-card")).toBeTruthy());

    cleanup();
    ipc.deviceStatus.mockResolvedValue({ ...LINKED, linked: false });
    render(<MachinePanel />);
    await waitFor(() => expect(screen.getByTestId("device-link")).toBeTruthy());
    expect(screen.queryByTestId("queue-card")).toBeNull();
  });

  it("does not offer a retry for a job that is still waiting for the code", async () => {
    // The job is running; the retry endpoint would refuse it (`Chỉ việc đang chờ`).
    ipc.deviceQueue.mockResolvedValue({ items: [{ ...ROWS[0], waiting_for_person: true }] });
    render(<MachinePanel />);
    await waitFor(() => expect(screen.getByTestId("queue-continue-ej_run")).toBeTruthy());

    act(() =>
      handlers.notice?.({
        text: "Cần nhập mã xác nhận trên online.bank.test để chạy tiếp bước doc-sao-ke.",
        job_id: "ej_run",
        reason: "manual_input_waiting",
      }),
    );
    expect(screen.getByTestId("device-notice").textContent).toContain("Cần nhập mã xác nhận");
    expect(screen.queryByTestId("notice-retry")).toBeNull();
  });

  it("offers 'Chạy lại' for a shift parked because nobody typed the code", async () => {
    ipc.deviceQueue.mockResolvedValue({ items: [] });
    ipc.deviceJobRetry.mockResolvedValue({ ok: true });
    render(<MachinePanel />);
    await waitFor(() => expect(screen.getByTestId("machine-panel")).toBeTruthy());

    act(() =>
      handlers.notice?.({ text: "Chưa nhập mã xác nhận", job_id: "ej_parked", reason: "manual_input_required" }),
    );
    expect(screen.getByTestId("notice-retry").textContent).toBe("Chạy lại");
    fireEvent.click(screen.getByTestId("notice-retry"));
    await waitFor(() => expect(ipc.deviceJobRetry).toHaveBeenCalledWith("ej_parked"));
  });
});

describe("the banner above the chat", () => {
  async function raise(notice: DeviceNotice) {
    render(<LoginPrompt onOpen={() => {}} />);
    await waitFor(() => expect(handlers.notice).toBeDefined());
    act(() => handlers.notice?.(notice));
  }

  it.each(["login_required", "manual_input_waiting", "manual_input_required", "queue_timeout", "queue_full"])(
    "shows a %s notice",
    async (reason) => {
      await raise({ text: "Một việc đang chờ", job_id: "ej_1", reason });
      expect(screen.getByTestId("login-prompt").getAttribute("data-reason")).toBe(reason);
      expect(screen.getByTestId("login-prompt").textContent).toContain("Một việc đang chờ");
    },
  );

  it.each([null, "approval_timeout", "unsupported_kind"])("ignores a %s notice", async (reason) => {
    await raise({ text: "Không phải của banner này", job_id: "ej_1", reason });
    expect(screen.queryByTestId("login-prompt")).toBeNull();
  });
});
