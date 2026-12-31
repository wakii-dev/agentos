import { describe, expect, it } from "vitest";
import { diffLineRatio, parseUnifiedDiff } from "./gitDiff";

describe("gitDiff", () => {
  it("parses multi-file unified diff with accurate line numbers and split pairing", () => {
    const patch = [
      "diff --git a/src/a.ts b/src/a.ts",
      "index 1111111..2222222 100644",
      "--- a/src/a.ts",
      "+++ b/src/a.ts",
      "@@ -10,3 +10,4 @@ export function run()",
      " const x = 1;",
      "-const y = 2;",
      "+const y = 3;",
      "+const z = 4;",
      " return x + y;",
      "diff --git a/src/old.ts b/src/new.ts",
      "similarity index 100%",
      "rename from src/old.ts",
      "rename to src/new.ts",
      "diff --git a/assets/logo.png b/assets/logo.png",
      "Binary files a/assets/logo.png and b/assets/logo.png differ",
    ].join("\n");

    const blocks = parseUnifiedDiff(patch);
    expect(blocks).toHaveLength(3);

    const a = blocks[0];
    expect(a.path).toBe("src/a.ts");
    expect(a.insertions).toBe(2);
    expect(a.deletions).toBe(1);
    expect(a.lines[0].kind).toBe("hunk");
    expect(a.lines[1]).toMatchObject({ kind: "context", oldLineNo: 10, newLineNo: 10, text: "const x = 1;" });
    expect(a.lines[2]).toMatchObject({ kind: "del", oldLineNo: 11, newLineNo: null, text: "const y = 2;" });
    expect(a.lines[3]).toMatchObject({ kind: "add", oldLineNo: null, newLineNo: 11, text: "const y = 3;" });
    expect(a.lines[4]).toMatchObject({ kind: "add", oldLineNo: null, newLineNo: 12, text: "const z = 4;" });
    expect(a.lines[5]).toMatchObject({ kind: "context", oldLineNo: 12, newLineNo: 13 });

    // Split rows pair deletion (11) with first add (11), then empty left with second add (12)
    expect(a.splitRows[2].left?.lineNo).toBe(11);
    expect(a.splitRows[2].right?.lineNo).toBe(11);
    expect(a.splitRows[3].left?.kind).toBe("empty");
    expect(a.splitRows[3].right?.lineNo).toBe(12);

    expect(blocks[1].path).toBe("src/new.ts");
    expect(blocks[1].oldPath).toBe("src/old.ts");

    expect(blocks[2].path).toBe("assets/logo.png");
    expect(blocks[2].isBinary).toBe(true);
  });

  it("handles empty patch and computes insertion/deletion ratio safely", () => {
    expect(parseUnifiedDiff("")).toEqual([]);
    expect(diffLineRatio(0, 0)).toEqual({ addPct: 0, delPct: 0 });
    expect(diffLineRatio(3, 1)).toEqual({ addPct: 75, delPct: 25 });
  });
});
