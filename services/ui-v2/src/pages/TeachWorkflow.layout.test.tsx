/**
 * Trang Dạy việc — bố cục mobile (#1649). jsdom không có layout nên khẳng định các class
 * chặn min-content của ô nhập/file-drop kéo cột grid (và `main`) rộng hơn viewport 390px.
 * Đỏ khi gỡ bản sửa: bỏ `grid-cols-[minmax(0,1fr)]` hoặc `min-w-0` ở hai cột ⇒ đỏ.
 */
import { describe, expect, it, vi } from "vitest";
import { render } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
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

describe("TeachWorkflowPage — bố cục mobile (#1649)", () => {
  it("lưới ngoài có cột minmax(0,…) và hai cột con min-w-0", () => {
    vi.mocked(useTeachSession).mockReturnValue({
      state: { ...initialTeachState },
      dispatch: vi.fn(), loadingDraft: false, draftError: null, draftErrorStatus: null,
      owners: { candidates: [], viewerGroups: [], loading: false, error: null, truncated: false, query: "", setQuery: () => {} },
      sendMessage: vi.fn(), undoLastTurn: vi.fn(), uploadSamples: vi.fn(), runTrial: vi.fn(), activate: vi.fn(),
      refreshDraft: vi.fn(), patchDraft: vi.fn(),
    } as unknown as ReturnType<typeof useTeachSession>);
    const { getByTestId } = render(
      <MemoryRouter initialEntries={["/workflows/new"]}>
        <Routes><Route path="/workflows/new" element={<TeachWorkflowPage />} /></Routes>
      </MemoryRouter>,
    );
    const left = getByTestId("chat").parentElement?.parentElement as HTMLElement;
    const right = getByTestId("lesson").parentElement as HTMLElement;
    const grid = left.parentElement as HTMLElement;
    expect(grid.className).toContain("grid-cols-[minmax(0,1fr)]");
    expect(grid.className).toContain("lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]");
    expect(left.className).toContain("min-w-0");
    expect(right.className).toContain("min-w-0");
  });
});
