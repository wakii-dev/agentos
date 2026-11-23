import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { IntentCards, confirmIdempotencyKey } from "@/components/kb/IntentCards";
import type {
  KbApprovalCard, KbChatCard, KbConfirmCard, KbFormCard, KbRunStatusCard,
} from "@/lib/kbTypes";
import formFixture from "@/lib/__fixtures__/kb-form-card.json";
import { CONNECTION_GUIDE } from "@/components/kb/IntentConnectionGuide";
import { recheckIdempotencyKey } from "@/components/kb/IntentRunCards";

const CONFIRM: KbConfirmCard = {
  card: "confirm", turn_id: "turn_a1", plan_hash: "sha256:" + "ab".repeat(32),
  title: "Xác nhận đối soát sao kê", effects: "write", delegation_level: "L2",
  rows: [{ label: "Kỳ", value: "10/2026" }], confirm_label: "Đồng ý", cancel_label: "Thôi",
};

function renderCards(
  cards: KbChatCard[], onPickIntent = vi.fn(), onSubmitForm = vi.fn(),
  more: { onConfirm?: ReturnType<typeof vi.fn>; onRecheck?: ReturnType<typeof vi.fn> } = {},
) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <IntentCards cards={cards} onPickIntent={onPickIntent} onSubmitForm={onSubmitForm}
          onConfirm={more.onConfirm} onRecheck={more.onRecheck} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return onPickIntent;
}

