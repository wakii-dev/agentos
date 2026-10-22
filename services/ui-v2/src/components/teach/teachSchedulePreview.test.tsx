/**
 * Review MAP-11: the teach activation panel previews the next firings WITH the draft's
 * relative-date defaults ("tháng trước"), before any workflow exists — the server resolves
 * them (one resolver), the panel only hands them over.
 *
 * Red when removed: `draftRelativeDefaults` returns nothing, or the panel does not pass it
 * to `SchedulePicker` (the preview request then carries `default_inputs: {}`).
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { draftRelativeDefaults } from "@/components/teach/teachActivationFollowUp";
import { TeachActivatePanel } from "@/components/teach/TeachActivatePanel";
import { initialTeachState } from "@/components/teach/teachReducer";
import type { TeachDraft } from "@/lib/teachApi";

const DRAFT = {
  session_id: "ts_1",
  team_proposal: { skills: [
    { id: "dl", name: "Tải", skill_type: "fetch", config_draft: { param_proposals: [
      { key: "tu_ngay", type: "date", format: "dd/MM/yyyy", mode: "relative", default: { relative: "M-1:SOM" } },
      { key: "chi_nhanh", type: "enum", mode: "iterate", default: null },
    ] } },
    { id: "dl2", name: "Tải 2", skill_type: "fetch", config_draft: { param_proposals: [
      { key: "tu_ngay", type: "date", mode: "relative", default: { relative: "D-1" } },
    ] } },
  ] },
} as unknown as TeachDraft;

describe("xem trước lịch ở bảng kích hoạt (review MAP-11)", () => {
  it("lấy mặc định ngày tương đối của bản nháp, khoá đầu tiên thắng", () => {
    expect(draftRelativeDefaults(DRAFT)).toEqual({ tu_ngay: { relative: "M-1:SOM", format: "dd/MM/yyyy" } });
    expect(draftRelativeDefaults(null)).toEqual({});
  });

  it("bộ lịch gửi các mặc định đó cho server giải", async () => {
    const spy = vi.spyOn(api, "previewScheduleDatesDraft").mockResolvedValue({
      resolved: {}, next_fire: "2026-11-03T08:00:00+07:00", timezone: "Asia/Ho_Chi_Minh", firings: [] });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <TeachActivatePanel form={{ ...initialTeachState.form, scheduleMode: "auto" }} onFormChange={vi.fn()}
          owners={{ candidates: [], viewerGroups: [], loading: false, error: null, truncated: false, query: "", setQuery: vi.fn() }}
          blockedReason="" activating={false} activateError={null} onActivate={vi.fn()}
          previewInputs={draftRelativeDefaults(DRAFT)} />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("radio", { name: "Tự chạy theo lịch" })).toHaveProperty("checked", true);
    await waitFor(() => expect(spy).toHaveBeenCalledWith(expect.objectContaining({
      default_inputs: { tu_ngay: { relative: "M-1:SOM", format: "dd/MM/yyyy" } } })));
  });
});
