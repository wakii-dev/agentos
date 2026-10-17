/**
 * `schemaKeyDelta` — so khoá cấp 1 của hai JSON Schema. Thuần, không DOM.
 * (Phần hiển thị của panel được phủ trong `pages/SkillTypeProposals.test.tsx`.)
 */
import { describe, expect, it } from "vitest";
import { schemaKeyDelta } from "@/components/workforce/ProposalDetailPanel";

const schema = (props: Record<string, unknown>) => ({ type: "object", properties: props });

describe("schemaKeyDelta", () => {
  it("tách được thêm / bỏ / đổi", () => {
    const delta = schemaKeyDelta(
      schema({ keep: { type: "string" }, drop: { type: "number" }, edit: { type: "string" } }),
      schema({ keep: { type: "string" }, edit: { type: "number" }, add: { type: "boolean" } }),
    );
    expect(delta).toEqual({ added: ["add"], removed: ["drop"], changed: ["edit"] });
  });

  it("thứ tự khoá khác nhau KHÔNG bị coi là thay đổi", () => {
    const delta = schemaKeyDelta(
      schema({ a: { type: "string" }, b: { type: "number" } }),
      schema({ b: { type: "number" }, a: { type: "string" } }),
    );
    expect(delta).toEqual({ added: [], removed: [], changed: [] });
  });

  it("mã mới (không có khuôn cũ) thì mọi khoá là thêm", () => {
    expect(schemaKeyDelta({}, schema({ period: { type: "string" } })))
      .toEqual({ added: ["period"], removed: [], changed: [] });
  });

  it("thiếu 'properties' thì coi như rỗng, không ném lỗi", () => {
    expect(schemaKeyDelta({ type: "object" }, { type: "object" }))
      .toEqual({ added: [], removed: [], changed: [] });
  });
});
