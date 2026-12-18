/**
 * The two new surfaces of the window: "Máy này" and "Dạy việc".
 *
 * The host is mocked at the one door (`../ipc`), so these tests assert what a
 * person can see and press — including the two things that are easy to get
 * wrong and expensive to miss: the owner is required before activation, and a
 * shift waiting for a login can actually be resumed.
 */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DeviceNotice, DeviceStatus, RecordProgress } from "../ipc";
import { describeDevice, describeRecordEndedEarly, readWaitingJobs } from "../machine";
import { MachinePanel } from "./MachinePanel";
import { TeachPanel } from "./TeachPanel";

const LINKED: DeviceStatus = {
  linked: true,
  device_id: "dev_7c4ab9e1",
  status: "active",
  policy_version: 3,
  online: true,
  extension: true,
  jobs_in_flight: 0,
  local_runtime: true,
  last_error: null,
};

const UNLINKED: DeviceStatus = { ...LINKED, linked: false, device_id: null, status: null, online: false, extension: false };

/** Captures the host-event handlers so a test can push an event. */
const handlers: {
  device?: (status: DeviceStatus) => void;
  notice?: (notice: DeviceNotice) => void;
  progress?: (progress: RecordProgress) => void;
} = {};

const ipc = vi.hoisted(() => ({
  deviceStatus: vi.fn(),
  deviceLink: vi.fn(),
  deviceUnlink: vi.fn(),
  deviceJobsWaiting: vi.fn(),
  deviceJobRetry: vi.fn(), deviceJobContinue: vi.fn(), deviceQueue: vi.fn(() => Promise.resolve({ items: [] })),
  recordStart: vi.fn(),
  recordStop: vi.fn(),
  recordSave: vi.fn(),
  teachPickFiles: vi.fn(),
  teachStart: vi.fn(),
  teachAttach: vi.fn(),
  teachAttachSample: vi.fn(() => Promise.resolve({ ok: true })),
  teachDeleteSample: vi.fn(() => Promise.resolve({ ok: true })),
  portalOpen: vi.fn(() => Promise.resolve()),
  teachSend: vi.fn(),
  teachWorkers: vi.fn(),
  teachActivate: vi.fn(),
  teachPropose: vi.fn(() => Promise.resolve({ ok: true })),
  teachTrial: vi.fn(() => Promise.resolve({ ok: true, data: {} })),
  artifactDownloadUrl: vi.fn(() => Promise.resolve()),
  // Spec teach-recorded-workflow-e2e R-1/R-6: the live session's host commands.
  teachSessionsMine: vi.fn(() => Promise.resolve({ ok: true, data: [], page: 1, page_size: 20, total: 0 })),
  teachSessionGet: vi.fn((id: string) =>
    Promise.resolve({
      ok: true,
      data: { session_id: id, name: "Việc", phase: "recruit", status: "draft", draft_version: 1, last_event_seq: 0, chat_history: [] as unknown[] } as Record<string, unknown>,
    }),
  ),
  teachEventsSubscribe: vi.fn(() => Promise.resolve({ stream_id: "ev_1" })),
  teachStepRecordings: vi.fn(() => Promise.resolve({ steps: [] })),
  recordingStepsGet: vi.fn(),
  testReplayStart: vi.fn(),
  testReplayGet: vi.fn(),
}));

vi.mock("../ipc", async () => {
  const unlisten = () => Promise.resolve(() => {});
  return {
    ...ipc,
    onAuthEvent: () => Promise.resolve(() => {}), onDeviceEvent: (handler: (status: DeviceStatus) => void) => {
      handlers.device = handler;
      return unlisten();
    },
    onDeviceNotice: (handler: (notice: DeviceNotice) => void) => {
      handlers.notice = handler;
      return unlisten();
    },
    onRecordProgress: (handler: (progress: RecordProgress) => void) => {
      handlers.progress = handler;
      return unlisten();
    },
    onFilesDropped: () => unlisten(),
    onStreamChunk: () => unlisten(),
    onStreamEnd: () => unlisten(),
  };
});

afterEach(cleanup);

describe("readWaitingJobs", () => {
  it("reads both shapes the route may answer with and skips rows with no id", () => {
    expect(readWaitingJobs({ items: [{ job_id: "ej_1", degrade_reason: "login_required" }] })).toMatchObject([
      { job_id: "ej_1", kind: undefined, degrade_reason: "login_required", step_id: null, run_id: null, workflow_name: null },
    ]);
    // R-16: the shift a waiting job belongs to travels, so it can be watched live.
    expect(readWaitingJobs({ items: [{ job_id: "ej_3", run_id: "run_9" }] })[0]?.run_id).toBe("run_9");
    expect(readWaitingJobs([{ job_id: "ej_2" }])).toHaveLength(1);
    expect(readWaitingJobs({ items: [{ step_id: "s" }, { job_id: "" }] })).toEqual([]);
    expect(readWaitingJobs(null)).toEqual([]);
  });
});

describe("describeDevice", () => {
  it.each([
    [null, "Đang kiểm tra máy này…"],
    [UNLINKED, "Máy này chưa được liên kết"],
    [{ ...LINKED, status: "pending" }, "Đang chờ quản trị duyệt máy này"],
    [{ ...LINKED, status: "revoked" }, "Máy này đã bị thu hồi"],
    [{ ...LINKED, online: false }, "Đã liên kết · chưa kết nối"],
    [LINKED, "Đã liên kết · đang kết nối"],
  ])("says %j is %s", (status, expected) => {
    expect(describeDevice(status as DeviceStatus | null)).toBe(expected);
  });
});

