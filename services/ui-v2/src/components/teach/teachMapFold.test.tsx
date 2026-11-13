/**
 * "Gộp thành một bước lặp?" — đề xuất `team_proposal.fold_proposals` (contract
 * `MapFoldProposal`) và cửa nhận `accept_map_folds` (contract `TeachProposeBody`).
 *
 * Đỏ khi gỡ:
 *   • `foldProposals` / thẻ trong `TeachDeviceStepsPanel` ⇒ không hiện câu hỏi gộp;
 *   • `acceptMapFold` của `useTeachDeviceSteps` ⇒ bấm nhận không gửi `accept_map_folds`,
 *     không đi qua reducer (DEVICE_ACTION_*), không nạp lại bản nháp;
 *   • `teachApi.acceptMapFolds` ⇒ body sai khoá.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { TeachDeviceStepsPanel } from "@/components/teach/TeachDeviceStepsPanel";
import { foldBusyKey, foldProposals } from "@/components/teach/teachDeviceModel";
import { initialTeachState, teachReducer, type TeachState } from "@/components/teach/teachReducer";
import { useTeachDeviceSteps, type UseTeachDeviceSteps } from "@/components/teach/useTeachDeviceSteps";
import { api } from "@/lib/api";
import { deviceStepApi } from "@/lib/deviceStepApi";
import { deviceTestReplayApi } from "@/lib/deviceTestReplayApi";
import { teachApi, type TeachDraft, type TeachMapFoldProposal, type TeachSkillCard } from "@/lib/teachApi";

function deviceCard(id: string, region: string): TeachSkillCard {
  return {
    id, name: `Tải ${region}`, skill_type: "fetch", sources: [`Doanh thu ${region}`],
    config_draft: { step_key: id, access_method: "device_recording" },
    skill_spec: { skill_id: id, operations: [{ id: `op_${id}`, kind: "fetch", params: {
      source: "recording", access_method: "device_recording", recording_id: "rec_9",
      dynamic_params: { region } } }] },
  };
}

const PROPOSAL: TeachMapFoldProposal = {
  kind: "map_fold", reason: "shared_recording", recording_id: "rec_9",
  step_ids: ["a", "b"], sources: ["Doanh thu A", "Doanh thu B"], map_step_id: "a_map",
  rows: [{ label: "A", values: { region: "A" } }, { label: "B", values: { region: "B" } }],
  question: "Các bước 'Doanh thu A', 'Doanh thu B' dùng chung một bản ghi. Gộp thành MỘT bước lặp?",
};

const DRAFT: TeachDraft = {
  session_id: "ts_1",
  team_proposal: { skills: [deviceCard("a", "A"), deviceCard("b", "B")], fold_proposals: [PROPOSAL] },
};

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

function actions(): UseTeachDeviceSteps {
  return {
    openRecord: vi.fn(), closeRecord: vi.fn(), attach: vi.fn(), editParam: vi.fn(),
    discardParams: vi.fn(), saveParams: vi.fn(), setEffect: vi.fn(), effectSaving: null,
    effectError: null, runTest: vi.fn(), editParamSet: vi.fn(), recordingChanged: vi.fn(),
    acceptMapFold: vi.fn(),
  };
}

function stateWith(patch: Partial<TeachState> = {}): TeachState {
  return { ...initialTeachState, sessionId: "ts_1", draft: DRAFT, ...patch };
}

describe("fold_proposals — model", () => {
  it("chỉ lấy đề xuất map_fold có recording_id; bản nháp không có ⇒ rỗng", () => {
    expect(foldProposals(DRAFT)).toEqual([PROPOSAL]);
    expect(foldProposals({ session_id: "x", team_proposal: { skills: [] } })).toEqual([]);
    expect(foldProposals({ session_id: "x", team_proposal: {
      fold_proposals: [{ ...PROPOSAL, recording_id: "" }] } })).toEqual([]);
    expect(foldProposals(null)).toEqual([]);
  });
});

describe("fold_proposals — thẻ trong khung bước máy", () => {
  it("hiện câu hỏi + các dòng; bấm nhận ⇒ acceptMapFold(recording_id)", async () => {
    const acts = actions();
    render(<TeachDeviceStepsPanel state={stateWith()} actions={acts} />, { wrapper });
    const card = screen.getByTestId("teach-map-fold");
    expect(card.textContent).toContain("Gộp thành một bước lặp?");
    expect(card.textContent).toContain("region = A");
    await userEvent.click(screen.getByRole("button", { name: "Gộp thành một bước lặp" }));
    expect(acts.acceptMapFold).toHaveBeenCalledWith("rec_9");
  });

  it("đang gộp (reducer giữ khoá bận của đề xuất) ⇒ nút khoá", () => {
    const busy = teachReducer(stateWith(), { type: "DEVICE_ACTION_STARTED", stepKey: foldBusyKey("rec_9") });
    render(<TeachDeviceStepsPanel state={busy} actions={actions()} />, { wrapper });
    expect((screen.getByRole("button", { name: "Đang gộp…" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("fold_proposals — cửa nhận", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(deviceStepApi, "listSessionRecordings").mockResolvedValue([]);
    vi.spyOn(deviceTestReplayApi, "listForSession").mockResolvedValue([]);
  });

  it("teachApi.acceptMapFolds gửi { accept_map_folds } tới propose", async () => {
    const propose = vi.spyOn(api, "propose").mockResolvedValue({ ok: true, data: {} });
    await teachApi.acceptMapFolds("ts_1", ["rec_9"]);
    expect(propose).toHaveBeenCalledWith("ts_1", { accept_map_folds: ["rec_9"] });
  });

  it("hook: bận/xong qua reducer rồi nạp lại bản nháp (HYDRATE)", async () => {
    const accept = vi.spyOn(teachApi, "acceptMapFolds").mockResolvedValue();
    const dispatch = vi.fn();
    const refreshDraft = vi.fn();
    const { result } = renderHook(() => useTeachDeviceSteps({
      sessionId: "ts_1", state: initialTeachState, dispatch, refreshDraft,
    }), { wrapper });
    act(() => result.current.acceptMapFold("rec_9"));
    await waitFor(() => expect(refreshDraft).toHaveBeenCalled());
    expect(accept).toHaveBeenCalledWith("ts_1", ["rec_9"]);
    expect(dispatch).toHaveBeenCalledWith({ type: "DEVICE_ACTION_STARTED", stepKey: foldBusyKey("rec_9") });
    expect(dispatch).toHaveBeenCalledWith({ type: "DEVICE_ACTION_DONE", stepKey: foldBusyKey("rec_9") });
  });

  it("server từ chối (422) ⇒ lỗi vào reducer, không nạp lại", async () => {
    vi.spyOn(teachApi, "acceptMapFolds").mockRejectedValue(new Error("x"));
    const dispatch = vi.fn();
    const refreshDraft = vi.fn();
    const { result } = renderHook(() => useTeachDeviceSteps({
      sessionId: "ts_1", state: initialTeachState, dispatch, refreshDraft,
    }), { wrapper });
    act(() => result.current.acceptMapFold("rec_9"));
    await waitFor(() => expect(dispatch).toHaveBeenCalledWith(
      expect.objectContaining({ type: "DEVICE_ACTION_FAILED" })));
    expect(refreshDraft).not.toHaveBeenCalled();
  });
});
