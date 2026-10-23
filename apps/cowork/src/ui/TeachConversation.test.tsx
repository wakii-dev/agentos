/**
 * TeachConversation (cowork-teach-ux-3 A1/C1): câu hỏi còn chờ hiện như bóng tô
 * màu trong luồng chat; khi đang chờ trả lời (busy) ô nhập + nút Gửi bị khoá để
 * người dùng không gửi chồng (chống câu trả lời turn cũ về sau turn mới).
 */
import { cleanup, fireEvent, render, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TeachLine } from "../teachLive";
import { TeachConversation } from "./TeachConversation";

afterEach(cleanup);

const line = (p: Partial<TeachLine>): TeachLine => ({ key: "k", who: "tim", text: "t", card: null, ...p });

describe("TeachConversation", () => {
  it("bóng câu hỏi (kind=question) có testid riêng để tô màu cảnh báo", () => {
    const { container } = render(
      <TeachConversation name="V" phase="" busy={false} onSend={vi.fn()}
        lines={[line({ key: "q1", kind: "question", text: "Áp lên cột nào?" })]} />,
    );
    const q = within(container).getByTestId("teach-line-question");
    expect(q.textContent).toContain("Áp lên cột nào?");
  });

  it("đang chờ trả lời (busy) → ô nhập + nút Gửi bị khoá, hiện 'Đang trả lời…'", () => {
    const onSend = vi.fn();
    const { container } = render(
      <TeachConversation name="V" phase="" busy onSend={onSend} lines={[]} />,
    );
    const q = within(container);
    expect((q.getByTestId("teach-message") as HTMLTextAreaElement).disabled).toBe(true);
    expect((q.getByTestId("teach-send") as HTMLButtonElement).disabled).toBe(true);
    expect(container.textContent).toContain("Đang trả lời");
    // Enter khi busy không gửi.
    fireEvent.keyDown(q.getByTestId("teach-message"), { key: "Enter" });
    expect(onSend).not.toHaveBeenCalled();
  });

  it("không busy → gửi được bằng nút", () => {
    const onSend = vi.fn();
    const { container } = render(
      <TeachConversation name="V" phase="" busy={false} onSend={onSend} lines={[]} />,
    );
    const q = within(container);
    fireEvent.change(q.getByTestId("teach-message"), { target: { value: "xin chào" } });
    fireEvent.click(q.getByTestId("teach-send"));
    expect(onSend).toHaveBeenCalledWith("xin chào");
  });
});
