/**
 * H8 (cowork-sheet-row-enrich): attach ONE spreadsheet in the chat — pick it
 * with the host's picker or drop it on the chat column, see a removable chip,
 * and send it as an `attachment` turn. The host is mocked at its one door.
 */
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ChatRequest, Transport } from "../api";
import type { OfferedFile } from "../ipc";
import { ChatPanel } from "./ChatPanel";
import { STALE_CONVERSATION, attachErrorCode, chipLabel, describeAttachError } from "./ChatAttach";
import { useCoworkChat } from "./useCoworkChat";

const drops: { chat?: (files: OfferedFile[], error: string | null) => void; drag?: (over: boolean) => void } = {};

const ipc = vi.hoisted(() => ({
  chatAttach: vi.fn(),
  teachPickFiles: vi.fn(),
}));

vi.mock("../ipc", () => ({
  ...ipc,
  isDesktopHost: () => true,
  onChatFilesDropped: (handler: (files: OfferedFile[], error: string | null) => void) => {
    drops.chat = handler;
    return Promise.resolve(() => {});
  },
  onChatDrag: (handler: (over: boolean) => void) => {
    drops.drag = handler;
    return Promise.resolve(() => {});
  },
}));

const LINKS: OfferedFile = { token: "tok_a1", name: "danh-sach-link.xlsx", bytes: 2048 };
const READY = { attachmentId: "att_0123456789abcdef", filename: "danh-sach-link.xlsx", bytes: 2048 };

function transport() {
  const sent: ChatRequest[] = [];
  const t = {
    decisionMode: "native_window",
    chat: vi.fn(async (body: ChatRequest) => void sent.push(body)),
    runEvents: vi.fn(), approvals: vi.fn(), review: vi.fn(), decide: vi.fn(), openPortal: vi.fn(),
  } as unknown as Transport;
  return { t, sent };
}

function mount() {
  const { t, sent } = transport();
  const hook = renderHook(() => useCoworkChat(t));
  const view = render(<ChatPanel chat={hook.result.current} onReview={vi.fn()} />);
  const rerender = () => view.rerender(<ChatPanel chat={hook.result.current} onReview={vi.fn()} />);
  return { hook, sent, rerender };
}

beforeEach(() => {
  Element.prototype.scrollTo = vi.fn();
  ipc.chatAttach.mockReset();
  ipc.teachPickFiles.mockReset();
});
afterEach(cleanup);

