import { describe, expect, it, vi } from "vitest";
import type { ComponentProps } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConversationList } from "@/components/kb/ConversationList";
import type { KbConversationBrief } from "@/lib/kbTypes";

/**
 * Ô tìm hội thoại (R-28, triage #18 "tìm lại hội thoại cũ").
 *
 * Hợp đồng với backend (handoff 2-I §3.3): `GET /kb/conversations?q=` là một điều
 * kiện WHERE trên CHÍNH endpoint đang dùng — envelope không đổi, chỉ hội thoại của
 * chính người gọi, khớp tiêu đề HOẶC chữ trong câu hỏi của họ, **không phân biệt
 * dấu** nhờ `kb_unaccent`. Hai điều được chốt ở đây:
 *
 *  1. FE KHÔNG tự xử lý chuỗi (không bỏ dấu, không lọc tại chỗ danh sách đã tải)
 *     — gửi nguyên chữ người dùng gõ rồi hiển thị đúng những gì server trả về;
 *  2. thành phần này vẫn là presentational: nó chỉ báo "từ khoá đã xong" lên trên
 *     (`onSearch`), việc nạp trang vẫn do `useKbChat` giữ.
 */

function conversation(over: Partial<KbConversationBrief> = {}): KbConversationBrief {
  return {
    id: "kbc_1", title: "Công tác phí đi tỉnh", scope_id: null, status: "active",
    created_at: "2026-10-01T03:00:00Z", updated_at: "2026-10-02T03:00:00Z",
    scope_label: null, message_count: 4, ...over,
  };
}

function renderList(over: Partial<ComponentProps<typeof ConversationList>> = {}) {
  const onSearch = vi.fn();
  const onSelect = vi.fn();
  render(
    <ConversationList
      items={[conversation()]}
      activeId={undefined}
      loading={false}
      loadError={false}
      hasMore={false}
      loadingMore={false}
      loadMoreError={false}
      query=""
      onSelect={onSelect}
      onCreate={vi.fn()}
      onLoadMore={vi.fn()}
      onRetry={vi.fn()}
      onSearch={onSearch}
      {...over}
    />,
  );
  return { onSearch, onSelect };
}

const type = (value: string) =>
  fireEvent.change(screen.getByLabelText("Tìm hội thoại"), { target: { value } });

describe("R-28 — ô tìm hội thoại", () => {
  it("có nhãn gắn với ô nhập (a11y) và gợi ý gõ không dấu", () => {
    renderList();

    const box = screen.getByLabelText("Tìm hội thoại");
    expect(box.getAttribute("id")).toBeTruthy();
    expect(box.getAttribute("placeholder")).toMatch(/không dấu/);
  });

  it("gõ xong ⇒ báo lên MỘT lần với chữ đã trim (debounce)", async () => {
    const { onSearch } = renderList();

    type("cong tac phi");

    await waitFor(() => expect(onSearch).toHaveBeenCalledWith("cong tac phi"), { timeout: 2000 });
    expect(onSearch).toHaveBeenCalledTimes(1);
  });

  it("gõ liên tiếp ⇒ chỉ lần gõ CUỐI được gửi (mỗi phím một request là tự DDoS)", async () => {
    const { onSearch } = renderList();

    type("c");
    type("co");
    type("cong");

    await waitFor(() => expect(onSearch).toHaveBeenCalledWith("cong"), { timeout: 2000 });
    expect(onSearch).toHaveBeenCalledTimes(1);
  });

  it("gửi NGUYÊN chữ người dùng gõ — FE không tự bỏ dấu (việc của kb_unaccent)", async () => {
    const { onSearch } = renderList();

    type("công tác phí");

    await waitFor(() => expect(onSearch).toHaveBeenCalledWith("công tác phí"), { timeout: 2000 });
  });

  it("`%` và `_` gửi nguyên văn — backend dùng strpos nên chúng là chữ, không phải wildcard", async () => {
    const { onSearch } = renderList();

    type("tăng lương 100%");

    await waitFor(() => expect(onSearch).toHaveBeenCalledWith("tăng lương 100%"), { timeout: 2000 });
  });

  it("xoá hết chữ ⇒ báo chuỗi rỗng để bỏ lọc", async () => {
    const { onSearch } = renderList({ query: "cong tac" });

    type("");

    await waitFor(() => expect(onSearch).toHaveBeenCalledWith(""), { timeout: 2000 });
  });

  it("từ khoá không đổi ⇒ KHÔNG báo lại (không nạp lại vô ích)", async () => {
    const { onSearch } = renderList({ query: "cong tac phi" });

    type("  cong tac phi  ");

    await new Promise((r) => setTimeout(r, 600));
    expect(onSearch).not.toHaveBeenCalled();
  });

  it("KHÔNG tự lọc danh sách đã tải — hiện đúng những gì server trả về", async () => {
    // Server đã lọc theo "cong tac phi"; một hội thoại khác chủ đề nằm trong
    // `items` vẫn phải hiện (nếu FE tự lọc thêm, kết quả sẽ lệch với `has_more`
    // và trang kế của server).
    renderList({
      query: "cong tac phi",
      items: [conversation(), conversation({ id: "kbc_2", title: "Nghỉ phép năm" })],
    });

    expect(screen.getByText("Công tác phí đi tỉnh")).toBeTruthy();
    expect(screen.getByText("Nghỉ phép năm")).toBeTruthy();
  });
});

