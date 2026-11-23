import { afterEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { MemoryRouter, useLocation, useNavigationType } from "react-router-dom";
import { type ReactNode } from "react";
import { EMPTY_FILTERS } from "@/lib/approvalFilters";
import { useApprovalFilters } from "@/lib/useApprovalFilters";

afterEach(() => { vi.useRealTimers(); });

function setup(url = "/approvals") {
  const wrapper = ({ children }: { children: ReactNode }) => (
    <MemoryRouter initialEntries={[url]}>{children}</MemoryRouter>
  );
  return renderHook(
    () => ({ h: useApprovalFilters(), search: new URLSearchParams(useLocation().search), nav: useNavigationType() }),
    { wrapper },
  );
}

describe("useApprovalFilters — URL ↔ state", () => {
  it("defaults to the pending tab with no filters", () => {
    const { result } = setup();
    expect(result.current.h.tab).toBe("pending");
    expect(result.current.h.filters).toEqual(EMPTY_FILTERS);
    expect(result.current.h.applied).toEqual(EMPTY_FILTERS);
  });

  it("reads tab + filters from the URL (q applies at once on first render)", () => {
    const { result } = setup("/approvals?tab=approved&q=tads&priority=High,Low&project=tads&from=2026-11-01&by=a@fpt.com");
    const { tab, filters, applied } = result.current.h;
    expect(tab).toBe("approved");
    expect(filters).toEqual({
      q: "tads", priority: ["High", "Low"], project: ["TADS"], from: "2026-11-01", to: "", by: ["a@fpt.com"],
    });
    expect(applied).toEqual(filters);
  });

  it("ignores an unknown tab and malformed params instead of breaking", () => {
    const { result } = setup("/approvals?tab=bogus&from=zzz&to=2026-99-99&project=1x");
    expect(result.current.h.tab).toBe("pending");
    expect(result.current.h.filters).toEqual(EMPTY_FILTERS);
  });

  it("drops `by` from the URL on the pending tab", () => {
    const { result } = setup("/approvals?by=a@fpt.com");
    expect(result.current.h.filters.by).toEqual([]);
  });

  it("accepts ?tab=failed (tab Chạy lỗi) and setTab writes it to the URL", () => {
    const { result } = setup("/approvals?tab=failed");
    expect(result.current.h.tab).toBe("failed");
    const other = setup("/approvals");
    act(() => other.result.current.h.setTab("failed"));
    expect(other.result.current.search.get("tab")).toBe("failed");
    expect(other.result.current.h.tab).toBe("failed");
  });

  it("patch writes the URL with replace, merges groups and keeps foreign params + tab", () => {
    const { result } = setup("/approvals?tab=all&foo=1");
    act(() => result.current.h.patch({ priority: ["High"] }));
    act(() => result.current.h.patch({ project: ["TADS"], by: ["a@fpt.com"] }));
    expect(result.current.nav).toBe("REPLACE");
    expect(result.current.search.get("tab")).toBe("all");
    expect(result.current.search.get("foo")).toBe("1");
    expect(result.current.search.get("priority")).toBe("High");
    expect(result.current.search.get("project")).toBe("TADS");
    expect(result.current.search.get("by")).toBe("a@fpt.com");
    expect(result.current.h.filters.priority).toEqual(["High"]);

    act(() => result.current.h.patch({ priority: [] }));
    expect(result.current.search.has("priority")).toBe(false);
    expect(result.current.search.get("project")).toBe("TADS");
  });

  it("patch ignores an invalid value instead of writing it", () => {
    const { result } = setup("/approvals?tab=all");
    act(() => result.current.h.patch({ from: "not-a-date" }));
    expect(result.current.search.has("from")).toBe(false);
  });

  it("patch does not write `by` on the pending tab", () => {
    const { result } = setup("/approvals");
    act(() => result.current.h.patch({ by: ["a@fpt.com"] }));
    expect(result.current.search.has("by")).toBe(false);
  });

  it("setTab keeps shared filters, writes ?tab= and pushes history", () => {
    const { result } = setup("/approvals?priority=High&q=tads");
    act(() => result.current.h.setTab("approved"));
    expect(result.current.h.tab).toBe("approved");
    expect(result.current.search.get("tab")).toBe("approved");
    expect(result.current.search.get("priority")).toBe("High");
    expect(result.current.search.get("q")).toBe("tads");
    expect(result.current.nav).toBe("PUSH");
  });

  it("setTab to a tab without decider drops `by`; going back does not resurrect it", () => {
    const { result } = setup("/approvals?tab=rejected&by=a@fpt.com&project=TADS");
    expect(result.current.h.filters.by).toEqual(["a@fpt.com"]);
    act(() => result.current.h.setTab("pending"));
    expect(result.current.search.has("by")).toBe(false);
    expect(result.current.search.get("project")).toBe("TADS");
    act(() => result.current.h.setTab("all"));
    expect(result.current.h.filters.by).toEqual([]);
  });

  it("clear removes every filter (including q) and keeps the tab", () => {
    const { result } = setup("/approvals?tab=all&q=tads&priority=High&project=TADS&from=2026-11-01&to=2026-11-02&by=a");
    act(() => result.current.h.clear());
    expect(result.current.h.filters).toEqual(EMPTY_FILTERS);
    expect(result.current.search.toString()).toBe("tab=all");
    expect(result.current.nav).toBe("REPLACE");
  });
});

describe("useApprovalFilters — debounce of q", () => {
  it("filters.q follows each keystroke; applied.q settles 250ms after the last one", () => {
    vi.useFakeTimers();
    const { result } = setup();
    act(() => result.current.h.patch({ q: "t" }));
    expect(result.current.h.filters.q).toBe("t");
    expect(result.current.h.applied.q).toBe("");

    act(() => { vi.advanceTimersByTime(200); });
    act(() => result.current.h.patch({ q: "ta" }));
    act(() => { vi.advanceTimersByTime(249); });
    expect(result.current.h.applied.q).toBe(""); // timer was reset by the last keystroke

    act(() => { vi.advanceTimersByTime(1); });
    expect(result.current.h.applied.q).toBe("ta");
  });

  it("other groups apply immediately, without waiting for the debounce", () => {
    vi.useFakeTimers();
    const { result } = setup();
    act(() => result.current.h.patch({ q: "ta", priority: ["High"] }));
    expect(result.current.h.applied).toEqual({ ...EMPTY_FILTERS, priority: ["High"] });
  });

  it("clearing applies at once and a stale q does not come back while typing again", () => {
    vi.useFakeTimers();
    const { result } = setup("/approvals?q=old&priority=High");
    expect(result.current.h.applied.q).toBe("old");

    act(() => result.current.h.clear());
    expect(result.current.h.applied).toEqual(EMPTY_FILTERS);

    act(() => result.current.h.patch({ q: "n" }));
    act(() => { vi.advanceTimersByTime(100); });
    expect(result.current.h.applied.q).toBe(""); // not "old"
    act(() => { vi.advanceTimersByTime(150); });
    expect(result.current.h.applied.q).toBe("n");
  });

  it("applied keeps the same reference while nothing it depends on changes", () => {
    const { result, rerender } = setup("/approvals?priority=High");
    const before = result.current.h.applied;
    rerender();
    expect(result.current.h.applied).toBe(before);
  });
});

describe("useApprovalFilters — sort (spec approvals-filter-v2 R-5, R-6)", () => {
  it("link cũ không có sort vẫn mở được ⇒ newest", () => {
    const { result } = setup("/approvals?tab=approved&priority=High");
    expect(result.current.h.sort).toBe("newest");
  });

  it("đọc ?sort=oldest; giá trị lạ ⇒ newest", () => {
    expect(setup("/approvals?sort=oldest").result.current.h.sort).toBe("oldest");
    expect(setup("/approvals?sort=zzz").result.current.h.sort).toBe("newest");
  });

  it("setSort('oldest') ghi URL bằng replace; setSort('newest') xoá khỏi URL", () => {
    const { result } = setup("/approvals?tab=approved");
    act(() => result.current.h.setSort("oldest"));
    expect(result.current.search.get("sort")).toBe("oldest");
    expect(result.current.nav).toBe("REPLACE");
    expect(result.current.search.get("tab")).toBe("approved");
    act(() => result.current.h.setSort("newest"));
    expect(result.current.search.has("sort")).toBe(false);
  });

  it("patch / clear / setTab giữ sort", () => {
    const { result } = setup("/approvals?sort=oldest&priority=High");
    act(() => result.current.h.patch({ project: ["TADS"] }));
    expect(result.current.search.get("sort")).toBe("oldest");
    act(() => result.current.h.setTab("approved"));
    expect(result.current.search.get("sort")).toBe("oldest");
    act(() => result.current.h.clear());
    expect(result.current.search.get("sort")).toBe("oldest");
    expect(result.current.search.has("priority")).toBe(false);
    expect(result.current.h.sort).toBe("oldest");
  });
});
