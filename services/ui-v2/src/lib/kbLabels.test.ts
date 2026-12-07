import { describe, expect, it } from "vitest";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import type { KbRunPhase } from "@/lib/kbCardTypes";
import {
  CLARIFY_ESCAPE_LABEL, docHoldNote, docLifecycleLabel, isDocOnHold, isPausedTurn,
  REPLACEMENT_OUTCOME_LABELS, runPhaseCls, TIER_INTENT, unansweredReasonLabel, verdictLabel,
  WARNING_KIND_LABELS, warningKindLabel,
} from "@/lib/kbLabels";
import { TIER_ACTION, TIER_BUSY, TIER_OUT_OF_SCOPE, TIER_PAUSED } from "@/lib/kbTypes";
import {
  ERROR_CODE_MESSAGES, faqCancelByLabel, faqCancelLevelCodeLabel, gateDecisionLabel,
  gateOriginLabel, gateReasonLabel,
} from "@/lib/kbFaqLabels";

/**
 * R-15 (`kb-quality-wave-2`): "ngoài phạm vi" KHÁC "thiếu căn cứ".
 *
 * Backend đã tách hai lớp này ra khỏi cửa "lỗ hổng tài liệu"
 * (`kb_answer_frames._not_a_gap`: `T0_out_of_scope` cho câu ngoài kho văn bản,
 * `T0_action` cho việc của chính người hỏi) và KHÔNG ghi `kb_unanswered` cho
 * chúng — nhưng cả hai vẫn mang `verdict="abstained"`. Nếu nhãn chỉ đọc verdict
 * thì màn chat và tab Đánh giá vẫn dán "Không đủ căn cứ", tức là vẫn nói "kho
 * văn bản của mình thiếu" cho một câu mà kho văn bản không bao giờ chứa.
 *
 * Gỡ tham số `tier` khỏi `verdictLabel` ⇒ khối đầu đỏ.
 */

describe("verdictLabel — ba lớp từ chối nói ba chuyện khác nhau (R-15)", () => {
  it("thiếu căn cứ THẬT (không có tier đặc biệt) ⇒ 'Không đủ căn cứ'", () => {
    expect(verdictLabel("abstained", "T2")?.text).toBe("Không đủ căn cứ");
    expect(verdictLabel("abstained", null)?.text).toBe("Không đủ căn cứ");
  });

  it("ngoài kho văn bản ⇒ 'Ngoài phạm vi kho văn bản', KHÔNG phải 'thiếu căn cứ'", () => {
    const label = verdictLabel("abstained", TIER_OUT_OF_SCOPE);

    expect(label?.text).toBe("Ngoài phạm vi kho văn bản");
    expect(label?.text).not.toBe("Không đủ căn cứ");
  });

  it("việc cần thao tác (R-21/D-4) ⇒ nhãn riêng, cũng không phải 'thiếu căn cứ'", () => {
    const label = verdictLabel("abstained", TIER_ACTION);

    expect(label?.text).toBe("Việc cần thao tác");
    expect(label?.text).not.toBe("Không đủ căn cứ");
  });

  it("ba lớp cho ba nhãn KHÁC nhau (chốt chính của R-15 ở phía hiển thị)", () => {
    const texts = ["T2", TIER_OUT_OF_SCOPE, TIER_ACTION]
      .map((tier) => verdictLabel("abstained", tier)?.text);

    expect(new Set(texts).size).toBe(3);
  });

  it("nhãn 'ngoài phạm vi' dùng ĐÚNG chữ đã có ở tab Câu chưa trả lời (một vốn từ)", () => {
    expect(verdictLabel("abstained", TIER_OUT_OF_SCOPE)?.text)
      .toBe(unansweredReasonLabel("router_out_of_scope"));
  });

  it("KHÔNG dùng class màu thô — chỉ semantic token (rules.md §3.7)", () => {
    for (const tier of [TIER_OUT_OF_SCOPE, TIER_ACTION]) {
      expect(verdictLabel("abstained", tier)?.cls).not.toMatch(/-(?:50|100|500|700)\b/);
    }
  });
});

