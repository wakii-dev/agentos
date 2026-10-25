/**
 * Reducer phiên dạy việc — luật hợp nhất (spec v3-teach-byot O-1 · O-2, INV-1 §3.4).
 *
 * Mỗi test dưới đây đỏ khi gỡ đúng một luật trong `teachReducer`:
 *   • gộp mảnh chữ vào MỘT lượt đang stream (gỡ `appendDelta` ⇒ nhiều bong bóng rời);
 *   • `HYDRATE` không xoá lượt đang stream (gỡ nhánh `streaming` ⇒ mất câu đang chảy);
 *   • bản nháp đổi ⇒ phán quyết chạy thử cũ bị đánh dấu hết hiệu lực (gỡ ⇒ xanh cũ
 *     vẫn mở được kích hoạt — đúng loại silent-wrong §0 cấm);
 *   • lượt lỗi thì bỏ câu nửa vời (gỡ ⇒ câu một nửa nằm lại như thể là trả lời);
 *   • nạp lại cùng một slot thì THAY THẾ thẻ xem trước (gỡ ⇒ nhân đôi).
 */
import { describe, expect, it } from "vitest";
import {
  initialTeachState, teachReducer, type TeachState,
} from "@/components/teach/teachReducer";
import { activationReadiness, draftSteps } from "@/components/teach/teachDraftModel";
import type { TeachDraft, TeachSamplePreview, TeachV2Setup } from "@/lib/teachApi";

function draftOf(partial: Partial<TeachDraft> = {}): TeachDraft {
  return { session_id: "sess_1", name: "Đối soát sổ phụ", ...partial };
}

function sample(slot: string, filename: string): TeachSamplePreview {
  return { slot, filename, columns: ["Ngày", "Số tiền"], rows: [{ "Ngày": "01/10", "Số tiền": 1000 }] };
}

function reduce(state: TeachState, ...actions: Parameters<typeof teachReducer>[1][]): TeachState {
  return actions.reduce((acc, action) => teachReducer(acc, action), state);
}

describe("teachReducer — một lượt hội thoại", () => {
  it("gộp các mảnh chữ vào MỘT lượt đang stream rồi chốt bằng câu cuối", () => {
    const after = reduce(
      initialTeachState,
      { type: "TURN_SENT", message: "đối soát sổ phụ MB với Bravo" },
      { type: "DELTA", text: "Mình hiểu " },
      { type: "DELTA", text: "là đối soát." },
    );
    expect(after.turns).toHaveLength(2);
    expect(after.turns[0]).toMatchObject({ role: "user", content: "đối soát sổ phụ MB với Bravo" });
    expect(after.turns[1]).toMatchObject({ role: "assistant", content: "Mình hiểu là đối soát.", streaming: true });
    expect(after.sending).toBe(true);

    const done = teachReducer(after, {
      type: "TURN_DONE", reply: "Mình hiểu là đối soát.", suggestions: ["Ngưỡng lệch?"], turnId: "trn_1",
    });
    expect(done.sending).toBe(false);
    expect(done.turns).toHaveLength(2);
    expect(done.turns[1]).toMatchObject({ streaming: false, turn_id: "trn_1" });
    expect(done.suggestions).toEqual(["Ngưỡng lệch?"]);
  });

  it("lượt lỗi thì BỎ câu đang chảy, không để lại câu một nửa", () => {
    const after = reduce(
      initialTeachState,
      { type: "TURN_SENT", message: "xin chào" },
      { type: "DELTA", text: "Mình đang" },
      { type: "TURN_FAILED", message: "Cuộc trò chuyện bị gián đoạn — vui lòng thử lại." },
    );
    expect(after.sending).toBe(false);
    expect(after.turns).toHaveLength(1);
    expect(after.turns[0].role).toBe("user");
    expect(after.error).toContain("gián đoạn");
  });

  it("câu hỏi lại kết thúc lượt và giữ các lựa chọn trả lời nhanh", () => {
    const after = reduce(
      initialTeachState,
      { type: "TURN_SENT", message: "đối soát" },
      { type: "ASK_USER", question: "Khoá so khớp là cột nào?", options: ["Mã giao dịch", "Số tiền"], turnId: "trn_2" },
    );
    expect(after.sending).toBe(false);
    expect(after.pendingQuestion).toEqual({
      question: "Khoá so khớp là cột nào?",
      options: ["Mã giao dịch", "Số tiền"],
      turnId: "trn_2",
    });
  });
});

