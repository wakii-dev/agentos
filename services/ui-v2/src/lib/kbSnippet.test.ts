import { describe, expect, it } from "vitest";
import { snippetLines } from "@/lib/kbSnippet";

describe("snippetLines — bảng markdown trong đoạn trích (#1705)", () => {
  it("bảng dồn một dòng ⇒ tiền tố + mỗi hàng một dòng, không còn | và ---", () => {
    const raw = "…mức hỗ trợ: |Khoảng cách|Định mức| |---|---| |Trên 200km/chiều|400.000 đồng/lần| |Từ 101 – 200km/chiều|300.000 đồng/lần|";
    expect(snippetLines(raw)).toEqual([
      "…mức hỗ trợ:",
      "Khoảng cách · Định mức",
      "Trên 200km/chiều · 400.000 đồng/lần",
      "Từ 101 – 200km/chiều · 300.000 đồng/lần",
    ]);
    expect(snippetLines(raw).join("")).not.toMatch(/\||---/);
  });

  it("bảng xuống dòng thật, có căn lề `:---:` và đoạn chữ phía sau", () => {
    const raw = "Biểu phí:\n|Loại|Phí|\n|:---:|---:|\n|A|10|\n|B|20|\nGhi chú: áp dụng từ 2023.";
    expect(snippetLines(raw)).toEqual(["Biểu phí:", "Loại · Phí", "A · 10", "B · 20", "Ghi chú: áp dụng từ 2023."]);
  });

  it("ô rỗng giữa hàng giữ các ô còn lại, không lẫn sang hàng sau", () => {
    expect(snippetLines("|A|B|C| |---|---|---| |1| |3| |4|5|6|")).toEqual(["A · B · C", "1 · 3", "4 · 5 · 6"]);
  });

  it("đoạn trích bắt đầu giữa hàng tiêu đề ⇒ không lệch pha, không mất ô nào", () => {
    expect(snippetLines("…ách|Định mức| |---|---| |A|B| |C|D|")).toEqual(["…ách", "Định mức", "A · B", "C · D"]);
  });

  it("đuôi bị cắt giữa hàng cuối ⇒ ô đuôi ghép vào hàng đó, không thành dòng riêng", () => {
    expect(snippetLines("|A|B| |---|---| |1|2| |3|4")).toEqual(["A · B", "1 · 2", "3 · 4"]);
  });

  it("văn bản thường (kể cả có dấu |) giữ nguyên một dòng; rỗng ⇒ []", () => {
    expect(snippetLines("Phụ cấp 1.500.000 đồng mỗi tháng.")).toEqual(["Phụ cấp 1.500.000 đồng mỗi tháng."]);
    expect(snippetLines("chọn a | b hoặc c")).toEqual(["chọn a | b hoặc c"]);
    expect(snippetLines("")).toEqual([]);
    expect(snippetLines(null)).toEqual([]);
    expect(snippetLines(undefined)).toEqual([]);
  });

  it("cấu trúc bảng hỏng không ném và không in | hay ---", () => {
    for (const raw of ["|---|", "||||", "|---|---|", "x |---| y"]) {
      expect(() => snippetLines(raw)).not.toThrow();
      expect(snippetLines(raw).join(" ")).not.toMatch(/---/);
    }
  });
});