describe("verdictLabel — hành vi cũ không đổi (tham số tier là THÊM)", () => {
  it("gọi một đối số như trước ⇒ y nguyên kết quả cũ", () => {
    expect(verdictLabel("abstained")?.text).toBe("Không đủ căn cứ");
    expect(verdictLabel("verify_failed")?.text).toBe("Không xác minh được");
    expect(verdictLabel("needs_scope")?.text).toBe("Cần chọn phạm vi");
    expect(verdictLabel("needs_clarify")?.text).toBe("Cần làm rõ");
  });

  it("câu trả lời bình thường không có nhãn — kể cả khi tier là lớp đặc biệt", () => {
    expect(verdictLabel("answered")).toBeNull();
    expect(verdictLabel("answered", TIER_OUT_OF_SCOPE)).toBeNull();
    expect(verdictLabel(null)).toBeNull();
    expect(verdictLabel(undefined)).toBeNull();
  });

  it("lượt Cổng ý định (tier intent) ⇒ KHÔNG nhãn — tin bị giữ / chưa có quyền không phải 'thiếu căn cứ'", () => {
    expect(verdictLabel("abstained", TIER_INTENT)).toBeNull();
    expect(verdictLabel("answered", TIER_INTENT)).toBeNull();
    expect(TIER_INTENT).toBe("intent");
  });

  it("tier lạ ⇒ rơi về nhãn theo verdict, không hiện chuỗi tier thô", () => {
    expect(verdictLabel("abstained", "T9_future_tier")?.text).toBe("Không đủ căn cứ");
  });
});

describe("CLARIFY_ESCAPE_LABEL — mirror kb_persona_copy (R-4/R-7)", () => {
  it("khớp ĐÚNG chuỗi backend (lệch là hai nút nói hai kiểu)", () => {
    expect(CLARIFY_ESCAPE_LABEL)
      .toBe("Không phải mấy trường hợp trên — Tím trả lời theo mục sát nhất nha");
  });
});

/**
 * `isDocOnHold` — mirror `knowledge/ingest_job_status.HELD_STATUSES`.
 *
 * Màn nạp dùng nó để KHÔNG nói "nạp xong" cho một văn bản bị giữ (TD-0402). Thêm
 * `failed` vào danh sách ⇒ một lần ingest sụp bị dán nhãn "Chưa đầy đủ"; bỏ
 * `link_only` ⇒ nhánh (b) của R-17 lại báo nạp xong.
 */
describe("isDocOnHold — văn bản TERMINAL nhưng bị giữ ngoài câu trả lời", () => {
  it("đúng với các trạng thái GIỮ của backend", () => {
    expect(isDocOnHold("incomplete")).toBe(true);
    expect(isDocOnHold("link_only")).toBe(true);
  });

  it("`failed` KHÔNG phải bị giữ — đó là ingest sụp, câu trên màn khác hẳn", () => {
    expect(isDocOnHold("failed")).toBe(false);
  });

  it("trạng thái đang chạy / sẵn dùng / rỗng ⇒ false", () => {
    for (const status of ["processing", "ocr_review", "ready", "", null, undefined]) {
      expect(isDocOnHold(status)).toBe(false);
    }
  });
});

/**
 * kb-harness-hardening **R-1** — một chặng harness lỗi KHÔNG BAO GIỜ được đọc
 * thành "kho văn bản thiếu".
 *
 * Backend bỏ hẳn frame `event: error LLM_UNAVAILABLE` và thay bằng một done-frame
 * ĐẦY ĐỦ: `verdict="infra_error"`, `tier=TIER_BUSY`, chữ "em đang bận"
 * (`ai/kb_turn_outcome._infra_frame`). Thiếu nhãn ⇒ nhánh dự phòng của
 * `verdictLabel` in nguyên chuỗi máy đọc `infra_error` lên badge cho người dùng.
 *
 * Gỡ `VERDICT.infra_error` **hoặc** `TIER_VERDICT[TIER_BUSY]` ⇒ khối này đỏ.
 */
describe("verdictLabel — lỗi hạ tầng ≠ thiếu căn cứ (R-1)", () => {
  it("infra_error + tier busy ⇒ 'Hệ thống đang bận', không in mã máy đọc", () => {
    const label = verdictLabel("infra_error", TIER_BUSY);

    expect(label?.text).toBe("Hệ thống đang bận");
    expect(label?.text).not.toBe("infra_error");
    expect(label?.text).not.toBe("Không đủ căn cứ");
  });

  it("thiếu tier (DONE_DEFAULTS trả null) vẫn ra nhãn tiếng Việt", () => {
    expect(verdictLabel("infra_error")?.text).toBe("Hệ thống đang bận");
    expect(verdictLabel("infra_error", null)?.text).toBe("Hệ thống đang bận");
  });

  it("lượt bị cửa admission chặn (abstained + busy) nói cùng một câu", () => {
    // Backpressure và outage khác nhau ở VERDICT (cho thống kê), giống nhau ở chữ
    // người đọc — nên nhãn nằm trên TIER.
    expect(verdictLabel("abstained", TIER_BUSY)?.text).toBe("Hệ thống đang bận");
  });

  it("dùng token semantic, không phải palette thô (rules §3.7)", () => {
    expect(verdictLabel("infra_error", TIER_BUSY)?.cls)
      .not.toMatch(/-(?:50|100|500|700)\b/);
  });
});