describe("Thẻ Cổng ý định trên Tím Portal (R-1)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("Đồng ý / Thôi ⇒ `onConfirm` nhận đúng thẻ + quyết định (hook theo dõi lượt chạy)", () => {
    const onConfirm = vi.fn();
    renderCards([CONFIRM], vi.fn(), vi.fn(), { onConfirm });
    expect(screen.getByText("Kỳ")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Đồng ý/ }));
    fireEvent.click(screen.getByRole("button", { name: "Thôi" }));
    expect(onConfirm.mock.calls).toEqual([[CONFIRM, "approve"], [CONFIRM, "cancel"]]);
  });

  it("không có `onConfirm` (bề mặt không chạy được) ⇒ nút bị khoá", () => {
    renderCards([CONFIRM]);
    expect((screen.getByRole("button", { name: /Đồng ý/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("khoá chống trùng cố định theo thẻ — bấm lại cùng thẻ không chạy hai lần", () => {
    expect(confirmIdempotencyKey(CONFIRM)).toBe(confirmIdempotencyKey({ ...CONFIRM }));
    expect(confirmIdempotencyKey(CONFIRM).length).toBeLessThanOrEqual(128);
  });

  it("thẻ Dạy việc là link trong Portal", () => {
    renderCards([{ card: "next_steps", turn_id: null,
      options: [{ id: "/workflows/new/ts_0123456789ab", label: "Mở phiên Dạy việc", kind: "link" }] }]);
    const link = screen.getByRole("link", { name: /Mở phiên Dạy việc/ });
    expect(link.getAttribute("href")).toBe("/workflows/new/ts_0123456789ab");
  });

  it("link không phải đường dẫn Portal thì không vẽ (review pass 1)", () => {
    // RED với `startsWith("/")`: `//evil.example` là link NGOÀI với react-router.
    renderCards([{ card: "next_steps", turn_id: null, options: [
      { id: "//evil.example/x", kind: "link", label: "Ngoài" },
      { id: "/runs?x=1", kind: "link", label: "Có query" },
      { id: "/runs", kind: "link", label: "Danh sách lượt chạy" },
    ] }]);
    expect(screen.queryByText("Ngoài")).toBeNull();
    expect(screen.queryByText("Có query")).toBeNull();
    expect(screen.getByText("Danh sách lượt chạy")).toBeTruthy();
  });

  it("link tới bản quy trình của một đơn vị (`<id>.<tenant>`) được vẽ; `..` thì không (E2E-4)", () => {
    renderCards([{ card: "next_steps", turn_id: null, options: [
      { id: "/workflows/wf_ams_inc_08_1.fptshop", kind: "link", label: "Mở quy trình đơn vị" },
      { id: "/workflows/../admin", kind: "link", label: "Hai chấm" },
      { id: "/workflows/x.", kind: "link", label: "Chấm cuối" },
    ] }]);
    const link = screen.getByRole("link", { name: /Mở quy trình đơn vị/ });
    expect(link.getAttribute("href")).toBe("/workflows/wf_ams_inc_08_1.fptshop");
    expect(screen.queryByText("Hai chấm")).toBeNull();
    expect(screen.queryByText("Chấm cuối")).toBeNull();
  });

  it("thẻ hỏi lại gửi lại NHÃN ý định đã chọn", () => {
    const onPick = renderCards([{ card: "clarify", turn_id: "turn_b", reason: "tier_unavailable",
      question: "Anh chị muốn làm việc nào ạ?", allow_free_text: true,
      options: [{ label: "workflow:wf_1", title: "Đối soát sao kê", p: 0.5 },
        { label: "kb:default", title: "Hỏi đáp quy trình/quy định", p: 0.4 }] }]);
    fireEvent.click(screen.getByRole("button", { name: "Hỏi đáp quy trình/quy định" }));
    expect(onPick).toHaveBeenCalledWith("kb:default");
  });

  it("thẻ lạ bị bỏ qua, không vỡ lượt", () => {
    const { container } = render(
      <MemoryRouter>
        <IntentCards cards={[{ card: "answer_meta" } as unknown as KbChatCard]} />
      </MemoryRouter>,
    );
    expect(container.querySelector("[data-card]")).toBeNull();
  });
});

describe("Thẻ form + giữ lại + kết nối (access-request-chat-self-service R-1/R-15/R-17)", () => {
  beforeEach(() => vi.clearAllMocks());

  const AWAITING_LOGIN: KbRunStatusCard = {
    card: "run_status", run_id: "run_9", workflow_id: "wf_ams_sr_10_1", phase: "awaiting_login",
    step_index: 1, steps_total: 9, step_id: "s02a", status_text: "Chờ đăng nhập",
    degraded_reason: null, artifacts: [],
  };

  it("`done.cards` = [form, link 'Mở biểu mẫu đầy đủ'] ⇒ vẽ cả thẻ form lẫn link phụ", () => {
    const onSubmitForm = vi.fn();
    renderCards([
      formFixture as KbFormCard,
      { card: "next_steps", turn_id: null,
        options: [{ id: "/workflows/wf_ams_sr_10_1", label: "Mở biểu mẫu đầy đủ", kind: "link" }] },
    ], vi.fn(), onSubmitForm);
    fireEvent.change(screen.getByLabelText(/^Tên đăng nhập/), { target: { value: "31184" } });
    fireEvent.click(screen.getByRole("button", { name: /Tiếp tục/ }));
    expect(onSubmitForm).toHaveBeenCalledWith("Phân quyền Jira/Confluence", {
      of_turn: "kbt_0123456789ab", form_id: "workflow:wf_ams_sr_10_1", values: { username: "31184" },
    });
    expect(screen.getByRole("link", { name: /Mở biểu mẫu đầy đủ/ }).getAttribute("href"))
      .toBe("/workflows/wf_ams_sr_10_1");
  });

  it("lượt chạy chờ đăng ký kết nối (awaiting_login) ⇒ thẻ hướng dẫn 3 bước + link Kết nối của tôi", () => {
    renderCards([AWAITING_LOGIN]);
    expect(screen.getByText(CONNECTION_GUIDE.title)).toBeTruthy();
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByRole("link", { name: /Mở Kết nối của tôi/ }).getAttribute("href"))
      .toBe("/my-connections");
    expect(screen.getByRole("link", { name: /Xem lượt chạy/ })).toBeTruthy();
  });

  it("awaiting_login do phiên hết hạn (wait_kind=session) ⇒ chữ phiên, KHÔNG thẻ đăng ký kết nối (#2374)", () => {
    renderCards([{ ...AWAITING_LOGIN, wait_kind: "session" }]);
    expect(screen.getByText(/Phiên đăng nhập đã hết hạn/)).toBeTruthy();
    expect(screen.queryByText(CONNECTION_GUIDE.title)).toBeNull();
    expect(screen.queryByRole("link", { name: /Mở Kết nối của tôi/ })).toBeNull();
    expect(screen.getByRole("link", { name: /Xem lượt chạy/ })).toBeTruthy();
  });

  it("chờ phiên của Monitor (wait_for) ⇒ chữ server nêu đúng người, KHÔNG thẻ đăng ký kết nối (#2418)", () => {
    renderCards([{ ...AWAITING_LOGIN, wait_kind: "session", wait_for: "ngannn10",
      status_text: "Đang chờ ngannn10 đăng nhập lại Portal — phiên đăng nhập của người đứng tên tra cứu (ngannn10) đã hết hạn." }]);
    expect(screen.getByText(/Đang chờ ngannn10 đăng nhập lại Portal/)).toBeTruthy();
    expect(screen.queryByText(/Phiên đăng nhập đã hết hạn — anh chị/)).toBeNull();
    expect(screen.queryByText(CONNECTION_GUIDE.title)).toBeNull();
  });

  it("wait_kind=connection ⇒ vẫn thẻ hướng dẫn (hành vi cũ)", () => {
    renderCards([{ ...AWAITING_LOGIN, wait_kind: "connection" }]);
    expect(screen.getByText(CONNECTION_GUIDE.title)).toBeTruthy();
  });

  it("link next_steps tới /my-connections ⇒ thẻ hướng dẫn thay vì chip trơn", () => {
    renderCards([{ card: "next_steps", turn_id: null, options: [
      { id: "/my-connections", label: "Kết nối của tôi", kind: "link" },
      { id: "/runs", label: "Danh sách lượt chạy", kind: "link" },
    ] }]);
    expect(screen.getByText(CONNECTION_GUIDE.title)).toBeTruthy();
    expect(screen.getByText("Danh sách lượt chạy")).toBeTruthy();
  });

  it("lượt chạy bình thường không hiện hướng dẫn kết nối", () => {
    renderCards([{ ...AWAITING_LOGIN, phase: "running", status_text: "Đang chạy" }]);
    expect(screen.queryByText(CONNECTION_GUIDE.title)).toBeNull();
  });
});

describe("Tin về lượt chạy (access-request-chat-self-service R-8/R-12)", () => {
  const APPROVAL: KbApprovalCard = {
    card: "approval", approval_id: "apr_1", run_id: "run_1", state: "pending",
    approver_role: "line_manager", approver_display: "Nguyễn Văn Duyệt", manager_source: "hrm",
    requested_at: "2026-10-28T09:00:00+07:00", decided_by: null, decided_at: null, comment: null,
  };
  const RECHECK = { card: "next_steps" as const, turn_id: null, options: [
    { id: "recheck:run_1", label: "Em đăng nhập rồi, kiểm lại", kind: "chip" as const },
  ] };

  it("phiếu duyệt đang chờ: trạng thái + người duyệt", () => {
    renderCards([APPROVAL]);
    expect(screen.getByText("Chờ duyệt")).toBeTruthy();
    expect(screen.getByText("Nguyễn Văn Duyệt")).toBeTruthy();
  });

  it("chip `recheck:<run_id>` ⇒ nút bấm gọi `onRecheck` với đúng lựa chọn", () => {
    const onRecheck = vi.fn();
    renderCards([RECHECK], vi.fn(), vi.fn(), { onRecheck });
    fireEvent.click(screen.getByRole("button", { name: /Em đăng nhập rồi, kiểm lại/ }));
    expect(onRecheck).toHaveBeenCalledWith(RECHECK.options[0]);
  });

  it("không có `onRecheck`, hoặc chip không đúng dạng `recheck:<run_id>` ⇒ không vẽ", () => {
    renderCards([RECHECK]);
    expect(screen.queryByRole("button", { name: /kiểm lại/ })).toBeNull();
  });

  it("chip lạ (id sai dạng) bị bỏ qua dù có `onRecheck`", () => {
    renderCards([{ card: "next_steps", turn_id: null, options: [
      { id: "recheck:../x", label: "Sai dạng", kind: "chip" },
      { id: "workflow:wf_1", label: "Chip khác", kind: "chip" },
    ] }], vi.fn(), vi.fn(), { onRecheck: vi.fn() });
    expect(screen.queryByText("Sai dạng")).toBeNull();
    expect(screen.queryByText("Chip khác")).toBeNull();
  });

  it("khoá chống trùng theo chip, ≤ 128 ký tự", () => {
    expect(recheckIdempotencyKey("recheck:run_1")).toBe("kb-recheck:run_1");
    expect(recheckIdempotencyKey(`recheck:${"a".repeat(119)}`).length).toBe(128);
  });
});

describe("Thẻ xác nhận chạy — nút Sửa (spec ams-inc-15-1-aegis)", () => {
  // ô điền sẵn từ kế hoạch đang chờ ⇒ gửi được ngay (không phải gõ lại)
  const PREFILLED = {
    ...(formFixture as KbFormCard),
    fields: [{ ...(formFixture as KbFormCard).fields[0], value: "nguyenvana", source: "user" as const }],
  };
  const WITH_EDIT: KbConfirmCard = { ...CONFIRM, edit_form: PREFILLED };

  it("không có `edit_form` ⇒ không có nút Sửa", () => {
    renderCards([CONFIRM], vi.fn(), vi.fn(), { onConfirm: vi.fn() });
    expect(screen.queryByRole("button", { name: /^Sửa/ })).toBeNull();
  });

  it("Sửa mở form điền sẵn; gửi ⇒ `onSubmitForm`, không gọi `onConfirm`", () => {
    const onConfirm = vi.fn();
    const onSubmitForm = vi.fn();
    renderCards([WITH_EDIT], vi.fn(), onSubmitForm, { onConfirm });
    fireEvent.click(screen.getByRole("button", { name: /^Sửa/ }));
    expect(screen.queryByRole("button", { name: /Đồng ý/ })).toBeNull(); // thẻ đã đổi thành form
    const form = document.querySelector('[data-card="form"]') as HTMLFormElement;
    expect(form.getAttribute("data-form-id")).toBe(WITH_EDIT.edit_form!.form_id);
    expect((screen.getByLabelText(/Tên đăng nhập/) as HTMLInputElement).value).toBe("nguyenvana");
    fireEvent.submit(form);
    expect(onConfirm).not.toHaveBeenCalled();
    expect(onSubmitForm).toHaveBeenCalledTimes(1);
    expect(onSubmitForm.mock.calls[0][1]).toEqual({
      of_turn: PREFILLED.turn_id, form_id: PREFILLED.form_id,
      values: { username: "nguyenvana" },
    });
  });

  it("Quay lại ⇒ về thẻ xác nhận cũ, nút Đồng ý còn nguyên", () => {
    renderCards([WITH_EDIT], vi.fn(), vi.fn(), { onConfirm: vi.fn() });
    fireEvent.click(screen.getByRole("button", { name: /^Sửa/ }));
    fireEvent.click(screen.getByRole("button", { name: "Quay lại thẻ xác nhận" }));
    expect(screen.getByRole("button", { name: /Đồng ý/ })).toBeTruthy();
  });

  it("thiếu `onConfirm` ⇒ nút Sửa bị khoá như Đồng ý/Thôi", () => {
    renderCards([WITH_EDIT]);
    expect((screen.getByRole("button", { name: /^Sửa/ }) as HTMLButtonElement).disabled).toBe(true);
  });
});
