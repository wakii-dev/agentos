import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FaqFilters } from "@/components/kb/FaqFilters";

// jsdom không đo layout ⇒ khoá bằng class: ô chọn phải co theo thẻ chứa (#1669). Số đo thật
// (main.scrollWidth 583 → 390 ở viewport 390px) lấy bằng Chromium khi sửa, ghi trong MR.
describe("FaqFilters — không làm tràn ngang trên mobile (#1669)", () => {
  it("mọi <select> có w-full max-w-full min-w-0 và wrapper có min-w-0", () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <FaqFilters
          value={{}}
          onChange={vi.fn()}
          categories={[]}
          cancelReasons={[{ code: "KHONG_CO_TRONG_VB", label: "Có thông tin không có trong văn bản (AI tự suy diễn)" } as never]}
        />
      </QueryClientProvider>,
    );
    const selects = screen.getAllByRole("combobox").filter((el) => el.tagName === "SELECT");
    expect(selects.length).toBeGreaterThanOrEqual(5);
    for (const sel of selects) {
      expect(sel.className).toMatch(/\bw-full\b/);
      expect(sel.className).toMatch(/\bmax-w-full\b/);
      expect(sel.className).toMatch(/\bmin-w-0\b/);
      expect(sel.parentElement?.className).toMatch(/\bmin-w-0\b/);
    }
  });
});