describe("teachReducer — bản nháp durable từ server", () => {
  it("HYDRATE lấy bản ghi hội thoại của server làm nguồn sự thật", () => {
    const after = teachReducer(initialTeachState, {
      type: "HYDRATE",
      draft: draftOf({
        chat_history: [
          { role: "user", content: "đối soát", turn_id: "trn_1" },
          { role: "assistant", content: "Đã hiểu.", turn_id: "trn_1" },
        ],
      }),
    });
    expect(after.sessionId).toBe("sess_1");
    expect(after.turns.map((turn) => turn.content)).toEqual(["đối soát", "Đã hiểu."]);
    expect(after.turns.every((turn) => turn.streaming === false)).toBe(true);
  });

  it("HYDRATE giữa lúc đang stream KHÔNG xoá câu đang chảy", () => {
    const streaming = reduce(
      initialTeachState,
      { type: "TURN_SENT", message: "đối soát" },
      { type: "DELTA", text: "Đang xem…" },
    );
    const after = teachReducer(streaming, {
      type: "HYDRATE",
      draft: draftOf({ chat_history: [{ role: "user", content: "đối soát", turn_id: "trn_1" }] }),
    });
    expect(after.turns.some((turn) => turn.streaming)).toBe(true);
    expect(after.turns[after.turns.length - 1].content).toBe("Đang xem…");
  });
});

describe("teachReducer — chạy thử không giữ 'xanh cũ'", () => {
  const withTrial = teachReducer(
    teachReducer(initialTeachState, { type: "HYDRATE", draft: draftOf() }),
    { type: "TRIAL_DONE", verdict: { overall_status: "pass", real_pass: true, results: [] } },
  );

  it("chạy thử xong thì không còn hết hiệu lực", () => {
    expect(withTrial.trial?.overall_status).toBe("pass");
    expect(withTrial.trialStale).toBe(false);
    expect(withTrial.trialRunning).toBe(false);
  });

  it("một lượt làm đổi bản nháp ⇒ phán quyết cũ hết hiệu lực", () => {
    const after = teachReducer(withTrial, { type: "DRAFT_CHANGED", turnId: "trn_9" });
    expect(after.trialStale).toBe(true);
    expect(after.undoTurnId).toBe("trn_9");
  });

  it("hoàn tác cũng làm phán quyết cũ hết hiệu lực", () => {
    const after = teachReducer(
      teachReducer(withTrial, { type: "DRAFT_CHANGED", turnId: "trn_9" }),
      { type: "UNDONE" },
    );
    expect(after.undoTurnId).toBeNull();
    expect(after.trialStale).toBe(true);
  });

  it("nạp thêm file mẫu cũng làm phán quyết cũ hết hiệu lực", () => {
    const after = teachReducer(withTrial, { type: "SAMPLE_ADDED", preview: sample("upload_1", "mb.xlsx") });
    expect(after.trialStale).toBe(true);
  });

  it("chạy thử lỗi thì báo lỗi và không đổi phán quyết cũ", () => {
    const after = reduce(
      withTrial,
      { type: "TRIAL_STARTED" },
      { type: "TRIAL_FAILED", message: "Không chạy thử được." },
    );
    expect(after.trialRunning).toBe(false);
    expect(after.trialError).toBe("Không chạy thử được.");
    expect(after.trial?.overall_status).toBe("pass");
  });
});

describe("teachReducer — file mẫu", () => {
  it("nạp lại cùng một slot thì THAY THẾ, không nhân đôi thẻ xem trước", () => {
    const after = reduce(
      initialTeachState,
      { type: "SAMPLE_ADDED", preview: sample("upload_1", "mb-cu.xlsx") },
      { type: "SAMPLE_ADDED", preview: sample("upload_1", "mb-moi.xlsx") },
      { type: "SAMPLE_ADDED", preview: sample("upload_2", "bravo.xlsx") },
    );
    expect(after.samples.map((item) => item.slot)).toEqual(["upload_1", "upload_2"]);
    expect(after.samples.find((item) => item.slot === "upload_1")?.filename).toBe("mb-moi.xlsx");
    expect(after.samples).toHaveLength(2);
  });

  it("cờ đang nạp bật/tắt theo hành động, không cần state riêng ngoài reducer", () => {
    const started = teachReducer(initialTeachState, { type: "UPLOAD_STARTED" });
    expect(started.uploading).toBe(true);
    expect(teachReducer(started, { type: "UPLOAD_ENDED" }).uploading).toBe(false);
  });
});

