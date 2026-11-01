/**
 * Trang Dạy việc — phiên không mở được (#1704): MỘT thông điệp có hướng dẫn + lối về danh sách, thay vì
 * hai banner giống nhau và khung chat/panel trống. Đỏ khi gỡ nhánh `draftError && draft === null` ở trang.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { TeachWorkflowPage } from "@/pages/TeachWorkflow";
import { initialTeachState } from "@/components/teach/teachReducer";
import { useTeachSession } from "@/components/teach/useTeachSession";

vi.mock("@/components/teach/useTeachSession", () => ({ useTeachSession: vi.fn() }));
vi.mock("@/components/teach/useTeachDeviceSteps", () => ({ useTeachDeviceSteps: vi.fn(() => ({})) }));
vi.mock("@/components/teach/TeachChatPanel", () => ({ TeachChatPanel: () => <div data-testid="chat" /> }));
vi.mock("@/components/teach/TeachFileDrop", () => ({ TeachFileDrop: () => null }));
vi.mock("@/components/teach/TeachDraftPanel", () => ({ TeachDraftPanel: () => null }));
vi.mock("@/components/teach/TeachDeviceStepsPanel", () => ({ TeachDeviceStepsPanel: () => null }));
vi.mock("@/components/teach/TeachRulesPanel", () => ({ TeachRulesPanel: () => null }));
vi.mock("@/components/teach/TeachLessonPanel", () => ({ TeachLessonPanel: () => <div data-testid="lesson" /> }));
vi.mock("@/components/teach/TeachActivatePanel", () => ({ TeachActivatePanel: () => null }));

const SID = "ts_cafd09703e47";
const refreshDraft = vi.fn();

function mockSession(over: { draftError: string | null; draftErrorStatus: number | null; draft?: object | null }) {
  vi.mocked(useTeachSession).mockReturnValue({
    state: { ...initialTeachState, draft: (over.draft ?? null) as never },
    dispatch: vi.fn(), loadingDraft: false, draftError: over.draftError, draftErrorStatus: over.draftErrorStatus,
    owners: { candidates: [], viewerGroups: [], loading: false, error: null, truncated: false, query: "", setQuery: () => {} },
    sendMessage: vi.fn(), undoLastTurn: vi.fn(), uploadSamples: vi.fn(), runTrial: vi.fn(), activate: vi.fn(),
    refreshDraft, patchDraft: vi.fn(),
  } as unknown as ReturnType<typeof useTeachSession>);
}

function Where() {
  return <span data-testid="where">{useLocation().pathname}</span>;
}

function renderAt() {
  render(
    <MemoryRouter initialEntries={[`/workflows/new/${SID}`]}>
      <Routes>
        <Route path="/workflows/new/:sessionId" element={<TeachWorkflowPage />} />
        <Route path="/workflows/drafts" element={<Where />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("TeachWorkflowPage — phiên không mở được (#1704)", () => {
  it("403 ⇒ đúng MỘT thông điệp có hướng dẫn, không dựng chat/panel, 'Về danh sách' điều hướng, không có Thử lại", () => {
    mockSession({ draftError: "Bạn chưa được cấp quyền cho thao tác này — liên hệ quản trị nền tảng.", draftErrorStatus: 403 });
    renderAt();
    expect(screen.getByRole("heading", { name: "Không mở được phiên dạy việc này" })).toBeTruthy();
    expect(screen.getAllByText(/chưa được cấp quyền mở phiên này/)).toHaveLength(1);
    expect(screen.queryByText(/liên hệ quản trị nền tảng/)).toBeNull();
    expect(screen.queryByTestId("chat")).toBeNull();
    expect(screen.queryByTestId("lesson")).toBeNull();
    expect(screen.queryByRole("button", { name: "Thử lại" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Về danh sách bản nháp" }));
    expect(screen.getByTestId("where").textContent).toBe("/workflows/drafts");
  });

  it("404 ⇒ câu 'không tìm thấy' riêng, cũng chỉ có lối về danh sách", () => {
    mockSession({ draftError: "Không tìm thấy dữ liệu", draftErrorStatus: 404 });
    renderAt();
    expect(screen.getByText(/Không tìm thấy phiên này/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Thử lại" })).toBeNull();
  });

  it("lỗi tạm thời (500/mạng) ⇒ giữ thông điệp của hook và có Thử lại gọi nạp lại bản nháp", () => {
    mockSession({ draftError: "Không mở được phiên dạy việc — vui lòng thử lại.", draftErrorStatus: 500 });
    renderAt();
    expect(screen.getAllByText(/vui lòng thử lại/)).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    expect(refreshDraft).toHaveBeenCalledTimes(1);
  });

  it("đã có bản nháp mà lần nạp lại lỗi ⇒ KHÔNG thay cả trang (giữ việc đang làm)", () => {
    mockSession({ draftError: "Không mở được phiên dạy việc — vui lòng thử lại.", draftErrorStatus: 500, draft: { draft_version: 1 } });
    renderAt();
    expect(screen.getByTestId("chat")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Không mở được phiên dạy việc này" })).toBeNull();
  });
});
