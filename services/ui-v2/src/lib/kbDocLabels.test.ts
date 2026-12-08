import { describe, expect, it } from "vitest";
import type { KbFaq } from "@/lib/kbFaqTypes";
import type { KbDocumentUnreadPart, KbLifecycleDocument } from "@/lib/kbDocTypes";
import {
  canReviewOcr, docFaqStats, docWarnings, effectText, parseDocView, partialWarningText,
  servingView, sha256Hex, UNREAD_PARTS_SHOWN, unreadPartLines, uploadableCategories,
  uploadFieldErrors, uploadProblem,
} from "@/lib/kbDocLabels";
import { ApiError } from "@/lib/http";

const COUNTS = { open: 0, pending: 0, approved: 2, cancelled: 0, removed: 0, blocked: 0, unresolved: 0, served: 2, total: 2 };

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
    expect(docWarnings(doc({ processing_warning: { pages_unextracted: 1, figures_unextracted: 0, tables_quarantined: 1 } }))).toEqual([]);
  });
});

describe("partialWarningText (R-29, D-24)", () => {
  it("chỉ khi có trang không trích được hoặc bảng bị giữ", () => {
    expect(partialWarningText(doc())).toBeNull();
    expect(partialWarningText(doc({ processing_warning: { pages_unextracted: 0, figures_unextracted: 0, tables_quarantined: 0 } }))).toBeNull();
    expect(partialWarningText(doc({ processing_warning: { pages_unextracted: 3, figures_unextracted: 0, tables_quarantined: 0 } })))
      .toBe("Xử lý một phần — 3 trang không trích được chữ");
  });

  it("#2780: hình trong trang có chữ cũng là “Xử lý một phần”", () => {
    expect(partialWarningText(doc({
      processing_warning: { pages_unextracted: 0, figures_unextracted: 1, tables_quarantined: 0 },
    }))).toBe("Xử lý một phần — 1 hình (lưu đồ, sơ đồ, ảnh chụp) chưa đọc được");
  });
});

