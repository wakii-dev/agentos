/**
 * S2-L phần F (spec `teach-recorded-workflow-e2e`) — luật thuần, mỗi luật đỏ khi gỡ bản sửa:
 *   • INV-1: danh sách tham số / người nhận thêm / múi giờ gõ TRƯỚC kích hoạt ⇒ `form_draft`
 *     (`formDraftPatch`) và nạp lại được (`HYDRATE` → `hydratedForm`); khoá đang sửa tay giữ;
 *     bước lặp chưa có danh sách lấy đề xuất của composer (`param_set_proposal`).
 *   • Lần chạy thử mới nhất theo server (`DEVICE_TESTS_LOADED`) không đè con trỏ mới hơn.
 *   • Thân bước lặp nằm TRONG node map ở danh sách "Các bước sẽ làm".
 *   • Quy tắc chưa biểu diễn được (`rule_gaps`) hiện nguyên câu.
 *   • MỘT chỗ chọn ô nhập HTML theo kiểu tham số (`paramRules.htmlInputType`).
 */
import { describe, expect, it } from "vitest";
import { formDraftPatch, hydratedFormExtras, storedParamSet } from "@/components/teach/teachFormDraft";
import { initialTeachState, teachReducer, type TeachState } from "@/components/teach/teachReducer";
import { draftSteps } from "@/components/teach/teachDraftModel";
import { draftRuleGaps } from "@/components/teach/teachRulesModel";
import { htmlInputType } from "@/components/recording/paramRules";
import type { TeachDraft } from "@/lib/teachApi";

const SET = { loginPolicy: "fresh" as const, rows: [{ label: "Hà Nội", values: { branch: "HN" } }] };

describe("formDraftPatch — chỉ khoá đã sửa, chỉ khi khác server", () => {
  const form = { paramSets: { map_0: SET }, notifyExtras: ["A@CongTy.vn"], schedule: { cron: "0 7 * * *", timezone: "Asia/Bangkok" } };

  it("chưa sửa gì ⇒ không ghi (mở trang không tự PATCH)", () => {
    expect(formDraftPatch({ form, edits: {}, saved: {} })).toBeNull();
  });

  it("đã sửa ⇒ gửi dạng lưu (WorkflowParamSetPut, email chữ thường, múi giờ)", () => {
    expect(formDraftPatch({ form, edits: { paramSets: true, notifyExtras: true, schedule: true }, saved: {} })).toEqual({
      paramSets: { map_0: { login_policy: "fresh", rows: [{ label: "Hà Nội", values: { branch: "HN" } }] } },
      notifyExtras: ["a@congty.vn"],
      timezone: "Asia/Bangkok",
    });
  });

  it("server đã khớp ⇒ không ghi lại (không vòng PATCH sau mỗi lần nạp lại)", () => {
    const saved = {
      paramSets: { map_0: { login_policy: "fresh", rows: [{ label: "Hà Nội", values: { branch: "HN" } }] } },
      notifyExtras: ["a@congty.vn"], timezone: "Asia/Bangkok",
    };
    expect(formDraftPatch({ form, edits: { paramSets: true, notifyExtras: true, schedule: true }, saved })).toBeNull();
  });

  it("lịch cron chọn ở bảng kích hoạt (chế độ tự động) cũng bền trước kích hoạt", () => {
    expect(formDraftPatch({ form: { ...form, scheduleMode: "auto" }, edits: { schedule: true }, saved: { timezone: "Asia/Bangkok" } }))
      .toEqual({ schedule: "0 7 * * *", scheduleMode: "auto" });
    expect(formDraftPatch({ form: { ...form, scheduleMode: "manual" }, edits: { schedule: true }, saved: { timezone: "Asia/Bangkok" } }))
      .toBeNull();
  });

  it("lúc kích hoạt (includeUnsaved) gửi cả danh sách người dùng chưa sửa nhưng server chưa có", () => {
    expect(formDraftPatch({ form: { ...form, notifyExtras: [] }, edits: {}, saved: {}, includeUnsaved: true })).toEqual({
      paramSets: { map_0: { login_policy: "fresh", rows: [{ label: "Hà Nội", values: { branch: "HN" } }] } },
    });
  });

  it("dòng chưa có nhãn / ô trống bị bỏ để PATCH không 422 giữa lúc gõ; không còn dòng ⇒ bỏ khoá", () => {
    expect(storedParamSet({ loginPolicy: "shared", rows: [{ label: " A ", values: { k: " 1 ", e: "" } }, { label: "  ", values: { k: "2" } }] }))
      .toEqual({ login_policy: "shared", rows: [{ label: "A", values: { k: "1" } }] });
    expect(storedParamSet({ loginPolicy: "fresh", rows: [{ label: "", values: {} }] })).toBeNull();
  });
});

const PROPOSAL_DRAFT: TeachDraft = {
  session_id: "ts_1",
  team_proposal: { skills: [{
    id: "fetch_0", name: "Tải", skill_type: "fetch",
    config_draft: { map_step_id: "fetch_0_map", param_set_proposal: {
      map_step_id: "fetch_0_map", login_policy: "fresh", rows: [{ label: "Đà Nẵng", values: { branch: "DN", n: 3 } }],
    } },
  }] },
  current_graph: { nodes: [{ id: "fetch_0_map", type: "map", data: { body: "fetch_0" } }, { id: "fetch_0" }] },
};

