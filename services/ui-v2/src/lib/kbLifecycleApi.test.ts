import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BASE } from "@/lib/http";
import { isUseLifecycleRoute, kbLifecycleApi, linkUnreadableOf } from "@/lib/kbLifecycleApi";
import { faqErrorMessage, staleVersionOf } from "@/lib/kbFaqApi";

/** Response giả cho `http.call` (chỉ đọc ok/status/headers/json/text). */
function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status < 400,
    status,
    statusText: status < 400 ? "OK" : "Conflict",
    headers: { get: () => "application/json" },
    json: async () => body,
    text: async () => JSON.stringify(body),
  } as unknown as Response;
}

let fetchMock: ReturnType<typeof vi.fn>;

function lastCall(): [string, RequestInit] {
  return fetchMock.mock.calls[fetchMock.mock.calls.length - 1] as unknown as [string, RequestInit];
}

const jsonBody = (): unknown => JSON.parse(String(lastCall()[1].body));

beforeEach(() => {
  fetchMock = vi.fn(async () => jsonResponse({}));
  vi.stubGlobal("fetch", fetchMock);
  const store = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
    removeItem: (k: string) => void store.delete(k),
    clear: () => store.clear(),
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const TRANSITION = {
  document_id: 7, from: "effective", to: "removed", retracted_faq: [11, 12],
  serving: false, journal_id: 99,
};
const DOC = { id: 7, title: "QĐ nghỉ phép", lifecycle_status: "removed", serving: false, row_version: 5 };

describe("kbLifecycleApi — thao tác vòng đời văn bản (UC3/5/6/8/11)", () => {
  it("editDates PATCH /kb/documents/{id}/dates, body đúng snake_case + row_version", async () => {
    fetchMock.mockResolvedValue(jsonResponse({
      result: { document_id: 7, transition: { ...TRANSITION, to: "pending_effective", retracted_faq: [] } },
      document: { ...DOC, lifecycle_status: "pending_effective" },
    }));
    const out = await kbLifecycleApi.editDates(7, { effective_from: "2026-12-01", row_version: 4 });
    const [url, init] = lastCall();
    expect(url).toBe(`${BASE}/kb/documents/7/dates`);
    expect(init.method).toBe("PATCH");
    expect(jsonBody()).toEqual({ effective_from: "2026-12-01", row_version: 4 });
    expect(out.result.transition?.to).toBe("pending_effective");
    expect(out.document.lifecycle_status).toBe("pending_effective");
  });

  it("removeDocument POST …/remove {reason,row_version} ⇒ result.retracted_faq", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ result: TRANSITION, document: DOC }));
    const out = await kbLifecycleApi.removeDocument(7, { reason: "hết dùng", row_version: 4 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents/7/remove`);
    expect(lastCall()[1].method).toBe("POST");
    expect(jsonBody()).toEqual({ reason: "hết dùng", row_version: 4 });
    expect(out.result.retracted_faq).toEqual([11, 12]);
  });

  it("previewReupload gửi multipart confirm=false, KHÔNG kèm tệp", async () => {
    fetchMock.mockResolvedValue(jsonResponse({
      confirm_required: true, active_faq: 3, manual_faq: 1,
      message_vi: "Sẽ gỡ 3 FAQ, trong đó 1 FAQ thêm thủ công.",
    }));
    const out = await kbLifecycleApi.previewReupload(7, 4);
    const [url, init] = lastCall();
    expect(url).toBe(`${BASE}/kb/documents/7/reupload`);
    const form = init.body as FormData;
    expect(form.get("row_version")).toBe("4");
    expect(form.get("confirm")).toBe("false");
    expect(form.get("file")).toBeNull();
    expect(out.confirm_required && out.manual_faq).toBe(1);
  });

  it("confirmReupload gửi multipart confirm=true + tệp ⇒ job_id để poll", async () => {
    fetchMock.mockResolvedValue(jsonResponse({
      confirm_required: false, job_id: "job-1",
      result: { document_id: 7, cleared_faq: [1], file_revision: 2, row_version: 6 },
    }));
    const file = new File(["x"], "qd.pdf", { type: "application/pdf" });
    const out = await kbLifecycleApi.confirmReupload(7, 5, file);
    const form = lastCall()[1].body as FormData;
    expect(form.get("confirm")).toBe("true");
    expect((form.get("file") as File).name).toBe("qd.pdf");
    expect(!out.confirm_required && out.job_id).toBe("job-1");
  });

  it("confirmReplacement / rejectReplacement đúng route + body", async () => {
    fetchMock.mockResolvedValue(jsonResponse({
      result: { outcome: "deferred", old_id: 3, new_id: 7, new_serving: false }, document: DOC,
    }));
    const out = await kbLifecycleApi.confirmReplacement(7, 2);
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents/7/replacement/confirm`);
    expect(jsonBody()).toEqual({ row_version: 2 });
    expect(out.result.outcome).toBe("deferred");

    fetchMock.mockResolvedValue(jsonResponse({ result: TRANSITION, document: DOC }));
    await kbLifecycleApi.rejectReplacement(7, { reason: "sai bản", row_version: 3 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents/7/replacement/reject`);
    expect(jsonBody()).toEqual({ reason: "sai bản", row_version: 3 });
  });

  it("editOcrText PATCH …/ocr-text {text,row_version}", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ document: { ...DOC, lifecycle_status: "ocr_review" }, status: "ocr_review" }));
    const out = await kbLifecycleApi.editOcrText(7, { text: "# Điều 1", row_version: 2 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents/7/ocr-text`);
    expect(lastCall()[1].method).toBe("PATCH");
    expect(jsonBody()).toEqual({ text: "# Điều 1", row_version: 2 });
    expect(out.status).toBe("ocr_review");
  });

  it("409 STALE_VERSION ⇒ staleVersionOf đọc người + thời điểm, message_vi hiện nguyên văn", async () => {
    const detail = {
      error: "STALE_VERSION", code: "STALE_VERSION", edited_by: "hr.lead",
      updated_at: "2026-10-27T08:00:00+00:00", current_row_version: 6,
      message_vi: "Đã được hr.lead xử lý lúc 2026-10-27T08:00:00+00:00 — hãy tải lại rồi thao tác tiếp.",
    };
    fetchMock.mockResolvedValue(jsonResponse({ detail }, 409));
    const err = await kbLifecycleApi.removeDocument(7, { reason: "x", row_version: 4 }).catch((e) => e);
    expect(staleVersionOf(err)).toEqual(detail);
    expect(faqErrorMessage(err)).toBe(detail.message_vi);
  });

  it("isUseLifecycleRoute nhận 409 của PATCH /kb/documents/{id}", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ detail: { error: "USE_LIFECYCLE_ROUTE", message_vi: "…" } }, 409));
    const { kbApi } = await import("@/lib/kbApi");
    const err = await kbApi.archiveDocument(7).catch((e) => e);
    expect(isUseLifecycleRoute(err)).toBe(true);
    expect(isUseLifecycleRoute(new Error("x"))).toBe(false);
  });
});

