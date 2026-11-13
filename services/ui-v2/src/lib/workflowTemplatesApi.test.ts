/**
 * Client mẫu cố định — link tải một phiên bản (spec `hr-bhxh-worker-consolidation` R-10).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { call } from "@/lib/http";
import {
  isSampleInput, sampleTemplatesQueryKey, storedTemplateSource, storedTemplatesQueryKey, workflowTemplatesApi,
  type StoredTemplateVersion,
} from "@/lib/workflowTemplatesApi";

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

describe("file mẫu — role=sample (spec run-input-sample-file AD-3)", () => {
  it("list / upload / downloadUrl gửi ?role=sample chỉ khi là file mẫu", async () => {
    vi.mocked(call).mockResolvedValue({ url: "https://files.test/s" });
    await workflowTemplatesApi.list("wf_1", "sample");
    expect(call).toHaveBeenLastCalledWith("/workflows/wf_1/stored-templates?role=sample");
    await workflowTemplatesApi.list("wf_1");
    expect(call).toHaveBeenLastCalledWith("/workflows/wf_1/stored-templates");
    const file = new File(["x"], "mau.xlsx");
    await workflowTemplatesApi.upload("wf_1", "contract_list", file, "sample");
    expect(vi.mocked(call).mock.lastCall?.[0]).toBe("/workflows/wf_1/stored-templates/contract_list?role=sample");
    await workflowTemplatesApi.downloadUrl("wf_1", "contract_list", 1, "sample");
    expect(call).toHaveBeenLastCalledWith(
      "/workflows/wf_1/stored-templates/contract_list/versions/1/download-url?role=sample");
    await workflowTemplatesApi.downloadUrl("wf_1", "contract_list", 1, "stored");
    expect(call).toHaveBeenLastCalledWith("/workflows/wf_1/stored-templates/contract_list/versions/1/download-url");
  });

  it("nguồn của file mẫu xin link ở route sample (theo tham số hoặc role của phiên bản); docx đúng loại", async () => {
    vi.mocked(call).mockResolvedValue({ url: "https://files.test/s" });
    const sample = { ...VERSION, workflow_id: "wf_1", input_name: "hd", role: "sample" as const, filename: "mau.docx" };
    const source = storedTemplateSource("wf_1", sample);
    expect(source.contentType).toContain("wordprocessingml");
    expect(source.key).not.toBe(storedTemplateSource("wf_1", { ...sample, role: "stored" }).key);
    await source.getUrl();
    expect(call).toHaveBeenLastCalledWith("/workflows/wf_1/stored-templates/hd/versions/2/download-url?role=sample");
    await storedTemplateSource("wf_1", { ...sample, role: undefined }, "sample").getUrl();
    expect(call).toHaveBeenLastCalledWith("/workflows/wf_1/stored-templates/hd/versions/2/download-url?role=sample");
  });

  it("isSampleInput: ô tệp đơn, sample=true, không stored", () => {
    expect(isSampleInput({ name: "a", type: "file", sample: true })).toBe(true);
    expect(isSampleInput({ name: "a", type: "file", sample: true, stored: true })).toBe(false);
    expect(isSampleInput({ name: "a", type: "file[]", sample: true })).toBe(false);
    expect(isSampleInput({ name: "a", type: "string", sample: true })).toBe(false);
    expect(isSampleInput({ name: "a", type: "file" })).toBe(false);
  });

  it("khoá cache tách khỏi mẫu cố định", () => {
    expect(sampleTemplatesQueryKey("wf_1")).not.toEqual(storedTemplatesQueryKey("wf_1"));
  });
});