describe("describeRecordEndedEarly", () => {
  it("names a closed tab, keeps unknown codes out of sight, and is silent on a normal stop", () => {
    expect(describeRecordEndedEarly("tab_closed", 4)).toBe(
      "Tab đang ghi đã bị đóng, nhưng 4 bước đã ghi vẫn được giữ lại.",
    );
    expect(describeRecordEndedEarly("attach_failed:x", 1)).toBe(
      "Phiên ghi đã dừng sớm, nhưng 1 bước đã ghi vẫn được giữ lại.",
    );
    expect(describeRecordEndedEarly(undefined, 3)).toBeNull();
  });
});

describe("Máy này", () => {
  it("offers the one link button when the machine is not linked yet", async () => {
    ipc.deviceStatus.mockResolvedValue(UNLINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [] });
    ipc.deviceLink.mockResolvedValue(LINKED);
    render(<MachinePanel />);

    await waitFor(() => expect(screen.getByTestId("device-link")).toBeTruthy());
    // Not linked ⇒ no recording surface: there is nothing to record against.
    expect(screen.queryByTestId("record-start")).toBeNull();

    fireEvent.click(screen.getByTestId("device-link"));
    await waitFor(() => expect(screen.getByTestId("device-unlink")).toBeTruthy());
    // One button, no pairing code typed in by the person.
    expect(ipc.deviceLink).toHaveBeenCalledWith();
    expect(screen.getByTestId("device-headline").textContent).toBe("Đã liên kết · đang kết nối");
  });

  it("follows the host's channel events rather than polling", async () => {
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [] });
    render(<MachinePanel />);
    await waitFor(() => expect(screen.getByTestId("device-online").textContent).toBe("Đang kết nối"));

    act(() => handlers.device?.({ ...LINKED, online: false, last_error: "transport:connect" }));
    expect(screen.getByTestId("device-online").textContent).toBe("Ngoại tuyến");
    expect(screen.getByTestId("device-last-error").textContent).toContain("transport:connect");
  });

  it("resumes the job the notice names when the person has signed in", async () => {
    // RED when the notice stops carrying job_id: the person would read
    // "cần đăng nhập" with no way to continue, which is DE O-4's whole point.
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [] });
    ipc.deviceJobRetry.mockResolvedValue({ ok: true });
    render(<MachinePanel />);
    await waitFor(() => expect(screen.getByTestId("machine-panel")).toBeTruthy());

    act(() =>
      handlers.notice?.({
        text: "Cần đăng nhập Hoá đơn điện tử",
        job_id: "ej_9f1c2d3e4a5b",
        reason: "login_required",
      }),
    );
    expect(screen.getByTestId("device-notice").textContent).toBe("Cần đăng nhập Hoá đơn điện tử");

    fireEvent.click(screen.getByTestId("notice-retry"));
    await waitFor(() => expect(ipc.deviceJobRetry).toHaveBeenCalledWith("ej_9f1c2d3e4a5b"));
    await waitFor(() => expect(screen.queryByTestId("device-notice")).toBeNull());
  });

  it("lists shifts that are still waiting after the notification is gone", async () => {
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({
      items: [{ job_id: "ej_a", degrade_reason: "login_required", step_id: "tai-bang-ke" }],
    });
    ipc.deviceJobRetry.mockResolvedValue({ ok: true });
    render(<MachinePanel />);

    await waitFor(() => expect(screen.getByTestId("waiting-ej_a")).toBeTruthy());
    expect(screen.getByTestId("waiting-ej_a").textContent).toContain("Cần anh chị đăng nhập");
    fireEvent.click(screen.getByTestId("waiting-retry-ej_a"));
    await waitFor(() => expect(screen.queryByTestId("waiting-ej_a")).toBeNull());
  });

  it("reports a recording that stopped for a login instead of claiming steps", async () => {
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [] });
    ipc.recordStart.mockResolvedValue({ status: "started" });
    ipc.recordStop.mockResolvedValue({ status: "login_required", notice: "Cần đăng nhập CQT" });
    render(<MachinePanel />);
    await waitFor(() => expect(screen.getByTestId("record-start")).toBeTruthy());

    fireEvent.change(screen.getByTestId("record-start-url"), {
      target: { value: "https://hoadondientu.gdt.gov.vn/" },
    });
    fireEvent.click(screen.getByTestId("record-start"));
    await waitFor(() => expect(screen.getByTestId("record-stop")).toBeTruthy());
    expect(ipc.recordStart).toHaveBeenCalledWith("https://hoadondientu.gdt.gov.vn/");

    fireEvent.click(screen.getByTestId("record-stop"));
    await waitFor(() =>
      expect(screen.getByTestId("machine-note").textContent).toBe("Cần đăng nhập CQT"),
    );
  });

  it("counts the steps when a recording finished", async () => {
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [] });
    ipc.recordStart.mockResolvedValue({ status: "started" });
    ipc.recordStop.mockResolvedValue({
      status: "success",
      steps: [{ seq: 0, action: "navigate" }, { seq: 1, action: "click" }],
    });
    ipc.recordSave.mockResolvedValue({ recording_id: "rec_abc123", version: 1 });
    render(<MachinePanel />);
    await waitFor(() => expect(screen.getByTestId("record-start")).toBeTruthy());
    fireEvent.click(screen.getByTestId("record-start"));
    await waitFor(() => expect(screen.getByTestId("record-stop")).toBeTruthy());
    // RED when the blank field is forwarded as "". The label says the start URL
    // is optional and the extension records the current tab without one, so
    // nothing may be sent — the host refuses an empty string, and this mock is
    // the only place that would otherwise hide it.
    expect(ipc.recordStart).toHaveBeenCalledWith(undefined);
    fireEvent.click(screen.getByTestId("record-stop"));
    await waitFor(() =>
      expect(screen.getByTestId("machine-note").textContent).toContain("Đã ghi 2 bước"),
    );
  });

  it("saves the recording with the read/write classification the host handed back (TD-0674)", async () => {
    // RED when the effect is not passed on: every recording would be saved
    // unclassified (⇒ write), so a download-only one could never run unasked.
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [] });
    ipc.recordStart.mockResolvedValue({ status: "started", recording: "ext-rec-r" });
    for (const [effect, expected] of [["read", "read"], ["write", "write"], ["maybe", undefined]]) {
      ipc.recordStop.mockResolvedValue({ status: "success", steps: [{ seq: 0, action: "download" }], effect });
      ipc.recordSave.mockResolvedValue({ recording_id: "rec_r", version: 1 });
      const view = render(<MachinePanel />);
      await waitFor(() => expect(screen.getByTestId("record-start")).toBeTruthy());
      fireEvent.click(screen.getByTestId("record-start"));
      await waitFor(() => expect(screen.getByTestId("record-stop")).toBeTruthy());
      ipc.recordSave.mockClear();
      fireEvent.click(screen.getByTestId("record-stop"));
      await waitFor(() => expect(ipc.recordSave).toHaveBeenCalled());
      expect(ipc.recordSave.mock.calls.at(-1)?.[0].effect).toBe(expected);
      view.unmount();
    }
  });

  it("saves the steps it just recorded instead of sending the person away", async () => {
    // The steps only exist on this machine. Before this was wired, the note
    // said "open the Recording studio on the Portal" for a recording that had
    // never been written anywhere — the capture was simply lost.
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [] });
    ipc.recordStart.mockResolvedValue({ status: "started", recording: "ext-rec-9" });
    ipc.recordStop.mockResolvedValue({
      status: "success",
      steps: [{ seq: 0, action: "navigate" }, { seq: 1, action: "click" }],
    });
    ipc.recordSave.mockResolvedValue({ recording_id: "rec_abc123", version: 2 });
    render(<MachinePanel />);
    await waitFor(() => expect(screen.getByTestId("record-start")).toBeTruthy());

    fireEvent.change(screen.getByTestId("record-start-url"), {
      target: { value: "https://hoadondientu.gdt.gov.vn/tra-cuu" },
    });
    fireEvent.click(screen.getByTestId("record-start"));
    await waitFor(() => expect(screen.getByTestId("record-stop")).toBeTruthy());
    fireEvent.click(screen.getByTestId("record-stop"));

    await waitFor(() => expect(ipc.recordSave).toHaveBeenCalled());
    const sent = ipc.recordSave.mock.calls.at(-1)?.[0];
    expect(sent.steps).toHaveLength(2);
    // The provisional owner pair, not a skill: there is no skill yet.
    expect(sent.skillId).toBeUndefined();
    expect(sent.teamSessionId).toBe("ext-rec-9");
    expect(sent.sourceKey).toBe("hoadondientu.gdt.gov.vn");
    // No classification from the host ⇒ none sent (the server treats it as write).
    expect(sent.effect).toBeUndefined();
    // And the person is told the recording exists, with its id.
    await waitFor(() =>
      expect(screen.getByTestId("machine-note").textContent).toContain("rec_abc123"),
    );
  });

  it("surfaces a failed save rather than claiming the recording was kept", async () => {
    ipc.deviceStatus.mockResolvedValue(LINKED);
    ipc.deviceJobsWaiting.mockResolvedValue({ items: [] });
    ipc.recordStart.mockResolvedValue({ status: "started", recording: "ext-rec-10" });
    ipc.recordStop.mockResolvedValue({
      status: "success",
      steps: [{ seq: 0, action: "navigate" }],
    });
    ipc.recordSave.mockRejectedValue(new Error("recording_invalid"));
    render(<MachinePanel />);
    await waitFor(() => expect(screen.getByTestId("record-start")).toBeTruthy());
    fireEvent.click(screen.getByTestId("record-start"));
    await waitFor(() => expect(screen.getByTestId("record-stop")).toBeTruthy());
    fireEvent.click(screen.getByTestId("record-stop"));

    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toContain("recording_invalid"),
    );
    // And it must not also claim the recording was kept.
    expect(screen.getByTestId("machine-note").textContent).not.toContain("Đã ghi");
  });

  describe("ghi thao tác trên tab mới", () => {
    const linked = () => {
      ipc.deviceStatus.mockResolvedValue(LINKED);
      ipc.deviceJobsWaiting.mockResolvedValue({ items: [] });
    };

    it("says which address the new tab opened when a start address was filled", async () => {
      linked();
      ipc.recordStart.mockResolvedValue({
        status: "started",
        recording: "ext-rec-1",
        tab_id: 42,
        url: "https://hoadondientu.gdt.gov.vn/",
      });
      render(<MachinePanel />);
      await waitFor(() => expect(screen.getByTestId("record-start")).toBeTruthy());
      fireEvent.change(screen.getByTestId("record-start-url"), {
        target: { value: "https://hoadondientu.gdt.gov.vn/" },
      });
      fireEvent.click(screen.getByTestId("record-start"));
      await waitFor(() => expect(screen.getByTestId("record-stop")).toBeTruthy());
      expect(screen.getByTestId("machine-note").textContent).toBe(
        "Đã mở https://hoadondientu.gdt.gov.vn/ trong tab mới của trình duyệt. Làm như thường rồi bấm “Dừng ghi”.",
      );
    });

    it("tells the person to type the address when the new tab is blank", async () => {
      linked();
      ipc.recordStart.mockResolvedValue({
        status: "started",
        recording: "ext-rec-2",
        tab_id: 43,
        url: "about:blank",
      });
      render(<MachinePanel />);
      await waitFor(() => expect(screen.getByTestId("record-start")).toBeTruthy());
      fireEvent.click(screen.getByTestId("record-start"));
      await waitFor(() => expect(screen.getByTestId("record-stop")).toBeTruthy());
      const note = screen.getByTestId("machine-note").textContent ?? "";
      expect(note).toBe(
        "Trình duyệt đã mở một tab mới — gõ địa chỉ trang cần làm, rồi làm như thường. Bấm “Dừng ghi” khi xong.",
      );
      // The tab id / about:blank are the host's codes, never shown.
      expect(note).not.toContain("about:blank");
    });

    it("counts recorded steps from record_progress and resets on the next start", async () => {
      linked();
      ipc.recordStart.mockResolvedValue({ status: "started", recording: "ext-rec-3" });
      ipc.recordStop.mockResolvedValue({ status: "success", steps: [{ seq: 0, action: "click" }] });
      ipc.recordSave.mockResolvedValue({ recording_id: "rec_p", version: 1 });
      render(<MachinePanel />);
      await waitFor(() => expect(screen.getByTestId("record-start")).toBeTruthy());
      fireEvent.click(screen.getByTestId("record-start"));
      await waitFor(() => expect(screen.getByTestId("record-stop")).toBeTruthy());
      expect(screen.getByTestId("record-progress").textContent).toBe("Đã ghi 0 bước");

      act(() => handlers.progress?.({ steps: 1, last_action: "navigate" }));
      act(() => handlers.progress?.({ steps: 3, last_action: "click" }));
      expect(screen.getByTestId("record-progress").textContent).toBe("Đã ghi 3 bước · vừa bấm");

      fireEvent.click(screen.getByTestId("record-stop"));
      await waitFor(() => expect(screen.getByTestId("record-start")).toBeTruthy());
      expect(screen.queryByTestId("record-progress")).toBeNull();
      // A new recording starts from zero, not from the last session's count.
      fireEvent.click(screen.getByTestId("record-start"));
      await waitFor(() => expect(screen.getByTestId("record-stop")).toBeTruthy());
      expect(screen.getByTestId("record-progress").textContent).toBe("Đã ghi 0 bước");
    });

    it("shows “Đang mở trình duyệt…” on the button while the start waits for Chrome", async () => {
      linked();
      let release: (value: unknown) => void = () => {};
      ipc.recordStart.mockReturnValue(new Promise((resolve) => (release = resolve)));
      render(<MachinePanel />);
      await waitFor(() => expect(screen.getByTestId("record-start")).toBeTruthy());
      fireEvent.click(screen.getByTestId("record-start"));
      const button = screen.getByTestId("record-start") as HTMLButtonElement;
      expect(button.textContent).toContain("Đang mở trình duyệt…");
      expect(button.disabled).toBe(true);
      await act(async () => release({ status: "started", recording: "ext-rec-4" }));
      await waitFor(() => expect(screen.getByTestId("record-stop")).toBeTruthy());
    });

    it("stays out of the recording state when the start is refused", async () => {
      linked();
      ipc.recordStart.mockRejectedValue(
        "invalid_request:record_failed:extension_not_connected",
      );
      render(<MachinePanel />);
      await waitFor(() => expect(screen.getByTestId("record-start")).toBeTruthy());
      fireEvent.click(screen.getByTestId("record-start"));
      await waitFor(() =>
        expect(screen.getByRole("alert").textContent).toContain("extension_not_connected"),
      );
      expect(screen.queryByTestId("record-stop")).toBeNull();
      expect(screen.queryByTestId("record-progress")).toBeNull();
      expect((screen.getByTestId("record-start") as HTMLButtonElement).textContent).toContain(
        "Bắt đầu ghi",
      );
    });

    it("stays out of the recording state on a reply that is not “started”", async () => {
      linked();
      ipc.recordStart.mockResolvedValue({ status: "failed", reason: "busy" });
      render(<MachinePanel />);
      await waitFor(() => expect(screen.getByTestId("record-start")).toBeTruthy());
      fireEvent.click(screen.getByTestId("record-start"));
      await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
      expect(screen.queryByTestId("record-stop")).toBeNull();
    });

    it("says the recording ended early in Chrome but the steps were kept", async () => {
      linked();
      ipc.recordStart.mockResolvedValue({ status: "started", recording: "ext-rec-5" });
      ipc.recordStop.mockResolvedValue({
        status: "success",
        steps: [{ seq: 0, action: "navigate" }, { seq: 1, action: "click" }],
        notice: "canceled_by_user",
      });
      ipc.recordSave.mockResolvedValue({ recording_id: "rec_e", version: 1 });
      render(<MachinePanel />);
      await waitFor(() => expect(screen.getByTestId("record-start")).toBeTruthy());
      fireEvent.click(screen.getByTestId("record-start"));
      await waitFor(() => expect(screen.getByTestId("record-stop")).toBeTruthy());
      fireEvent.click(screen.getByTestId("record-stop"));
      await waitFor(() => expect(ipc.recordSave).toHaveBeenCalled());
      await waitFor(() =>
        expect(screen.getByTestId("machine-note").textContent).toContain(
          "Anh chị đã huỷ ghi trên trình duyệt, nhưng 2 bước đã ghi vẫn được giữ lại.",
        ),
      );
      expect(screen.getByTestId("machine-note").textContent).not.toContain("canceled_by_user");
    });
  });
});

