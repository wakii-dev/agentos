/**
 * TeachPanel ↔ app: phiên đang mở được báo lên app để sống qua lần chuyển tab
 * (spec cowork-teach-record-step R-6). Đỏ khi gỡ `onSessionChange`: "Máy này"
 * sẽ không quay lại được đúng phiên dạy dở.
 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { TeachPanel } from "./TeachPanel";

const ipc = vi.hoisted(() => ({
  teachStart: vi.fn(() => Promise.resolve({ session_id: "sess_keep", name: "Việc", analyze_status: "analyzing" })),
  teachPickFiles: vi.fn(() => Promise.resolve([])),
  teachAttachSample: vi.fn(() => Promise.resolve({ ok: true })),
  teachSessionsMine: vi.fn(() => Promise.resolve({ ok: true, data: [], page: 1, page_size: 20, total: 0 })),
  teachSessionGet: vi.fn((id: string) =>
    Promise.resolve({
      ok: true,
      data: { session_id: id, name: "Việc", phase: "recruit", status: "draft",
        draft_version: 1, last_event_seq: 0, chat_history: [] as unknown[] },
    }),
  ),
  teachEventsSubscribe: vi.fn(() => Promise.resolve({ stream_id: "ev_1" })),
  teachStepRecordings: vi.fn(() => Promise.resolve({ steps: [] })),
  teachSend: vi.fn(),
  teachDeleteSample: vi.fn(),
  teachWorkers: vi.fn(() => Promise.resolve([])),
  teachPropose: vi.fn(),
  teachActivate: vi.fn(),
  teachTrial: vi.fn(),
  artifactDownloadUrl: vi.fn(),
  portalOpen: vi.fn(),
}));

vi.mock("../ipc", () => ({
  ...ipc,
  onFilesDropped: () => Promise.resolve(() => {}),
}));
vi.mock("./TeachDeviceSteps", () => ({ TeachDeviceSteps: () => null }));

afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("TeachPanel session hand-off (record-step R-6)", () => {
  it("reports null on mount, then the new session id once started", async () => {
    const onSessionChange = vi.fn<(id: string | null) => void>();
    render(<TeachPanel onSessionChange={onSessionChange} />);
    await waitFor(() => expect(onSessionChange).toHaveBeenCalledWith(null));

    fireEvent.change(screen.getByTestId("teach-name"), { target: { value: "Việc" } });
    fireEvent.change(screen.getByTestId("teach-description"), { target: { value: "mỗi sáng" } });
    fireEvent.click(screen.getByTestId("teach-start"));
    // The app is told the id — what lets "Máy này" round-trip back to this session.
    await waitFor(() => expect(onSessionChange).toHaveBeenCalledWith("sess_keep"));
  });

  it("reports the id it was opened with (a deep link / app re-open)", async () => {
    const onSessionChange = vi.fn<(id: string | null) => void>();
    render(<TeachPanel openRequest={{ sessionId: "sess_reopen", nonce: 1 }} onSessionChange={onSessionChange} />);
    await waitFor(() => expect(onSessionChange).toHaveBeenCalledWith("sess_reopen"));
  });
});
