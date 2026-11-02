import { describe, expect, it } from "vitest";
import { snippetLines } from "@/lib/kbSnippet";

/** Nội dung ô theo thứ tự (bỏ `|`, ô gạch, ô rỗng, dấu "–" của ô rỗng, dấu cắt `…` đứng riêng) — đo "không mất/ghép ô" bất kể cách trình bày. */
function contentCells(chunks: string[]): string[] {
  return chunks.flatMap((c) => c.split(/\||\s·\s/)).map((c) => c.trim()).filter((c) => c && c !== "–" && c !== "…" && !/^:?-{3,}:?$/.test(c));
}

describe("snippetLines — bảng đầy đủ (#1705)", () => {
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

  it("ô rỗng giữa hàng giữ đúng cột (hiện –), không dồn ô sau lên cột trước", () => {
    expect(snippetLines("|A|B|C| |---|---|---| |1| |3| |4|5|6|")).toEqual(["A · B · C", "1 · – · 3", "4 · 5 · 6"]);
  });

  it("bảng viết có khoảng trắng quanh ô (`| A | B |`) cũng dựng được", () => {
    expect(snippetLines("| Loại | Phí | | --- | --- | | A | 10 |")).toEqual(["Loại · Phí", "A · 10"]);
  });

  it("chữ '…' đứng một mình trước bảng đầy đủ thì bỏ; '…' sau bảng giữ (còn hàng bị cắt)", () => {
    expect(snippetLines("…|A|B| |---|---| |1|2| …")).toEqual(["A · B", "1 · 2", "…"]);
  });
});

describe("snippetLines — đoạn trích bị cắt không đáng tin ⇒ NGUYÊN VĂN, không bỏ/ghép ô", () => {
  // Ba chuỗi Tech Lead tái hiện (!227 note_928150) + các cửa sổ cắt ở đầu/giữa hàng tiêu đề, giữa hàng `---`,
  // bắt đầu ở hàng dữ liệu. Mỗi chuỗi: trả đúng [nguyên văn] (người đọc thấy đủ mọi giá trị), không mất ô nào.
  const CUT_HEAD = [
    "…---|---| |Trên 200km|400.000 đồng| |Dưới|200.000|",
    "…-|---|---| |A|B|C|",
    "…--|---| |A|B|",
    "…ách|Định mức| |---|---| |A|B| |C|D|",
    "…|Định mức| |---|---| |A|B|",
    "…|---|---| |A|B| |C|D|",
    "…|Trên 200km|400.000 đồng| |Dưới|200.000|",
    "…ức| |---|---| |A|B|",
    "…Khoảng cách|Định mức| |---|-…", // cắt cả hai đầu: hàng `---` bị đếm thiếu cột nhưng tiêu đề lại "vừa" khớp
  ];

  it.each(CUT_HEAD)("cắt đầu: %s", (raw) => {
    expect(snippetLines(raw)).toEqual([raw]);
  });

  it("cắt đầu: người đọc vẫn thấy 400.000 đồng (ca gây sai số tiền)", () => {
    expect(snippetLines(CUT_HEAD[0]).join(" ")).toContain("400.000 đồng");
  });

  it("hàng `---` đủ nhưng tiêu đề thiếu ô, hoặc có chữ lạ chen vào ô đệm ⇒ nguyên văn", () => {
    for (const raw of ["|A| |---|---| |1|2|", "|A|B| |---|---| xen kẽ |1|2|", "|A|B| |---|--| |1|2|"]) {
      expect(snippetLines(raw)).toEqual([raw]);
    }
  });

  it("nhiều bảng trong một đoạn ⇒ không dựng (ô đệm có chữ xen), không mất ô", () => {
    const raw = "|A|B| |---|---| |1|2| Mục sau: |C|D| |---|---| |3|4|";
    expect(snippetLines(raw)).toEqual([raw]);
  });

  it("văn bản thường (kể cả có dấu |) giữ nguyên một dòng; rỗng ⇒ []", () => {
    expect(snippetLines("Phụ cấp 1.500.000 đồng mỗi tháng.")).toEqual(["Phụ cấp 1.500.000 đồng mỗi tháng."]);
    expect(snippetLines("chọn a | b hoặc c")).toEqual(["chọn a | b hoặc c"]);
    expect(snippetLines("")).toEqual([]);
    expect(snippetLines(null)).toEqual([]);
    expect(snippetLines(undefined)).toEqual([]);
  });

  it("cấu trúc hỏng không ném, không mất chữ", () => {
    for (const raw of ["|---|", "||||", "|---|---|", "x |---| y"]) {
      expect(() => snippetLines(raw)).not.toThrow();
      expect(snippetLines(raw)).toEqual([raw]);
    }
  });
});