describe("Dạy việc", () => {
  it("starts a session: description goes with the requirement, input/output samples attach by slot", async () => {
    // Each pick returns one file; the block decides the filter + the slot.
    ipc.teachPickFiles
      .mockResolvedValueOnce([{ token: "tok_in", name: "sao-ke.xlsx", bytes: 11 }])
      .mockResolvedValueOnce([{ token: "tok_out", name: "ket-qua.xlsx", bytes: 12 }]);
    ipc.teachStart.mockResolvedValue({
      session_id: "sess_8f21ac9b",
      name: "Đối soát sổ phụ MB",
      analyze_status: "analyzing",
    });
    render(<TeachPanel />);

    fireEvent.change(screen.getByTestId("teach-name"), { target: { value: "Đối soát sổ phụ MB" } });
    fireEvent.change(screen.getByTestId("teach-description"), { target: { value: "mỗi sáng 8h" } });
    fireEvent.click(screen.getByTestId("teach-pick-input"));
    await waitFor(() => expect(screen.getByTestId("teach-file-input")).toBeTruthy());
    fireEvent.click(screen.getByTestId("teach-pick-output"));
    await waitFor(() => expect(screen.getByTestId("teach-file-output")).toBeTruthy());

    fireEvent.click(screen.getByTestId("teach-start"));
    await waitFor(() => expect(screen.getByTestId("teach-session-name")).toBeTruthy());
    // Description (not a document file) is the requirement; no doc token travels.
    expect(ipc.teachStart).toHaveBeenCalledWith("Đối soát sổ phụ MB", "mỗi sáng 8h", []);
    // RED when a sample is dropped or keyed to the wrong slot: input/output must
    // each reach the session under their own slot so the draft shows them.
    await waitFor(() => {
      expect(ipc.teachAttachSample).toHaveBeenCalledWith("sess_8f21ac9b", "input", "tok_in");
      expect(ipc.teachAttachSample).toHaveBeenCalledWith("sess_8f21ac9b", "output", "tok_out");
    });
  });

  it("without a description, Bắt đầu dạy stays disabled until both samples are present", async () => {
    ipc.teachPickFiles
      .mockResolvedValueOnce([{ token: "tok_in", name: "vao.xlsx", bytes: 11 }])
      .mockResolvedValueOnce([{ token: "tok_out", name: "ra.xlsx", bytes: 12 }]);
    render(<TeachPanel />);
    fireEvent.change(screen.getByTestId("teach-name"), { target: { value: "Việc" } });

    // No description, no files ⇒ blocked, reason names what is missing.
    expect(screen.getByTestId("teach-start")).toHaveProperty("disabled", true);
    expect(screen.getByTestId("teach-start-blocker").textContent).toContain("mô tả công việc");

    fireEvent.click(screen.getByTestId("teach-pick-input"));
    await waitFor(() => expect(screen.getByTestId("teach-file-input")).toBeTruthy());
    // Input only (no output) ⇒ still blocked, reason names the missing output.
    expect(screen.getByTestId("teach-start")).toHaveProperty("disabled", true);
    expect(screen.getByTestId("teach-start-blocker").textContent).toContain("đầu ra mẫu");

    fireEvent.click(screen.getByTestId("teach-pick-output"));
    await waitFor(() => expect(screen.getByTestId("teach-file-output")).toBeTruthy());
    // Input + output ⇒ allowed.
    expect(screen.getByTestId("teach-start")).toHaveProperty("disabled", false);
  });

  it("cannot activate without an owning digital worker", async () => {
    ipc.teachStart.mockResolvedValue({ session_id: "sess_1", name: "Việc", analyze_status: "ready" });
    // The session already has a built team (steps present), so the ONLY gate under
    // test here is the owner — not the "dựng đội trước" gate (that is R-3 below).
    ipc.teachSessionGet.mockResolvedValue({
      ok: true,
      data: {
        session_id: "sess_1", name: "Việc", phase: "propose", status: "draft",
        draft_version: 1, last_event_seq: 0, chat_history: [],
        team_proposal: { skills: [{ id: "s1", name: "Lấy dữ liệu", skill_type: "fetch" }] },
      },
    });
    ipc.teachWorkers.mockResolvedValue([
      { worker_id: "wrk_221b", display_name: "Kế toán Thuế", job_role: "Chuyên viên thuế", status: "active" },
    ]);
    ipc.teachActivate.mockResolvedValue({ ok: true, data: { workflow_id: "wf_1" } });
    render(<TeachPanel />);
    fireEvent.change(screen.getByTestId("teach-name"), { target: { value: "Việc" } });
    fireEvent.change(screen.getByTestId("teach-description"), { target: { value: "mô tả" } });
    fireEvent.click(screen.getByTestId("teach-start"));

    await waitFor(() => expect(screen.getByTestId("teach-activate")).toBeTruthy());
    // RED when the guard goes: activation would 422 with a pointer to
    // /worker_id, which a person cannot act on (ADR-0058).
    expect((screen.getByTestId("teach-activate") as HTMLButtonElement).disabled).toBe(true);

    // Giao cho nhân viên số → bước 3 (Chạy khi nào) mở; mặc định "Thủ công" nên
    // Kích hoạt bật ngay (manual không cần lịch).
    fireEvent.focus(screen.getByTestId("teach-worker"));
    fireEvent.change(screen.getByTestId("teach-worker"), { target: { value: "wrk_221b" } });
    await waitFor(() =>
      expect((screen.getByTestId("teach-activate") as HTMLButtonElement).disabled).toBe(false),
    );
    fireEvent.click(screen.getByTestId("teach-activate"));

    await waitFor(() =>
      expect(ipc.teachActivate).toHaveBeenCalledWith({
        sessionId: "sess_1",
        workerId: "wrk_221b",
        workflowName: "Việc",
        schedule: "",
        scheduleMode: "manual",
        scheduleSpec: undefined,
      }),
    );
    await waitFor(() => expect(screen.getByTestId("teach-note").textContent).toContain("Đã kích hoạt"));
  });

  it("builds the team before activation is allowed (R-2/R-3)", async () => {
    ipc.teachStart.mockResolvedValue({ session_id: "sess_p", name: "Việc", analyze_status: "analyzed" });
    ipc.teachWorkers.mockResolvedValue([
      { worker_id: "wrk_1", display_name: "Thủ quỹ", job_role: "", status: "active" },
    ]);
    // First hydrate: analyzed, understanding but NO steps. After propose + reload:
    // a built team (steps present).
    const analyzed = {
      ok: true,
      data: {
        session_id: "sess_p", name: "Việc", phase: "recruit", status: "draft",
        draft_version: 1, last_event_seq: 0, chat_history: [],
        analysis: { summary: "Mỗi sáng đối soát" },
      },
    };
    const built = {
      ok: true,
      data: {
        ...analyzed.data, phase: "propose",
        team_proposal: { skills: [{ id: "s1", name: "Lấy dữ liệu", skill_type: "fetch" }] },
      },
    };
    ipc.teachSessionGet.mockResolvedValue(analyzed);
    ipc.teachPropose.mockResolvedValue({ ok: true });
    render(<TeachPanel />);
    fireEvent.change(screen.getByTestId("teach-name"), { target: { value: "Việc" } });
    fireEvent.change(screen.getByTestId("teach-description"), { target: { value: "mô tả" } });
    fireEvent.click(screen.getByTestId("teach-start"));

    // No steps yet: "Kích hoạt" is blocked with the hint, and the build button reads "Dựng đội".
    await waitFor(() => expect(screen.getByTestId("teach-propose")).toBeTruthy());
    expect(screen.getByTestId("teach-propose").textContent).toContain("Tạo công việc");
    expect((screen.getByTestId("teach-activate") as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByTestId("teach-activate-hint").textContent).toContain("Cần tạo công việc");

    // Build the team → the next hydrate returns steps → "Kích hoạt" opens (with an owner).
    ipc.teachSessionGet.mockResolvedValue(built);
    fireEvent.click(screen.getByTestId("teach-propose"));
    await waitFor(() => expect(ipc.teachPropose).toHaveBeenCalledWith("sess_p"));
    await waitFor(() => expect(screen.getByTestId("teach-propose").textContent).toContain("Tạo lại công việc"));
    fireEvent.focus(screen.getByTestId("teach-worker"));
    fireEvent.change(screen.getByTestId("teach-worker"), { target: { value: "wrk_1" } });
    await waitFor(() =>
      expect((screen.getByTestId("teach-activate") as HTMLButtonElement).disabled).toBe(false),
    );
  });

  it("a rejected propose shows the server reason and re-enables the button (R-5)", async () => {
    ipc.teachStart.mockResolvedValue({ session_id: "sess_r5", name: "Việc", analyze_status: "analyzed" });
    ipc.teachSessionGet.mockResolvedValue({
      ok: true,
      data: {
        session_id: "sess_r5", name: "Việc", phase: "recruit", status: "draft",
        draft_version: 1, last_event_seq: 0, chat_history: [],
        analysis: { summary: "Mỗi sáng đối soát" },
      },
    });
    // The host already turned the problem+json into a status_{N}: reason string.
    ipc.teachPropose.mockRejectedValue("status_422:Phân tích đã đổi trong lúc dựng đội.");
    render(<TeachPanel />);
    fireEvent.change(screen.getByTestId("teach-name"), { target: { value: "Việc" } });
    fireEvent.change(screen.getByTestId("teach-description"), { target: { value: "mô tả" } });
    fireEvent.click(screen.getByTestId("teach-start"));

    await waitFor(() => expect(screen.getByTestId("teach-propose")).toBeTruthy());
    fireEvent.click(screen.getByTestId("teach-propose"));
    // The reason is shown, and the button is usable again (not stuck disabled).
    await waitFor(() => expect(document.body.textContent).toContain("Phân tích đã đổi"));
    await waitFor(() =>
      expect((screen.getByTestId("teach-propose") as HTMLButtonElement).disabled).toBe(false),
    );
  });

  it("tự động mỗi tháng cuối tháng gửi scheduleSpec có cấu trúc (R-2/R-4)", async () => {
    ipc.teachStart.mockResolvedValue({ session_id: "sess_2", name: "Việc", analyze_status: "ready" });
    ipc.teachSessionGet.mockResolvedValue({
      ok: true,
      data: {
        session_id: "sess_2", name: "Việc", phase: "propose", status: "draft",
        draft_version: 1, last_event_seq: 0, chat_history: [],
        team_proposal: { skills: [{ id: "s1", name: "Lấy dữ liệu", skill_type: "fetch" }] },
      },
    });
    ipc.teachWorkers.mockResolvedValue([
      { worker_id: "wrk_1", display_name: "Thủ quỹ", job_role: "", status: "active" },
    ]);
    ipc.teachActivate.mockResolvedValue({ ok: true, data: { workflow_id: "wf_2" } });
    render(<TeachPanel />);
    fireEvent.change(screen.getByTestId("teach-name"), { target: { value: "Việc" } });
    fireEvent.change(screen.getByTestId("teach-description"), { target: { value: "mô tả" } });
    fireEvent.click(screen.getByTestId("teach-start"));
    await waitFor(() => expect(screen.getByTestId("teach-worker")).toBeTruthy());

    // Giao người → bước 3 mở → chọn Tự động / Mỗi tháng / Cuối tháng (giờ mặc định 08:00).
    fireEvent.focus(screen.getByTestId("teach-worker"));
    await waitFor(() => expect(screen.getByRole("option", { name: /Thủ quỹ/ })).toBeTruthy());
    fireEvent.change(screen.getByTestId("teach-worker"), { target: { value: "wrk_1" } });
    fireEvent.click(screen.getByTestId("teach-runmode-auto"));
    fireEvent.change(screen.getByTestId("teach-freq"), { target: { value: "monthly" } });
    fireEvent.change(screen.getByTestId("teach-dom"), { target: { value: "last" } });

    await waitFor(() =>
      expect((screen.getByTestId("teach-activate") as HTMLButtonElement).disabled).toBe(false),
    );
    fireEvent.click(screen.getByTestId("teach-activate"));
    await waitFor(() =>
      expect(ipc.teachActivate).toHaveBeenCalledWith(
        expect.objectContaining({
          scheduleMode: "auto",
          scheduleSpec: { freq: "monthly", time: "08:00", dayOfMonth: "last" },
        }),
      ),
    );
  });

  it("sends a turn and shows it straight away", async () => {
    ipc.teachStart.mockResolvedValue({ session_id: "sess_3", name: "Việc", analyze_status: "ready" });
    ipc.teachSend.mockResolvedValue({ stream_id: "st_1" });
    // The requirement is the first stored turn: the panel hydrates it from the server.
    ipc.teachSessionGet.mockResolvedValueOnce({
      ok: true,
      data: {
        session_id: "sess_3", name: "Việc", phase: "recruit", status: "draft", draft_version: 1, last_event_seq: 0,
        chat_history: [{ role: "user", content: "mô tả", turn_id: "t0", phase: "recruit", ts: "2026-10-22T00:00:00Z" }],
      },
    });
    render(<TeachPanel />);
    fireEvent.change(screen.getByTestId("teach-name"), { target: { value: "Việc" } });
    fireEvent.change(screen.getByTestId("teach-description"), { target: { value: "mô tả" } });
    fireEvent.click(screen.getByTestId("teach-start"));
    await waitFor(() => expect(screen.getAllByTestId("teach-line-me")).toHaveLength(1));

    fireEvent.change(screen.getByTestId("teach-message"), { target: { value: "thêm cột mã CN" } });
    fireEvent.click(screen.getByTestId("teach-send"));
    await waitFor(() => expect(ipc.teachSend).toHaveBeenCalledWith("sess_3", "thêm cột mã CN"));
    expect(screen.getAllByTestId("teach-line-me").map((node) => node.textContent)).toEqual([
      "mô tả",
      "thêm cột mã CN",
    ]);
  });

  it("gỡ một file mẫu đã nạp gọi host theo slot + filename (R-1)", async () => {
    ipc.teachStart.mockResolvedValue({ session_id: "sess_4", name: "Việc", analyze_status: "ready" });
    // The draft the panel hydrates already holds one sample under its stable slot id.
    ipc.teachSessionGet.mockResolvedValue({
      ok: true,
      data: {
        session_id: "sess_4", name: "Việc", phase: "recruit", status: "draft",
        draft_version: 1, last_event_seq: 0, chat_history: [],
        uploaded_samples: [{ slot: "intake:input", filename: "sao-ke.xlsx", columns: ["Ngày"] }],
      } as never,
    });
    render(<TeachPanel />);
    fireEvent.change(screen.getByTestId("teach-name"), { target: { value: "Việc" } });
    fireEvent.change(screen.getByTestId("teach-description"), { target: { value: "mô tả" } });
    fireEvent.click(screen.getByTestId("teach-start"));

    const remove = await screen.findByRole("button", { name: "Gỡ dữ liệu mẫu sao-ke.xlsx" });
    fireEvent.click(remove);
    // RED when the slot id is dropped or the filename is not forwarded: the
    // delete must name the SAME stable slot the draft projected (intake:input).
    await waitFor(() =>
      expect(ipc.teachDeleteSample).toHaveBeenCalledWith("sess_4", "intake:input", "sao-ke.xlsx"),
    );
  });

  it("mở phiên hiện tại trên portal theo đúng path (R-4)", async () => {
    ipc.portalOpen.mockClear();
    ipc.teachStart.mockResolvedValue({ session_id: "sess_5", name: "Việc", analyze_status: "ready" });
    // A clean session with an empty draft → the empty-state's single "Mở trên portal".
    ipc.teachSessionGet.mockResolvedValue({
      ok: true,
      data: { session_id: "sess_5", name: "Việc", phase: "recruit", status: "draft", draft_version: 1, last_event_seq: 0, chat_history: [] },
    });
    render(<TeachPanel />);
    fireEvent.change(screen.getByTestId("teach-name"), { target: { value: "Việc" } });
    fireEvent.change(screen.getByTestId("teach-description"), { target: { value: "mô tả" } });
    fireEvent.click(screen.getByTestId("teach-start"));

    const open = await screen.findByTestId("teach-open-portal");
    fireEvent.click(open);
    // RED when the portal path drifts from nav.ts TEACH_PATH (/workflows/new).
    await waitFor(() => expect(ipc.portalOpen).toHaveBeenCalledWith("/workflows/new/sess_5"));
  });

  // Helper: một phiên đã dựng đội (có bước) + 1 nhân viên, bắt đầu + render.
  const builtData = (id: string, extra: Record<string, unknown> = {}) => ({
    ok: true,
    data: {
      session_id: id, name: "Việc", phase: "propose", status: "draft",
      draft_version: 1, last_event_seq: 0, chat_history: [],
      team_proposal: { skills: [{ id: "s1", name: "Lấy dữ liệu", skill_type: "fetch" }], ...extra },
    },
  });
  const startBuilt = (id: string) => {
    ipc.teachStart.mockResolvedValue({ session_id: id, name: "Việc", analyze_status: "ready" });
    ipc.teachWorkers.mockResolvedValue([{ worker_id: "wrk_1", display_name: "Thủ quỹ", job_role: "", status: "active" }]);
    render(<TeachPanel />);
    fireEvent.change(screen.getByTestId("teach-name"), { target: { value: "Việc" } });
    fireEvent.change(screen.getByTestId("teach-description"), { target: { value: "mô tả" } });
    fireEvent.click(screen.getByTestId("teach-start"));
  };

  it("còn câu hỏi quy tắc chặn → khoá Kích hoạt + hiện lý do; câu hỏi hiện trong khung chat (A3/A1)", async () => {
    ipc.teachSessionGet.mockResolvedValue(builtData("sess_rq", { rule_questions: [{ question: "Áp lên cột nào?", blocking: true }] }));
    startBuilt("sess_rq");
    await waitFor(() => expect(screen.getByTestId("teach-line-question").textContent).toContain("Áp lên cột nào?"));
    fireEvent.focus(screen.getByTestId("teach-worker"));
    fireEvent.change(screen.getByTestId("teach-worker"), { target: { value: "wrk_1" } });
    expect(screen.getByTestId("teach-rulequestion-gate").textContent).toContain("1 câu hỏi về quy tắc");
    expect((screen.getByTestId("teach-activate") as HTMLButtonElement).disabled).toBe(true);
  });

  it("sau khi kích hoạt hiện thẻ 'Đã kích hoạt' cạnh nút (D1)", async () => {
    ipc.teachSessionGet.mockResolvedValue(builtData("sess_act"));
    ipc.teachActivate.mockResolvedValue({ ok: true, data: { workflow_id: "wf_1" } });
    startBuilt("sess_act");
    await waitFor(() => expect(screen.getByTestId("teach-worker")).toBeTruthy());
    fireEvent.focus(screen.getByTestId("teach-worker"));
    fireEvent.change(screen.getByTestId("teach-worker"), { target: { value: "wrk_1" } });
    await waitFor(() => expect((screen.getByTestId("teach-activate") as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByTestId("teach-activate"));
    await waitFor(() => expect(screen.getByTestId("teach-activated").textContent).toContain("Đã kích hoạt"));
  });

  it("chạy thử (tùy chọn) Mode A → gọi host teach_trial + hiện kết quả; không chạy vẫn kích hoạt được (F)", async () => {
    ipc.teachSessionGet.mockResolvedValue(builtData("sess_tr"));
    ipc.teachTrial.mockResolvedValue({ ok: true, data: { overall_status: "pass", results: [{ skill_id: "s1", skill_name: "Lấy dữ liệu", status: "pass", output_summary: "12 dòng" }] } });
    startBuilt("sess_tr");
    fireEvent.click(await screen.findByTestId("teach-trial-run"));
    await waitFor(() => expect(ipc.teachTrial).toHaveBeenCalledWith("sess_tr"));
    await waitFor(() => expect(screen.getByTestId("teach-trial-overall").textContent).toContain("các bước đều chạy được"));
  });
});
