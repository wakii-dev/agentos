import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FaqParaphraseSuggest } from "@/components/kb/FaqParaphraseSuggest";
import { kbFaqApi } from "@/lib/kbFaqApi";

vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return { ...actual, kbFaqApi: { ...actual.kbFaqApi, paraphraseSuggestions: vi.fn() } };
});

function renderSuggest(existingCount = 0) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onAdd = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <FaqParaphraseSuggest faqId={12} existingCount={existingCount} onAdd={onAdd} />
    </QueryClientProvider>,
  );
  return { onAdd };
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("R-11 (#8, #11) — AI đề xuất cách hỏi, người chốt", () => {
  it("gợi ý KHÔNG tự lưu: chỉ trả về những câu người duyệt tick", async () => {
    vi.mocked(kbFaqApi.paraphraseSuggestions).mockResolvedValue({
      faq_id: 12, model: "gemma4:26b-a4b",
      suggestions: ["Phép năm được mấy ngày?", "phep nam duoc may ngay", "Phép năm bn ngày?"],
    });
    const { onAdd } = renderSuggest();

    fireEvent.click(screen.getByRole("button", { name: "Gợi ý cách hỏi" }));
    await screen.findByLabelText("Dùng cách hỏi: Phép năm được mấy ngày?");

    // Chưa tick gì ⇒ không thêm được (không có đường "lưu hết cho nhanh").
    expect((screen.getByRole("button", { name: /Thêm .*cách hỏi đã chọn/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(onAdd).not.toHaveBeenCalled();

    fireEvent.click(screen.getByLabelText("Dùng cách hỏi: phep nam duoc may ngay"));
    fireEvent.click(screen.getByRole("button", { name: /Thêm 1 cách hỏi đã chọn/ }));

    expect(onAdd).toHaveBeenCalledWith(["phep nam duoc may ngay"]);
  });

  it("người duyệt SỬA được chữ trước khi thêm", async () => {
    vi.mocked(kbFaqApi.paraphraseSuggestions).mockResolvedValue({
      faq_id: 12, model: "m", suggestions: ["Phép năm bn ngày?"],
    });
    const { onAdd } = renderSuggest();

    fireEvent.click(screen.getByRole("button", { name: "Gợi ý cách hỏi" }));
    const input = await screen.findByLabelText("Sửa cách hỏi đề xuất: Phép năm bn ngày?");
    fireEvent.change(input, { target: { value: "Phép năm bao nhiêu ngày?" } });
    fireEvent.click(screen.getByLabelText("Dùng cách hỏi: Phép năm bn ngày?"));
    fireEvent.click(screen.getByRole("button", { name: /Thêm 1 cách hỏi đã chọn/ }));

    expect(onAdd).toHaveBeenCalledWith(["Phép năm bao nhiêu ngày?"]);
  });

  it("503 PARAPHRASE_UNAVAILABLE ⇒ hiện message_vi, KHÔNG hiện như “không có gợi ý”", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(kbFaqApi.paraphraseSuggestions).mockRejectedValue(
      new ApiError(503, "Service Unavailable", JSON.stringify({
        detail: {
          error: "PARAPHRASE_UNAVAILABLE",
          message_vi: "Trợ lý chưa đề xuất được cách hỏi lúc này — vui lòng thử lại sau ít phút.",
        },
      })),
    );
    renderSuggest();

    fireEvent.click(screen.getByRole("button", { name: "Gợi ý cách hỏi" }));

    expect(await screen.findByText(/vui lòng thử lại sau ít phút/)).toBeTruthy();
  });

  it("đã đủ 10 cách hỏi ⇒ khoá nút, nói rõ phải bỏ bớt", () => {
    renderSuggest(10);

    expect((screen.getByRole("button", { name: "Gợi ý cách hỏi" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Đã đủ 10 cách hỏi/)).toBeTruthy();
  });

  it("backend trả mảng rỗng ⇒ nói là không có gì MỚI (đã lọc trùng ở BE)", async () => {
    vi.mocked(kbFaqApi.paraphraseSuggestions).mockResolvedValue({
      faq_id: 12, model: "m", suggestions: [],
    });
    renderSuggest();

    fireEvent.click(screen.getByRole("button", { name: "Gợi ý cách hỏi" }));

    await waitFor(() =>
      expect(screen.getByText(/cách hỏi nào mới/i)).toBeTruthy());
  });
});