/**
 * kb-harness-hardening **R-4** — một lượt nạp bị kết thúc từ bên ngoài (OOM / quá
 * hạn heartbeat) giờ về `status='failed'` + `error_code='ingest_interrupted'`
 * (`activities/kb_ingest.INGEST_INTERRUPTED_ERROR_CODE`). Spec §"Hợp đồng ở biên"
 * đòi "FE quản trị hiện ĐÚNG NHÃN" — bỏ mục dưới ⇒ màn in nguyên mã máy đọc.
 */
describe("docHoldNote — lượt nạp bị dừng giữa đường (R-4)", () => {
  it("có câu tiếng Việt + việc cần làm cho ingest_interrupted", () => {
    const note = docHoldNote({ status: "failed", error_code: "ingest_interrupted" });

    expect(note?.why).toContain("dừng giữa đường");
    expect(note?.todo).toContain("Nạp lại");
  });

  it("mã lạ vẫn ⇒ null (bảng tự in nguyên mã, không ẩn đi)", () => {
    expect(docHoldNote({ status: "failed", error_code: "something_new" })).toBeNull();
  });
});

/**
 * kb-faq-admin-restore **R-7** (RCA F-8) — trang ở liên kết chỉ là lời nhắc "bật
 * JavaScript" giờ bị giữ `incomplete` + `error_code='incomplete_empty_text'`
 * (`knowledge/doc_quality.EMPTY_TEXT_ERROR_CODE`). Bỏ mục nhãn ⇒ màn in nguyên mã.
 */
describe("docHoldNote — trang chỉ có lời nhắc bật JavaScript (R-7)", () => {
  it("có câu tiếng Việt + việc cần làm cho incomplete_empty_text", () => {
    const note = docHoldNote({ status: "incomplete", error_code: "incomplete_empty_text" });

    expect(note?.why).toContain("JavaScript");
    expect(note?.todo).toContain("PDF/DOCX");
  });
});

/**
 * kb-faq-admin-restore **R-3 / R-8** — mã lý do mới trong `kb_gate_log.reason_code`
 * (`faq_gate.REASON_ANSWER_HEADING_ONLY`, `REASON_QUESTION_MISSING_QUALIFIER`,
 * `etl_v2.repair_ocr_status.REASON_CODE`) có nhãn tiếng Việt ở tab Nhật ký cổng;
 * bỏ mục nhãn ⇒ màn in nguyên mã.
 */
/**
 * kb-doc-faq-lifecycle review pass 1 — nhật ký FAQ (`FaqHistoryDialog`) gọi tên mọi
 * `kb_gate_log.decision` server ghi (`submitted`, `stage_approved`, D-14 `overridden`) và
 * mã gỡ (R-8) — bỏ nhãn ⇒ màn in mã máy.
 */
describe("nhật ký FAQ — quyết định và mã gỡ có nhãn", () => {
  it.each(["submitted", "stage_approved", "overridden"])("quyết định %s", (code) => {
    expect(gateDecisionLabel(code)).not.toBe(code);
  });
  it.each(["CASCADE_VB_GO", "CLEAR_TAI_LAI_FILE", "GO_LE"])("mã gỡ %s", (code) => {
    expect(gateReasonLabel(code)).not.toBe(code);
  });
});

describe("gateReasonLabel — mã lý do của kb-faq-admin-restore", () => {
  it.each(["answer_heading_only", "question_missing_qualifier", "etl_ocr_status_repair"])(
    "%s có nhãn tiếng Việt", (code) => {
      expect(gateReasonLabel(code)).not.toBe(code);
    });
});

/**
 * `KbRunPhase` phải bằng đúng vốn từ `KbChatRunStatusCard.phase` của hợp đồng
 * (cowork-sheet-row-enrich thêm `partially_failed`). Vốn từ đọc từ client SINH RA
 * (khuôn `labels.test.ts` — ui-v2 không import `contracts/generated/ts`).
 */
const KB_RUN_PHASES = {
  pending: true, running: true, awaiting_approval: true, awaiting_login: true, degraded: true,
  succeeded: true, partially_failed: true, failed: true, cancelled: true,
} satisfies Record<KbRunPhase, true>;

