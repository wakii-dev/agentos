/**
 * Trang Dạy việc nối bảng "Kích hoạt" với bản nháp (spec `teach-recorded-workflow-e2e` R-15 ·
 * S2-I1 REQUEST R3): mục "Gửi tóm tắt qua FPT Chat" chỉ hiện khi bản nháp CÓ bước notify, và
 * lỗi lưu `form_draft` (danh sách / người nhận / múi giờ) tới được bảng. Các khung khác được
 * stub — test chỉ ghim prop trang truyền xuống.
 *
 * Từ spec `ui-ux-polish-wave-2` R-A1 cột phải chỉ hiện MỘT bước: bảng "Kích hoạt" nằm ở tab ④ và khung
 * "Dạy từng bước" ở tab ②, nên test mở đúng tab trước khi đọc prop (trước đây cả hai luôn hiện).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { TeachWorkflowPage } from "@/pages/TeachWorkflow";
import { initialTeachState } from "@/components/teach/teachReducer";
import { useTeachSession } from "@/components/teach/useTeachSession";
import type { TeachActivatePanelProps } from "@/components/teach/TeachActivatePanel";
import type { TeachLessonPanelProps } from "@/components/teach/TeachLessonPanel";
import type { TeachDraft } from "@/lib/teachApi";

const panelProps: TeachActivatePanelProps[] = [];
const lessonProps: TeachLessonPanelProps[] = [];

vi.mock("@/components/teach/useTeachSession", () => ({ useTeachSession: vi.fn() }));
vi.mock("@/components/teach/useTeachDeviceSteps", () => ({ useTeachDeviceSteps: vi.fn(() => ({})) }));
vi.mock("@/components/teach/TeachChatPanel", () => ({ TeachChatPanel: () => null }));
vi.mock("@/components/teach/TeachFileDrop", () => ({ TeachFileDrop: () => null }));
vi.mock("@/components/teach/TeachDeviceStepsPanel", () => ({ TeachDeviceStepsPanel: () => null }));
vi.mock("@/components/teach/TeachLessonPanel", () => ({
  TeachLessonPanel: (props: TeachLessonPanelProps) => {
    lessonProps.push(props);
    return null;
  },
}));
// Giữ `activationBlockReason` thật (thanh dưới dùng nó); chỉ thay thân bảng để ghim prop.
vi.mock("@/components/teach/TeachActivatePanel", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/components/teach/TeachActivatePanel")>()),
  TeachActivatePanel: (props: TeachActivatePanelProps) => {
    panelProps.push(props);
    return null;
  },
}));

function mountWith(draft: TeachDraft, formSaveError: string | null = null) {
  vi.mocked(useTeachSession).mockReturnValue({
    state: { ...initialTeachState, sessionId: "ts_1", draft, formSaveError },
    dispatch: vi.fn(), loadingDraft: false, draftError: null,
    owners: { candidates: [], viewerGroups: [], loading: false, error: null, truncated: false, query: "", setQuery: () => {} },
    sendMessage: vi.fn(), undoLastTurn: vi.fn(), uploadSamples: vi.fn(), runTrial: vi.fn(), activate: vi.fn(),
    refreshDraft: vi.fn(), patchDraft: vi.fn(),
  } as unknown as ReturnType<typeof useTeachSession>);
  render(
    <MemoryRouter initialEntries={["/workflows/new/ts_1"]}>
      <Routes><Route path="/workflows/new/:sessionId" element={<TeachWorkflowPage />} /></Routes>
    </MemoryRouter>,
  );
}

/** Mở một tab bước của cột phải rồi trả prop lần render cuối của khung tương ứng. */
function openStep(name: RegExp) {
  fireEvent.click(screen.getByRole("tab", { name }));
}

describe("TeachWorkflowPage → TeachActivatePanel", () => {
  beforeEach(() => { panelProps.length = 0; lessonProps.length = 0; });

  it("bản nháp có bước notify ⇒ hasNotifyStep = true; lỗi lưu bản nháp tới bảng", () => {
    mountWith({
      session_id: "ts_1",
      team_proposal: { skills: [{ id: "notify_0", name: "Báo", skill_type: "notify" }] },
    }, "Chưa lưu được bản nháp: múi giờ không hợp lệ.");
    openStep(/Kích hoạt/);
    const props = panelProps[panelProps.length - 1];
    expect(props.hasNotifyStep).toBe(true);
    expect(props.formSaveError).toBe("Chưa lưu được bản nháp: múi giờ không hợp lệ.");
  });

  it("bản nháp không có bước notify ⇒ hasNotifyStep = false (ẩn mục người nhận)", () => {
    mountWith({
      session_id: "ts_1",
      team_proposal: { skills: [{ id: "report_0", name: "Báo cáo", skill_type: "report" }] },
    });
    openStep(/Kích hoạt/);
    const props = panelProps[panelProps.length - 1];
    expect(props.hasNotifyStep).toBe(false);
  });

  it("khung Dạy từng bước được gắn vào trang với phiên, state bài dạy của reducer và ô chat", () => {
    mountWith({ session_id: "ts_1", team_proposal: { skills: [] } });
    openStep(/Các bước/);
    const props = lessonProps[lessonProps.length - 1];
    expect(props.sessionId).toBe("ts_1");
    expect(props.lesson).toBe(initialTeachState.lesson); // INV-1: không có state song song
    expect(props.chatBusy).toBe(false);
    expect(typeof props.onSay).toBe("function");
  });
});
