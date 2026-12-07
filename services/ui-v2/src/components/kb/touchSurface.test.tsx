/**
 * Bề mặt cảm ứng (trang chat nhúng trong WebView): ô ngày gốc, nút gửi của thẻ rộng hết hàng và
 * composer dạng gọn. Web (không bật cờ) phải giữ nguyên DatePicker + composer đầy đủ.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import fixture from "@/lib/__fixtures__/kb-form-card.json";
import { ChatComposer } from "@/components/kb/ChatComposer";
import { IntentFormCard } from "@/components/kb/IntentFormCard";
import { TouchSurfaceContext } from "@/components/kb/touchSurface";
import { TypedRunField } from "@/components/runs/TypedRunField";
import type { KbFormCard } from "@/lib/kbTypes";
import type { WorkflowInput } from "@/lib/types";

const DATE_INPUT: WorkflowInput = { name: "from_date", label: "Từ ngày", type: "date", required: true };
const SCOPES = [{ id: 13, label: "Long Châu · Vaccine", business_unit: "vaccine", is_own: true }];

function wrap(touch: boolean, children: ReactNode) {
  return (
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TouchSurfaceContext.Provider value={touch}>{children}</TouchSurfaceContext.Provider>
      </MemoryRouter>
    </QueryClientProvider>
  );
}

function dateField(touch: boolean, onChange = vi.fn()) {
  render(wrap(touch, <TypedRunField input={DATE_INPUT} value="" error={null} onChange={onChange} />));
  return onChange;
}

describe("ô ngày trên bề mặt cảm ứng", () => {
  it("bật cờ ⇒ ô ngày gốc type=date, giá trị ra là ISO yyyy-MM-dd", () => {
    const onChange = dateField(true);
    const input = document.getElementById("run-from_date") as HTMLInputElement;
    expect(input.type).toBe("date");
    expect(screen.queryByRole("button", { name: /Mở lịch/ })).toBeNull();
    fireEvent.change(input, { target: { value: "2026-12-10" } });
    expect(onChange).toHaveBeenCalledWith("2026-12-10");
  });

  it("không bật cờ (web) ⇒ vẫn là DatePicker design system có nút lịch", () => {
    dateField(false);
    expect((document.getElementById("run-from_date") as HTMLInputElement).type).toBe("text");
    expect(screen.getByRole("button", { name: /Mở lịch/ })).toBeTruthy();
  });
});

describe("nút gửi của thẻ form", () => {
  const CARD = fixture as KbFormCard;
  const submitButton = () => screen.getByRole("button", { name: /Tiếp tục/ });

  it("cảm ứng ⇒ nút rộng hết hàng, cao tối thiểu 48px", () => {
    render(wrap(true, <IntentFormCard card={CARD} onSubmit={vi.fn()} />));
    expect(submitButton().className).toContain("w-full");
    expect(submitButton().className).toContain("min-h-12");
  });

  it("web ⇒ không đổi cỡ nút", () => {
    render(wrap(false, <IntentFormCard card={CARD} onSubmit={vi.fn()} />));
    expect(submitButton().className).not.toContain("w-full");
  });
});

describe("ChatComposer dạng gọn", () => {
  function composer(compact: boolean, onSend = vi.fn()) {
    render(
      <ChatComposer scopes={SCOPES} activeScope={null} onChangeScope={vi.fn()} onSend={onSend}
        onStop={vi.fn()} streaming={false} compact={compact} />,
    );
    return onSend;
  }

  it("gọn: không có dòng gợi ý bàn phím, nút gửi là biểu tượng có tên truy cập, vẫn chọn được phạm vi", () => {
    composer(true);
    expect(document.getElementById("kb-question-hint")).toBeNull();
    expect(screen.getByRole("button", { name: "Gửi" }).textContent).toBe("");
    expect(screen.getByRole("combobox", { name: /Phạm vi áp dụng/ })).toBeTruthy();
    expect((document.getElementById("kb-question") as HTMLTextAreaElement).rows).toBe(1);
  });

  it("gọn: Enter gửi câu hỏi, Shift+Enter không gửi; ô trống thì nút gửi khoá", () => {
    const onSend = composer(true);
    const area = screen.getByRole("textbox", { name: /Câu hỏi/ });
    expect((screen.getByRole("button", { name: "Gửi" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(area, { target: { value: "Thử việc bao nhiêu ngày?" } });
    fireEvent.keyDown(area, { key: "Enter", shiftKey: true });
    expect(onSend).not.toHaveBeenCalled();
    fireEvent.keyDown(area, { key: "Enter" });
    expect(onSend).toHaveBeenCalledWith("Thử việc bao nhiêu ngày?");
  });

  it("web (mặc định): giữ nguyên dạng đầy đủ có dòng gợi ý và nút có chữ", () => {
    composer(false);
    expect(document.getElementById("kb-question-hint")).not.toBeNull();
    expect(screen.getByRole("button", { name: "Gửi" }).textContent).toContain("Gửi");
  });
});
