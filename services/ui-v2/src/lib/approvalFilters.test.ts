import { describe, expect, it } from "vitest";
import {
  EMPTY_FILTERS,
  Q_MAX_LENGTH,
  UNSET_TOKEN,
  activeFilterCount,
  dateRangeInvalid,
  filtersFromParams,
  filtersToParams,
  filtersToQuery,
  isFilterActive,
  displayDate,
  sortFromParams,
  sortToParams,
  tabHasDecider,
  type ApprovalFilters,
} from "@/lib/approvalFilters";

const withFilters = (patch: Partial<ApprovalFilters>): ApprovalFilters => ({ ...EMPTY_FILTERS, ...patch });
const ms = (iso: string | string[] | undefined): number => new Date(iso as string).getTime();

describe("tabHasDecider", () => {
  it("is false only for the pending tab", () => {
    expect(tabHasDecider("pending")).toBe(false);
    expect(tabHasDecider("approved")).toBe(true);
    expect(tabHasDecider("rejected")).toBe(true);
    expect(tabHasDecider("all")).toBe(true);
  });
});

describe("activeFilterCount / isFilterActive / dateRangeInvalid", () => {
  it("counts groups (date range = 1, q not counted)", () => {
    expect(activeFilterCount(EMPTY_FILTERS)).toBe(0);
    expect(activeFilterCount(withFilters({ q: "tads" }))).toBe(0);
    expect(activeFilterCount(withFilters({ priority: ["High", "Low"], project: ["TADS"] }))).toBe(2);
    expect(activeFilterCount(withFilters({ from: "2026-11-01" }))).toBe(1);
    expect(activeFilterCount(withFilters({ from: "2026-11-01", to: "2026-11-05", by: ["a@b.vn"] }))).toBe(2);
  });

  it("isFilterActive includes q but ignores blank q", () => {
    expect(isFilterActive(EMPTY_FILTERS)).toBe(false);
    expect(isFilterActive(withFilters({ q: "   " }))).toBe(false);
    expect(isFilterActive(withFilters({ q: "tads-1" }))).toBe(true);
    expect(isFilterActive(withFilters({ by: ["x"] }))).toBe(true);
  });

  it("dateRangeInvalid only when both ends are set and from > to", () => {
    expect(dateRangeInvalid(withFilters({ from: "2026-11-05", to: "2026-11-01" }))).toBe(true);
    expect(dateRangeInvalid(withFilters({ from: "2026-11-01", to: "2026-11-01" }))).toBe(false);
    expect(dateRangeInvalid(withFilters({ from: "2026-11-05" }))).toBe(false);
    expect(dateRangeInvalid(withFilters({ to: "2026-11-01" }))).toBe(false);
    expect(dateRangeInvalid(EMPTY_FILTERS)).toBe(false);
  });
});

describe("filtersToQuery", () => {
  it("omits every empty group", () => {
    const q = filtersToQuery(EMPTY_FILTERS);
    expect(Object.values(q).every((v) => v === undefined)).toBe(true);
    expect(Object.values(filtersToQuery(withFilters({ q: "   " }))).every((v) => v === undefined)).toBe(true);
  });

  it("maps to the API parameter names, trims q and keeps the unset token", () => {
    const q = filtersToQuery(withFilters({
      q: "  tads-12 ",
      priority: ["High", UNSET_TOKEN],
      project: ["TADS"],
      by: ["a@fpt.com"],
    }));
    expect(q.ticket).toBe("tads-12");
    expect(q.priority).toEqual(["High", UNSET_TOKEN]);
    expect(q.project).toEqual(["TADS"]);
    expect(q.decided_by).toEqual(["a@fpt.com"]);
    expect(q.created_from).toBeUndefined();
    expect(q.created_to).toBeUndefined();
  });

  it("created_from = local 00:00:00.000, created_to = local 23:59:59.999, both with a UTC offset", () => {
    const q = filtersToQuery(withFilters({ from: "2026-11-01", to: "2026-11-30" }));
    expect(q.created_from).toMatch(/^2026-11-01T00:00:00\.000[+-]\d{2}:\d{2}$/);
    expect(q.created_to).toMatch(/^2026-11-30T23:59:59\.999[+-]\d{2}:\d{2}$/);
    // Cùng một instant với biên ngày địa phương, bất kể múi giờ máy chạy test.
    expect(ms(q.created_from)).toBe(new Date(2026, 10, 1, 0, 0, 0, 0).getTime());
    expect(ms(q.created_to)).toBe(new Date(2026, 10, 30, 23, 59, 59, 999).getTime());
  });

  it("the end day is inclusive up to 23:59:59.999 and the next local midnight is outside", () => {
    const q = filtersToQuery(withFilters({ to: "2026-11-30" }));
    expect(ms(q.created_to) + 1).toBe(new Date(2026, 11, 1, 0, 0, 0, 0).getTime());
  });

  it("is one-sided when only one end is chosen", () => {
    const fromOnly = filtersToQuery(withFilters({ from: "2026-11-01" }));
    expect(fromOnly.created_from).toBeDefined();
    expect(fromOnly.created_to).toBeUndefined();
    const toOnly = filtersToQuery(withFilters({ to: "2026-11-01" }));
    expect(toOnly.created_from).toBeUndefined();
    expect(toOnly.created_to).toBeDefined();
  });

  it("still sends from > to (server answers 422; the page blocks it earlier)", () => {
    const q = filtersToQuery(withFilters({ from: "2026-11-05", to: "2026-11-01" }));
    expect(ms(q.created_from)).toBeGreaterThan(ms(q.created_to));
  });

  it("never sends a malformed or non-existent calendar date", () => {
    for (const bad of ["abc", "2026-13-01", "2026-02-30", "2026-1-1", "26-11-01"]) {
      const q = filtersToQuery(withFilters({ from: bad, to: bad }));
      expect(q.created_from).toBeUndefined();
      expect(q.created_to).toBeUndefined();
    }
  });

  it("produces the repeated-param shape the server expects", () => {
    const q = filtersToQuery(withFilters({ priority: ["High", "Low"] }));
    const sp = new URLSearchParams();
    for (const [k, v] of Object.entries(q)) {
      if (Array.isArray(v)) v.forEach((x) => sp.append(k, x));
      else if (v !== undefined) sp.set(k, v);
    }
    expect(sp.getAll("priority")).toEqual(["High", "Low"]);
  });
});

