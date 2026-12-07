import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, BASE } from "@/lib/http";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import {
  FAQ_IMPORT_TEMPLATE_FILENAME, faqImportErrorOf, kbFaqImportApi, type KbFaqImportResult,
} from "@/lib/kbFaqImportApi";

const RESULT: KbFaqImportResult = {
  document_id: 123, filename: "faq-bhxh.xlsx", dry_run: true,
  summary: { total: 2, new: 1, skip: 0, error: 1, warning: 0 },
  rows: [
    { line: 2, question: "Nghỉ phép?", action: "new", reason: null, detail: null, warnings: [],
      section_path: "Điều 4 › Khoản 1", faq_id: null },
    { line: 3, question: "", action: "error", reason: "missing_question", detail: null, warnings: [],
      section_path: null, faq_id: null },
  ],
  applied: null,
};

function jsonResponse(body: unknown): Response {
  return {
    ok: true, status: 200, statusText: "OK",
    headers: { get: () => "application/json" },
    json: async () => body, text: async () => JSON.stringify(body),
  } as unknown as Response;
}

function errorResponse(status: number, body: unknown): Response {
  return {
    ok: false, status, statusText: "Unprocessable",
    headers: { get: () => "application/json" },
    json: async () => body, text: async () => JSON.stringify(body),
  } as unknown as Response;
}

let fetchMock: ReturnType<typeof vi.fn>;
const lastCall = () => fetchMock.mock.calls[fetchMock.mock.calls.length - 1] as unknown as [string, RequestInit];

beforeEach(() => {
  fetchMock = vi.fn(async () => jsonResponse(RESULT));
  vi.stubGlobal("fetch", fetchMock);
  const store = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
    removeItem: (k: string) => void store.delete(k),
    clear: () => store.clear(),
  });
});

afterEach(() => vi.unstubAllGlobals());

describe("kbFaqImportApi.importFaq — hình yêu cầu", () => {
  it.each([[true, "true"], [false, "false"]])("dryRun=%s ⇒ multipart file + document_id + dry_run=%s", async (dryRun, wire) => {
    const file = new File(["x"], "faq.xlsx");
    const out = await kbFaqImportApi.importFaq({ documentId: 123, file, dryRun });
    expect(out.summary.total).toBe(2);
    const [url, init] = lastCall();
    expect(url).toBe(`${BASE}/kb/faq/import`);
    expect(init.method).toBe("POST");
    const form = init.body as FormData;
    expect(form).toBeInstanceOf(FormData);
    expect(form.get("file")).toBeInstanceOf(File);
    expect((form.get("file") as File).name).toBe("faq.xlsx");
    expect(form.get("document_id")).toBe("123");
    expect(form.get("dry_run")).toBe(wire);
    // multipart: không tự đặt Content-Type (trình duyệt tự thêm boundary).
    expect((init.headers as Record<string, string>)["Content-Type"]).toBeUndefined();
  });
});

describe("kbFaqImportApi.importFaq — phong bì lỗi", () => {
  it("FAQ_IMPORT_FILE_INVALID ⇒ message_vi nguyên văn", async () => {
    fetchMock.mockResolvedValue(errorResponse(422, {
      detail: { error: "FAQ_IMPORT_FILE_INVALID", detail: "thiếu cột", message_vi: "Tệp thiếu cột Câu hỏi." },
    }));
    const err = await kbFaqImportApi.importFaq({ documentId: 1, file: new File(["x"], "a.csv"), dryRun: true })
      .catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(422);
    expect(faqImportErrorOf(err)?.error).toBe("FAQ_IMPORT_FILE_INVALID");
    expect(faqErrorMessage(err, "fallback")).toBe("Tệp thiếu cột Câu hỏi.");
  });

  it("FAQ_IMPORT_ROW_REFUSED ⇒ đọc được line + reason", async () => {
    fetchMock.mockResolvedValue(errorResponse(422, {
      detail: { error: "FAQ_IMPORT_ROW_REFUSED", line: 7, reason: "grounding_blocked", detail: "d", message_vi: "m" },
    }));
    const err = await kbFaqImportApi.importFaq({ documentId: 1, file: new File(["x"], "a.csv"), dryRun: false })
      .catch((e: unknown) => e);
    const body = faqImportErrorOf(err);
    expect(body?.line).toBe(7);
    expect(body?.reason).toBe("grounding_blocked");
  });

  it("thân không phải JSON ⇒ null", async () => {
    expect(faqImportErrorOf(new ApiError(502, "Bad Gateway", "<html>"))).toBeNull();
  });
});

describe("kbFaqImportApi.downloadImportTemplate", () => {
  it("GET /kb/faq/import-template, trả Blob + tên tệp cố định", async () => {
    const blob = new Blob(["xlsx"]);
    fetchMock.mockResolvedValue({
      ok: true, status: 200, statusText: "OK",
      headers: { get: () => "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" },
      blob: async () => blob,
    } as unknown as Response);
    const file = await kbFaqImportApi.downloadImportTemplate();
    expect(lastCall()[0]).toBe(`${BASE}/kb/faq/import-template`);
    expect(file.blob).toBe(blob);
    expect(file.filename).toBe(FAQ_IMPORT_TEMPLATE_FILENAME);
    expect(FAQ_IMPORT_TEMPLATE_FILENAME).toBe("faq-import-template.xlsx");
  });
});
