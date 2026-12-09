/**
 * Cột phải trang Dạy việc: thanh 4 bước + nội dung một bước + thanh dưới (spec ui-ux-polish-wave-2
 * R-A1 · R-A2 · R-A4 · R-A8). Panel dựng THẬT; chỉ khung "Dạy từng bước" (gọi API) bị stub.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { TeachDraftSteps } from "@/components/teach/TeachDraftSteps";
import { initialTeachState, type TeachState } from "@/components/teach/teachReducer";
import type { UseTeachSession } from "@/components/teach/useTeachSession";
import type { TeachDraft, TeachTrialVerdict } from "@/lib/teachApi";

vi.mock("@/components/teach/TeachLessonPanel", () => ({ TeachLessonPanel: () => <div data-testid="lesson" /> }));

const PASS: TeachTrialVerdict = { overall_status: "pass", results: [] };
const FAIL: TeachTrialVerdict = { overall_status: "fail", results: [] };
const SUMMARY: TeachDraft = { session_id: "s", analysis: { summary: "Đối soát sổ phụ ngân hàng" } };
const WITH_STEPS: TeachDraft = {
  ...SUMMARY,
  team_proposal: { skills: [{
    id: "transform_0", name: "Lọc dòng", skill_type: "transform",
    skill_spec: { operations: [{ id: "o1", kind: "transform", params: { rules: [{ type: "dedupe" }] } }] },
  }] },
};
const NAMED = { name: "Đối soát sổ phụ", workerId: "wk_1" };

function makeTeach(over: Partial<TeachState> = {}) {
  const teach = {
    state: { ...initialTeachState, sessionId: "s", ...over },
    dispatch: vi.fn(), sendMessage: vi.fn(), runTrial: vi.fn(), activate: vi.fn(), publishHeld: vi.fn(),
    owners: { candidates: [], viewerGroups: [], loading: false, error: null, truncated: false, query: "", setQuery: vi.fn() },
  };
  return teach as unknown as UseTeachSession & typeof teach;
}

function ui(teach: UseTeachSession) {
  return (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TeachDraftSteps teach={teach} deviceActions={{} as never} sessionId="s" onOpenForm={vi.fn()} />
    </QueryClientProvider>
  );
}
const mount = (over: Partial<TeachState> = {}) => {
  const teach = makeTeach(over);
  return { teach, ...render(ui(teach)) };
};
const selected = () => screen.getByRole("tab", { selected: true }).textContent ?? "";
const reasons = () => [...screen.queryAllByTestId("teach-readiness-reason"), ...screen.queryAllByTestId("teach-activate-blocked")];

describe("TeachDraftSteps — thanh 4 bước (R-A1)", () => {
  it("giữ nhãn vùng E2E dò và có đúng 4 tab theo thứ tự", () => {
    mount();
    expect(screen.getByRole("region", { name: "Bản nháp quy trình" })).toBeTruthy();
    expect(screen.getAllByRole("tab").map((tab) => tab.textContent?.replace(/^[\d✓]+/, ""))).toEqual([
      "Hiểu việc", "Các bước", "Chạy thử", "Kích hoạt",
    ]);
    expect(screen.getByRole("tablist")).toBeTruthy();
  });

  it("bấm tab ⇒ tabpanel đổi sang nội dung bước đó (mỗi lúc đúng một bước)", () => {
    mount({ draft: WITH_STEPS, trial: PASS });
    fireEvent.click(screen.getByRole("tab", { name: /Hiểu việc/ }));
    expect(screen.getByRole("heading", { name: "Hệ thống hiểu việc của bạn" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Kết quả chạy thử" })).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: /Chạy thử/ }));
    expect(screen.getByRole("heading", { name: "Kết quả chạy thử" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Hệ thống hiểu việc của bạn" })).toBeNull();
    expect(screen.getByRole("tabpanel").getAttribute("aria-labelledby")).toBe(screen.getByRole("tab", { name: /Chạy thử/ }).id);
  });

  it("phím → / ← / Home / End chuyển tab và đưa focus theo", () => {
    mount({ draft: SUMMARY });
    fireEvent.click(screen.getByRole("tab", { name: /Hiểu việc/ }));
    const tablist = screen.getByRole("tablist");
    fireEvent.keyDown(tablist, { key: "ArrowRight" });
    expect(selected()).toContain("Các bước");
    expect(document.activeElement).toBe(screen.getByRole("tab", { name: /Các bước/ }));
    fireEvent.keyDown(tablist, { key: "ArrowLeft" });
    fireEvent.keyDown(tablist, { key: "ArrowLeft" }); // từ ① vòng về ④
    expect(selected()).toContain("Kích hoạt");
    fireEvent.keyDown(tablist, { key: "Home" });
    expect(selected()).toContain("Hiểu việc");
    fireEvent.keyDown(tablist, { key: "End" });
    expect(selected()).toContain("Kích hoạt");
  });

  it("tab chọn có tabindex 0, các tab khác -1 (roving)", () => {
    mount();
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((tab) => tab.getAttribute("tabindex"))).toEqual(["0", "-1", "-1", "-1"]);
  });

  it("ô trạng thái: ✓ khi xong, số khi còn thiếu, số thứ tự khi chưa tới", () => {
    mount({ draft: { ...WITH_STEPS, rule_gaps: [{ key: "g", skill_id: "transform_0", sentence: "bỏ VIP" }] }, form: { ...initialTeachState.form, name: "", workerId: "" } });
    const chip = (name: RegExp) => within(screen.getByRole("tab", { name })).getByText(/./, { selector: "[data-step-state]" });
    expect(chip(/Hiểu việc/).textContent).toBe("✓");
    expect(chip(/Các bước/).textContent).toBe("1");
    expect(chip(/Các bước/).getAttribute("data-step-state")).toBe("warn");
    expect(chip(/Chạy thử/).textContent).toBe("3");
    expect(chip(/Kích hoạt/).textContent).toBe("2");
  });
});

describe("TeachDraftSteps — bước mở lúc đầu (R-A1)", () => {
  it("mở bước đầu tiên chưa xong; bản nháp đổi sau đó KHÔNG giật bước", () => {
    const teach = makeTeach({ draft: null });
    const view = render(ui(teach));
    expect(selected()).toContain("Hiểu việc");
    // Bản nháp nạp lần đầu (có bước, chưa chạy thử) ⇒ khởi tạo MỘT lần vào ③.
    const loaded = makeTeach({ draft: WITH_STEPS });
    view.rerender(ui(loaded));
    expect(selected()).toContain("Chạy thử");
    // Polling: chạy thử đạt + bản nháp đổi ⇒ không tự nhảy sang ④.
    const polled = makeTeach({ draft: WITH_STEPS, trial: PASS, form: { ...initialTeachState.form, ...NAMED } });
    view.rerender(ui(polled));
    expect(selected()).toContain("Chạy thử");
  });

  it("người dùng đã chọn tab thì bản nháp nạp sau không đè lựa chọn", () => {
    const view = render(ui(makeTeach({ draft: null })));
    fireEvent.click(screen.getByRole("tab", { name: /Kích hoạt/ }));
    view.rerender(ui(makeTeach({ draft: WITH_STEPS })));
    expect(selected()).toContain("Kích hoạt");
  });
});

describe("TeachDraftSteps — nội dung từng bước (R-A2)", () => {
  it("② gắn câu quy tắc xử lý vào đúng bước của nó và có nút Xem chi tiết", () => {
    mount({ draft: WITH_STEPS });
    fireEvent.click(screen.getByRole("tab", { name: /Các bước/ }));
    const rules = screen.getByTestId("step-rules");
    expect(within(screen.getByTestId("draft-step")).getByTestId("step-rules")).toBe(rules);
    expect(rules.textContent).toContain("Bỏ các dòng trùng");
    expect(screen.getByRole("button", { name: /Xem chi tiết/ })).toBeTruthy();
    expect(screen.getByTestId("lesson")).toBeTruthy();
    expect(screen.queryByText("Quy tắc xử lý file")).toBeNull(); // khối riêng đã biến mất
  });

  it("③ chưa chạy thử ⇒ 'Chưa chạy thử lần nào.'", () => {
    mount({ draft: WITH_STEPS });
    fireEvent.click(screen.getByRole("tab", { name: /Chạy thử/ }));
    expect(screen.getByText("Chưa chạy thử lần nào.")).toBeTruthy();
  });

  it("④ giữ vùng Kích hoạt quy trình, ô tên; KHÔNG còn nút kích hoạt trong vùng đó", () => {
    mount({ draft: WITH_STEPS });
    fireEvent.click(screen.getByRole("tab", { name: /Kích hoạt/ }));
    const region = screen.getByRole("region", { name: "Kích hoạt quy trình" });
    expect(within(region).getByLabelText("Tên quy trình")).toBeTruthy();
    expect(within(region).queryByRole("button", { name: /Kích hoạt quy trình/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Kích hoạt quy trình/ })).toBeTruthy(); // ở thanh dưới
  });
});

describe("TeachDraftSteps — thanh dưới (R-A4)", () => {
  it("① 'Tiếp: Các bước' mở bước ②", () => {
    mount({ draft: SUMMARY });
    fireEvent.click(screen.getByRole("tab", { name: /Hiểu việc/ }));
    fireEvent.click(screen.getByRole("button", { name: "Tiếp: Các bước" }));
    expect(selected()).toContain("Các bước");
  });

  it("② 'Chạy thử' chạy thử rồi mở bước ③; khoá khi chưa có bước", () => {
    const { teach } = mount({ draft: WITH_STEPS });
    fireEvent.click(screen.getByRole("tab", { name: /Các bước/ }));
    fireEvent.click(screen.getByRole("button", { name: "Chạy thử" }));
    expect(teach.runTrial).toHaveBeenCalledTimes(1);
    expect(selected()).toContain("Chạy thử");
  });

  it("② không có bước ⇒ nút Chạy thử bị khoá", () => {
    mount({ draft: SUMMARY });
    fireEvent.click(screen.getByRole("tab", { name: /Các bước/ }));
    expect(screen.getByRole("button", { name: "Chạy thử" })).toHaveProperty("disabled", true);
  });

  it("② đang chạy thử ⇒ nút khoá + hiện Đang chạy thử…", () => {
    mount({ draft: WITH_STEPS, trialRunning: true });
    fireEvent.click(screen.getByRole("tab", { name: /Các bước/ }));
    expect(screen.getByRole("button", { name: "Chạy thử" })).toHaveProperty("disabled", true);
    expect(screen.getByText("Đang chạy thử…")).toBeTruthy();
  });

  it("③ chưa chạy ⇒ 'Chạy thử'; chưa đạt ⇒ 'Chạy thử lại'; đạt ⇒ 'Tiếp: Kích hoạt' mở ④", () => {
    const first = mount({ draft: WITH_STEPS });
    fireEvent.click(screen.getByRole("tab", { name: /Chạy thử/ }));
    expect(screen.getByRole("button", { name: "Chạy thử" })).toBeTruthy();
    first.unmount();

    const failed = mount({ draft: WITH_STEPS, trial: FAIL });
    fireEvent.click(screen.getByRole("tab", { name: /Chạy thử/ }));
    fireEvent.click(screen.getByRole("button", { name: "Chạy thử lại" }));
    expect(failed.teach.runTrial).toHaveBeenCalledTimes(1);
    failed.unmount();

    mount({ draft: WITH_STEPS, trial: PASS });
    fireEvent.click(screen.getByRole("tab", { name: /Chạy thử/ }));
    expect(screen.queryByRole("button", { name: /Chạy thử/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Tiếp: Kích hoạt" }));
    expect(selected()).toContain("Kích hoạt");
  });

  it("④ 'Kích hoạt quy trình' gửi đúng payload; khoá khi thiếu tên / người phụ trách", () => {
    const { teach } = mount({ draft: WITH_STEPS, trial: PASS, form: { ...initialTeachState.form, ...NAMED } });
    fireEvent.click(screen.getByRole("tab", { name: /Kích hoạt/ }));
    fireEvent.click(screen.getByRole("button", { name: /Kích hoạt quy trình/ }));
    expect(teach.activate).toHaveBeenCalledWith({ worker_id: "wk_1", workflow_name: "Đối soát sổ phụ", schedule_mode: "manual" });
  });

  it("đúng MỘT phần tử lý do ở mọi bước, và nút trỏ tới nó bằng aria-describedby", () => {
    mount({ draft: WITH_STEPS }); // chưa chạy thử, chưa tên, chưa người phụ trách
    for (const [tab, testId, button] of [
      [/Hiểu việc/, null, "Tiếp: Các bước"],
      [/Các bước/, "teach-readiness-reason", "Chạy thử"],
      [/Chạy thử/, "teach-readiness-reason", "Chạy thử"],
      [/Kích hoạt/, "teach-activate-blocked", "Kích hoạt quy trình"],
    ] as const) {
      fireEvent.click(screen.getByRole("tab", { name: tab }));
      if (testId === null) {
        expect(reasons()).toHaveLength(0);
        continue;
      }
      expect(reasons()).toHaveLength(1);
      const reason = screen.getByTestId(testId);
      expect(screen.getByRole("button", { name: button }).getAttribute("aria-describedby")).toBe(reason.id);
    }
  });

  it("④ lý do theo thứ tự: tên → người phụ trách → cổng chạy thử", () => {
    const { unmount } = mount({ draft: WITH_STEPS, trial: PASS });
    fireEvent.click(screen.getByRole("tab", { name: /Kích hoạt/ }));
    expect(screen.getByTestId("teach-activate-blocked").textContent).toContain("đặt tên");
    unmount();
    mount({ draft: WITH_STEPS, form: { ...initialTeachState.form, ...NAMED } });
    fireEvent.click(screen.getByRole("tab", { name: /Kích hoạt/ }));
    expect(screen.getByTestId("teach-activate-blocked").textContent).toContain("Hãy chạy thử một lần");
  });

  it("④ đủ điều kiện ⇒ không có dòng lý do và nút không có aria-describedby", () => {
    mount({ draft: WITH_STEPS, trial: PASS, form: { ...initialTeachState.form, ...NAMED } });
    fireEvent.click(screen.getByRole("tab", { name: /Kích hoạt/ }));
    expect(reasons()).toHaveLength(0);
    expect(screen.getByRole("button", { name: /Kích hoạt quy trình/ }).getAttribute("aria-describedby")).toBeNull();
  });

  it("đang giữ kích hoạt (#1585) ⇒ thanh dưới ẩn, 'Phát hành' nằm trong ④", () => {
    const held = { workflowId: "wf_1", reason: "mcp_credential", message: "Thiếu kết nối", missing: [], scheduleMode: "manual" as const };
    mount({ draft: WITH_STEPS, trial: PASS, held });
    expect(selected()).toContain("Kích hoạt");
    expect(screen.queryByTestId("teach-step-actions")).toBeNull();
    expect(screen.getByRole("button", { name: /Phát hành quy trình/ })).toBeTruthy();
  });
});