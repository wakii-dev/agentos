import { describe, expect, it } from "vitest";
import { answerSegments } from "@/lib/kbAnswerTable";

const HR = [
  "| Đối tượng | Mức hỗ trợ |", "|---|---|",
  "| Phó phòng/ASM trở lên | 10 triệu đồng |", "| CBQL | 5 triệu đồng |",
].join("\n");

describe("answerSegments — bảng nguyên văn trong đáp án (#2789)", () => {
  it("tiêu đề + |---| + các dòng ⇒ một bảng, ô nguyên văn, dòng |---| không thành hàng", () => {
    expect(answerSegments(HR)).toEqual([{
      kind: "table", header: ["Đối tượng", "Mức hỗ trợ"],
      rows: [["Phó phòng/ASM trở lên", "10 triệu đồng"], ["CBQL", "5 triệu đồng"]],
    }]);
  });

  it("chữ trước/sau bảng giữ nguyên; ô rỗng giữ vị trí; không |---| ⇒ không tiêu đề", () => {
    const segs = answerSegments("Mức như sau:\n| A | 1 | |\n| B | 2 | x |\nHồ sơ nộp trong 30 ngày.");
    expect(segs).toEqual([
      { kind: "text", text: "Mức như sau:" },
      { kind: "table", header: null, rows: [["A", "1", ""], ["B", "2", "x"]] },
      { kind: "text", text: "Hồ sơ nộp trong 30 ngày." },
    ]);
  });

  it("một dòng | lẻ hoặc dòng đang stream dở ⇒ giữ nguyên chữ", () => {
    expect(answerSegments("| CBQL | 5 triệu đồng |")).toEqual(
      [{ kind: "text", text: "| CBQL | 5 triệu đồng |" }]);
    expect(answerSegments("| A | 1 |\n| B | 2")).toEqual([{ kind: "text", text: "| A | 1 |\n| B | 2" }]);
  });
});

describe("answerSegments — chỉ vẽ bảng khi chắc chắn (#2789 vòng 3)", () => {
  it("hai bảng liền nhau: mỗi |---| mở một bảng mới với dòng trên làm tiêu đề", () => {
    const text = ["| Đối tượng | Mức |", "|---|---|", "| CBQL | 5 |", "| CBNV | 2 |",
      "| Hạng | Số ngày |", "|---|---|", "| Hạng 1 | 12 |", "| Hạng 2 | 14 |"].join("\n");
    expect(answerSegments(text)).toEqual([
      { kind: "table", header: ["Đối tượng", "Mức"], rows: [["CBQL", "5"], ["CBNV", "2"]] },
      { kind: "table", header: ["Hạng", "Số ngày"], rows: [["Hạng 1", "12"], ["Hạng 2", "14"]] },
    ]);
  });

  it("có \\| hoặc số ô lệch ⇒ giữ nguyên chữ, không vẽ bảng", () => {
    const escaped = "| Đối tượng | Mức |\n|---|---|\n| CBQL \\| HCM | 5 |\n| CBNV | 2 |";
    expect(answerSegments(escaped)).toEqual([{ kind: "text", text: escaped }]);
    const ragged = "| Đối tượng | Mức |\n|---|---|\n| CBQL | 5 | x |\n| CBNV | 2 |";
    expect(answerSegments(ragged)).toEqual([{ kind: "text", text: ragged }]);
  });

  it("dòng trống sát bảng được bỏ", () => {
    const segs = answerSegments("Mức:\n\n| A | 1 |\n| B | 2 |\n\nHết.");
    expect(segs).toEqual([
      { kind: "text", text: "Mức:" },
      { kind: "table", header: null, rows: [["A", "1"], ["B", "2"]] },
      { kind: "text", text: "Hết." },
    ]);
  });
});