/**
 * O-5 — mở lại phiên vẫn thấy khung "File mẫu".
 *
 * Trước O-5 `state.samples` chỉ sống trong RAM: F5 là khung trắng dù phiên đã có file,
 * nên bằng chứng grounding (tên file thật, header thật) biến mất khỏi mắt người dùng.
 * Mỗi test dưới đây đỏ khi gỡ `hydratedSamples` khỏi nhánh `HYDRATE`.
 */
describe("teachReducer — kho file mẫu từ bản nháp server (O-5)", () => {
  const persisted = [
    { slot: "sao-ke.csv", filename: "sao-ke.csv", columns: ["ref", "ngay", "so_tien"] },
    { slot: "so-ke-toan.csv", filename: "so-ke-toan.csv", columns: ["ref", "tai_khoan"] },
  ];

  it("dựng lại thẻ xem trước từ uploaded_samples khi mở lại phiên", () => {
    const after = teachReducer(initialTeachState, {
      type: "HYDRATE", draft: draftOf({ uploaded_samples: persisted }),
    });
    expect(after.samples.map((item) => item.slot)).toEqual(["sao-ke.csv", "so-ke-toan.csv"]);
    expect(after.samples[0].filename).toBe("sao-ke.csv");
    // Header THẬT của chính file đó — không hợp nhất cột của hai file (AD-5).
    expect(after.samples[0].columns).toEqual(["ref", "ngay", "so_tien"]);
    expect(after.samples[1].columns).toEqual(["ref", "tai_khoan"]);
    // Bản nháp không mang dòng xem trước ⇒ thẻ hydrate chỉ có header, không bày dòng rỗng.
    expect(after.samples[0].rows).toEqual([]);
  });

  it("giữ các dòng xem trước của file vừa nạp trong phiên này", () => {
    const afterUpload = teachReducer(initialTeachState, {
      type: "SAMPLE_ADDED", preview: sample("sao-ke.csv", "sao-ke.csv"),
    });
    const after = teachReducer(afterUpload, {
      type: "HYDRATE", draft: draftOf({ uploaded_samples: persisted }),
    });
    expect(after.samples).toHaveLength(2);
    expect(after.samples[0].rows).toHaveLength(1);   // dòng thật của lượt nạp vừa rồi
    expect(after.samples[1].rows).toEqual([]);       // file hydrate từ server
  });

  it("KHÔNG làm biến mất thẻ người dùng vừa tạo mà server chưa kể", () => {
    const afterUpload = teachReducer(initialTeachState, {
      type: "SAMPLE_ADDED", preview: sample("bravo.xlsx", "bravo.xlsx"),
    });
    const after = teachReducer(afterUpload, {
      type: "HYDRATE", draft: draftOf({ uploaded_samples: persisted }),
    });
    expect(after.samples.map((item) => item.slot))
      .toEqual(["sao-ke.csv", "so-ke-toan.csv", "bravo.xlsx"]);
  });

  it("bản nháp không có khoá uploaded_samples ⇒ không xoá thứ đang hiển thị", () => {
    const afterUpload = teachReducer(initialTeachState, {
      type: "SAMPLE_ADDED", preview: sample("sao-ke.csv", "sao-ke.csv"),
    });
    const after = teachReducer(afterUpload, { type: "HYDRATE", draft: draftOf() });
    expect(after.samples.map((item) => item.slot)).toEqual(["sao-ke.csv"]);
    expect(after.samples[0].rows).toHaveLength(1);
  });

  it("tên file rỗng ⇒ lùi về slot, thẻ luôn có nhan đề đọc được", () => {
    const after = teachReducer(initialTeachState, {
      type: "HYDRATE",
      draft: draftOf({ uploaded_samples: [{ slot: "sao-ke.csv", filename: "", columns: ["ref"] }] }),
    });
    expect(after.samples[0].filename).toBe("sao-ke.csv");
  });
});

