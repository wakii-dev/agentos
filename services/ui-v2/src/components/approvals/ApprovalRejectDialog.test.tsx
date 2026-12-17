/**
 * Hộp ghi chú của Từ chối (spec approval-mail-row-reject-note R-5, R-6): ghi chú bắt buộc ≥ 10 ký tự,
 * con trỏ ở sẵn trong ô, Huỷ / Esc chỉ đóng hộp này, lỗi server hiện trong hộp và giữ chữ đã gõ, đang gửi
 * thì khoá nút, nhớ chữ khi Huỷ và xoá khi đổi phiếu. Phần chồng lên hộp quyết định: xem
 * `ApprovalDecisionDialog.test.tsx`.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ApprovalRejectDialog } from "@/components/approvals/ApprovalRejectDialog";

type Props = Parameters<typeof ApprovalRejectDialog>[0];

const NOTE = "Sai người được cấp quyền, nhờ gửi lại.";

function setup(over: Partial<Props> = {}) {
  const onCancel = vi.fn();
  const onConfirm = vi.fn();
  const base: Props = { approvalId: "ap_1", open: true, onCancel, onConfirm };
  const view = render(<ApprovalRejectDialog {...base} {...over} />);
  const again = (next: Partial<Props>) => view.rerender(<ApprovalRejectDialog {...base} {...over} {...next} />);
  return { onCancel, onConfirm, rerender: again };
}

const noteBox = () => screen.getByRole("textbox", { name: /^Ghi chú/ }) as HTMLTextAreaElement;
const confirmBtn = () => screen.getByRole("button", { name: /^(Xác nhận từ chối|Đang gửi…)$/ }) as HTMLButtonElement;
const cancelBtn = () => screen.getByRole("button", { name: "Huỷ" }) as HTMLButtonElement;
const write = (value: string) => fireEvent.change(noteBox(), { target: { value } });

describe("ApprovalRejectDialog", () => {
  it("mở ⇒ hộp nhỏ tên «Từ chối phiếu», con trỏ ở sẵn trong ô, có sao đỏ + gợi ý ≥ 10 ký tự + lưu nhật ký", () => {
    setup();
    expect(screen.getByRole("dialog", { name: "Từ chối phiếu" })).toBeTruthy();
    expect(document.activeElement).toBe(noteBox());
    expect(noteBox().getAttribute("aria-invalid")).toBe("false");
    expect(noteBox().getAttribute("placeholder")).toBe("Nói rõ vì sao từ chối để người sau tra lại được.");
    expect(screen.getByText("Ít nhất 10 ký tự. Chỉ lưu ở nhật ký duyệt, không đăng lên Jira.")).toBeTruthy();
  });

  it("đóng (open=false) ⇒ không vẽ gì", () => {
    setup({ open: false });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it.each([["trống", ""], ["toàn khoảng trắng", "            "], ["dưới 10 ký tự sau khi bỏ khoảng trắng", "   ngắn thôi   "]])(
    "ghi chú %s ⇒ chặn, không gọi onConfirm, báo lỗi dưới ô, con trỏ về ô", (_name, value) => {
      const { onConfirm } = setup();
      write(value);
      fireEvent.click(confirmBtn());
      expect(onConfirm).not.toHaveBeenCalled();
      const err = screen.getByText(/Từ chối cần ghi chú ít nhất 10 ký tự/);
      expect(err.getAttribute("role")).toBe("alert");
      expect(noteBox().getAttribute("aria-invalid")).toBe("true");
      expect(noteBox().getAttribute("aria-describedby")).toContain(err.id);
      expect(document.activeElement).toBe(noteBox());
    });

  it("đủ 10 ký tự ⇒ lỗi tự tắt, Xác nhận gọi onConfirm đúng một lần với chữ đã trim", () => {
    const { onConfirm } = setup();
    fireEvent.click(confirmBtn());
    expect(screen.getByText(/Từ chối cần ghi chú/)).toBeTruthy();
    write(`  ${NOTE}  `);
    expect(screen.queryByText(/Từ chối cần ghi chú/)).toBeNull();
    fireEvent.click(confirmBtn());
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(onConfirm).toHaveBeenCalledWith(NOTE);
  });

  it("đúng 10 ký tự là đủ; 9 ký tự thì không", () => {
    const { onConfirm } = setup();
    write("123456789");
    fireEvent.click(confirmBtn());
    expect(onConfirm).not.toHaveBeenCalled();
    write("1234567890");
    fireEvent.click(confirmBtn());
    expect(onConfirm).toHaveBeenCalledWith("1234567890");
  });

  it("Huỷ và Esc chỉ gọi onCancel, không gọi onConfirm", () => {
    const { onCancel, onConfirm } = setup();
    write(NOTE);
    fireEvent.click(cancelBtn());
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onCancel).toHaveBeenCalledTimes(2);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("lỗi server ⇒ hiện trong hộp, chữ đã gõ còn nguyên, hộp còn mở", () => {
    const { rerender } = setup();
    write(NOTE);
    rerender({ errorMessage: "Phiếu này đã được người khác quyết định." });
    expect(screen.getByText("Phiếu này đã được người khác quyết định.").getAttribute("role")).toBe("alert");
    expect(noteBox().value).toBe(NOTE);
    expect(screen.getByRole("dialog", { name: "Từ chối phiếu" })).toBeTruthy();
  });

  it("đang gửi ⇒ cả hai nút khoá, bấm không gọi gì, Esc không đóng", () => {
    const { onCancel, onConfirm } = setup({ deciding: true });
    expect(confirmBtn().disabled).toBe(true);
    expect(confirmBtn().textContent).toBe("Đang gửi…");
    expect(cancelBtn().disabled).toBe(true);
    fireEvent.click(confirmBtn());
    fireEvent.click(cancelBtn());
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onConfirm).not.toHaveBeenCalled();
    expect(onCancel).not.toHaveBeenCalled();
  });

  it("nhớ chữ khi Huỷ (đóng rồi mở lại cùng phiếu); đổi approvalId ⇒ xoá", () => {
    const { rerender } = setup();
    write(NOTE);
    rerender({ open: false });
    expect(screen.queryByRole("dialog")).toBeNull();
    rerender({ open: true });
    expect(noteBox().value).toBe(NOTE);
    expect(document.activeElement).toBe(noteBox());
    rerender({ approvalId: "ap_2" });
    expect(noteBox().value).toBe("");
  });

  it("mở lại sau khi đóng ⇒ lỗi ghi chú cũ không còn treo", () => {
    const { rerender } = setup();
    fireEvent.click(confirmBtn());
    expect(screen.getByText(/Từ chối cần ghi chú/)).toBeTruthy();
    rerender({ open: false });
    rerender({ open: true });
    expect(screen.queryByText(/Từ chối cần ghi chú/)).toBeNull();
  });
});
