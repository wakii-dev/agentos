import { describe, expect, it } from "vitest";
import { EMPTY_FILTER, filterError, toApiFilters } from "@/components/kb/QualityFilters";
import { formatRatio, metricLabel } from "@/lib/kbQualityLabels";

describe("QualityFilters — chuyển nháp thành tham số API", () => {
  it("ngày kết thúc là ngày GỒM ⇒ until = 00:00 ngày hôm sau", () => {
    const f = toApiFilters({ ...EMPTY_FILTER, from: "2026-10-01", to: "2026-10-31" });
    expect(f.since).toBe("2026-10-01T00:00:00Z");
    expect(f.until).toBe("2026-11-01T00:00:00.000Z");
  });

  it("ô trống ⇒ không gửi tham số", () => {
    expect(toApiFilters({ ...EMPTY_FILTER, model_version: "  " })).toEqual({
      since: undefined, until: undefined, model_version: undefined, prompt_version: undefined,
      source_kind: undefined, department: undefined,
    });
  });

  it("từ ngày sau đến ngày ⇒ lỗi", () => {
    expect(filterError({ ...EMPTY_FILTER, from: "2026-10-10", to: "2026-10-01" })).toMatch(/trước hoặc bằng/);
    expect(filterError({ ...EMPTY_FILTER, from: "2026-10-01", to: "2026-10-01" })).toBe("");
  });
});

describe("kbQualityLabels", () => {
  it("formatRatio: null ⇒ '—', không bao giờ '0 %'", () => {
    expect(formatRatio({ value: null })).toBe("—");
    expect(formatRatio({ value: 0 })).toBe("0 %");
    expect(formatRatio({ value: 0.125 })).toBe("12,5 %");
  });
  it("metricLabel có tên tiếng Việt + REASON_SHARE", () => {
    expect(metricLabel("M9")).toBe("M9 — Tỷ lệ bổ sung thủ công");
    expect(metricLabel("REASON_SHARE")).toMatch(/Lý do tập trung/);
  });
});