/**
 * R-5 — biểu mẫu dự phòng (wizard) dùng CHÍNH state container này (INV-1 §3.4).
 *
 * Trước R-5: `WizardFlow` giữ `step/name/mode/freq/time/workerId` bằng `useState`,
 * `Step3BuildTrial` giữ thêm `cols/outputConfig/built/fvStatus`, và bước đang dở suy
 * ở một module riêng (`wizardResume.resumeWizardStep`). Mỗi test dưới đây đỏ khi gỡ
 * đúng một luật đã gom về đây:
 *
 *   • suy bước từ NHIỀU field durable, lấy `max` (gỡ ⇒ bản nháp cũ `phase: recruit`
 *     kéo người dùng về làm lại từ bước 2 dù đội đã dựng xong);
 *   • hydrate KHÔNG ghi đè field người dùng đang sửa, nhưng field chưa sửa thì luôn
 *     theo server (gỡ một trong hai ⇒ mất chữ đang gõ, hoặc mất O-2);
 *   • đội dựng lại / bị bỏ ⇒ nonce đổi + phán quyết dữ liệu thật hết hiệu lực +
 *     chạy thử cũ bị đánh dấu stale (gỡ ⇒ xanh cũ mở được kích hoạt — silent-wrong);
 *   • `FULL_VALIDATE_CHANGED` cùng trạng thái ⇒ trả về CHÍNH state cũ (gỡ ⇒ vòng
 *     lặp render vô hạn, vì panel báo lên từ trong `useEffect`).
 */