describe("filtersFromParams", () => {
  it("reads every group (comma-joined) on a tab that has a decider", () => {
    const p = new URLSearchParams("q=tads&priority=High,Low&project=tads,FADS&from=2026-11-01&to=2026-11-05&by=a@fpt.com,b@fpt.com");
    expect(filtersFromParams(p, "all")).toEqual({
      q: "tads",
      priority: ["High", "Low"],
      project: ["TADS", "FADS"],
      from: "2026-11-01",
      to: "2026-11-05",
      by: ["a@fpt.com", "b@fpt.com"],
    });
  });

  it("drops `by` when the tab has no decider", () => {
    const p = new URLSearchParams("by=a@fpt.com&priority=High");
    expect(filtersFromParams(p, "pending").by).toEqual([]);
    expect(filtersFromParams(p, "pending").priority).toEqual(["High"]);
    expect(filtersFromParams(p, "approved").by).toEqual(["a@fpt.com"]);
  });

  it("accepts the unset token, repeated params, blanks and duplicates", () => {
    const p = new URLSearchParams("priority=High&priority=__none__&priority=High,,%20&project=__none__,tads");
    const f = filtersFromParams(p, "all");
    expect(f.priority).toEqual(["High", UNSET_TOKEN]);
    expect(f.project).toEqual([UNSET_TOKEN, "TADS"]);
  });

  it("silently drops malformed values", () => {
    const p = new URLSearchParams(`from=2026-13-01&to=not-a-date&project=1abc,TA DS,ok_1&q=${"x".repeat(Q_MAX_LENGTH + 1)}`);
    const f = filtersFromParams(p, "all");
    expect(f.from).toBe("");
    expect(f.to).toBe("");
    expect(f.project).toEqual(["OK_1"]);
    expect(f.q).toBe("");
  });

  it("keeps a q of exactly the max length and returns EMPTY shape for no params", () => {
    expect(filtersFromParams(new URLSearchParams(`q=${"x".repeat(Q_MAX_LENGTH)}`), "all").q).toHaveLength(Q_MAX_LENGTH);
    expect(filtersFromParams(new URLSearchParams(), "all")).toEqual(EMPTY_FILTERS);
  });
});

describe("filtersToParams", () => {
  it("omits empty groups and invalid dates", () => {
    expect(filtersToParams(EMPTY_FILTERS, "all").toString()).toBe("");
    expect(filtersToParams(withFilters({ from: "bad" }), "all").has("from")).toBe(false);
  });

  it("drops `by` for a tab without decider", () => {
    const f = withFilters({ by: ["a@fpt.com"], priority: ["High"] });
    expect(filtersToParams(f, "pending").has("by")).toBe(false);
    expect(filtersToParams(f, "rejected").get("by")).toBe("a@fpt.com");
  });

  it("round-trips through filtersFromParams", () => {
    const f = withFilters({
      q: "tads 12",
      priority: ["High", UNSET_TOKEN],
      project: ["TADS", UNSET_TOKEN],
      from: "2026-11-01",
      to: "2026-11-30",
      by: ["a@fpt.com"],
    });
    const back = filtersFromParams(new URLSearchParams(filtersToParams(f, "approved").toString()), "approved");
    expect(back).toEqual(f);
  });
});

describe("sort (spec approvals-filter-v2 R-5)", () => {
  it("sortFromParams: oldest ⇒ oldest; vắng hoặc giá trị lạ ⇒ newest", () => {
    expect(sortFromParams(new URLSearchParams("sort=oldest"))).toBe("oldest");
    expect(sortFromParams(new URLSearchParams(""))).toBe("newest");
    expect(sortFromParams(new URLSearchParams("sort=sideways"))).toBe("newest");
    expect(sortFromParams(new URLSearchParams("sort=OLDEST"))).toBe("newest");
  });

  it("sortToParams: mặc định (newest) bị bỏ khỏi URL, oldest được ghi", () => {
    expect(sortToParams("newest")).toBeNull();
    expect(sortToParams("oldest")).toBe("oldest");
  });
});

describe("displayDate", () => {
  it("yyyy-mm-dd ⇒ dd/mm/yyyy; chuỗi khác giữ nguyên", () => {
    expect(displayDate("2026-11-17")).toBe("17/11/2026");
    expect(displayDate("zzz")).toBe("zzz");
  });
});