function contractCardPhases(): string[] {
  const generated = join(process.cwd(), "..", "..", "contracts/generated/ts/openapi.ts");
  const text = readFileSync(generated, "utf8");
  const block = /KbChatRunStatusCard:\s*\{[\s\S]*?phase:\s*([^;]*);/.exec(text)?.[1];
  if (!block) throw new Error(`không tìm thấy KbChatRunStatusCard.phase trong ${generated}`);
  const values = [...block.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]!);
  expect(values.length).toBeGreaterThan(4);
  return values;
}

describe("runPhaseCls — màu thẻ tình hình chạy", () => {
  it("KbRunPhase == vốn từ hợp đồng của thẻ run_status (không thiếu, không thừa)", () => {
    expect(Object.keys(KB_RUN_PHASES).sort()).toEqual(contractCardPhases().sort());
  });

  it("phủ mọi pha bằng token trạng thái", () => {
    for (const phase of Object.keys(KB_RUN_PHASES)) {
      expect(runPhaseCls(phase), phase).toMatch(/^bg-status-[a-z]+-bg text-status-[a-z]+$/);
    }
  });

  it("partially_failed ⇒ cảnh báo (xong, có dòng lỗi kèm lý do), không phải lỗi", () => {
    expect(runPhaseCls("partially_failed")).toBe("bg-status-warn-bg text-status-warn");
    expect(runPhaseCls("failed")).toBe("bg-status-err-bg text-status-err");
  });
});

// spec kb-doc-faq-lifecycle R-1 / R-15: nhãn vòng đời đủ 8 trạng thái + 5 loại cảnh báo.
describe("nhãn vòng đời văn bản + cảnh báo", () => {
  it("8 trạng thái văn bản đúng mục 5 tài liệu; null ⇒ “—”", () => {
    expect(docLifecycleLabel("ocr_review").text).toBe("Chờ duyệt OCR");
    expect(docLifecycleLabel("pending_effective").text).toBe("Chờ hiệu lực");
    expect(docLifecycleLabel("effective").text).toBe("Hiệu lực");
    expect(docLifecycleLabel("replace_rejected").text).toBe("Từ chối thay thế");
    expect(docLifecycleLabel(null).text).toBe("—");
    expect(docLifecycleLabel("unknown_x").text).toBe("unknown_x");
  });

  it("đủ 7 loại cảnh báo của API (kb_warnings.WARNING_KINDS, v2 thêm faq_over_sla, #2737 thêm audience_unmatched)", () => {
    expect(Object.keys(WARNING_KIND_LABELS).sort()).toEqual([
      "audience_unmatched", "cutover_overdue", "empty_faq_not_serving", "empty_faq_serving",
      "expiring_soon", "faq_over_sla", "ocr_over_sla",
    ]);
    expect(warningKindLabel("audience_unmatched").text).toBe("Quyền xem không khớp danh bạ");
    expect(warningKindLabel("lạ").text).toBe("lạ");
  });

  it("3 kết quả xác nhận thay thế", () => {
    expect(Object.keys(REPLACEMENT_OUTCOME_LABELS).sort()).toEqual(["cut_over", "deferred", "independent"]);
  });
});

// spec kb-doc-faq-lifecycle v2 (T-18): từ vựng mới của API có nhãn tiếng Việt.
describe("v2 — nhãn kill switch, huỷ bởi, nguồn nhật ký cổng, mã lỗi", () => {
  it("verdict `paused` (frame done) và tier `paused` (hàng transcript) ⇒ “Chatbot tạm dừng”", () => {
    expect(verdictLabel("paused")?.text).toBe("Chatbot tạm dừng");
    expect(verdictLabel("abstained", TIER_PAUSED)?.text).toBe("Chatbot tạm dừng");
    // Hàng transcript mở lại: `verdict NULL` + `tier="paused"` vẫn có nhãn.
    expect(verdictLabel(null, TIER_PAUSED)?.text).toBe("Chatbot tạm dừng");
    expect(verdictLabel(null, "paused")?.text).toBe("Chatbot tạm dừng");
    expect(isPausedTurn(null, TIER_PAUSED)).toBe(true);
    expect(isPausedTurn("paused", null)).toBe(true);
    expect(isPausedTurn("abstained", null)).toBe(false);
  });

  it("cancel_by AUTHOR/LEAD và cancel_level CAP_1/CAP_2", () => {
    expect(faqCancelByLabel("AUTHOR")).toBe("Nhân viên soạn");
    expect(faqCancelByLabel("LEAD")).toBe("Trưởng bộ phận");
    expect(faqCancelByLabel(null)).toBe("—");
    expect(faqCancelLevelCodeLabel("CAP_1")).toBe("Cấp 1");
    expect(faqCancelLevelCodeLabel("CAP_2")).toBe("Cấp 2");
  });

  it("origin của nhật ký cổng: human / system", () => {
    expect(gateOriginLabel("human")).not.toBe("human");
    expect(gateOriginLabel("system")).not.toBe("system");
  });

  it.each([
    "DEPARTMENT_REQUIRED", "FORBIDDEN_DEPARTMENT", "CHAIN_FIXED", "EFFECTIVE_FROM_REQUIRED",
    "DOC_CODE_REQUIRED", "QMS_UNREADABLE", "SCHEDULE_UPDATE_FAILED", "SOURCE_SYNC_DISABLED",
    "RETRACT_DISABLED", "RESTORE_DISABLED", "ACKNOWLEDGE_DISABLED", "TERM_EXISTS",
    "SYNONYM_SET_SIZE", "SYNONYM_TERM_TAKEN", "SYNONYM_SET_NOT_FOUND", "SHARED_ENTRY_READONLY",
    "EXPANSION_REQUIRED", "DICTIONARY_FORBIDDEN", "DICTIONARY_LEAD_REQUIRED",
    "SWITCH_NOT_INITIALISED", "INVALID_TRANSITION", "STALE_VERSION",
  ])("mã lỗi %s có câu tiếng Việt", (code) => {
    expect(ERROR_CODE_MESSAGES[code]?.trim()).toBeTruthy();
  });
});

