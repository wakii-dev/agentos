/**
 * TD-0531 — bản ghi hội thoại phải đọc được bằng trình đọc màn hình.
 *
 * Đỏ khi gỡ bản sửa: bỏ `role="log"` ⇒ test đầu đỏ; bỏ vùng thông báo ⇒ test thứ hai
 * đỏ (lượt trả lời xong mà không ai được báo). Câu đang stream KHÔNG được đọc (mỗi
 * mảnh chữ một lần đọc chen ngang là tệ hơn không đọc).
 */
import { beforeAll, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { TeachChatPanel, type TeachChatPanelProps } from "@/components/teach/TeachChatPanel";

function renderChat(overrides: Partial<TeachChatPanelProps> = {}) {
  const props: TeachChatPanelProps = {
    turns: [], sending: false, pendingQuestion: null, suggestions: [], toolNote: "",
    canUndo: false, error: null, onSend: vi.fn(), onUndo: vi.fn(), ...overrides,
  };
  return render(<TeachChatPanel {...props} />);
}

describe("TeachChatPanel — a11y của bản ghi", () => {
  // jsdom không có `scrollIntoView` (panel cuộn tới lượt mới nhất mỗi lần render).
  beforeAll(() => {
    Element.prototype.scrollIntoView = vi.fn();
  });

  it("bản ghi là role=log có nhãn, và không tự đọc từng mảnh chữ", () => {
    renderChat({ turns: [{ role: "user", content: "đối soát sổ phụ" }] });
    const log = screen.getByRole("log", { name: "Bản ghi hội thoại" });
    expect(log.getAttribute("aria-live")).toBe("off");
    expect(log.textContent).toContain("đối soát sổ phụ");
  });

  it("lượt trả lời đang stream ⇒ im; xong ⇒ thông báo polite đúng câu trả lời", () => {
    const user = { role: "user" as const, content: "đối soát sổ phụ" };
    const { rerender } = renderChat({
      sending: true, turns: [user, { role: "assistant", content: "Mình hiểu", streaming: true }],
    });
    const announcer = screen.getByTestId("teach-chat-announcer");
    expect(announcer.getAttribute("aria-live")).toBe("polite");
    expect(announcer.textContent).toBe("");

    rerender(
      <TeachChatPanel
        turns={[user, { role: "assistant", content: "Mình hiểu là đối soát.", streaming: false }]}
        sending={false} pendingQuestion={null} suggestions={[]} toolNote="" canUndo={false}
        error={null} onSend={vi.fn()} onUndo={vi.fn()}
      />,
    );
    expect(screen.getByTestId("teach-chat-announcer").textContent).toBe("Trả lời: Mình hiểu là đối soát.");
  });
});

/** jsdom không có layout: khẳng định các class chặn min-content kéo main vượt 390px (#1649). */
describe("TeachChatPanel — bố cục mobile (#1649)", () => {
  beforeAll(() => {
    Element.prototype.scrollIntoView = vi.fn();
  });

  it("panel, ô nhập và nút Gửi co được trong cột grid (min-w-0, nút shrink-0)", () => {
    renderChat();
    const textarea = screen.getByRole("textbox");
    expect(textarea.className).toContain("min-w-0");
    expect(screen.getByRole("region", { name: "Trò chuyện dạy việc" }).className).toContain("min-w-0");
    expect(screen.getByRole("button", { name: "Gửi" }).className).toContain("shrink-0");
  });
});

