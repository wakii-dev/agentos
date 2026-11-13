/**
 * `Modal` — overlay dùng chung (focus-trap + Esc + aria-modal).
 *
 * TD-0581: effect focus/trap từng khai `[open, onClose]` làm deps. Người gọi gần như
 * luôn truyền `onClose` là closure mới mỗi lần render, nên MỖI ký tự gõ vào một ô mà
 * state nằm ở component cha làm effect chạy lại: cleanup trả focus về phần tử trước
 * đó, rồi focus nhảy về nút đầu tiên trong hộp ⇒ chỉ ký tự ĐẦU lọt vào ô. Test dưới
 * đỏ khi đưa `onClose` trở lại deps của effect.
 */
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Modal } from "@/components/sessions/Modal";

function ParentOwnsTheInput() {
  const [open, setOpen] = useState(true);
  const [value, setValue] = useState("");
  return (
    <>
      <p data-testid="state">{open ? "open" : "closed"}</p>
      {/* closure MỚI mỗi lần render — đúng cách người gọi thường viết */}
      <Modal open={open} onClose={() => setOpen(false)} title="Chuyển người sở hữu">
        <label htmlFor="to-sub">Người sở hữu mới</label>
        <input id="to-sub" value={value} onChange={(e) => setValue(e.target.value)} />
      </Modal>
    </>
  );
}

describe("Modal — size (#1746)", () => {
  it.each([["sm", "max-w-md"], ["lg", "max-w-4xl"], ["xl", "max-w-6xl"]] as const)("size=%s ⇒ %s", (size, cls) => {
    render(<Modal open onClose={() => undefined} title="Xem trước" size={size}><p>nội dung</p></Modal>);
    const dialog = screen.getByRole("dialog");
    expect(dialog.className).toContain(cls);
    for (const other of ["max-w-md", "max-w-4xl", "max-w-6xl"].filter((c) => c !== cls)) expect(dialog.className).not.toContain(other);
  });
});

describe("Modal", () => {
  it("không giành focus khỏi ô đang gõ khi người gọi truyền onClose mới mỗi lần render", async () => {
    const user = userEvent.setup();
    render(<ParentOwnsTheInput />);
    const input = screen.getByLabelText("Người sở hữu mới");
    await user.click(input);
    await user.type(input, "tax.lead");
    expect((input as HTMLInputElement).value).toBe("tax.lead");
    expect(document.activeElement).toBe(input);
  });

  it("Esc vẫn gọi onClose MỚI NHẤT của người gọi", async () => {
    const user = userEvent.setup();
    render(<ParentOwnsTheInput />);
    await user.type(screen.getByLabelText("Người sở hữu mới"), "a");
    await user.keyboard("{Escape}");
    expect(screen.getByTestId("state").textContent).toBe("closed");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("Modal lồng nhau (xem trước mở từ phiếu duyệt — run-form-inputs-image-preview R-6)", () => {
  it("Esc chỉ đóng modal mở SAU CÙNG; đóng xong thì modal dưới nhận Esc lại", () => {
    const outer = vi.fn();
    const inner = vi.fn();
    const tree = (innerOpen: boolean) => (
      <Modal open onClose={outer} title="Phiếu"><Modal open={innerOpen} onClose={inner} title="Xem trước">x</Modal></Modal>
    );
    const { rerender } = render(tree(false));
    rerender(tree(true));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(inner).toHaveBeenCalledTimes(1);
    expect(outer).not.toHaveBeenCalled();
    rerender(tree(false));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(outer).toHaveBeenCalledTimes(1);
  });
});
