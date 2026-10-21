/**
 * Bóng chat của Tím — các delta v2 được port (spec kb-v2-port T-17):
 *  - URL trong câu trả lời bấm được (R-14, `Linkify`), mở tab mới, không `innerHTML`;
 *  - lượt "không xác minh được" (`verdict = verify_failed`) hiện nhãn giữ lại, chữ mờ;
 *  - lượt `T0_action`: nhãn "Việc cần thao tác" nhưng KHÔNG có thẻ nghỉ phép của v2
 *    (ngoài phạm vi port — việc thao tác thuộc Cổng ý định, ADR-0064) và KHÔNG có câu
 *    "chưa kết nối" do FE tự viết (backend không gửi `next_step` trên `done`).
 */
import type { ReactNode } from "react";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { ChatBubble } from "@/components/kb/ChatBubble";
import { TIER_ACTION } from "@/lib/kbTypes";

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={client}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>
  );
}

const REPLY = "Tím chưa thực hiện được thay anh chị việc này.";

describe("ChatBubble — liên kết bấm được (R-14)", () => {
  it("URL trong câu trả lời là thẻ <a> mở tab mới, an toàn", () => {
    render(wrap(
      <ChatBubble role="assistant" verdict="answered"
        text="Anh chị xem chi tiết tại https://qms.example.com/quy-trinh nhé." />,
    ));
    const link = screen.getByRole("link", { name: "https://qms.example.com/quy-trinh" });
    expect(link.getAttribute("href")).toBe("https://qms.example.com/quy-trinh");
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toContain("noopener");
  });
});

describe("ChatBubble — lượt bị giữ vì không xác minh được", () => {
  it("verify_failed ⇒ nhãn 'Không xác minh được'", () => {
    render(wrap(<ChatBubble role="assistant" verdict="verify_failed" text="Em chưa chắc chắn." />));
    expect(screen.getByText("Không xác minh được")).toBeTruthy();
  });
});

describe("ChatBubble — lượt thao tác (T0_action) không có thẻ nghỉ phép của v2", () => {
  it("nhãn 'Việc cần thao tác', không có vùng 'Đăng ký nghỉ phép', không tự nói 'chưa kết nối'", () => {
    render(wrap(
      <ChatBubble role="assistant" text={REPLY} verdict="abstained" tier={TIER_ACTION} />,
    ));
    expect(screen.getByText("Việc cần thao tác")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Đăng ký nghỉ phép" })).toBeNull();
    expect(screen.queryByText(/chưa kết nối/)).toBeNull();
  });
});
