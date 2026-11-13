/**
 * Bước "làm trên máy" trong Dạy việc (spec tax-reconciliation-onboarding R-3 · R-4).
 *
 * Đỏ khi gỡ:
 *   • nhánh `DEVICE_*` trong `teachReducer` ⇒ các test reducer đỏ (state không đổi,
 *     chạy thử cũ không bị đánh dấu cũ);
 *   • `deviceSteps` / `isDeviceOp` ⇒ khung không hiện bước máy, "Đã ghi: N bước" mất;
 *   • `reusableRecordings` ⇒ không có lựa chọn dùng lại bản ghi;
 *   • `coworkRecordLink` ⇒ yêu cầu ghi không mang `teach_session_id` + `step_key`.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import userEvent from "@testing-library/user-event";
import { TeachDeviceStepsPanel } from "@/components/teach/TeachDeviceStepsPanel";
import { deviceSteps, reusableRecordings } from "@/components/teach/teachDeviceModel";
import { initialTeachState, teachReducer, type TeachState } from "@/components/teach/teachReducer";
import type { UseTeachDeviceSteps } from "@/components/teach/useTeachDeviceSteps";
import { coworkRecordLink, type TeachStepRecording } from "@/lib/deviceStepApi";
import type { TeachDraft, TeachSkillCard } from "@/lib/teachApi";

function deviceCard(id: string, name: string, params: Record<string, string> = {}): TeachSkillCard {
  return {
    id, name, skill_type: "fetch",
    config_draft: { step_key: id, access_method: "device_recording" },
    skill_spec: {
      skill_id: id,
      operations: [{
        id: `op_fetch_${id}`, kind: "fetch",
        params: {
          source: "recording", access_method: "device_recording",
          recording_id: `rec_pending_${id}`, dynamic_params: params,
          target_url: "https://portal.example.test/login",
        },
      }],
    },
  };
}

const DRAFT: TeachDraft = {
  session_id: "ts_1",
  team_proposal: {
    skills: [
      deviceCard("file_a_1", "Tải file A 1", { account_code: "0101" }),
      deviceCard("file_a_2", "Tải file A 2", { account_code: "0202" }),
      { id: "op_1_merge", name: "Gộp", skill_type: "transform",
        skill_spec: { operations: [{ id: "m", kind: "merge", params: { mode: "concat" } }] } },
      { id: "srv", name: "Cổng server", skill_type: "fetch",
        skill_spec: { operations: [{ id: "f", kind: "fetch",
          params: { source: "recording", access_method: "browser_recording", recording_id: "rec_x" } }] } },
    ],
  },
};

const RECORDED: TeachStepRecording = {
  step_key: "file_a_1", recording_id: "rec_1", recorded_here: true,
  name: "Cổng A", step_count: 7,
};

/** Thẻ bước máy đọc schema tham số bằng TanStack Query ⇒ cần client (không gọi mạng ở đây). */
function QueryWrap({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

function stateWith(patch: Partial<TeachState> = {}): TeachState {
  return { ...initialTeachState, sessionId: "ts_1", draft: DRAFT, ...patch };
}

function actions(): UseTeachDeviceSteps {
  return {
    openRecord: vi.fn(), closeRecord: vi.fn(), attach: vi.fn(),
    editParam: vi.fn(), discardParams: vi.fn(), saveParams: vi.fn(),
    setEffect: vi.fn(), effectSaving: null, effectError: null, runTest: vi.fn(), editParamSet: vi.fn(), recordingChanged: vi.fn(),
    acceptMapFold: vi.fn(),
  };
}

describe("teachDeviceModel", () => {
  it("chỉ thẻ có thao tác device_recording là bước máy, kèm tham số và bản ghi", () => {
    const steps = deviceSteps(DRAFT, [RECORDED]);
    expect(steps.map((s) => s.stepKey)).toEqual(["file_a_1", "file_a_2"]);
    expect(steps[0].fixedParams).toEqual({ account_code: "0101" });
    expect(steps[0].recording?.step_count).toBe(7);
    expect(steps[1].recording).toBeNull();
  });

  it("R-8: thẻ action gửi biểu mẫu qua bản ghi cũng là bước máy, đánh dấu gửi biểu mẫu", () => {
    // RED nếu `isDeviceOp` chỉ nhận `fetch`: bước gửi biểu mẫu không có nút "Ghi trên Cowork".
    const submit: TeachSkillCard = {
      id: "act_ppx", name: "Tạo tài khoản", skill_type: "action",
      config_draft: { step_key: "act_ppx", access_method: "device_recording" },
      skill_spec: { skill_id: "act_ppx", operations: [{ id: "op_submit_0", kind: "tool_call",
        params: { source: "recording", access_method: "device_recording",
          recording_id: "rec_pending_act_ppx", dynamic_params: { full_name: "${read.next.full_name}" } } }] },
    };
    const mcpWrite: TeachSkillCard = {
      id: "write_x", name: "Ghi hệ thống", skill_type: "action",
      skill_spec: { operations: [{ id: "w", kind: "tool_call",
        params: { server: "inside", tool: "onboarding_update" } }] },
    };
    const draft = { ...DRAFT, team_proposal: { skills: [deviceCard("file_a_1", "A"), submit, mcpWrite] } };
    const steps = deviceSteps(draft, []);
    expect(steps.map((s) => [s.stepKey, s.submitsForm])).toEqual([["file_a_1", false], ["act_ppx", true]]);
    expect(steps[1].fixedParams).toEqual({ full_name: "${read.next.full_name}" });
  });

  it("dùng lại = bản ghi của bước khác, không lặp, không gồm bản đang gắn", () => {
    const rows = [RECORDED, { ...RECORDED, step_key: "x", recorded_here: false }];
    expect(reusableRecordings(rows, "file_a_2").map((r) => r.recordingId)).toEqual(["rec_1"]);
    expect(reusableRecordings(rows, "file_a_1")).toEqual([]);
  });

  it("yêu cầu ghi mang teach_session_id + step_key (+ địa chỉ điền sẵn)", () => {
    const raw = coworkRecordLink({
      teach_session_id: "ts_1", step_key: "file_a_1",
      start_url: "https://portal.example.test/a?x=1&y=2", label: "Tải file A 1",
    });
    expect(raw).toBe("rai-cowork://record?teach_session_id=ts_1&step_key=file_a_1"
      + `&start_url=${encodeURIComponent("https://portal.example.test/a?x=1&y=2")}`
      + `&label=${encodeURIComponent("Tải file A 1")}`);
    const link = new URL(raw);
    expect(link.searchParams.get("label")).toBe("Tải file A 1");
    expect(coworkRecordLink({ teach_session_id: "s", step_key: "k", start_url: "javascript:x" }))
      .toBe("rai-cowork://record?teach_session_id=s&step_key=k");
  });

  it("không gửi thứ Cowork sẽ từ chối cả link (review pass 1)", () => {
    // RED nếu bỏ lọc: Cowork (`ipc_links.rs`) từ chối CẢ link khi start_url có
    // user:pass@ hoặc > 2048 ký tự, hay nhãn có ký tự điều khiển / > 200 ký tự.
    const base = "rai-cowork://record?teach_session_id=s&step_key=k";
    expect(coworkRecordLink({ teach_session_id: "s", step_key: "k",
      start_url: "https://u:p@portal.example.test/" })).toBe(base);
    expect(coworkRecordLink({ teach_session_id: "s", step_key: "k",
      start_url: `https://portal.example.test/${"a".repeat(2048)}` })).toBe(base);
    const link = new URL(coworkRecordLink({ teach_session_id: "s", step_key: "k",
      label: `Tải\nfile\t${"Đ".repeat(300)}` }));
    const label = link.searchParams.get("label") ?? "";
    expect(label.startsWith("Tải file ")).toBe(true);
    expect(Array.from(label).some((ch) => ch.charCodeAt(0) < 0x20)).toBe(false);
    expect(Array.from(label).length).toBeLessThanOrEqual(200);
  });
});

describe("teachReducer — DEVICE_*", () => {
  it("nạp bản ghi đóng hộp chờ ghi khi bước đó đã có bản ghi", () => {
    let state = teachReducer(stateWith(), { type: "DEVICE_RECORD_OPENED", stepKey: "file_a_1" });
    expect(state.device.recordingStep).toBe("file_a_1");
    state = teachReducer(state, { type: "DEVICE_RECORDINGS_LOADED", recordings: [] });
    expect(state.device.recordingStep).toBe("file_a_1");
    state = teachReducer(state, { type: "DEVICE_RECORDINGS_LOADED", recordings: [RECORDED] });
    expect(state.device.recordingStep).toBeNull();
    expect(state.device.recordings).toEqual([RECORDED]);
  });

  it("ghi lại: hộp chờ chỉ đóng khi có bản ghi MỚI, và chạy thử cũ hết hiệu lực (review pass 1)", () => {
    // RED khi đóng hộp chỉ vì bước "đã có bản ghi": lần hỏi lại đầu tiên trả bản CŨ
    // và đóng hộp trước khi người dùng kịp ghi lại trên Cowork.
    let state = teachReducer(stateWith(), { type: "DEVICE_RECORDINGS_LOADED", recordings: [RECORDED] });
    state = { ...state, trial: { status: "succeeded" } as unknown as TeachState["trial"], trialStale: false };
    state = teachReducer(state, { type: "DEVICE_RECORD_OPENED", stepKey: "file_a_1" });
    state = teachReducer(state, { type: "DEVICE_RECORDINGS_LOADED", recordings: [RECORDED] });
    expect(state.device.recordingStep).toBe("file_a_1");
    expect(state.trialStale).toBe(false);
    const again = { ...RECORDED, recording_id: "rec_2" };
    state = teachReducer(state, { type: "DEVICE_RECORDINGS_LOADED", recordings: [again] });
    expect(state.device.recordingStep).toBeNull();
    expect(state.trialStale).toBe(true);
  });

  it("sửa tham số giữ bản tạm; lưu xong xoá bản tạm và đánh dấu chạy thử cũ", () => {
    let state = stateWith({ trial: { overall_status: "pass" } });
    state = teachReducer(state, { type: "DEVICE_PARAM_EDITED", stepKey: "file_a_1", name: "account_code", value: "9" });
    expect(state.device.paramEdits).toEqual({ file_a_1: { account_code: "9" } });
    expect(state.trialStale).toBe(false);
    state = teachReducer(state, { type: "DEVICE_ACTION_STARTED", stepKey: "file_a_1" });
    expect(state.device.busyStep).toBe("file_a_1");
    state = teachReducer(state, { type: "DEVICE_ACTION_DONE", stepKey: "file_a_1" });
    expect(state.device.paramEdits).toEqual({});
    expect(state.device.busyStep).toBeNull();
    expect(state.trialStale).toBe(true);
  });

  it("lỗi giữ bản tạm để người dùng sửa lại; bỏ thay đổi thì xoá", () => {
    let state = teachReducer(stateWith(), { type: "DEVICE_PARAM_EDITED", stepKey: "k", name: "a", value: "1" });
    state = teachReducer(state, { type: "DEVICE_ACTION_FAILED", message: "hỏng" });
    expect(state.device.error).toBe("hỏng");
    expect(state.device.paramEdits.k).toEqual({ a: "1" });
    state = teachReducer(state, { type: "DEVICE_PARAMS_DISCARDED", stepKey: "k" });
    expect(state.device.paramEdits).toEqual({});
  });
});

describe("TeachDeviceStepsPanel", () => {
  it("hiện 'Đã ghi: N bước' / 'Chưa ghi' cho từng bước máy", () => {
    const state = stateWith({ device: { ...initialTeachState.device, recordings: [RECORDED] } });
    render(<TeachDeviceStepsPanel state={state} actions={actions()} />, { wrapper: QueryWrap });
    const cards = screen.getAllByTestId("device-step");
    expect(cards).toHaveLength(2);
    expect(within(cards[0]).getByText("Đã ghi: 7 bước")).toBeTruthy();
    expect(within(cards[1]).getByText("Chưa ghi")).toBeTruthy();
  });

  it("Ghi trên Cowork mở yêu cầu ghi gắn đúng phiên + bước", async () => {
    const acts = actions();
    const { rerender } = render(<TeachDeviceStepsPanel state={stateWith()} actions={acts} />, { wrapper: QueryWrap });
    const second = screen.getAllByTestId("device-step")[1];
    await userEvent.click(within(second).getByRole("button", { name: /Ghi trên Cowork/ }));
    expect(acts.openRecord).toHaveBeenCalledWith("file_a_2");

    const open = stateWith({ device: { ...initialTeachState.device, recordingStep: "file_a_2" } });
    rerender(<TeachDeviceStepsPanel state={open} actions={acts} />);
    const link = screen.getByRole("link", { name: "Mở Cowork để ghi" }).getAttribute("href") ?? "";
    expect(link).toContain("rai-cowork://record?");
    expect(link).toContain("teach_session_id=ts_1");
    expect(link).toContain("step_key=file_a_2");
    expect((screen.getByLabelText("Hoặc dán mã này vào Cowork") as HTMLInputElement).value).toBe(link);
  });

  it("dùng lại bản ghi của bước khác gọi attach với đúng bản ghi", async () => {
    const acts = actions();
    const state = stateWith({ device: { ...initialTeachState.device, recordings: [RECORDED] } });
    render(<TeachDeviceStepsPanel state={state} actions={acts} />, { wrapper: QueryWrap });
    const second = screen.getAllByTestId("device-step")[1];
    await userEvent.click(within(second).getByRole("button", { name: /Dùng cho bước này/ }));
    expect(acts.attach).toHaveBeenCalledWith("file_a_2", "rec_1");
  });

  it("sửa tham số cố định rồi lưu", async () => {
    const acts = actions();
    const state = stateWith({
      device: { ...initialTeachState.device, paramEdits: { file_a_1: { account_code: "0909" } } },
    });
    render(<TeachDeviceStepsPanel state={state} actions={acts} />, { wrapper: QueryWrap });
    const first = screen.getAllByTestId("device-step")[0];
    expect((within(first).getByLabelText("account_code") as HTMLInputElement).value).toBe("0909");
    await userEvent.type(within(first).getByLabelText("account_code"), "1");
    expect(acts.editParam).toHaveBeenLastCalledWith("file_a_1", "account_code", "09091");
    await userEvent.click(within(first).getByRole("button", { name: "Lưu tham số" }));
    expect(acts.saveParams).toHaveBeenCalledWith(
      expect.objectContaining({ stepKey: "file_a_1", opId: "op_fetch_file_a_1" }),
      { account_code: "0909" },
    );
  });

  it("TD-0674: Loại thao tác — chưa phân loại hiện là Ghi (an toàn); Chỉ đọc hiện đúng", () => {
    // RED nếu gỡ `TeachDeviceEffectField` khỏi thẻ, hoặc `effectiveEffect` coi null là đọc.
    const read = { ...RECORDED, step_key: "file_a_2", recording_id: "rec_2", effect: "read" as const };
    const state = stateWith({ device: { ...initialTeachState.device, recordings: [{ ...RECORDED, effect: null }, read] } });
    render(<TeachDeviceStepsPanel state={state} actions={actions()} />, { wrapper: QueryWrap });
    const [first, second] = screen.getAllByTestId("device-step");
    const group = within(first).getByRole("group", { name: "Loại thao tác" });
    expect((within(group).getByLabelText(/^Ghi \(gửi/) as HTMLInputElement).checked).toBe(true);
    expect((within(group).getByLabelText(/^Chỉ đọc/) as HTMLInputElement).checked).toBe(false);
    expect(within(first).getByText("Chưa phân loại — coi là Ghi (an toàn).")).toBeTruthy();
    expect((within(second).getByLabelText(/^Chỉ đọc/) as HTMLInputElement).checked).toBe(true);
    expect(within(second).queryByText(/Chưa phân loại/)).toBeNull();
  });

  it("TD-0674: chọn Chỉ đọc gọi setEffect(read) cho bản ghi đang gắn; lỗi server hiện trên thẻ", async () => {
    const acts = actions();
    const state = stateWith({ device: { ...initialTeachState.device, recordings: [{ ...RECORDED, effect: "write" }] } });
    const { rerender } = render(<TeachDeviceStepsPanel state={state} actions={acts} />, { wrapper: QueryWrap });
    const first = screen.getAllByTestId("device-step")[0];
    await userEvent.click(within(first).getByLabelText(/^Chỉ đọc/));
    expect(acts.setEffect).toHaveBeenCalledWith("rec_1", "read");

    const failed = { ...acts, effectError: { recordingId: "rec_1", message: "Bản ghi đã khoá — ghi lại để đổi." } };
    rerender(<TeachDeviceStepsPanel state={state} actions={failed} />);
    expect(within(screen.getAllByTestId("device-step")[0]).getByRole("alert").textContent)
      .toBe("Bản ghi đã khoá — ghi lại để đổi.");
    const saving = { ...acts, effectSaving: "rec_1" };
    rerender(<TeachDeviceStepsPanel state={state} actions={saving} />);
    expect((screen.getByRole("group", { name: "Loại thao tác" }) as HTMLFieldSetElement).disabled).toBe(true);
  });

  it("không có bước máy ⇒ không hiện khung", () => {
    const { container } = render(
      <TeachDeviceStepsPanel state={stateWith({ draft: { session_id: "ts_1" } })} actions={actions()} />,
    );
    expect(container.innerHTML).toBe("");
  });
});
