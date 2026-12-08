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

describe("ChatBubble — tin tóm tắt tự động sau lượt chạy (kb-chat-run-recap R-5)", () => {
  it("autoSummary ⇒ nhãn 'Tóm tắt tự động' kèm nội dung tóm tắt", () => {
    render(wrap(<ChatBubble role="assistant" text="Đã đối soát xong 120 dòng." autoSummary messageId="kbm_r" />));
    expect(screen.getByText("Tóm tắt tự động")).toBeTruthy();
    expect(screen.getByText("Đã đối soát xong 120 dòng.")).toBeTruthy();
  });

  it("đối chứng: tin thường không có nhãn tóm tắt", () => {
    render(wrap(<ChatBubble role="assistant" text="Có." verdict="answered" messageId="kbm_1" />));
    expect(screen.queryByText("Tóm tắt tự động")).toBeNull();
  });
});

describe("ChatBubble — lượt tạm dừng (v2 R-41, OQ-20 / TD-2169)", () => {
  const NOTICE = "Trợ lý hỏi đáp đang tạm dừng.";

  it("lượt đang hiển thị (verdict paused): nhãn + đầu mối, không có 👍/👎", () => {
    render(wrap(
      <ChatBubble role="assistant" text={NOTICE} verdict="paused" tier="paused" contact="Phòng Nhân sự · ext 1010" messageId={null} />,
    ));
    expect(screen.getByText("Chatbot tạm dừng")).toBeTruthy();
    expect(screen.getByText("Phòng Nhân sự · ext 1010")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /hữu ích/i })).toBeNull();
  });

  it("hội thoại mở lại (verdict NULL, tier paused, có id): vẫn có nhãn và ẩn 👍/👎", () => {
    render(wrap(<ChatBubble role="assistant" text={NOTICE} verdict={null} tier="paused" messageId="kbm_9" />));
    expect(screen.getByText("Chatbot tạm dừng")).toBeTruthy();
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });

  it("đối chứng: lượt trả lời thường có id vẫn có nút đánh giá", () => {
    render(wrap(<ChatBubble role="assistant" text="Có." verdict="answered" tier="T2" messageId="kbm_1" />));
    expect(screen.queryAllByRole("button").length).toBeGreaterThan(0);
  });
});

describe("ChatBubble — đáp án chép đủ các mức theo bảng nguồn (#2789)", () => {
  it("dòng | … | nguyên văn ⇒ <table> có tiêu đề cột, chữ khác giữ nguyên", () => {
    render(wrap(
      <ChatBubble role="assistant" verdict="answered"
        text={"Mức hỗ trợ:\n| Đối tượng | Mức hỗ trợ |\n|---|---|\n| CBQL | 5 triệu đồng |\n| CBNV | 2 triệu đồng |"} />,
    ));
    const table = screen.getByRole("table");
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Đối tượng", "Mức hỗ trợ"]);
    expect(table.querySelectorAll("tbody tr")).toHaveLength(2);
    expect(screen.getByRole("cell", { name: "5 triệu đồng" })).toBeTruthy();
    expect(screen.getByText("Mức hỗ trợ:")).toBeTruthy();
    expect(screen.queryByText(/---/)).toBeNull();
  });

  it("đối chứng: câu trả lời không có bảng ⇒ không có <table>", () => {
    render(wrap(<ChatBubble role="assistant" verdict="answered" text={REPLY} />));
    expect(screen.queryByRole("table")).toBeNull();
  });
});

describe("ChatBubble — danh sách trong đáp án (#2820)", () => {
  it("dãy '- ' ⇒ <ul>, dãy '1. ' ⇒ <ol>; mục là chữ, không còn dấu '- ' thô", () => {
    render(wrap(
      <ChatBubble role="assistant" verdict="answered"
        text={"Hồ sơ gồm:\n- Đơn <b>đề nghị</b>\n- Bản sao CCCD\nCác bước:\n1. Nộp đơn\n2. Chờ duyệt"} />,
    ));
    const lists = screen.getAllByRole("list");
    expect(lists.map((l) => l.tagName)).toEqual(["UL", "OL"]);
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual(
      ["Đơn <b>đề nghị</b>", "Bản sao CCCD", "Nộp đơn", "Chờ duyệt"]);
    expect(lists[0].querySelector("b")).toBeNull();
    expect(screen.queryByText(/^- /)).toBeNull();
  });

  it("đối chứng: dấu trộn ⇒ không có danh sách, chữ giữ nguyên", () => {
    render(wrap(<ChatBubble role="assistant" verdict="answered" text={"- A\n• B"} />));
    expect(screen.queryByRole("list")).toBeNull();
  });
});
