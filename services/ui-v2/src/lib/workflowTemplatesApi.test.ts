/**
 * Client mẫu cố định — link tải một phiên bản (spec `hr-bhxh-worker-consolidation` R-10).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { call } from "@/lib/http";
import { storedTemplateSource, workflowTemplatesApi, type StoredTemplateVersion } from "@/lib/workflowTemplatesApi";

vi.mock("@/lib/http", async (orig) => ({ ...(await orig<typeof import("@/lib/http")>()), call: vi.fn() }));

beforeEach(() => vi.clearAllMocks());

const VERSION: StoredTemplateVersion = {
  template_id: "wst_1", workflow_id: "wf 1", input_name: "mẫu", version: 2, filename: "d02.xlsx", size_bytes: 10,
  uploaded_by: "hr.owner", uploaded_at: "2026-10-31T03:00:00Z", content_sha256: "x", header_sheets: [],
};

describe("workflowTemplatesApi.downloadUrl", () => {
  it("xin link của ĐÚNG quy trình + ô + phiên bản (id được mã hoá trên URL)", async () => {
    vi.mocked(call).mockResolvedValueOnce({ url: "https://files.test/signed", filename: "d02.xlsx" });
    const url = await workflowTemplatesApi.downloadUrl("wf 1", "mẫu", 2);
    expect(url).toBe("https://files.test/signed");
    expect(call).toHaveBeenLastCalledWith(
      `/workflows/wf%201/stored-templates/${encodeURIComponent("mẫu")}/versions/2/download-url`);
  });

  it("server không trả link ⇒ ném lỗi, không mở gì", async () => {
    vi.mocked(call).mockResolvedValueOnce({});
    await expect(workflowTemplatesApi.downloadUrl("wf_1", "mau", 1)).rejects.toThrow("download_url_missing");
  });
});

describe("storedTemplateSource", () => {
  it("nguồn xem/tải: tên tệp, loại xlsx, khoá theo phiên bản, link xin MỚI mỗi lần", async () => {
    vi.mocked(call).mockResolvedValue({ url: "https://files.test/signed" });
    const source = storedTemplateSource("wf 1", VERSION);
    expect(source).toMatchObject({ key: "stored-template:wf 1:mẫu:2", name: "d02.xlsx" });
    expect(source.contentType).toContain("spreadsheetml");
    await source.getUrl();
    await source.getUrl();
    expect(call).toHaveBeenCalledTimes(2);
  });
});