describe("kbLifecycleApi — cảnh báo + chất lượng (kb.read)", () => {
  it("warningCounts / listWarnings — kind ghép dấu phẩy, phòng ban qua query", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ day: "2026-10-27", counts: { cutover_overdue: 1 }, total: 1 }));
    const counts = await kbLifecycleApi.warningCounts();
    expect(lastCall()[0]).toBe(`${BASE}/kb/warnings/counts`);
    expect(counts.counts.cutover_overdue).toBe(1);

    fetchMock.mockResolvedValue(jsonResponse({
      day: "2026-10-27", counts: { cutover_overdue: 1 },
      items: [{
        kind: "cutover_overdue", document_id: 7, display_code: "VB-7", title: "QĐ",
        uploader_username: "hr.operator", category_id: 2, department_slug: "hr",
        since: "2026-10-20", supersedes_id: 3, supersedes_display_code: "VB-3",
        pending_faq: [{ faq_id: 41, display_seq: 2, question: "Nghỉ phép?" }],
      }],
    }));
    const list = await kbLifecycleApi.listWarnings({ kind: ["cutover_overdue", "ocr_over_sla"], department: "hr" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/warnings?kind=cutover_overdue%2Cocr_over_sla&department=hr`);
    expect(list.items[0].pending_faq?.[0].faq_id).toBe(41);

    await kbLifecycleApi.listWarnings();
    expect(lastCall()[0]).toBe(`${BASE}/kb/warnings`);
  });

  it("qualityMetrics / qualityDocuments / qualityBreaches — query + parse tỉ lệ null", async () => {
    const ratio = { numerator: 0, denominator: 0, value: null };
    fetchMock.mockResolvedValue(jsonResponse({
      filters: {}, decided: 0, cancelled: 0, published: 0, M1: ratio, M2: ratio, M3: ratio,
      M3a: { original: ratio, edited: ratio }, M4: ratio, M5: ratio, M6: ratio,
      M7: { total: 0, reasons: [] }, M8: { documents: 0, top: [] }, M9: ratio,
      excluded: { cancel_codes: {}, removed_before_decision: 0 },
      flagged_manual_review: { code: "KHAC", count: 0, faq_ids: [] },
      gate_overridden: { ai: 0, all: 0 },
    }));
    const m = await kbLifecycleApi.qualityMetrics({ department: "hr", source_kind: "OCR" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/quality/metrics?department=hr&source_kind=OCR`);
    expect(m.M1.value).toBeNull();

    fetchMock.mockResolvedValue(jsonResponse({ total: 0, items: [], limit: 20, offset: 0 }));
    await kbLifecycleApi.qualityDocuments({ limit: 20, min_decided: 5 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/quality/metrics/documents?limit=20&min_decided=5`);

    fetchMock.mockResolvedValue(jsonResponse({ period: "document", today: "2026-10-27", items: [] }));
    await kbLifecycleApi.qualityBreaches("document");
    expect(lastCall()[0]).toBe(`${BASE}/kb/quality/breaches?period=document`);
  });
});

describe("kbLifecycleApi — cấu hình vòng đời (kb.admin)", () => {
  it("quyền của tôi: GET /kb/me/permissions (chỉ đọc), không còn route thành viên", async () => {
    fetchMock.mockResolvedValue(jsonResponse({
      source: "groups", departments: [{ department: "hr", level: "lead" }],
      admin_read_only: false, notice: "Quyền lấy từ hệ thống định danh.",
    }));
    const me = await kbLifecycleApi.myPermissions();
    expect(lastCall()[0]).toBe(`${BASE}/kb/me/permissions`);
    expect(lastCall()[1]?.method ?? "GET").toBe("GET");
    expect(me.departments[0].level).toBe("lead");
    expect(Object.keys(kbLifecycleApi).some((k) => /member/i.test(k))).toBe(false);
  });

  it("mã lý do huỷ, ngưỡng, cài đặt — đúng route + method", async () => {
    await kbLifecycleApi.listCancelReasons(true);
    expect(lastCall()[0]).toBe(`${BASE}/kb/admin/cancel-reasons?include_archived=true`);
    await kbLifecycleApi.upsertCancelReason({ code: "KHAC", label: "Khác", requires_note: true });
    expect(lastCall()[1].method).toBe("POST");
    await kbLifecycleApi.patchCancelReason(3, { label: "Mới" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/admin/cancel-reasons/3`);

    await kbLifecycleApi.listQualityThresholds();
    expect(lastCall()[0]).toBe(`${BASE}/kb/admin/quality-thresholds?include_archived=false`);
    await kbLifecycleApi.upsertQualityThreshold({ metric: "M1", period: "week", max_ratio: 0.2 });
    expect(jsonBody()).toEqual({ metric: "M1", period: "week", max_ratio: 0.2 });
    await kbLifecycleApi.patchQualityThreshold(4, { min_count: 10 });
    expect(lastCall()[0]).toBe(`${BASE}/kb/admin/quality-thresholds/4`);

    fetchMock.mockResolvedValue(jsonResponse({
      settings: [{ id: 1, shared: true, department_slug: null, key: "ocr_sla_business_days", value: 2 }],
      total: 1, keys: ["ocr_sla_business_days"], tenant_wide_keys: ["daily_job_cron"],
    }));
    const list = await kbLifecycleApi.listLifecycleSettings();
    expect(list.settings[0].value).toBe(2);
    await kbLifecycleApi.putLifecycleSetting("expiry_notice_days", { value: 10, department_slug: "hr" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/admin/lifecycle-settings/expiry_notice_days`);
    expect(lastCall()[1].method).toBe("PUT");
    expect(jsonBody()).toEqual({ value: 10, department_slug: "hr" });
  });
});

describe("kbLifecycleApi — đọc cho Portal (S4c-BE)", () => {
  it("readOcrText GET /kb/documents/{id}/ocr-text — chữ gốc + row_version để sửa", async () => {
    fetchMock.mockResolvedValue(jsonResponse({
      document_id: 7, row_version: 4, text: "Điều 5.", chars: 7, redaction_placeholders: 0,
    }));
    const out = await kbLifecycleApi.readOcrText(7);
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents/7/ocr-text`);
    expect(lastCall()[1].method ?? "GET").toBe("GET");
    expect([out.text, out.row_version, out.redaction_placeholders]).toEqual(["Điều 5.", 4, 0]);
  });

  it("editOcrText 422 OCR_TEXT_REDACTED — đọc được mã + message_vi", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ detail: {
      error: "OCR_TEXT_REDACTED", message_vi: "Nội dung còn 2 chỗ đã che…" } }, 422));
    const err = await kbLifecycleApi.editOcrText(7, { text: "«PERSON_1»", row_version: 4 })
      .catch((e: unknown) => e);
    expect(faqErrorMessage(err)).toBe("Nội dung còn 2 chỗ đã che…");
  });

  it("faqHistory GET /kb/faq/{id}/history — phiên bản + nhật ký", async () => {
    fetchMock.mockResolvedValue(jsonResponse({
      faq_id: 41, journal_truncated: false,
      revisions: [{ id: 1, revision: 1, question: "Q?", answer: "A", origin: "generated",
        status: "candidate", edited_by: null, note: null, created_at: "2026-10-27T01:00:00Z" }],
      journal: [{ id: 9, decision: "stage_approved", reason_code: "", detail: "",
        actor: "hr.operator", actor_role: "kb.author", approval_stage_id: 3,
        stage_key: "author-review", stage_label: "Cấp 1", document_id: 7,
        at: "2026-10-27T02:00:00Z" }],
    }));
    const h = await kbLifecycleApi.faqHistory(41);
    expect(lastCall()[0]).toBe(`${BASE}/kb/faq/41/history`);
    expect(h.journal[0].actor_role).toBe("kb.author");
    expect(h.revisions).toHaveLength(1);
  });

  it("qualityFacets GET /kb/quality/facets", async () => {
    const facets = { model_versions: ["gemma-4"], prompt_versions: ["p-v3"],
      source_kinds: ["OCR", "TEXT"], departments: ["hr"] };
    fetchMock.mockResolvedValue(jsonResponse(facets));
    await expect(kbLifecycleApi.qualityFacets()).resolves.toEqual(facets);
    expect(lastCall()[0]).toBe(`${BASE}/kb/quality/facets`);
  });
});

