/**
 * Trang Dạy việc — bố cục. jsdom không có layout nên khẳng định bằng class:
 *  • mobile (#1649): các class chặn min-content của ô nhập/file-drop kéo cột grid (và `main`) rộng hơn
 *    viewport 390px. Đỏ khi gỡ bản sửa: bỏ `grid-cols-[minmax(0,1fr)]` hoặc `min-w-0` ở hai cột ⇒ đỏ.
 *  • một vùng cuộn mỗi cột (spec ui-ux-polish-wave-2 R-A3): trong cột phải chỉ NỘI DUNG bước đang mở là
 *    chủ cuộn (`overflow-y-auto`); thanh bước và thanh dưới `shrink-0`. Đỏ khi cột phải/TeachOwnerPicker
 *    (hoặc khung nào khác bên trong) lại có `overflow-y-auto` — cuộn lồng trong cuộn co `clientHeight` về 0.
 *
 * Cột phải dựng bằng panel THẬT (TeachDraftSteps, bảng kích hoạt, bộ chọn người phụ trách, các bước);
 * chỉ hội thoại / file mẫu (cột trái, stage 2) và khung "Dạy từng bước" (gọi API) bị stub.
 */
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { TeachWorkflowPage } from "@/pages/TeachWorkflow";
import { initialTeachState } from "@/components/teach/teachReducer";
import { useTeachSession } from "@/components/teach/useTeachSession";
import type { TeachDraft } from "@/lib/teachApi";
import type { Worker } from "@/lib/workforceApi";

vi.mock("@/components/teach/useTeachSession", () => ({ useTeachSession: vi.fn() }));
vi.mock("@/components/teach/useTeachDeviceSteps", () => ({ useTeachDeviceSteps: vi.fn(() => ({})) }));
// Mặc định chat là stub; test "cột trái một vùng cuộn" bật bản THẬT (cùng chip/vùng kéo file thật).
const chat = vi.hoisted(() => ({ real: false }));
vi.mock("@/components/teach/TeachChatPanel", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/components/teach/TeachChatPanel")>();
  return {
    TeachChatPanel: (props: Parameters<typeof actual.TeachChatPanel>[0]) =>
      chat.real ? <actual.TeachChatPanel {...props} /> : <div data-testid="chat" />,
  };
});
vi.mock("@/components/teach/TeachLessonPanel", () => ({ TeachLessonPanel: () => <div data-testid="lesson" /> }));

function worker(n: number): Worker {
  return {
    worker_id: `wk_${n}`, display_name: `Nhân viên ${n}`, job_role: null, org_unit: null, owner_sub: null,
    manager_sub: null, visibility: "tenant", workplace: "cluster", delegation_level: 2, status: "active",
    workflows: [], usage: null, open_issues: 0, created_at: null, updated_at: null,
  };
}

const DRAFT: TeachDraft = {
  session_id: "ts_1",
  analysis: { summary: "Đối soát sổ phụ" },
  team_proposal: { skills: [{ id: "report_0", name: "Báo cáo", skill_type: "report" }] },
  rule_gaps: [{ key: "g1", skill_id: "report_0", sentence: "bỏ dòng khách VIP" }],
};

