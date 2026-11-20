import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FeedbackButtons } from "@/components/kb/FeedbackButtons";
import { kbApi } from "@/lib/kbApi";

vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return { ...actual, kbApi: { ...actual.kbApi, sendFeedback: vi.fn() } };
});

function renderButtons(value: number | null = null) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const ui = (v: number | null) => (
    <QueryClientProvider client={client}>
      <FeedbackButtons messageId="kbm_42" value={v} />
    </QueryClientProvider>
  );
  const view = render(ui(value));
  return { client, rerender: (v: number | null) => view.rerender(ui(v)) };
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.sendFeedback).mockResolvedValue({
    ok: true, message_id: "kbm_42", value: -1, reason: "missing_info", faq_retracted: false,
  });
});

describe("R-9 (#5) — 👎 phải nêu lý do", () => {
  it("bấm 👎 CHƯA gửi gì, mở khung chọn lý do", () => {
    renderButtons();

    fireEvent.click(screen.getByRole("button", { name: "Chưa hữu ích" }));

    // Backend trả 422 nếu 👎 không có lý do ⇒ màn phải hỏi TRƯỚC khi gửi.
    expect(kbApi.sendFeedback).not.toHaveBeenCalled();
    expect(screen.getByRole("radiogroup")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Gửi đánh giá" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("đủ 5 lý do nhanh theo đúng từ vựng backend", () => {
    renderButtons();
    fireEvent.click(screen.getByRole("button", { name: "Chưa hữu ích" }));

    for (const label of ["Sai thông tin", "Thiếu thông tin", "Không liên quan", "Khó hiểu", "Khác"]) {
      expect(screen.getByRole("radio", { name: label })).toBeTruthy();
    }
  });

  it("chọn lý do + ghi chú ⇒ gửi đúng mã lý do (không gửi chữ tiếng Việt)", async () => {
    renderButtons();
    fireEvent.click(screen.getByRole("button", { name: "Chưa hữu ích" }));
    fireEvent.click(screen.getByRole("radio", { name: "Sai thông tin" }));
    fireEvent.change(screen.getByLabelText(/Ghi chú thêm/), { target: { value: "trích sai điều" } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi đánh giá" }));

    await waitFor(() => expect(kbApi.sendFeedback).toHaveBeenCalledWith("kbm_42", -1, {
      reason: "wrong_info", note: "trích sai điều",
    }));
  });

  it("👍 gửi ngay, không hỏi lý do", async () => {
    renderButtons();

    fireEvent.click(screen.getByRole("button", { name: "Hữu ích" }));

    await waitFor(() => expect(kbApi.sendFeedback).toHaveBeenCalledWith("kbm_42", 1, {
      reason: null, note: "",
    }));
    expect(screen.queryByRole("radiogroup")).toBeNull();
  });

  it("lỗi gửi hiện message_vi của backend, không im lặng", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(kbApi.sendFeedback).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      detail: {
        error: "VALIDATION_ERROR", fields: { reason: "bắt buộc khi value = -1" },
        message_vi: "Anh chị chọn giúp Tím một lý do nha.",
      },
    })));
    renderButtons();

    fireEvent.click(screen.getByRole("button", { name: "Chưa hữu ích" }));
    fireEvent.click(screen.getByRole("radio", { name: "Khác" }));
    fireEvent.click(screen.getByRole("button", { name: "Gửi đánh giá" }));

    expect(await screen.findByText("Anh chị chọn giúp Tím một lý do nha.")).toBeTruthy();
  });

  it("đã đánh giá trước đó ⇒ hiện trạng thái đã ghi nhận", () => {
    renderButtons(1);

    expect(screen.getByText("Đã ghi nhận, cảm ơn bạn.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Hữu ích" }).getAttribute("aria-pressed")).toBe("true");
  });
});

describe("#2300 — the vote survives the live bubble becoming the transcript row", () => {
  it("a vote invalidates the conversation transcript, so the persisted value comes back", async () => {
    vi.mocked(kbApi.sendFeedback).mockResolvedValue({
      ok: true, message_id: "kbm_42", value: 1, reason: null, faq_retracted: false,
    });
    const { client } = renderButtons();
    const spy = vi.spyOn(client, "invalidateQueries");

    fireEvent.click(screen.getByRole("button", { name: "Hữu ích" }));

    await waitFor(() => expect(spy).toHaveBeenCalledWith({ queryKey: ["kb", "conversation"] }));
  });

  it("a newer value from the server wins over the state the bubble mounted with", () => {
    const { rerender } = renderButtons(null);
    expect(screen.getByRole("button", { name: "Hữu ích" }).getAttribute("aria-pressed")).toBe("false");

    rerender(1);   // the transcript re-read after the vote carries feedback = 1

    expect(screen.getByRole("button", { name: "Hữu ích" }).getAttribute("aria-pressed")).toBe("true");
  });
});