describe("snippetLines — đuôi bị cắt", () => {
  it("cắt giữa hàng cuối ⇒ ô đuôi ghép vào hàng đó, không thành dòng riêng", () => {
    expect(snippetLines("|A|B| |---|---| |1|2| |3|4")).toEqual(["A · B", "1 · 2", "3 · 4"]);
    expect(snippetLines("|A|B| |---|---| |1|2| |3|4…")).toEqual(["A · B", "1 · 2", "3 · 4…"]);
  });

  it("cắt ngay đầu hàng mới ⇒ chữ đuôi là dòng riêng; ngay sau `|` đóng ô ⇒ hàng ngắn, không đoán ô thiếu", () => {
    expect(snippetLines("|A|B| |---|---| |1|2| |Dưới 1…")).toEqual(["A · B", "1 · 2", "Dưới 1…"]);
    expect(snippetLines("|A|B| |---|---| |1|2| |3|")).toEqual(["A · B", "1 · 2", "3"]);
  });

  it("chữ sau bảng đầy đủ là dòng riêng", () => {
    expect(snippetLines("|A|B| |---|---| |1|2| Ghi chú: hết.")).toEqual(["A · B", "1 · 2", "Ghi chú: hết."]);
  });
});

describe("snippetLines — bất biến trên MỌI cửa sổ cắt (đầu/giữa/cuối hàng, giữa hàng `---`, nhiều bảng, tiếng Việt)", () => {
  const FIXTURES: Record<string, string> = {
    "một dòng, tiếng Việt":
      "Mức hỗ trợ đi lại: |Khoảng cách|Định mức| |---|---| |Trên 200km/chiều|400.000 đồng/lần| |Từ 101 – 200km/chiều|300.000 đồng/lần| |Dưới 100km|200.000 đồng/lần| Ghi chú: áp dụng từ 2023.",
    "ô rỗng, 3 cột": "Bảng: |Mã|Tên|Phí| |---|---|---| |01| |150.000| |02|Phụ cấp|| |03|Khác|20.000| Hết.",
    "viết có khoảng trắng": "Phí: | Loại | Mức | | :--- | ---: | | Nhà ở | 1.500.000 | | Xăng xe | 400.000 |",
    "nhiều bảng": "|A|B| |---|---| |1|2| |3|4| Mục sau: |Mã|Phí| |---|---| |X|100.000| |Y|200.000|",
    "xuống dòng thật": "Biểu phí:\n|Loại|Phí|\n|:---:|---:|\n|A|10|\n|B|20|\nGhi chú: áp dụng từ 2023.",
  };

  /**
   * Dòng "lý tưởng" của đoạn đầy đủ (đã kiểm bằng kỳ vọng cứng ở nhóm trên), làm chuẩn đối chiếu căn cột. Đoạn có
   * nhiều bảng thì chuẩn là dòng của TỪNG bảng (nguyên đoạn không dựng được nên không có chuẩn chung).
   */
  const oracle = (full: string) =>
    [full, ...full.split(" Mục sau: ")].flatMap((part) => snippetLines(part)).map((l) => l.replace(/…/g, "").trim());

  it.each(Object.entries(FIXTURES))("%s: không mất/ghép ô và mọi dòng dựng ra khớp một dòng gốc", (_name, full) => {
    const ideal = oracle(full);
    let tableMode = 0;
    for (let s = 0; s < full.length; s += 1) {
      for (let e = s + 1; e <= full.length; e += 1) {
        const raw = `${s > 0 ? "…" : ""}${full.slice(s, e)}${e < full.length ? "…" : ""}`;
        const out = snippetLines(raw);
        const where = `[${s},${e}) ${JSON.stringify(raw)} ⇒ ${JSON.stringify(out)}`;

        // (1) không mất, không thêm, không đổi thứ tự nội dung ô — bất kể dựng bảng hay nguyên văn.
        expect(contentCells(out), where).toEqual(contentCells([raw.trim()]));
        if (out.length === 1 && out[0] === raw.trim()) continue; // nguyên văn: (2) không áp dụng
        tableMode += 1;
        // (2) đã dựng bảng thì không còn ký hiệu bảng và mỗi dòng phải là một đoạn của một dòng gốc (đúng cột).
        expect(out.join(" "), where).not.toMatch(/\||(^|\s):?-{3,}:?(\s|$)/);
        for (const line of out) {
          const bare = line.replace(/…/g, "").trim();
          expect(ideal.some((o) => o.includes(bare)), `${where} — dòng "${line}" không thuộc dòng gốc nào`).toBe(true);
        }
      }
    }
    expect(tableMode).toBeGreaterThan(0); // cửa sổ đủ bằng chứng (kể cả bị cắt đuôi) vẫn dựng được
  });
});