function mount(draft: TeachDraft | null = null) {
  vi.mocked(useTeachSession).mockReturnValue({
    state: { ...initialTeachState, sessionId: draft ? "ts_1" : null, draft },
    dispatch: vi.fn(), loadingDraft: false, draftError: null, draftErrorStatus: null,
    owners: {
      // 7 ứng viên ⇒ ô tìm + danh sách dài: nơi lần trước đã có khung cuộn riêng.
      candidates: Array.from({ length: 7 }, (_, i) => worker(i + 1)), viewerGroups: [], loading: false,
      error: null, truncated: false, query: "", setQuery: () => {},
    },
    sendMessage: vi.fn(), undoLastTurn: vi.fn(), uploadSamples: vi.fn(), runTrial: vi.fn(), activate: vi.fn(),
    publishHeld: vi.fn(), refreshDraft: vi.fn(), patchDraft: vi.fn(),
  } as unknown as ReturnType<typeof useTeachSession>);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/workflows/new"]}>
        <Routes><Route path="/workflows/new" element={<TeachWorkflowPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => { chat.real = false; });
/** Cột phải = cha của vùng "Bản nháp quy trình" (nhãn E2E dò). */
function rightColumn(): HTMLElement {
  return screen.getByRole("region", { name: "Bản nháp quy trình" }).parentElement as HTMLElement;
}

describe("TeachWorkflowPage — bố cục mobile (#1649)", () => {
  it("lưới ngoài có cột minmax(0,…) và hai cột con min-w-0", () => {
    mount();
    const left = screen.getByTestId("chat").parentElement?.parentElement as HTMLElement;
    const right = rightColumn();
    const grid = left.parentElement as HTMLElement;
    expect(grid.className).toContain("grid-cols-[minmax(0,1fr)]");
    expect(grid.className).toContain("lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]");
    expect(left.className).toContain("min-w-0");
    expect(right.className).toContain("min-w-0");
    expect(grid.contains(right)).toBe(true);
  });
});

describe("TeachWorkflowPage — cột phải: một vùng cuộn (R-A3)", () => {
  it("thanh bước và thanh dưới đứng yên (shrink-0); tabpanel là chủ cuộn; cột phải không cuộn", () => {
    mount(DRAFT);
    const right = rightColumn();
    expect(right.className).not.toContain("overflow-y-auto");
    expect(screen.getByRole("tablist", { name: "Các bước dạy việc" }).className).toContain("shrink-0");
    expect(screen.getByTestId("teach-step-actions").className).toContain("shrink-0");
    const panel = screen.getByRole("tabpanel");
    expect(panel.className).toContain("min-h-0");
    expect(panel.className).toContain("lg:overflow-y-auto");
  });

  it.each([/Hiểu việc/, /Các bước/, /Chạy thử/, /Kích hoạt/])(
    "bước %s: đúng 1 phần tử overflow-y-auto trong cột phải và đó là tabpanel",
    (tab) => {
      mount(DRAFT);
      fireEvent.click(screen.getByRole("tab", { name: tab }));
      const scrollers = rightColumn().querySelectorAll('[class*="overflow-y-auto"]');
      expect(scrollers).toHaveLength(1);
      expect(scrollers[0]).toBe(screen.getByRole("tabpanel"));
    },
  );

  it("bước Kích hoạt có bộ chọn người phụ trách (7 người) mà vẫn chỉ một vùng cuộn", () => {
    mount(DRAFT);
    fireEvent.click(screen.getByRole("tab", { name: /Kích hoạt/ }));
    expect(screen.getAllByRole("radio", { name: /Nhân viên/ })).toHaveLength(7);
    expect(rightColumn().querySelectorAll('[class*="overflow-y-auto"]')).toHaveLength(1);
  });
});
describe("TeachWorkflowPage — cột trái: một vùng cuộn (R-A3, R-A5, R-A6)", () => {
  beforeAll(() => {
    Element.prototype.scrollIntoView = vi.fn();
  });
  it("cột trái (khung chat + chip/vùng kéo file) có đúng 1 phần tử overflow-y-auto và không còn max-h-56", () => {
    chat.real = true;
    mount();
    const left = screen.getByRole("region", { name: "Trò chuyện dạy việc" }).parentElement?.parentElement as HTMLElement;
    expect(left.querySelectorAll('[class*="overflow-y-auto"]')).toHaveLength(1);
    expect(left.innerHTML).not.toContain("max-h-56");
    // Lần đầu: vùng kéo lớn nằm TRONG vùng cuộn duy nhất đó (log chat).
    const scroller = left.querySelector('[class*="overflow-y-auto"]') as HTMLElement;
    expect(scroller.textContent).toContain("Kéo file mẫu vào đây");
  });
});
describe("TeachWorkflowPage — màn hẹp: hai tab Trò chuyện / Bản nháp (R-A7)", () => {
  const columns = () => {
    const left = screen.getByTestId("chat").parentElement?.parentElement as HTMLElement;
    return { left, right: rightColumn() };
  };
  const strip = () => screen.getByRole("tablist", { name: "Chọn phần hiển thị" });
  it("tablist có 2 tab và chỉ hiện dưới lg; nhãn tab Bản nháp ghi bước đang mở n/4", () => {
    mount(DRAFT);
    expect(strip().className).toContain("lg:hidden");
    const tabs = Array.from(strip().querySelectorAll('[role="tab"]'));
    expect(tabs.map((tab) => tab.textContent)).toEqual(["Trò chuyện", expect.stringMatching(/^Bản nháp · \d\/4$/)]);
    // Đổi bước ở cột phải ⇒ nhãn đổi theo (③ Chạy thử).
    fireEvent.click(screen.getByRole("tab", { name: /Chạy thử/ }));
    expect(screen.getByRole("tab", { name: "Bản nháp · 3/4" })).toBeTruthy();
  });
  it("mặc định hiện Trò chuyện; đổi tab đổi cột hiện (hidden) mà không unmount; từ lg cả hai cột hiện", () => {
    mount(DRAFT);
    const { left, right } = columns();
    for (const col of [left, right]) expect(col.className).toContain("lg:flex");
    expect(left.className).not.toMatch(/(^|\s)hidden(\s|$)/);
    expect(right.className).toMatch(/(^|\s)hidden(\s|$)/);
    fireEvent.click(screen.getByRole("tab", { name: /^Bản nháp/ }));
    expect(screen.getByRole("tab", { name: /^Bản nháp/ }).getAttribute("aria-selected")).toBe("true");
    expect(left.className).toMatch(/(^|\s)hidden(\s|$)/);
    expect(right.className).not.toMatch(/(^|\s)hidden(\s|$)/);
    expect(screen.getByTestId("chat")).toBeTruthy();
  });
  it("←/→ chuyển tab", () => {
    mount(DRAFT);
    fireEvent.keyDown(screen.getByRole("tab", { name: "Trò chuyện" }), { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: /^Bản nháp/ }).getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(screen.getByRole("tab", { name: /^Bản nháp/ }), { key: "ArrowLeft" });
    expect(screen.getByRole("tab", { name: "Trò chuyện" }).getAttribute("aria-selected")).toBe("true");
  });
});