describe("unansweredReasonLabel — mọi mã lý do backend đều có nhãn (#1668)", () => {
  // Đọc NGUỒN backend, không giữ danh sách tay: mã REASON_* mới ở các file trả lời KB mà chưa có nhãn ⇒ đỏ.
  const REPO = join(process.cwd(), "..", "..");
  const AI_DIR = join(REPO, "services/runtime/ai");
  const SOURCES = [
    ...readdirSync(AI_DIR)
      .filter((f) => /^(kb_answer.*|kb_verify.*|kb_evidence_admit)\.py$/.test(f))
      .map((f) => join(AI_DIR, f)),
    join(REPO, "services/runtime/knowledge/conflict_gate.py"),
  ];

  /** REASON_* KHÔNG ghi vào `kb_unanswered.reason` — lý do loại trừ nằm ở đây, mã khác bắt buộc có nhãn. */
  const NOT_BACKLOG: Record<string, string> = {
    REASON_OFF_CORPUS: "kb_answer_frames._not_a_gap: refusal is NOT a documentation gap ⇒ log_unanswered bị bỏ qua",
    REASON_OWN_RECORD: "kb_answer_frames._not_a_gap: refusal is NOT a documentation gap ⇒ log_unanswered bị bỏ qua",
    REASON_REWRITE_SENTINEL: "chi tiết (detail) của kết quả viết lại câu hỏi, không phải lý do từ chối",
  };

  const found = new Map<string, string>(); // tên hằng → giá trị
  for (const file of SOURCES) {
    for (const m of readFileSync(file, "utf8").matchAll(/^(_?REASON_[A-Z_]+)\s*=\s*"([^"]+)"/gm)) {
      found.set(m[1]!, m[2]!);
    }
  }

  it("quét được nguồn backend (không rỗng) và danh sách loại trừ không lỗi thời", () => {
    expect(found.size).toBeGreaterThanOrEqual(12);
    for (const name of Object.keys(NOT_BACKLOG)) expect(found.has(name), `${name} không còn trong backend`).toBe(true);
    // Hằng riêng tư (tiền tố `_`) cũng là mã lý do thật (#1694): regex phải nhận, không được sót.
    expect(found.get("_REASON_NO_ANSWER")).toBe("composer_no_answer");
  });

  it("mọi REASON_* ghi vào backlog đều có nhãn người đọc, không phải mã máy", () => {
    const missing = [...found]
      .filter(([name]) => !(name in NOT_BACKLOG))
      .filter(([, code]) => unansweredReasonLabel(code) === code)
      .map(([name, code]) => `${name}=${code}`);
    expect(missing).toEqual([]);
  });

  it("mã của bộ kiểm chứng (OFFENCE_CODES) đều có nhãn", () => {
    const src = readFileSync(join(AI_DIR, "kb_verify_subject.py"), "utf8");
    const block = /OFFENCE_CODES\s*=\s*frozenset\(\{([^}]*)\}\)/.exec(src)?.[1] ?? "";
    const codes = [...block.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]!);
    codes.push(found.get("REASON_SUBJECT_MISMATCH")!); // phần tử viết bằng tên hằng
    expect(codes.length).toBeGreaterThanOrEqual(6);
    for (const code of codes) expect(unansweredReasonLabel(code), code).not.toBe(code);
  });
});