describe("kbLifecycleApi — v2 (R-27, R-31, R-33)", () => {
  it("duplicateCheck POST /kb/documents/duplicate-check {category_id, doc_code, sha256}", async () => {
    const sha = "a".repeat(64);
    fetchMock.mockResolvedValue(jsonResponse({ department: "hr", count: 1, duplicates: [{
      document_id: 3, display_code: "VB-2026-00003", title: "QĐ", doc_code: "QĐ-1",
      lifecycle_status: "effective", match: ["same_file"], suggest_replacement: true, message_vi: "Trùng tệp",
    }] }));
    const out = await kbLifecycleApi.duplicateCheck({ category_id: 4, doc_code: "QĐ-1", sha256: sha });
    expect(lastCall()[0]).toBe(`${BASE}/kb/documents/duplicate-check`);
    expect(lastCall()[1].method).toBe("POST");
    expect(jsonBody()).toEqual({ category_id: 4, doc_code: "QĐ-1", sha256: sha });
    expect(out.department).toBe("hr");
    expect(out.duplicates[0]?.match).toEqual(["same_file"]);
  });

  it("linkUnreadableOf đọc 422 QMS_UNREADABLE (reason + reason_text); mã khác ⇒ null", async () => {
    fetchMock.mockResolvedValue(jsonResponse({ detail: {
      error: "QMS_UNREADABLE", reason: "link_fetch_auth_required",
      reason_text: "liên kết yêu cầu đăng nhập", message_vi: "Hãy tải tệp lên trực tiếp.",
    } }, 422));
    const err = await kbLifecycleApi.duplicateCheck({ category_id: 1 }).catch((e: unknown) => e);
    expect(linkUnreadableOf(err)?.reason).toBe("link_fetch_auth_required");
    expect(faqErrorMessage(err)).toBe("Hãy tải tệp lên trực tiếp.");

    fetchMock.mockResolvedValue(jsonResponse({ detail: { error: "DEPARTMENT_REQUIRED" } }, 422));
    const other = await kbLifecycleApi.duplicateCheck({ category_id: 1 }).catch((e: unknown) => e);
    expect(linkUnreadableOf(other)).toBeNull();
    expect(faqErrorMessage(other)).toContain("phòng ban");
  });

  it("putLifecycleSetting trả previous_value (R-27); 503 SCHEDULE_UPDATE_FAILED có câu tiếng Việt", async () => {
    fetchMock.mockResolvedValue(jsonResponse({
      id: 1, shared: false, department_slug: "hr", key: "role_label_lead", value: "HR Lead",
      previous_value: "Trưởng bộ phận",
    }));
    const row = await kbLifecycleApi.putLifecycleSetting("role_label_lead", { value: "HR Lead", department_slug: "hr" });
    expect(lastCall()[0]).toBe(`${BASE}/kb/admin/lifecycle-settings/role_label_lead`);
    expect(row.previous_value).toBe("Trưởng bộ phận");

    fetchMock.mockResolvedValue(jsonResponse({ detail: { error: "SCHEDULE_UPDATE_FAILED" } }, 503));
    const err = await kbLifecycleApi.putLifecycleSetting("daily_job_cron", { value: "5 1 * * *" })
      .catch((e: unknown) => e);
    expect(faqErrorMessage(err)).toContain("giữ nguyên");
  });
});
