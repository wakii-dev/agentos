import { describe, expect, it } from "vitest";
import { headerNamesProblem, parseHeaderNames } from "./credentialHeaders";

const RULES = { pattern: "^[A-Za-z0-9][A-Za-z0-9-]{0,63}$", reserved: ["authorization", "x-agentos-acting-as"], max: 2 };

describe("credential header names (mcp-enabler R-6)", () => {
  it("tách theo dấu phẩy, bỏ trùng không phân biệt hoa thường", () => {
    expect(parseHeaderNames(" X-A, x-a , X-B,,")).toEqual(["X-A", "X-B"]);
    expect(parseHeaderNames("X Bad")).toEqual(["X Bad"]);
  });
  it("áp đúng luật server công bố", () => {
    expect(headerNamesProblem([], RULES)).toMatch(/ít nhất một/);
    expect(headerNamesProblem(["AUTHORIZATION"], RULES)).toMatch(/header hệ thống/);
    expect(headerNamesProblem(["X-AgentOS-Acting-As"], RULES)).toMatch(/header hệ thống/);
    expect(headerNamesProblem(["-x"], RULES)).toMatch(/không hợp lệ/);
    expect(headerNamesProblem(["A", "B", "C"], RULES)).toMatch(/Tối đa 2/);
    expect(headerNamesProblem(["X-Jira-Token"], RULES)).toBeNull();
  });
});