describe("chat attach", () => {
  it("picks with the host's TABLE picker, uploads into this conversation, shows a chip that can be removed", async () => {
    ipc.teachPickFiles.mockResolvedValue([LINKS]);
    ipc.chatAttach.mockResolvedValue(READY);
    const { hook } = mount();
    expect(screen.getByLabelText("Đính kèm bảng tính")).toBeTruthy();
    // RED when the marker goes: the host's drop would be routed to Dạy việc.
    expect(screen.getByTestId("chat-column").getAttribute("data-drop-zone")).toBe("chat");

    fireEvent.click(screen.getByTestId("chat-attach"));
    await waitFor(() => expect(screen.getByTestId("chat-attach-chip").textContent).toBe("danh-sach-link.xlsx · 2 KB"));
    expect(ipc.teachPickFiles).toHaveBeenCalledWith("table");
    expect(ipc.chatAttach).toHaveBeenCalledWith("tok_a1", hook.result.current.conversationId());

    fireEvent.click(screen.getByLabelText("Bỏ tệp danh-sach-link.xlsx"));
    expect(screen.queryByTestId("chat-attach-chip")).toBeNull();
  });

  it("says what went wrong in plain Vietnamese and leaves no chip", async () => {
    ipc.teachPickFiles.mockResolvedValue([LINKS]);
    ipc.chatAttach.mockRejectedValue({ code: "file_too_large", message: "file_too_large:40000000" });
    mount();
    fireEvent.click(screen.getByTestId("chat-attach"));
    await waitFor(() => expect(screen.getByTestId("chat-attach-error").textContent).toContain("Tệp quá lớn"));
    expect(screen.queryByTestId("chat-attach-chip")).toBeNull();
  });

  it("stays quiet when the person just closes the picker", async () => {
    ipc.teachPickFiles.mockRejectedValue("host:file_dialog_cancelled");
    mount();
    fireEvent.click(screen.getByTestId("chat-attach"));
    await act(async () => {});
    expect(screen.queryByTestId("chat-attach-error")).toBeNull();
  });

  it("sends ONE attachment turn carrying the typed words, then clears the chip", async () => {
    ipc.teachPickFiles.mockResolvedValue([LINKS]);
    ipc.chatAttach.mockResolvedValue(READY);
    const { sent, hook, rerender } = mount();
    fireEvent.click(screen.getByTestId("chat-attach"));
    await waitFor(() => expect(screen.getByTestId("chat-attach-chip")).toBeTruthy());

    fireEvent.change(screen.getByTestId("chat-input"), { target: { value: "  điền số lượt thích giúp em " } });
    fireEvent.click(screen.getByTestId("chat-send"));
    await waitFor(() => expect(sent).toHaveLength(1));
    // RED when the composer sends a text turn instead: the server never sees the file.
    expect(sent[0]?.message).toEqual({
      kind: "attachment", attachment_id: "att_0123456789abcdef", text: "điền số lượt thích giúp em",
    });
    expect(sent[0]?.conversation_id).toBe(hook.result.current.conversationId());
    rerender();
    expect(screen.queryByTestId("chat-attach-chip")).toBeNull();
    expect(screen.getByTestId("chat-user").textContent).toContain("Tệp đính kèm: danh-sach-link.xlsx");
  });

  it("can send the attachment with no words, and not at all while it uploads", async () => {
    ipc.teachPickFiles.mockResolvedValue([LINKS]);
    let finish!: (a: typeof READY) => void;
    ipc.chatAttach.mockReturnValue(new Promise((res) => (finish = res)));
    const { sent } = mount();
    fireEvent.click(screen.getByTestId("chat-attach"));
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Đang tải danh-sach-link.xlsx lên"));
    expect((screen.getByTestId("chat-send") as HTMLButtonElement).disabled).toBe(true);
    await act(async () => finish(READY));
    expect((screen.getByTestId("chat-send") as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(screen.getByTestId("chat-send"));
    await waitFor(() => expect(sent[0]?.message).toEqual({ kind: "attachment", attachment_id: "att_0123456789abcdef" }));
  });

  it("takes a drop on the chat column, lights the column while dragging, and keeps only the first file", async () => {
    ipc.chatAttach.mockResolvedValue(READY);
    mount();
    await waitFor(() => expect(drops.chat).toBeDefined());
    act(() => drops.drag?.(true));
    expect(screen.getByTestId("chat-drop-hint")).toBeTruthy();
    act(() => drops.chat?.([LINKS, { ...LINKS, token: "tok_b2", name: "b.csv" }], null));
    expect(screen.queryByTestId("chat-drop-hint")).toBeNull();
    await waitFor(() => expect(screen.getByTestId("chat-attach-chip")).toBeTruthy());
    expect(ipc.chatAttach).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("chat-attach-error").textContent).toContain("Mỗi lần chỉ gửi được một tệp");
  });

  it("refuses an attachment uploaded into a conversation that has since been reset", async () => {
    ipc.teachPickFiles.mockResolvedValue([LINKS]);
    ipc.chatAttach.mockResolvedValue(READY);
    const { sent, hook, rerender } = mount();
    fireEvent.click(screen.getByTestId("chat-attach"));
    await waitFor(() => expect(screen.getByTestId("chat-attach-chip")).toBeTruthy());
    act(() => hook.result.current.reset());
    rerender();
    fireEvent.click(screen.getByTestId("chat-send"));
    await waitFor(() => expect(screen.getByTestId("chat-attach-error").textContent).toBe(STALE_CONVERSATION));
    expect(sent).toHaveLength(0);
  });
});

describe("attach copy", () => {
  it.each([
    [{ code: "unsupported_format", message: "x" }, "Chỉ đính kèm được bảng tính"],
    [{ code: "token_expired", message: "x" }, "hết hạn"],
    ["too_many_files", "thả từng bảng tính một"],
    ["host:whatever", "Chưa tải tệp lên được"],
  ])("%j ⇒ %s", (error, expected) => {
    expect(describeAttachError(error)).toContain(expected);
  });

  it("reads both error shapes and sizes the chip in KB", () => {
    expect(attachErrorCode({ code: "file_too_large", message: "m" })).toBe("file_too_large");
    expect(attachErrorCode("not_authenticated")).toBe("not_authenticated");
    expect(chipLabel("a.csv", 10)).toBe("a.csv · 1 KB");
  });
});
