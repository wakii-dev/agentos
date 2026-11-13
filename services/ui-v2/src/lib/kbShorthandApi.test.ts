import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/http";
import {
  dictionaryRuleErrorOf, dictionarySourceLabel, normalizeTerms, setLiveTerms, setMatchesStatus,
} from "@/lib/kbShorthandApi";
import type { KbSynonymSet } from "@/lib/kbShorthandTypes";

const pendingSet: KbSynonymSet = {
  group_id: 770, shared: false, status: "active", terms: ["a", "b", "c"],
  members: [{ id: 770, term: "a", status: "active" }, { id: 771, term: "b", status: "active" },
    { id: 9, term: "c", status: "proposed" }],
  pending_terms: ["c"], row_version: 1, updated_at: "",
};

describe("kbShorthandApi — luật hiển thị tab Từ điển", () => {
  it("normalizeTerms bỏ trống + trùng không phân biệt hoa/thường", () => {
    expect(normalizeTerms([" Nghỉ đẻ", "", "nghỉ đẻ ", "sinh con"])).toEqual(["Nghỉ đẻ", "sinh con"]);
  });

  it("bộ đang dùng có đề xuất thêm: thuộc lọc Đề xuất, từ đề xuất không tính là đang dùng", () => {
    expect(setMatchesStatus(pendingSet, "proposed")).toBe(true);
    expect(setMatchesStatus(pendingSet, "active")).toBe(true);
    expect(setMatchesStatus(pendingSet, "rejected")).toBe(false);
    expect(setLiveTerms(pendingSet)).toEqual(["a", "b"]);
  });

  it("đọc SYNONYM_TERM_TAKEN kèm bộ đang giữ; lỗi không có body ⇒ fallback", () => {
    const err = new ApiError(409, "x", JSON.stringify({
      detail: { error: "SYNONYM_TERM_TAKEN", message_vi: "m", term: "a", group_id: 770 },
    }));
    expect(dictionaryRuleErrorOf(err, "f")).toEqual({ code: "SYNONYM_TERM_TAKEN", message: "m", term: "a", groupId: 770 });
    expect(dictionaryRuleErrorOf(new Error("x"), "f")).toEqual({
      code: null, message: "f", term: undefined, groupId: undefined,
    });
  });

  it("nguồn: seed / người thêm + văn bản gốc", () => {
    expect(dictionarySourceLabel({ source: "seed" })).toBe("Dùng chung (seed)");
    expect(dictionarySourceLabel({ source: "admin", created_by: "hr.lead", source_document_id: 12 }))
      .toBe("hr.lead · từ văn bản #12");
    expect(dictionarySourceLabel(undefined)).toBe("—");
  });
});
