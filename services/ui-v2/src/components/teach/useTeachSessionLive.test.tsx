/**
 * Phiên dạy sống giữa hai cửa (spec `teach-recorded-workflow-e2e` R-1 · D-13), qua hook thật:
 *   • chỉ mở stream sự kiện SAU khi bản nháp đã nạp (biết seq bản nháp phản ánh);
 *   • sự kiện ⇒ `dispatch` vào reducer (lượt chat của Cowork hiện ở Portal);
 *   • `draft_patch` mới hơn ⇒ nạp lại `GET /teach/{id}`;
 *   • ghi gửi kèm `draft_version`; 409 `draft_version_stale` ⇒ nạp lại, trả `false`;
 *   • stream mở từ seq bản nháp đã phản ánh (không phát lại từ 0 — lần chạy thử đọc qua route);
 *   • danh sách tham số / người nhận thêm / múi giờ ⇒ `PATCH form_draft` (gộp nông), và được
 *     ghi nốt TRƯỚC khi kích hoạt; kích hoạt gửi múi giờ; client không PUT gì sau kích hoạt.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { useTeachSession } from "@/components/teach/useTeachSession";
import { teachApi } from "@/lib/teachApi";
import { subscribeTeachEvents, type TeachEventsSubscription } from "@/lib/teachEventsApi";
import { ApiError } from "@/lib/http";

vi.mock("@/components/wizard/ownerCandidates", () => ({
  useOwnerCandidates: vi.fn(() => ({
    candidates: [], viewerGroups: [], loading: false, error: null, truncated: false, query: "", setQuery: () => {},
  })),
}));
vi.mock("@/lib/teachApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/teachApi")>()),
  teachApi: { getDraft: vi.fn(), patchDraft: vi.fn(), activate: vi.fn(), streamChat: vi.fn(() => () => {}) },
}));
vi.mock("@/lib/teachEventsApi", () => ({ subscribeTeachEvents: vi.fn(() => () => {}) }));

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

const mount = (onActivated: (id: string) => void = () => {}) => renderHook(
  () => useTeachSession({ sessionId: "ts_live", onSessionCreated: () => {}, onActivated }),
  { wrapper },
);

function subscription(): TeachEventsSubscription {
  const calls = vi.mocked(subscribeTeachEvents).mock.calls;
  return calls[calls.length - 1][1];
}

describe("useTeachSession — đồng bộ sống", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(teachApi.getDraft).mockResolvedValue({
      session_id: "ts_live", draft_version: 3, last_event_seq: 7, chat_history: [],
    });
  });

  it("mở stream sau khi nạp bản nháp; lượt chat của cửa kia ⇒ đọc lại bản chưa che vào reducer", async () => {
    const { result } = mount();
    await waitFor(() => expect(subscribeTeachEvents).toHaveBeenCalledWith("ts_live", expect.objectContaining({ fromSeq: 7 })));
    expect(result.current.state.sync.lastSeq).toBe(7);
    // Server đọc lại = bản CHƯA che; payload sự kiện = bản đã che (review UI-4).
    vi.mocked(teachApi.getDraft).mockResolvedValue({
      session_id: "ts_live", draft_version: 3, last_event_seq: 8,
      chat_history: [{ role: "user", content: "gõ từ Cowork cho an@congty.vn", turn_id: "t1" }],
    });
    act(() => subscription().onEvent({
      seq: 8, kind: "chat_turn", at: null, door: "cowork",
      payload: { turn_id: "t1", role: "user", content: "gõ từ Cowork cho [EMAIL]" },
    }));
    await waitFor(() => expect(result.current.state.turns.map((t) => t.content)).toEqual(["gõ từ Cowork cho an@congty.vn"]));
  });

  it("stream dừng hẳn (401/403/404) ⇒ state báo ngắt đồng bộ (review UI-7)", async () => {
    const { result } = mount();
    await waitFor(() => expect(subscribeTeachEvents).toHaveBeenCalled());
    act(() => subscription().onClosed?.("http_401"));
    expect(result.current.state.sync.closed).toBe("http_401");
  });

  it("draft_patch mới hơn ⇒ nạp lại bản nháp", async () => {
    mount();
    await waitFor(() => expect(subscribeTeachEvents).toHaveBeenCalled());
    const before = vi.mocked(teachApi.getDraft).mock.calls.length;
    act(() => subscription().onEvent({ seq: 8, kind: "draft_patch", at: null, door: "cowork", payload: { draft_version: 4 } }));
    await waitFor(() => expect(vi.mocked(teachApi.getDraft).mock.calls.length).toBe(before + 1));
  });

  it("ghi kèm draft_version; 409 draft_version_stale ⇒ nạp lại và trả false", async () => {
    const { result } = mount();
    await waitFor(() => expect(result.current.state.draft?.draft_version).toBe(3));
    vi.mocked(teachApi.patchDraft).mockRejectedValueOnce(new ApiError(409, "Conflict", JSON.stringify({ detail: "draft_version_stale" })));
    const before = vi.mocked(teachApi.getDraft).mock.calls.length;
    let saved = true;
    await act(async () => { saved = await result.current.patchDraft({ name: "x" }); });
    expect(saved).toBe(false);
    expect(teachApi.patchDraft).toHaveBeenCalledWith("ts_live", { name: "x" }, 3);
    await waitFor(() => expect(vi.mocked(teachApi.getDraft).mock.calls.length).toBe(before + 1));
  });

  it("sửa danh sách / người nhận ⇒ PATCH form_draft (chỉ khoá đã sửa, kèm draft_version), một lần", async () => {
    vi.mocked(teachApi.patchDraft).mockResolvedValue(4);
    const { result } = mount();
    await waitFor(() => expect(result.current.state.draft?.draft_version).toBe(3));
    act(() => result.current.dispatch({ type: "FORM_CHANGED", patch: {
      paramSets: { map_0: { loginPolicy: "shared", rows: [{ label: " HN ", values: { branch: "HN", note: "" } }, { label: "", values: {} }] } },
      notifyExtras: ["Ke.Toan@CongTy.vn"],
    } }));
    await waitFor(() => expect(teachApi.patchDraft).toHaveBeenCalledWith("ts_live", {
      form_draft: {
        paramSets: { map_0: { login_policy: "shared", rows: [{ label: "HN", values: { branch: "HN" } }] } },
        notifyExtras: ["ke.toan@congty.vn"],
      },
    }, 3), { timeout: 2000 });
    expect(teachApi.patchDraft).toHaveBeenCalledTimes(1);
  });

  it("server từ chối form_draft (422 fields) ⇒ nói rõ phần sai, không nuốt", async () => {
    vi.mocked(teachApi.patchDraft).mockRejectedValue(new ApiError(422, "Unprocessable",
      JSON.stringify({ detail: { error: "VALIDATION_ERROR", fields: { notifyExtras: "invalid" } } })));
    const { result } = mount();
    await waitFor(() => expect(result.current.state.draft).not.toBeNull());
    act(() => result.current.dispatch({ type: "FORM_CHANGED", patch: { notifyExtras: ["a@congty.vn"] } }));
    await waitFor(() => expect(result.current.state.formSaveError).toBe(
      "Chưa lưu được bản nháp: người nhận thêm không hợp lệ.",
    ), { timeout: 2000 });
  });

  it("kích hoạt: ghi nốt form_draft (cả danh sách đề xuất chưa lưu) TRƯỚC, gửi múi giờ, không PUT gì sau", async () => {
    vi.mocked(teachApi.getDraft).mockResolvedValue({
      session_id: "ts_live", draft_version: 3, last_event_seq: 7, chat_history: [],
      team_proposal: { skills: [{ id: "fetch_0", name: "Tải", skill_type: "fetch", config_draft: {
        map_step_id: "fetch_0_map",
        param_set_proposal: { map_step_id: "fetch_0_map", login_policy: "fresh", rows: [{ label: "Đà Nẵng", values: { branch: "DN" } }] },
      } }] },
    });
    vi.mocked(teachApi.patchDraft).mockResolvedValue(4);
    vi.mocked(teachApi.activate).mockResolvedValue({ workflow_id: "wf_2", param_sets: { fetch_0_map: "wps_1" } });
    const onActivated = vi.fn();
    const { result } = mount(onActivated);
    await waitFor(() => expect(result.current.state.form.paramSets.fetch_0_map?.rows[0].label).toBe("Đà Nẵng"));
    act(() => result.current.activate({
      worker_id: "wk", workflow_name: "Q", schedule_mode: "auto", schedule: "0 7 * * *", timezone: "Asia/Bangkok",
    }));
    await waitFor(() => expect(onActivated).toHaveBeenCalledWith("wf_2"));
    expect(teachApi.patchDraft).toHaveBeenCalledWith("ts_live", { form_draft: {
      paramSets: { fetch_0_map: { login_policy: "fresh", rows: [{ label: "Đà Nẵng", values: { branch: "DN" } }] } },
    } }, 3);
    const patchOrder = vi.mocked(teachApi.patchDraft).mock.invocationCallOrder[0];
    expect(patchOrder).toBeLessThan(vi.mocked(teachApi.activate).mock.invocationCallOrder[0]);
    // UI-5: the version the flush just wrote is the one activation is checked against.
    expect(teachApi.activate).toHaveBeenCalledWith("ts_live", expect.objectContaining({
      timezone: "Asia/Bangkok", draft_version: 4 }));
  });

  it("kích hoạt bị từ chối vì bản nháp cũ (409, UI-5) ⇒ nạp lại, không coi là đã kích hoạt", async () => {
    vi.mocked(teachApi.activate).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({ detail: "draft_version_stale" })));
    const onActivated = vi.fn();
    const { result } = mount(onActivated);
    await waitFor(() => expect(result.current.state.draft).not.toBeNull());
    const reads = vi.mocked(teachApi.getDraft).mock.calls.length;
    act(() => result.current.activate({ worker_id: "wk", workflow_name: "Q", schedule_mode: "manual" }));
    await waitFor(() => expect(result.current.state.activateError).toContain("vừa được sửa ở nơi khác"));
    expect(teachApi.activate).toHaveBeenCalledWith("ts_live", expect.objectContaining({ draft_version: 3 }));
    await waitFor(() => expect(vi.mocked(teachApi.getDraft).mock.calls.length).toBeGreaterThan(reads));
    expect(onActivated).not.toHaveBeenCalled();
  });

  it("cửa kích hoạt từ chối (422 nêu phần) ⇒ ở lại trang, câu của server", async () => {
    vi.mocked(teachApi.activate).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      detail: "Thông tin kích hoạt chưa đầy đủ.", errors: [{ detail: "paramSets.fetch_0_map: Bước lặp chưa có dòng nào." }],
    })));
    const onActivated = vi.fn();
    const { result } = mount(onActivated);
    await waitFor(() => expect(result.current.state.draft).not.toBeNull());
    act(() => result.current.activate({ worker_id: "wk", workflow_name: "Q", schedule_mode: "manual" }));
    await waitFor(() => expect(result.current.state.activateError).toContain("paramSets.fetch_0_map"));
    expect(onActivated).not.toHaveBeenCalled();
  });

  it("bản nháp vừa đổi ở cửa khác lúc ghi nốt (409) ⇒ không kích hoạt trên bản cũ", async () => {
    vi.mocked(teachApi.patchDraft).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({ detail: "draft_version_stale" })));
    const { result } = mount();
    await waitFor(() => expect(result.current.state.draft).not.toBeNull());
    act(() => result.current.dispatch({ type: "FORM_CHANGED", patch: { notifyExtras: ["a@congty.vn"] } }));
    act(() => result.current.activate({ worker_id: "wk", workflow_name: "Q", schedule_mode: "manual" }));
    await waitFor(() => expect(result.current.state.activateError).toContain("vừa được sửa ở nơi khác"));
    expect(teachApi.activate).not.toHaveBeenCalled();
  });
});
