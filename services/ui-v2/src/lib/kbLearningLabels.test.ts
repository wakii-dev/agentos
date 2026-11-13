/**
 * Nhãn vòng tự học (spec kb-learning-loop): từ vựng enum của FE phải BẰNG đúng hợp đồng sinh ra
 * (`contracts/generated/ts/openapi.ts` — khuôn `kbLabels.test.ts`, ui-v2 không import client
 * sinh), mã lạ hiện nguyên mã, và mã lỗi đọc được cả `{detail:{error}}` lẫn `{error}`.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { ApiError } from "@/lib/http";
import {
  EXPECTED_KIND_LABELS, RECONCILE_OUTCOME_LABELS, RESULT_OUTCOME_LABELS, RUN_STATUS_LABELS,
  groupLabel, healthReasonLabel, learningErrorCode, learningErrorMessage, passRateText, resultReasonLabel,
} from "@/lib/kbLearningLabels";
import { REGRESSION_EXPECTED_KINDS } from "@/lib/kbLearningTypes";
import { setLocale } from "@/lib/i18n";

const GENERATED = readFileSync(join(process.cwd(), "..", "..", "contracts/generated/ts/openapi.ts"), "utf8");

/** Vốn từ của một enum trong schema `name` (dòng `field: "a" | "b"` hoặc alias). */
function contractEnum(pattern: RegExp): string[] {
  const block = pattern.exec(GENERATED)?.[1];
  if (!block) throw new Error(`không tìm thấy ${pattern} trong openapi.ts`);
  return [...block.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]!).sort();
}

describe("từ vựng enum == hợp đồng", () => {
  it("kỳ vọng ca kiểm", () => {
    const contract = contractEnum(/KbRegressionExpectedKind:\s*([^;]*);/);
    expect([...REGRESSION_EXPECTED_KINDS].sort()).toEqual(contract);
    expect(Object.keys(EXPECTED_KIND_LABELS).sort()).toEqual(contract);
  });

  it("trạng thái lần chạy", () => {
    expect(Object.keys(RUN_STATUS_LABELS).sort())
      .toEqual(contractEnum(/KbRegressionRun:\s*\{[\s\S]*?status:\s*([^;]*);/));
  });

  it("kết cục từng ca", () => {
    expect(Object.keys(RESULT_OUTCOME_LABELS).sort())
      .toEqual(contractEnum(/KbRegressionResult:\s*\{[\s\S]*?outcome:\s*([^;]*);/));
  });

  it("kết cục xét lại cờ", () => {
    expect(Object.keys(RECONCILE_OUTCOME_LABELS).sort())
      .toEqual(contractEnum(/KbConflictReconcileItem:\s*\{[\s\S]*?outcome:\s*([^;]*);/));
  });
});

describe("nhãn", () => {
  it("nhóm lấy từ từ vựng API; null / undiagnosed ⇒ 'Chưa chẩn đoán'; mã lạ ⇒ mã", () => {
    const vocab = [{ code: "content_gap", label: "Thiếu nội dung" }];
    expect(groupLabel("content_gap", vocab)).toBe("Thiếu nội dung");
    expect(groupLabel(null, vocab)).toBe("Chưa chẩn đoán");
    expect(groupLabel("undiagnosed", vocab)).toBe("Chưa chẩn đoán");
    expect(groupLabel("new_group", vocab)).toBe("new_group");
  });

  it("lý do kết quả có hậu tố verdict", () => {
    expect(resultReasonLabel("answered")).toBe("Đã trả lời đúng văn bản");
    expect(resultReasonLabel("expected_answer_got_refused")).toBe("Kỳ vọng trả lời, nhận refused");
    expect(resultReasonLabel("transport_502")).toBe("Lỗi kết nối 502");
    expect(resultReasonLabel("lạ")).toBe("lạ");
  });

  it("lý do sức khoẻ: mã đã biết, http_<n> khác, mã lạ", () => {
    expect(healthReasonLabel("http_404")).toBe("Sai đường dẫn hoặc model");
    expect(healthReasonLabel("http_503")).toBe("Máy chủ trả lỗi 503");
    expect(healthReasonLabel("weird")).toBe("weird");
  });

  it("tỉ lệ đạt", () => {
    expect(passRateText(0.875)).toBe("87,5 %");
    expect(passRateText(null)).toBe("—");
  });
});

describe("mã lỗi", () => {
  it("đọc {detail:{error}} của FastAPI", () => {
    const err = new ApiError(409, "Conflict", JSON.stringify({ detail: { error: "RECONCILE_PLAN_STALE", plan_id: 3 } }));
    expect(learningErrorCode(err)).toBe("RECONCILE_PLAN_STALE");
    expect(learningErrorMessage(err, "x")).toMatch(/lập kế hoạch lại/);
  });

  it("đọc {error} phẳng (503 của Chạy ngay)", () => {
    const err = new ApiError(503, "Unavailable", JSON.stringify({ error: "REGRESSION_QUEUE_UNAVAILABLE", run_id: 9 }));
    expect(learningErrorMessage(err, "x")).toMatch(/hàng đợi/);
  });

  it("thân không phải JSON ⇒ fallback", () => {
    expect(learningErrorMessage(new ApiError(502, "Bad Gateway", "<html>"), "Lỗi chung")).toBe("Lỗi chung");
  });
});

describe("groupLabel — nhóm nguyên nhân dịch theo mã ở FE (#1673)", () => {
  afterEach(async () => { await setLocale("vi"); });

  const FIXTURE = JSON.parse(
    readFileSync(join(process.cwd(), "..", "..", "services/runtime/ai/kb_unanswered_groups.fixture.json"), "utf8"),
  ) as { groups: { code: string; label_vi: string }[] };

  it("mọi nhóm của bộ luật dựng sẵn đều có bản EN, dù API trả label_vi tiếng Việt", async () => {
    await setLocale("en");
    const vocab = FIXTURE.groups.map((g) => ({ code: g.code, label: g.label_vi }));
    expect(vocab.length).toBeGreaterThanOrEqual(12);
    for (const g of FIXTURE.groups) {
      const label = groupLabel(g.code, vocab);
      expect(label, g.code).not.toBe(g.label_vi);
      expect(label, g.code).toMatch(/^[A-Za-z /-]+$/);
    }
  });

  it("nhóm ngoài bảng dựng sẵn ⇒ nhãn API trả kèm; VI giữ nguyên chữ Việt", async () => {
    expect(groupLabel("tenant_rule", [{ code: "tenant_rule", label: "Nhóm riêng" }])).toBe("Nhóm riêng");
    expect(groupLabel("content_gap", [])).toBe("Thiếu nội dung");
  });
});