describe("unreadPartLines (#2780) — trang/mục/nguyên nhân từng phần chưa đọc được", () => {
  const figure = (over: Partial<KbDocumentUnreadPart> = {}): KbDocumentUnreadPart => ({
    kind: "figure", page: 1, section_path: "Mục 4", after: "Các bước thực hiện theo lưu đồ dưới đây:", ...over,
  });
  const withParts = (parts: KbDocumentUnreadPart[], over: Partial<KbLifecycleDocument> = {}) => doc({
    processing_warning: {
      pages_unextracted: parts.filter((p) => p.kind === "page").length,
      figures_unextracted: parts.filter((p) => p.kind === "figure").length,
      tables_quarantined: 0, unread_parts: parts,
    },
    ...over,
  });

  it("ghi trang, mục, dòng ngay trước hình và nguyên nhân", () => {
    expect(unreadPartLines(withParts([
      figure(), { kind: "page", page: 3, section_path: null, after: null },
    ])).lines).toEqual([
      "Trang 1 · Mục 4 · ngay sau dòng “Các bước thực hiện theo lưu đồ dưới đây:” — nội dung trong hình không được đọc thành chữ",
      "Trang 3 — cả trang là ảnh hoặc bản scan, không có chữ đọc được",
    ]);
  });

  it("bước tiếp theo theo loại phần: chỉ trang scan ⇒ không nói chuyện gõ lại lưu đồ", () => {
    const page: KbDocumentUnreadPart = { kind: "page", page: 2, section_path: null, after: null };
    const onlyPages = unreadPartLines(withParts([page])).next;
    expect(onlyPages).toHaveLength(1);
    expect(onlyPages[0]).toMatch(/^Bước tiếp theo với trang ảnh\/scan/);
    expect(onlyPages[0]).not.toMatch(/lưu đồ/);
    expect(unreadPartLines(withParts([figure(), page])).next.map((s) => s.split(":")[0]))
      .toEqual(["Bước tiếp theo với hình", "Bước tiếp theo với trang ảnh/scan"]);
  });

  it("hình DOCX không khớp được mục ⇒ nói rõ chưa xác định được vị trí", () => {
    expect(unreadPartLines(withParts([figure({ page: null, section_path: null, after: null })])).lines)
      .toEqual(["Chưa xác định được vị trí — nội dung trong hình không được đọc thành chữ"]);
  });

  it(`quá ${UNREAD_PARTS_SHOWN} phần ⇒ rút gọn; trạng thái cuối ⇒ không hiện`, () => {
    const many = Array.from({ length: UNREAD_PARTS_SHOWN + 2 }, (_, i) => figure({ page: i + 1 }));
    const out = unreadPartLines(withParts(many));
    expect(out.lines).toHaveLength(UNREAD_PARTS_SHOWN);
    expect(out.more).toBe("… và 2 phần khác");
    expect(unreadPartLines(withParts(many, { lifecycle_status: "removed" })))
      .toEqual({ lines: [], more: null, next: [] });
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

describe("uploadFieldErrors (R-28, spec kb-upload-form-errors R-2)", () => {
  const base = {
    hasSource: true, source: "file" as const, docCode: "QĐ", effectiveFrom: "2026-01-01", effectiveTo: "",
    categoryId: "1", scopeCount: 1, audience: [{ kind: "all" as const }],
  };
  it("đủ ⇒ {}", () => {
    expect(uploadFieldErrors(base)).toEqual({});
  });

  it("form trống ⇒ đủ các khoá trong một lượt", () => {
    const e = uploadFieldErrors({
      source: "file", hasSource: false, docCode: "", effectiveFrom: "", effectiveTo: "",
      categoryId: "", scopeCount: 0, audience: [],
    });
    expect(Object.keys(e).sort()).toEqual(["audience", "category", "docCode", "effectiveFrom", "file", "scopes"]);
  });

  it.each([
    ["thiếu tệp", { hasSource: false }, "file", /Chọn tệp văn bản/],
    ["link sai dạng", { hasSource: false, source: "link" as const }, "url", /http/],
    ["thiếu mã (khoảng trắng)", { docCode: " " }, "docCode", "Nhập mã văn bản."],
    ["thiếu ngày hiệu lực", { effectiveFrom: "" }, "effectiveFrom", "Ngày hiệu lực bắt buộc."],
    ["hết hiệu lực ≤ hôm nay", { effectiveTo: "2020-01-01" }, "effectiveTo", "Ngày hết hiệu lực phải sau hôm nay."],
    ["hết hiệu lực ≤ hiệu lực", { effectiveFrom: "2999-03-01", effectiveTo: "2999-03-01" }, "effectiveTo",
      "Ngày hết hiệu lực phải sau ngày hiệu lực."],
    ["thiếu danh mục", { categoryId: "" }, "category", "Chọn danh mục nghiệp vụ."],
    ["thiếu phạm vi", { scopeCount: 0 }, "scopes", "Chọn ít nhất một phạm vi áp dụng."],
    ["quyền xem rỗng", { audience: [] }, "audience", /^Chọn quyền xem/],
    ["quyền xem giới hạn có dòng trống", { audience: [{ kind: "group" as const, value: " " }] }, "audience",
      /dòng trống/],
  ])("%s ⇒ đúng một khoá %s", (_n, over, key, msg) => {
    const e = uploadFieldErrors({ ...base, ...over });
    expect(Object.keys(e)).toEqual([key]);
    const got = (e as Record<string, string>)[key];
    if (typeof msg === "string") expect(got).toBe(msg);
    else expect(got).toMatch(msg);
  });

  it("quyền xem giới hạn có tên nhóm ⇒ hợp lệ", () => {
    expect(uploadFieldErrors({ ...base, audience: [{ kind: "group", value: "finance.tax_lead" }] })).toEqual({});
  });
});

describe("uploadProblem (spec kb-upload-form-errors R-3)", () => {
  const api = (status: number, body?: unknown) =>
    new ApiError(status, "x", body === undefined ? "" : typeof body === "string" ? body : JSON.stringify(body));

  it("422 có fields ⇒ gắn vào ô, không còn câu ở ErrorNote", () => {
    const p = uploadProblem(api(422, { detail: { error: "VALIDATION_ERROR", fields: {
      file: "tệp rỗng", url: "liên kết sai", category_id: "danh mục lạ", effective_to: "phải sau effective_from",
    } } }));
    expect(p.fields).toEqual({
      file: "tệp rỗng", url: "liên kết sai", category: "danh mục lạ", effectiveTo: "phải sau effective_from",
    });
    expect(p.message).toBe("");
  });

  it("422 fields lạ ⇒ giữ câu 'khoá: nội dung' ở ErrorNote", () => {
    const p = uploadProblem(api(422, { detail: { fields: { doc_code: "bắt buộc", file: "tệp rỗng" } } }));
    expect(p.fields).toEqual({ file: "tệp rỗng" });
    expect(p.message).toBe("doc_code: bắt buộc");
  });

  it("422 QMS_UNREADABLE ⇒ message_vi + reason_text", () => {
    const p = uploadProblem(api(422, { detail: {
      error: "QMS_UNREADABLE", message_vi: "Không đọc được liên kết.", reason: "link_fetch_not_found",
      reason_text: "liên kết không tồn tại hoặc đã bị gỡ trên QMS",
    } }));
    expect(p.message).toBe("Không đọc được liên kết. — liên kết không tồn tại hoặc đã bị gỡ trên QMS");
  });

  it("413 ⇒ câu dung lượng", () => {
    // Ingress trả HTML (vượt proxy-body-size) ⇒ câu FE, kèm hướng xử lý.
    expect(uploadProblem(api(413, "<html>too large</html>")).message).toBe(
      "Tệp vượt quá dung lượng cho phép — hãy nén tệp hoặc tách thành nhiều tệp nhỏ hơn rồi tải lên lại.");
    // Server có câu riêng (MB + hướng xử lý, _kb_upload.too_large_text) ⇒ hiện nguyên văn.
    const own = "Tệp 26 MB vượt giới hạn 10 MB cho định dạng PDF — hãy nén tệp hoặc tách thành nhiều tệp nhỏ hơn rồi tải lên lại.";
    expect(uploadProblem(api(413, { detail: { error: "FILE_TOO_LARGE", detail: own } })).message).toBe(own);
  });

  it("502 OBJECT_STORE_UNAVAILABLE có detail ⇒ hiện nguyên văn, không phải câu chung", () => {
    const p = uploadProblem(api(502, { detail: { error: "OBJECT_STORE_UNAVAILABLE", detail: "Kho lưu trữ tạm ngưng." } }));
    expect(p.message).toBe("Kho lưu trữ tạm ngưng.");
  });

  it("503 không thân ⇒ câu hệ thống đang lỗi", () => {
    expect(uploadProblem(api(503)).message).toBe(
      "Hệ thống đang lỗi, tệp chưa được nhận — thử lại sau ít phút.");
  });

  it("message_vi ở 409 / 403 ⇒ nguyên văn", () => {
    expect(uploadProblem(api(409, { detail: { error: "X", message_vi: "Đang có bản thay thế." } })).message)
      .toBe("Đang có bản thay thế.");
    expect(uploadProblem(api(403)).message).toBe("Bạn không có quyền tải văn bản lên.");
  });

  it("lỗi mạng / hết giờ (không phải ApiError) ⇒ câu mất kết nối", () => {
    const net = "Mất kết nối hoặc quá thời gian — tệp chưa được gửi, kiểm tra mạng rồi thử lại.";
    expect(uploadProblem(new TypeError("Failed to fetch")).message).toBe(net);
    expect(uploadProblem(new DOMException("timeout", "AbortError")).message).toBe(net);
  });

  it("status lạ không có thân ⇒ lưới cuối (câu chung hoặc fallback truyền vào)", () => {
    expect(uploadProblem(api(400)).message).toBe("Không tải lên được — vui lòng thử lại.");
    expect(uploadProblem(api(400), "Không tạo được văn bản từ liên kết.").message)
      .toBe("Không tạo được văn bản từ liên kết.");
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
