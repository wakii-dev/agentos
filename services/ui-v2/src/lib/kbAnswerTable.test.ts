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
  it("#2813: một dãy có |---| thứ hai (dòng tổng, hay hai bảng dính nhau) ⇒ giữ nguyên chữ", () => {
    // Không phân biệt chắc chắn được "kẻ trước dòng tổng" với "bảng thứ hai dính liền":
    // đoán sai sẽ đặt giá trị dưới tên cột sai ⇒ không vẽ bảng.
    const totals = ["| Khoản | Số tiền |", "|---|---|", "| Tiền ăn | 3 triệu đồng |",
      "| Tiền xe | 2 triệu đồng |", "|---|---|", "| Tổng cộng | 5 triệu đồng |"].join("\n");
    expect(answerSegments(totals)).toEqual([{ kind: "text", text: totals }]);
    const glued = ["| Đối tượng | Mức |", "|---|---|", "| CBQL | 5 |", "| CBNV | 2 |",
      "| Hạng | Số ngày |", "|---|---|", "| Hạng 1 | 12 |"].join("\n");
    expect(answerSegments(glued)).toEqual([{ kind: "text", text: glued }]);
    // Dòng dữ liệu ngay trên |---| giữa dãy không bao giờ thành tiêu đề.
    expect(answerSegments("| A | 1 |\n| B | 2 |\n|---|---|\n| C | 3 |")).toEqual([
      { kind: "text", text: "| A | 1 |\n| B | 2 |\n|---|---|\n| C | 3 |" }]);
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

describe("answerSegments — danh sách nguyên văn (#2820)", () => {
  it("dãy '- ' / '• ' ⇒ một danh sách không đánh số, mục = chữ nguyên văn bỏ dấu đầu dòng", () => {
    expect(answerSegments("Hồ sơ gồm:\n- Đơn đề nghị\n- Bản sao CCCD\n\nNộp trong 30 ngày.")).toEqual([
      { kind: "text", text: "Hồ sơ gồm:" },
      { kind: "list", ordered: false, items: ["Đơn đề nghị", "Bản sao CCCD"] },
      { kind: "text", text: "Nộp trong 30 ngày." },
    ]);
    expect(answerSegments("• A - 1\n• B")).toEqual([{ kind: "list", ordered: false, items: ["A - 1", "B"] }]);
  });

  it("dãy '1. 2. 3.' chạy đúng 1..n ⇒ danh sách đánh số", () => {
    expect(answerSegments("1. Nộp đơn\n2. Chờ duyệt\n3. Nhận tiền")).toEqual([
      { kind: "list", ordered: true, items: ["Nộp đơn", "Chờ duyệt", "Nhận tiền"] }]);
  });

  it("không chắc chắn ⇒ giữ nguyên chữ: trộn dấu, số nhảy/không từ 1, một mục, mục rỗng, lồng", () => {
    for (const t of [
      "- A\n• B", "- A\n1. B", "1. A\n3. B", "2. A\n3. B", "1. A\n1. B",
      "- Chỉ một mục", "- A\n- ", "- A\n  - A1\n- B",
    ]) {
      expect(answerSegments(t), t).toEqual([{ kind: "text", text: t }]);
    }
  });

  it("danh sách cạnh bảng: mỗi khối tách riêng, bảng giữ hành vi cũ", () => {
    expect(answerSegments("- A\n- B\n| X | 1 |\n| Y | 2 |")).toEqual([
      { kind: "list", ordered: false, items: ["A", "B"] },
      { kind: "table", header: null, rows: [["X", "1"], ["Y", "2"]] },
    ]);
  });
  it("#2820: số có 0 đứng đầu (01., 02.) giữ nguyên chữ, không đánh số lại", () => {
    expect(answerSegments("01. Nộp đơn\n02. Nhận kết quả")).toEqual([
      { kind: "text", text: "01. Nộp đơn\n02. Nhận kết quả" }]);
  });
});
