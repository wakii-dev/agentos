import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { EgressBindingsPanel } from "@/components/approvals/EgressBindingsPanel";
import type { Approval } from "@/lib/approvalsApi";

const HASH = "a1b2c3d4e5f60718293a4b5c6d7e8f90";

function approvalWith(bindings: unknown): Approval {
  return {
    approval_id: "ap_x",
    run_id: "run_x",
    step_id: "reply",
    status: "pending",
    payload: { title: "Trả lời bình luận", egress_bindings: bindings },
  };
}

describe("EgressBindingsPanel (R-6/R-7)", () => {
  it("hiện đích, người nhận, nội dung và cờ 'Nội dung từ bên ngoài' khi external_content=true", () => {
    render(
      <EgressBindingsPanel
        approval={approvalWith([
          {
            step_id: "reply",
            server: "SAMPLE-social",
            tool: "reply_comment",
            content_hash: HASH,
            external_content: true,
            audience: "public",
            arguments: { message: "Cảm ơn anh chị đã góp ý" },
          },
        ])}
      />,
    );
    const card = screen.getByRole("listitem", { name: "Lần gửi tới SAMPLE-social.reply_comment" });
    expect(within(card).getByText("SAMPLE-social.reply_comment")).toBeTruthy();
    expect(within(card).getByText("Công khai")).toBeTruthy();
    expect(within(card).getByText("Cảm ơn anh chị đã góp ý")).toBeTruthy();
    expect(within(card).getByText("Nội dung từ bên ngoài")).toBeTruthy();
    expect(within(card).getByLabelText(/^Nội dung từ bên ngoài: .*không tin cậy/)).toBeTruthy();
    expect(within(card).getByText(HASH.slice(0, 12))).toBeTruthy();
  });

  it("KHÔNG hiện cờ khi external_content=false; audience 'none' bị ẩn; 'direct' có nhãn", () => {
    const { rerender } = render(
      <EgressBindingsPanel
        approval={approvalWith([
          { step_id: "s", server: "SAMPLE-crm", tool: "update", content_hash: HASH,
            external_content: false, audience: "none", arguments: { note: "ok" } },
        ])}
      />,
    );
    expect(screen.queryByText("Nội dung từ bên ngoài")).toBeNull();
    expect(screen.queryByText(/Người nhận/)).toBeNull();
    rerender(
      <EgressBindingsPanel
        approval={approvalWith([
          { step_id: "s", server: "SAMPLE-chat", tool: "send_dm", content_hash: HASH,
            external_content: false, audience: "direct", arguments: {} },
        ])}
      />,
    );
    expect(screen.getByText("Tin nhắn tới một người")).toBeTruthy();
  });

  it("render tham số dưới dạng CHỮ — '<script>' hiện nguyên văn, không thành phần tử", () => {
    const evil = '<script>alert("x")</script><img src=x onerror=alert(1)>';
    const { container } = render(
      <EgressBindingsPanel
        approval={approvalWith([
          { step_id: "s", server: "SAMPLE-social", tool: "post", content_hash: HASH,
            external_content: true, arguments: { message: evil, meta: { tags: ["a"] } } },
        ])}
      />,
    );
    expect(screen.getByText(evil)).toBeTruthy();
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    // Giá trị không phải chuỗi in JSON (người duyệt thấy cấu trúc).
    expect(screen.getByText(/"tags"/)).toBeTruthy();
  });

  it("hiện '(đã rút gọn)' khi arguments_truncated", () => {
    render(
      <EgressBindingsPanel
        approval={approvalWith([
          { step_id: "s", server: "SAMPLE-social", tool: "post", content_hash: HASH,
            external_content: false, arguments: { message: "phần đầu…" }, arguments_truncated: true },
        ])}
      />,
    );
    expect(screen.getByText(/\(đã rút gọn\)/)).toBeTruthy();
  });

  it("phiếu cũ (chỉ có hash) vẫn hiện đích + mã nội dung + cờ, báo không có bản xem", () => {
    render(
      <EgressBindingsPanel
        approval={approvalWith([
          { step_id: "s", server: "SAMPLE-social", tool: "post", content_hash: HASH, external_content: true },
        ])}
      />,
    );
    expect(screen.getByText("SAMPLE-social.post")).toBeTruthy();
    expect(screen.getByText(/không kèm bản xem nội dung/)).toBeTruthy();
    expect(screen.getByText("Nội dung từ bên ngoài")).toBeTruthy();
  });

  it("không có egress_bindings (hoặc sai hình dạng) ⇒ không render gì", () => {
    const { container, rerender } = render(<EgressBindingsPanel approval={approvalWith(undefined)} />);
    expect(container.innerHTML).toBe("");
    rerender(<EgressBindingsPanel approval={approvalWith("not-a-list")} />);
    expect(container.innerHTML).toBe("");
  });
});
