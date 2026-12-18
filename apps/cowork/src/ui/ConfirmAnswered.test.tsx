/** A confirm card takes one answer, and says which (#3300). */
import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, type Transport } from "../api";
import type { ConfirmCard } from "../cards";
import type { CoworkTurn } from "../conversationsTransport";
import type { UiFrame } from "../api";
import { SAMPLES } from "../test/samples";
import { CardView } from "./CardView";
import { type CoworkChat, useCoworkChat } from "./useCoworkChat";

vi.mock("../ipc", () => ({ runPickUpload: vi.fn() }));
afterEach(cleanup);

const CARD = SAMPLES.confirm as ConfirmCard;

function Harness({ transport, onChat }: { transport: Transport; onChat?: (chat: CoworkChat) => void }) {
  const chat = useCoworkChat(transport);
  onChat?.(chat);
  return <CardView card={CARD} chat={chat} onReview={vi.fn()} />;
}

const withChat = (chat: Transport["chat"]) => ({ chat }) as unknown as Transport;

describe("an answered confirm card", () => {
  it.each([
    ["confirm-submit", "Đã xác nhận"],
    ["confirm-cancel", "Đã huỷ"],
  ])("swaps its buttons for the answer at once (%s)", async (button, text) => {
    let finish = () => {};
    const send = vi.fn(() => new Promise<void>((done) => { finish = done; }));
    render(<Harness transport={withChat(send)} />);

    fireEvent.click(screen.getByTestId(button));
    expect(screen.getByTestId("confirm-answered").textContent).toBe(text);
    await act(async () => finish());  // the turn ends: the buttons used to come back here

    expect(screen.getByTestId("confirm-answered").textContent).toBe(text);
    expect(screen.queryByTestId("confirm-submit")).toBeNull();
    expect(screen.queryByTestId("confirm-cancel")).toBeNull();
    expect(send).toHaveBeenCalledTimes(1);
  });

  it("gives the buttons back when the answer was refused", async () => {
    render(<Harness transport={withChat(vi.fn().mockRejectedValue(new ApiError(503, "bận")))} />);
    await act(async () => { fireEvent.click(screen.getByTestId("confirm-submit")); });
    expect(screen.getByTestId("confirm-submit")).toHaveProperty("disabled", false);
    expect(screen.queryByTestId("confirm-answered")).toBeNull();
  });

  const card = (data: unknown) => ({ type: "data-chat_card", data }) as unknown as UiFrame;

  it("gives them back when the answer asks for a permission first, also later", async () => {
    const send = vi.fn((_req: unknown, _key: unknown, onFrame: (f: UiFrame) => void) => {
      onFrame(card(SAMPLES.permission_request));
      return Promise.resolve();
    });
    render(<Harness transport={withChat(send as unknown as Transport["chat"])} />);
    await act(async () => { fireEvent.click(screen.getByTestId("confirm-submit")); });
    expect(screen.getByTestId("confirm-submit")).toBeTruthy();
  });

  it("keeps the answer when the stream breaks after the run started", async () => {
    const send = vi.fn((_req: unknown, _key: unknown, onFrame: (f: UiFrame) => void) => {
      onFrame(card(SAMPLES.run_status));
      return Promise.reject(new Error("mất mạng"));
    });
    render(<Harness transport={withChat(send as unknown as Transport["chat"])} />);
    await act(async () => { fireEvent.click(screen.getByTestId("confirm-submit")); });
    expect(screen.getByTestId("confirm-answered")).toBeTruthy();
  });

  it.each([["Đồng ý", "approve"], ["Thôi", "cancel"], ["Đã gửi biểu mẫu", undefined]])(
    "is still answered in a reopened conversation (%s)", (stored, decision) => {
      const row = (seq: number, role: CoworkTurn["role"], text: string, answers: string | null, cards: unknown[] = []) => ({
        turn_id: `ctu_${seq}`, seq, role, text, answers_turn_id: answers, created_at: "2026-12-16T10:00:00Z", cards,
      }) as unknown as CoworkTurn;
      const { result } = renderHook(() => useCoworkChat(withChat(vi.fn())));
      act(() => result.current.restore("conv_1", [
        row(1, "assistant", "", null, [CARD]), row(2, "user", stored, CARD.turn_id), row(3, "assistant", "Dạ", null),
      ], false));
      expect(result.current.decisions[CARD.turn_id]).toBe(decision);
      act(() => result.current.restore("conv_1", [
        row(1, "assistant", "", null, [CARD]), row(2, "user", stored, CARD.turn_id),
        row(3, "assistant", "Anh chị cho phép trang này trước", null, [SAMPLES.permission_request]),
      ], false));
      expect(result.current.decisions[CARD.turn_id]).toBeUndefined();
      act(() => result.current.reset());
      expect(result.current.decisions).toEqual({});
    });
});
