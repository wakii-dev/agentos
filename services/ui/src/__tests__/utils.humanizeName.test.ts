import { describe, it, expect } from "vitest";
import { humanizeName } from "@/lib/utils";

// Display fallback for a run-form input with no i18n key + no description (BUG #2:
// a recording's runtime param like from_Date). Must never surface a raw id; the
// slug fix is a separate lane — this is presentation-only.
describe("humanizeName", () => {
  it("title-cases an underscore id", () => {
    expect(humanizeName("from_Date")).toBe("From Date");
    expect(humanizeName("branch_code")).toBe("Branch Code");
  });

  it("splits camelCase boundaries", () => {
    expect(humanizeName("fromDate")).toBe("From Date");
    expect(humanizeName("toDateRange")).toBe("To Date Range");
  });

  it("handles hyphen/dot/space separators", () => {
    expect(humanizeName("report-date")).toBe("Report Date");
    expect(humanizeName("a.b.c")).toBe("A B C");
    expect(humanizeName("two words")).toBe("Two Words");
  });

  it("returns empty for empty input", () => {
    expect(humanizeName("")).toBe("");
  });
});