describe("teachReducer — biểu mẫu dự phòng là cùng một SoT (R-5)", () => {
  const BUILT = {
    intake: { transforms: [] },
    columns: [{ output_col: "tong", sources: [], description: "Tổng tiền", verified: "match" }],
    mapped: {},
    readiness: { ok: true, issues: [] },
    verify: { match_pct: 1, checked_columns: 1, mismatch_columns: 0 },
  } as unknown as NonNullable<TeachV2Setup["built"]>;

  it("nạp tên + lịch + bước đang dở từ bản nháp server", () => {
    const after = teachReducer(initialTeachState, {
      type: "HYDRATE",
      draft: draftOf({
        name: "Đối soát sổ phụ",
        phase: "trial",
        form_draft: { scheduleMode: "auto", schedule: "mỗi tuần lúc 08:30" },
      }),
    });
    expect(after.form.step).toBe(4);
    expect(after.form.name).toBe("Đối soát sổ phụ");
    expect(after.form.scheduleMode).toBe("auto");
    expect(after.form.scheduleFreq).toBe("weekly");
    expect(after.form.scheduleTime).toBe("08:30");
  });

  it("chưa lưu chuỗi lịch ⇒ giữ mặc định, không suy từ chuỗi rỗng", () => {
    const after = teachReducer(initialTeachState, {
      type: "HYDRATE", draft: draftOf({ form_draft: { scheduleMode: "auto" } }),
    });
    expect(after.form.scheduleMode).toBe("auto");
    expect(after.form.scheduleFreq).toBe("daily");
    expect(after.form.scheduleTime).toBe("07:00");
  });

  it("bản nháp cũ đứng ở recruit nhưng đã có đội ⇒ vẫn về bước 3", () => {
    const after = teachReducer(initialTeachState, {
      type: "HYDRATE", draft: draftOf({ phase: "recruit", team_proposal: { skills: [] } }),
    });
    expect(after.form.step).toBe(3);
  });

  it("phase mới hơn thì KHÔNG bị v2_setup.step cũ kéo lùi", () => {
    const after = teachReducer(initialTeachState, {
      type: "HYDRATE", draft: draftOf({ phase: "trial", v2_setup: { step: 3 } }),
    });
    expect(after.form.step).toBe(4);
  });

  it("đã kích hoạt ⇒ bước 5 và giữ kết quả kích hoạt của phiên", () => {
    const after = teachReducer(initialTeachState, {
      type: "HYDRATE",
      draft: draftOf({ phase: "recruit", activation: { workflow_id: "wf-7", schedule_mode: "auto" } }),
    });
    expect(after.form.step).toBe(5);
    expect(after.activation?.workflow_id).toBe("wf-7");
  });

  it("hội thoại tiến tiếp sau lần nạp đầu ⇒ mở biểu mẫu thấy bước MỚI, không bước cũ (review P1)", () => {
    // Trang Dạy việc hydrate phiên NGAY khi mở (đội chưa dựng ⇒ bước 2), rồi hội thoại
    // dựng đội và mỗi lượt đổi lại hydrate. Người dùng chưa từng điều hướng trong biểu
    // mẫu, nên bước phải theo bản nháp MỚI NHẤT — nếu khoá ở lần nạp đầu, "Xem chi
    // tiết" mở ở bước 2 và `WizardFlow` còn ghi `phase` lùi về server.
    const after = reduce(
      initialTeachState,
      { type: "HYDRATE", draft: draftOf({ phase: "propose" }) },
      { type: "HYDRATE", draft: draftOf({ phase: "propose", team_proposal: { skills: [] } }) },
    );
    expect(after.form.step).toBe(3);
  });

  it("người dùng điều hướng rồi ⇒ nạp lại bản nháp KHÔNG kéo về bước suy từ server", () => {
    const after = reduce(
      initialTeachState,
      { type: "HYDRATE", draft: draftOf({ phase: "orchestrate" }) },
      { type: "STEP_CHANGED", step: 4 },
      { type: "HYDRATE", draft: draftOf({ phase: "orchestrate" }) },
    );
    expect(after.form.step).toBe(4);
  });

  it("tên người dùng đang gõ KHÔNG bị bản server ghi đè, field chưa sửa thì vẫn theo server", () => {
    const after = reduce(
      initialTeachState,
      { type: "HYDRATE", draft: draftOf({ name: "Tên cũ" }) },
      { type: "FORM_CHANGED", patch: { name: "Tên tôi vừa gõ" } },
      {
        type: "HYDRATE",
        draft: draftOf({ name: "Tên cũ", form_draft: { scheduleMode: "auto", schedule: "mỗi tháng lúc 09:00" } }),
      },
    );
    expect(after.form.name).toBe("Tên tôi vừa gõ");
    // Lịch chưa ai sửa tay ⇒ vẫn nhận bản server (nếu không thì mất O-2).
    expect(after.form.scheduleFreq).toBe("monthly");
    expect(after.form.scheduleTime).toBe("09:00");
  });

  it("lịch người dùng đã chọn KHÔNG bị bản server ghi đè", () => {
    const after = reduce(
      initialTeachState,
      { type: "FORM_CHANGED", patch: { scheduleFreq: "weekly", scheduleTime: "06:15" } },
      { type: "HYDRATE", draft: draftOf({ form_draft: { scheduleMode: "auto", schedule: "mỗi ngày lúc 07:00" } }) },
    );
    expect(after.form.scheduleFreq).toBe("weekly");
    expect(after.form.scheduleTime).toBe("06:15");
  });

  it("nhân viên số phụ trách không bền ⇒ nạp lại bản nháp không xoá lựa chọn đang chọn", () => {
    const after = reduce(
      initialTeachState,
      { type: "FORM_CHANGED", patch: { workerId: "wk_1" } },
      { type: "HYDRATE", draft: draftOf() },
    );
    expect(after.form.workerId).toBe("wk_1");
  });

  it("nạp lại cách tính + đội đã dựng + file kết quả từ v2_setup", () => {
    const after = teachReducer(initialTeachState, {
      type: "HYDRATE",
      draft: draftOf({
        v2_setup: {
          step: 3,
          columns: [{ output_col: "tong", sources: [], description: "Tổng tiền" }],
          output_config: { format: "xlsx", filename: "Bao_cao.xlsx" },
          built: BUILT,
        },
      }),
    });
    expect(after.build.columns?.[0].output_col).toBe("tong");
    expect(after.build.outputConfig?.filename).toBe("Bao_cao.xlsx");
    expect(after.build.built).toBe(BUILT);
  });

  it("bản nháp không có khoá v2_setup ⇒ không xoá cách tính đang hiển thị", () => {
    const after = reduce(
      initialTeachState,
      { type: "COLUMNS_CHANGED", columns: [{ output_col: "tong", sources: [], description: "Tổng" }] },
      { type: "HYDRATE", draft: draftOf() },
    );
    expect(after.build.columns?.[0].output_col).toBe("tong");
  });

  it("cột đang sửa chưa kịp persist ⇒ một lần nạp lại không trả về bản cũ", () => {
    const after = reduce(
      initialTeachState,
      { type: "COLUMNS_CHANGED", columns: [{ output_col: "tong_moi", sources: [], description: "Tổng mới" }] },
      {
        type: "HYDRATE",
        draft: draftOf({
          v2_setup: { columns: [{ output_col: "tong_cu", sources: [], description: "Tổng cũ" }] },
        }),
      },
    );
    expect(after.build.columns?.[0].output_col).toBe("tong_moi");
  });

  it("mầm file kết quả mặc định KHÔNG đè lựa chọn người dùng đã chốt", () => {
    const after = reduce(
      initialTeachState,
      { type: "OUTPUT_CONFIG_CHANGED", config: { format: "csv", filename: "cua_toi.csv" } },
      { type: "OUTPUT_CONFIG_SEEDED", config: { format: "xlsx", filename: "Bao_cao.xlsx" } },
    );
    expect(after.build.outputConfig).toEqual({ format: "csv", filename: "cua_toi.csv" });
  });

  it("dựng xong đội ⇒ remount panel kiểm chứng, xoá phán quyết cũ, đánh dấu chạy thử stale", () => {
    const withTrial = reduce(
      initialTeachState,
      { type: "TRIAL_DONE", verdict: { overall_status: "passed" } },
      { type: "FULL_VALIDATE_CHANGED", status: "passed" },
    );
    expect(withTrial.trialStale).toBe(false);

    const after = teachReducer(withTrial, { type: "BUILD_DONE", built: BUILT });
    expect(after.build.built).toBe(BUILT);
    expect(after.build.nonce).toBe(withTrial.build.nonce + 1);
    expect(after.build.fullValidate).toBeUndefined();
    expect(after.trialStale).toBe(true);
  });

  it("“Sửa lại cách tính” ⇒ bỏ đội đã dựng, giữ cột, và nạp lại không mang đội cũ về", () => {
    const built = reduce(
      initialTeachState,
      { type: "COLUMNS_CHANGED", columns: [{ output_col: "tong", sources: [], description: "Tổng" }] },
      { type: "BUILD_DONE", built: BUILT },
    );
    const cleared = teachReducer(built, { type: "BUILD_CLEARED" });
    expect(cleared.build.built).toBeNull();
    expect(cleared.build.columns?.[0].output_col).toBe("tong");
    expect(cleared.build.nonce).toBe(built.build.nonce + 1);

    const rehydrated = teachReducer(cleared, {
      type: "HYDRATE", draft: draftOf({ v2_setup: { built: BUILT } }),
    });
    expect(rehydrated.build.built).toBeNull();
  });

  it("báo lại ĐÚNG trạng thái kiểm chứng đang có ⇒ trả về chính state cũ (không vòng lặp render)", () => {
    const passed = teachReducer(initialTeachState, { type: "FULL_VALIDATE_CHANGED", status: "passed" });
    expect(passed.build.fullValidate).toBe("passed");
    expect(teachReducer(passed, { type: "FULL_VALIDATE_CHANGED", status: "passed" })).toBe(passed);
    expect(teachReducer(passed, { type: "FULL_VALIDATE_CHANGED", status: "failed" })).not.toBe(passed);
  });

  it("kích hoạt xong ⇒ bước 5 + giữ mã quy trình vừa tạo kể cả khi bản nháp chưa kịp kể", () => {
    const after = reduce(
      initialTeachState,
      { type: "ACTIVATED", activation: { workflow_id: "wf-new", schedule_mode: "manual" } },
      { type: "HYDRATE", draft: draftOf({ activation: null }) },
    );
    expect(after.form.step).toBe(5);
    expect(after.activation?.workflow_id).toBe("wf-new");
  });
});

