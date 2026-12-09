/**
 * TD-0531 — bản ghi hội thoại phải đọc được bằng trình đọc màn hình.
 *
 * Đỏ khi gỡ bản sửa: bỏ `role="log"` ⇒ test đầu đỏ; bỏ vùng thông báo ⇒ test thứ hai
 * đỏ (lượt trả lời xong mà không ai được báo). Câu đang stream KHÔNG được đọc (mỗi
 * mảnh chữ một lần đọc chen ngang là tệ hơn không đọc).
 */
import { beforeAll, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import type { TeachSamplePreview } from "@/lib/teachApi";
import { TeachChatPanel, type TeachChatPanelProps } from "@/components/teach/TeachChatPanel";

function renderChat(overrides: Partial<TeachChatPanelProps> = {}) {
  const props: TeachChatPanelProps = {
    turns: [], sending: false, pendingQuestion: null, suggestions: [], toolNote: "",
    canUndo: false, error: null, onSend: vi.fn(), onUndo: vi.fn(), samples: [], uploading: false, onFiles: vi.fn(), ...overrides,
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
        error={null} onSend={vi.fn()} onUndo={vi.fn()} samples={[]} uploading={false} onFiles={vi.fn()}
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


const SAMPLE: TeachSamplePreview = { slot: "s1", filename: "sao-ke.csv", columns: ["ref", "so_tien"], rows: [{ ref: "TX-1", so_tien: 10 }] };
/** R-A6: vùng kéo file lớn chỉ hiện lần đầu; câu "Ví dụ" giữ nguyên chữ và chỉ để đọc (OQ-2). */
describe("TeachChatPanel — trạng thái lần đầu (R-A6)", () => {
  beforeAll(() => {
    Element.prototype.scrollIntoView = vi.fn();
  });
  it("chưa tin nhắn, chưa file ⇒ có vùng kéo lớn; câu Ví dụ là văn bản, không phải nút", () => {
    renderChat();
    expect(screen.getByText("Kéo file mẫu vào đây")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Chọn file từ máy" })).toBeTruthy();
    const example = screen.getByText(/Ví dụ:/);
    expect(example.closest("button")).toBeNull();
    expect(example.textContent).toContain("Mỗi sáng đối soát sổ phụ ngân hàng với sổ nội bộ, lệch quá 1.000 đồng thì báo tôi.");
    // Chỉ một ô chọn file, và chưa có chip "Thêm file" (vùng lớn đã làm việc đó).
    expect(document.querySelectorAll("input#teach-sample-files")).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Thêm file" })).toBeNull();
  });
  it("có một tin nhắn ⇒ vùng lớn biến mất, còn chip Thêm file", () => {
    renderChat({ turns: [{ role: "user", content: "đối soát" }] });
    expect(screen.queryByText("Kéo file mẫu vào đây")).toBeNull();
    expect(screen.getByRole("button", { name: "Thêm file" })).toBeTruthy();
    expect(document.querySelectorAll("input#teach-sample-files")).toHaveLength(1);
  });
  it("có file ⇒ vùng lớn biến mất, còn chip của file", () => {
    renderChat({ samples: [SAMPLE] });
    expect(screen.queryByText("Kéo file mẫu vào đây")).toBeNull();
    expect(screen.getByRole("button", { name: /sao-ke\.csv/ })).toBeTruthy();
  });
  it("vùng lớn không thêm vùng cuộn mới: chỉ log chat có overflow-y-auto", () => {
    renderChat();
    const panel = screen.getByRole("region", { name: "Trò chuyện dạy việc" });
    expect(panel.querySelectorAll('[class*="overflow-y-auto"]')).toHaveLength(1);
  });
});