describe("HYDRATE — form_draft về lại biểu mẫu (F5 không mất)", () => {
  it("nạp danh sách / người nhận / múi giờ từ form_draft", () => {
    const state = teachReducer(initialTeachState, { type: "HYDRATE", draft: {
      session_id: "ts_1",
      form_draft: {
        paramSets: { map_0: { login_policy: "shared", rows: [{ label: "HN", values: { branch: "HN", limit: 12 } }] } },
        notifyExtras: ["a@congty.vn"], timezone: "Asia/Tokyo",
      },
    } });
    expect(state.form.paramSets).toEqual({ map_0: { loginPolicy: "shared", rows: [{ label: "HN", values: { branch: "HN", limit: "12" } }] } });
    expect(state.form.notifyExtras).toEqual(["a@congty.vn"]);
    expect(state.form.schedule.timezone).toBe("Asia/Tokyo");
  });

  it("khoá đang sửa tay thì GIỮ (nạp lại không xoá chữ đang gõ)", () => {
    let state: TeachState = teachReducer(initialTeachState, { type: "FORM_CHANGED", patch: { paramSets: { map_0: SET }, notifyExtras: ["x@congty.vn"] } });
    expect(state.formEdits).toMatchObject({ paramSets: true, notifyExtras: true });
    state = teachReducer(state, { type: "HYDRATE", draft: { session_id: "ts_1", form_draft: { notifyExtras: [] } } });
    expect(state.form.paramSets).toEqual({ map_0: SET });
    expect(state.form.notifyExtras).toEqual(["x@congty.vn"]);
  });

  it("bước lặp chưa có danh sách ⇒ lấy đề xuất của composer (vẫn sửa được); server có thì server thắng", () => {
    const seeded = hydratedFormExtras(PROPOSAL_DRAFT, initialTeachState);
    expect(seeded.paramSets.fetch_0_map).toEqual({ loginPolicy: "fresh", rows: [{ label: "Đà Nẵng", values: { branch: "DN", n: "3" } }] });
    const saved = hydratedFormExtras({ ...PROPOSAL_DRAFT, form_draft: { paramSets: {
      fetch_0_map: { login_policy: "shared", rows: [{ label: "Huế", values: { branch: "HUE" } }] },
    } } }, initialTeachState);
    expect(saved.paramSets.fetch_0_map.rows[0].label).toBe("Huế");
  });

  it("lỗi lưu bản nháp đi vào reducer và được xoá khi lưu được", () => {
    const failed = teachReducer(initialTeachState, { type: "FORM_SAVE_FAILED", message: "x" });
    expect(failed.formSaveError).toBe("x");
    expect(teachReducer(failed, { type: "FORM_SAVED" }).formSaveError).toBeNull();
  });
});

describe("DEVICE_TESTS_LOADED — lần chạy thử mới nhất của mỗi bước theo server", () => {
  it("đặt con trỏ cho bước chưa có; KHÔNG đè con trỏ do sự kiện mới hơn đặt", () => {
    let state = teachReducer(initialTeachState, {
      type: "DEVICE_TEST_SEEN", stepKey: "b", testReplayId: "etr_new", verdict: "pending", seq: 20, live: true,
    });
    state = teachReducer(state, {
      type: "DEVICE_TESTS_LOADED", seq: 10,
      items: [{ stepKey: "a", testReplayId: "etr_a", verdict: "fail" }, { stepKey: "b", testReplayId: "etr_old", verdict: "pass" }],
    });
    expect(state.device.tests.a).toEqual({ testReplayId: "etr_a", verdict: "fail", seq: 10 });
    expect(state.device.tests.b.testReplayId).toBe("etr_new");
  });
});

describe("draftSteps — thân bước lặp nằm TRONG node map", () => {
  it("thẻ thân bước hiện bên trong map, không là bước cấp trên riêng", () => {
    const steps = draftSteps({
      ...PROPOSAL_DRAFT,
      current_graph: { nodes: [
        { id: "fetch_0_map", type: "map", data: { body: "fetch_0", label: "Tải theo chi nhánh" } }, { id: "fetch_0" }, { id: "report_0" },
      ] },
      team_proposal: { skills: [
        ...(PROPOSAL_DRAFT.team_proposal?.skills ?? []),
        { id: "report_0", name: "Báo cáo", skill_type: "report" },
      ] },
    });
    expect(steps.map((s) => s.id)).toEqual(["fetch_0_map", "report_0"]);
    expect(steps[0].name).toBe("Tải theo chi nhánh");
    expect(steps[0].body?.map((s) => s.id)).toEqual(["fetch_0"]);
  });

  it("bản nháp chỉ có sơ đồ: node thân bước cũng lồng vào map", () => {
    const steps = draftSteps({ session_id: "s", current_graph: PROPOSAL_DRAFT.current_graph });
    expect(steps).toHaveLength(1);
    expect(steps[0].body?.[0].id).toBe("fetch_0");
  });
});

describe("rule_gaps + htmlInputType", () => {
  it("quy tắc chưa biểu diễn được: nguyên câu người dạy + tên bước", () => {
    expect(draftRuleGaps({
      session_id: "s",
      team_proposal: { skills: [{ id: "t_0", name: "Lọc", skill_type: "transform" }] },
      rule_gaps: [{ key: "g1", skill_id: "t_0", sentence: "bỏ dòng khách VIP", status: "chưa biểu diễn được" }, { sentence: " " }],
    })).toEqual([{ key: "g1", sentence: "bỏ dòng khách VIP", stepName: "Lọc" }]);
  });

  it("một chỗ chọn ô nhập theo kiểu", () => {
    expect(["text", "number", "integer", "date", "datetime", "enum", "boolean"].map((t) => htmlInputType(t as never)))
      .toEqual(["text", "number", "number", "date", "datetime-local", "text", "text"]);
  });
});