/**
 * TD-0534 — mở lại phiên phải đọc phán quyết chạy thử BỀN (`trial_status.latest`)
 * qua allow-list kiểu, rồi đi qua CÙNG cổng kích hoạt allow-list.
 * Đỏ khi gỡ `trialVerdictFromStatus` khỏi `hydratedTrial`: phiên đã chạy thử xanh
 * mở lại vẫn bị khoá ("chưa đọc được"), phiên `not_ready` hiện như chưa chạy thử.
 */
describe("teachReducer — HYDRATE đọc trial_status.latest", () => {
  const steps: Partial<TeachDraft> = { current_graph: { nodes: [{ id: "s1", type: "ai" }] } };

  it("phiên đã chạy thử xanh ⇒ mở lại là kích hoạt được, kèm các dòng kết quả", () => {
    const rows = [{ skill_id: "s1", skill_name: "Đọc sổ phụ", status: "pass" }];
    const after = teachReducer(initialTeachState, {
      type: "HYDRATE",
      draft: draftOf({
        ...steps,
        trial_results: rows,
        trial_status: { latest: { overall_status: "pass", mode: "B", real_pass: true, any_simulated: false } },
      }),
    });
    expect(after.trial).toEqual({
      overall_status: "pass", mode: "B", real_pass: true, any_simulated: false, results: rows,
    });
    expect(activationReadiness({ draft: after.draft, trial: after.trial, trialStale: false }).ready).toBe(true);
  });

  it("not_ready (BE đã xoá trial_results) ⇒ vẫn có phán quyết, nói đúng lý do", () => {
    const after = teachReducer(initialTeachState, {
      type: "HYDRATE",
      draft: draftOf({
        ...steps,
        trial_results: [],
        trial_status: { latest: { overall_status: "not_ready", not_ready: true, real_pass: false } },
      }),
    });
    expect(after.trial?.overall_status).toBe("not_ready");
    expect(activationReadiness({ draft: after.draft, trial: after.trial, trialStale: false }).reason)
      .toContain("chưa đủ điều kiện");
  });

  it("field sai kiểu / lạ bị bỏ ⇒ không tự suy thành đạt (fail-closed)", () => {
    const after = teachReducer(initialTeachState, {
      type: "HYDRATE",
      draft: draftOf({
        ...steps,
        trial_results: [{ skill_id: "s1", skill_name: "Đọc sổ phụ", status: "pass" }],
        trial_status: { latest: { overall_status: 1, real_pass: "yes", injected: "pass" } },
      }),
    });
    expect(after.trial).toEqual({ results: [{ skill_id: "s1", skill_name: "Đọc sổ phụ", status: "pass" }] });
    expect(activationReadiness({ draft: after.draft, trial: after.trial, trialStale: false }).ready).toBe(false);
  });

  it("mở lại phiên vẫn thấy kết quả so đầu ra + xem trước (teach-unpivot-honest-build OQ-4)", () => {
    const output_check = { status: "mismatch", missing: ["Mã ca"] };
    const output_preview = { columns: ["STT"], rows: [["1"]] };
    const after = teachReducer(initialTeachState, {
      type: "HYDRATE",
      draft: draftOf({
        ...steps,
        trial_status: { latest: { overall_status: "fail", output_check, output_preview, junk: [1] } },
      }),
    });
    expect(after.trial).toEqual({ overall_status: "fail", output_check, output_preview });
  });

  it("kết quả chạy thử của chính phiên này thắng bản nháp", () => {
    const live = { overall_status: "error" };
    const state = { ...initialTeachState, trial: live };
    const after = teachReducer(state, {
      type: "HYDRATE",
      draft: draftOf({ trial_status: { latest: { overall_status: "pass" } } }),
    });
    expect(after.trial).toBe(live);
  });
});

describe("teachReducer — công cụ hệ thống của bước (mcp-enablement R-4)", () => {
  const withTool = (tool: string) => draftOf({
    team_proposal: { skills: [{ id: "r", name: "An Đọc", skill_type: "fetch",
      config_draft: { tool, tool_effects: "read" } }] },
  });

  it("công cụ đã chọn đi qua state container DUY NHẤT: HYDRATE mang về, lần sau thay thế", () => {
    const first = teachReducer(initialTeachState, { type: "HYDRATE", draft: withTool("mcp:inside.new_hires") });
    expect(draftSteps(first.draft)[0].system?.tool).toBe("mcp:inside.new_hires");
    // Người dùng nói "đổi sang công cụ khác" ⇒ server đổi bản nháp ⇒ HYDRATE thay, không giữ bản cũ.
    const changed = teachReducer(first, { type: "HYDRATE", draft: withTool("mcp:inside.hires_v2") });
    expect(draftSteps(changed.draft)[0].system?.tool).toBe("mcp:inside.hires_v2");
  });
});