describe("R-28 — trạng thái rỗng nói đúng chuyện", () => {
  it("chưa tìm gì mà không có hội thoại ⇒ 'Chưa có hội thoại nào.'", () => {
    renderList({ items: [], query: "" });

    expect(screen.getByText("Chưa có hội thoại nào.")).toBeTruthy();
  });

  it("đang tìm mà không ra ⇒ nói rõ là KHÔNG KHỚP, kèm từ khoá", () => {
    renderList({ items: [], query: "cong tac phi" });

    expect(screen.getByText(/Không có hội thoại nào khớp/)).toBeTruthy();
    expect(screen.getByText(/cong tac phi/)).toBeTruthy();
    // Không được nói "chưa có hội thoại nào" — người dùng có hội thoại, chỉ là
    // từ khoá không khớp; nói sai sẽ làm họ tưởng lịch sử bị mất.
    expect(screen.queryByText("Chưa có hội thoại nào.")).toBeNull();
  });

  it("đang nạp trang đầu ⇒ hiện spinner, không hiện câu 'không khớp'", () => {
    renderList({ items: [], query: "cong tac phi", loading: true });

    expect(screen.queryByText(/Không có hội thoại nào khớp/)).toBeNull();
  });

  it("ô tìm vẫn còn khi không có kết quả (phải sửa được từ khoá)", () => {
    renderList({ items: [], query: "cong tac phi" });

    expect(screen.getByLabelText("Tìm hội thoại")).toBeTruthy();
  });
});

describe("ConversationList — hành vi cũ không đổi", () => {
  it("bấm một hội thoại trả về id của nó", () => {
    const { onSelect } = renderList();

    fireEvent.click(screen.getByRole("button", { name: /Công tác phí đi tỉnh/ }));
    expect(onSelect).toHaveBeenCalledWith("kbc_1");
  });

  it("còn trang sau ⇒ hiện 'Xem thêm hội thoại'", () => {
    renderList({ hasMore: true });

    expect(screen.getByRole("button", { name: "Xem thêm hội thoại" })).toBeTruthy();
  });

  it("trang kế lỗi ⇒ giữ các trang đã tải + cho thử lại", () => {
    renderList({ hasMore: true, loadMoreError: true });

    expect(screen.getByText("Không tải được thêm hội thoại.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Thử tải lại hội thoại" })).toBeTruthy();
    expect(screen.getByText("Công tác phí đi tỉnh")).toBeTruthy();
  });
});

describe("#1641 — lỗi tải trang đầu ≠ danh sách rỗng", () => {
  it("loadError ⇒ role=alert + Thử lại gọi onRetry, không hiện câu 'chưa có hội thoại'", () => {
    const onRetry = vi.fn();
    renderList({ items: [], loadError: true, onRetry });

    expect(screen.getByRole("alert").textContent).toBe("Không tải được lịch sử hội thoại.");
    expect(screen.queryByText("Chưa có hội thoại nào.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Thử tải lại hội thoại" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});
