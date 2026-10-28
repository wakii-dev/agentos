import { describe, expect, it } from "vitest";
import type { KbFaq } from "@/lib/kbFaqTypes";
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";
import {
  canReviewOcr, docFaqStats, docWarnings, effectText, missingUploadField, parseDocView,
  partialWarningText, servingView, sha256Hex, uploadableCategories,
} from "@/lib/kbDocLabels";

const COUNTS = { open: 0, pending: 0, approved: 2, cancelled: 0, removed: 0, unresolved: 0, served: 2, total: 2 };

function doc(over: Partial<KbLifecycleDocument> = {}): KbLifecycleDocument {
  return {
    id: 1, doc_code: "QĐ-1", title: "T", status: "ready", effective_from: "2026-01-01", effective_to: null,
    object_key: null, mime_type: null, error_code: null, owner_contact: null, supersedes_id: null, version: 1,
    created_at: null, updated_at: null, collection_name: null, audience: [], scopes: [], chunk_count: 1,
    lifecycle_status: "effective", serving: true, faq_counts: COUNTS, ...over,
  };
}

describe("docWarnings (R-49)", () => {
  it("thứ tự mockup: OCR → lỗi xử lý → 0 FAQ duyệt → AI không sinh → chờ xác nhận thay thế", () => {
    const w = docWarnings(doc({
      lifecycle_status: "ocr_review", status: "failed", faq_counts: { ...COUNTS, approved: 0 },
      ai_no_faq: true, supersedes_id: 9, replace_confirmed: false,
    }));
    expect(w.map((x) => x.text.split(" ")[0])).toEqual(["Chờ", "Lỗi", "Đang", "AI", "Chờ"]);
    expect(w[1].tone).toBe("err");
  });

  it("trạng thái cuối ⇒ không cảnh báo", () => {
    expect(docWarnings(doc({ lifecycle_status: "removed", status: "failed" }))).toEqual([]);
  });

  it("“Xử lý một phần” KHÔNG nằm trong cảnh báo chung (dòng riêng)", () => {
    expect(docWarnings(doc({ processing_warning: { pages_unextracted: 1, tables_quarantined: 1 } }))).toEqual([]);
  });
});

describe("partialWarningText (R-29, D-24)", () => {
  it("chỉ khi có trang không trích được hoặc bảng bị giữ", () => {
    expect(partialWarningText(doc())).toBeNull();
    expect(partialWarningText(doc({ processing_warning: { pages_unextracted: 0, tables_quarantined: 0 } }))).toBeNull();
    expect(partialWarningText(doc({ processing_warning: { pages_unextracted: 3, tables_quarantined: 0 } })))
      .toBe("Xử lý một phần — 3 trang không trích được chữ");
  });
});

describe("servingView / canReviewOcr / parseDocView / effectText", () => {
  it("serving", () => {
    expect(servingView(doc())).toEqual({ kind: "on", faq: 2 });
    expect(servingView(doc({ serving: false }))).toEqual({ kind: "off" });
    expect(servingView(doc({ lifecycle_status: "ocr_review" }))).toEqual({ kind: "none" });
  });

  it("OCR chỉ khi chờ duyệt OCR và server trao một thao tác OCR", () => {
    expect(canReviewOcr(doc({ lifecycle_status: "ocr_review", allowed_actions: ["ocr_reject"] }))).toBe(true);
    expect(canReviewOcr(doc({ lifecycle_status: "ocr_review", allowed_actions: ["dates"] }))).toBe(false);
    expect(canReviewOcr(doc({ lifecycle_status: "effective", allowed_actions: ["ocr_approve"] }))).toBe(false);
  });

  it("tab con lạ ⇒ Thông tin", () => {
    expect(parseDocView("content")).toBe("content");
    expect(parseDocView("hack")).toBe("info");
    expect(parseDocView(null)).toBe("info");
  });

  it("hiệu lực dạng dd/mm/yyyy", () => {
    expect(effectText("2026-01-05", null)).toBe("05/01/2026 → vô thời hạn");
    expect(effectText("2026-01-05", "2027-02-01")).toBe("05/01/2026 → 01/02/2027");
  });
});

describe("docFaqStats", () => {
  const f = (over: Partial<KbFaq>) => over as KbFaq;
  it("tách cấp huỷ, đếm thêm lẻ, tỷ lệ huỷ trên quyết định", () => {
    const s = docFaqStats([
      f({ review_state: "approved" }), f({ review_state: "cancelled", cancel_level: "CAP_1" }),
      f({ review_state: "cancelled", cancel_level: null }), f({ review_state: "open", origin_kind: "MANUAL_LEAD" }),
    ]);
    expect([s.cancelledCap1, s.cancelledCap2, s.cancelledOther, s.manual, s.cancelRate]).toEqual([1, 0, 1, 1, 67]);
    expect(docFaqStats([]).cancelRate).toBeNull();
  });
});

describe("missingUploadField (R-28)", () => {
  const base = { hasSource: true, source: "file" as const, docCode: "QĐ", effectiveFrom: "2026-01-01", categoryId: "1", scopeCount: 1 };
  it("đủ ⇒ null; thiếu từng trường ⇒ câu riêng", () => {
    expect(missingUploadField(base)).toBeNull();
    expect(missingUploadField({ ...base, docCode: " " })).toBe("Nhập mã văn bản.");
    expect(missingUploadField({ ...base, effectiveFrom: "" })).toBe("Ngày hiệu lực bắt buộc.");
    expect(missingUploadField({ ...base, categoryId: "" })).toBe("Chọn danh mục nghiệp vụ.");
  });
});

describe("sha256Hex (Web Crypto)", () => {
  it("băm đúng SHA-256 chuẩn", async () => {
    expect(await sha256Hex(new Blob(["abc"])))
      .toBe("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  });
});

describe("uploadableCategories (R-4, D-15)", () => {
  const cat = (id: number, owner: string | null) => ({
    id, shared: false, slug: `c${id}`, label: `C${id}`, ord: id, status: "active", owner_department_slug: owner,
  });
  const cats = [cat(1, "hr"), cat(2, "finance-accounting"), cat(3, null)];

  it("chỉ danh mục của phòng ban có cấp (soạn hoặc trưởng bộ phận)", () => {
    const me = { source: "groups" as const, admin_read_only: false, notice: "",
      departments: [{ department: "hr", level: "author" as const }] };
    expect(uploadableCategories(cats, me).map((c) => c.id)).toEqual([1]);
  });

  it("chưa biết quyền / không có cấp ⇒ rỗng (fail-closed)", () => {
    expect(uploadableCategories(cats, undefined)).toEqual([]);
    expect(uploadableCategories(cats, { source: "none", departments: [], admin_read_only: true, notice: "" }))
      .toEqual([]);
  });
});
