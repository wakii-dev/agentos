import { describe, expect, it } from "vitest";
import { parseDescriptionBlocks, type DescriptionBlock } from "@/lib/jiraWikiTable";

const img = (name: string) => `[IMG ${name}]`;
const parse = (s: string) => parseDescriptionBlocks(s, img);
const texts = (bs: DescriptionBlock[]) => bs.map((b) => (b.kind === "text" ? b.text : "<table>"));
const cells = (b: DescriptionBlock) => (b.kind === "table" ? b.rows.map((r) => r.map((c) => c.text)) : []);

/** Dạng mẫu nhập AMS của ticket thật TADS-67517 (số đơn là số giả). */
const AMS_FORM = [
  "|_+Nền tảng/thiết bị có lỗi:+_ |RSA Ecom - AI AUTO TEST|",
  "|+_Ngày tạo YC_+|19/11/2026|",
  "|_+Các bước tái lập (Steps)+_|MĐH: 0000000000000000001",
  "Đơn hàng TTOL thành công, check RSA thấy đã map tiền vào đơn nhưng chưa đẩy đơn.....|",
  "|_+Kết quả mong muốn (Expected)+_|Nhờ anh chị check nguyên nhân và xử lý. Em cảm ơn ạ.|",
].join("\n");

describe("parseDescriptionBlocks — bảng (R-10.1/.2)", () => {
  it("mẫu nhập AMS ⇒ một bảng 4 hàng × 2 ô, bỏ dấu bao ô, ô nhiều dòng gộp, cột đầu là nhãn", () => {
    const bs = parse(AMS_FORM);
    expect(bs).toHaveLength(1);
    expect(bs[0].kind === "table" && bs[0].labelColumn).toBe(true);
    expect(cells(bs[0])).toEqual([
      ["Nền tảng/thiết bị có lỗi:", "RSA Ecom - AI AUTO TEST"],
      ["Ngày tạo YC", "19/11/2026"],
      ["Các bước tái lập (Steps)",
        "MĐH: 0000000000000000001\nĐơn hàng TTOL thành công, check RSA thấy đã map tiền vào đơn nhưng chưa đẩy đơn....."],
      ["Kết quả mong muốn (Expected)", "Nhờ anh chị check nguyên nhân và xử lý. Em cảm ơn ạ."],
    ]);
  });

  it("hàng tiêu đề || ⇒ ô header, không coi cột đầu là nhãn", () => {
    const [b] = parse("||Bước||Kết quả||\n|1|*OK*|");
    expect(b.kind === "table" && b.rows[0].every((c) => c.header)).toBe(true);
    expect(b.kind === "table" && b.labelColumn).toBe(false);
    expect(cells(b)).toEqual([["Bước", "Kết quả"], ["1", "OK"]]);
  });

  it("ô rỗng giữ số ô mỗi hàng", () => {
    expect(cells(parse("|a| |c|\n|d|e|f|")[0])).toEqual([["a", "", "c"], ["d", "e", "f"]]);
  });

  it("chữ trước và sau bảng giữ nguyên, đúng thứ tự", () => {
    expect(texts(parse("Chào anh chị\n|a|b|\n|c|d|\nCảm ơn"))).toEqual(["Chào anh chị", "<table>", "Cảm ơn"]);
  });

  it("hàng mở không đóng tới hết ⇒ trả lại thành chữ, không mất nội dung", () => {
    const bs = parse("|a|b|\n|c|d dở dang\nchữ cuối");
    expect(texts(bs)).toEqual(["<table>", "|c|d dở dang\nchữ cuối"]);
    expect(cells(bs[0])).toEqual([["a", "b"]]);
  });

  it("chuỗi rất dài nhiều dấu * không treo (giới hạn regex, review P2-1)", () => {
    const t0 = performance.now();
    parse(" *a".repeat(600)); // 1800 ký tự: dưới ngưỡng bỏ qua, chạy regex có giới hạn
    parse("*a ".repeat(600));
    parse("*a ".repeat(20000));
    expect(performance.now() - t0).toBeLessThan(1500);
  });

  it("không có | ⇒ một khối chữ bằng đúng đầu vào (giữ khoảng trắng đầu dòng)", () => {
    expect(parse("dòng 1\n  dòng 2")).toEqual([{ kind: "text", text: "dòng 1\n  dòng 2" }]);
  });

  it("CRLF như LF", () => {
    expect(parse(AMS_FORM.replace(/\n/g, "\r\n"))).toEqual(parse(AMS_FORM));
  });

  it("|| giữa hàng là dấu ô tiêu đề như Jira (ô rỗng viết | |)", () => {
    expect(parse("|a||b|")[0]).toMatchObject({ rows: [[{ header: false, text: "a" }, { header: true, text: "b" }]] });
  });

  it("hàng ngắn được bù ô rỗng cho bằng hàng dài nhất", () => {
    const [b] = parse("|a|b|c|\n|d|e|");
    expect(cells(b)).toEqual([["a", "b", "c"], ["d", "e", ""]]);
    expect(b.kind === "table" && b.labelColumn).toBe(false); // 3 cột ⇒ không phải mẫu nhãn → giá trị
  });

  it("link có nhãn trong ô không làm vỡ cột", () => {
    expect(cells(parse("|Link|[Trang|https://a.vn/x?b=1]|")[0])).toEqual([["Link", "Trang (https://a.vn/x?b=1)"]]);
  });
});

describe("parseDescriptionBlocks — markup trong dòng (R-10.3)", () => {
  const one = (s: string) => texts(parse(s))[0];
  it.each([
    ["\\\\ ⇒ xuống dòng", "a\\\\b", "a\nb"],
    ["định dạng ngoài bảng", "Lỗi *nghiêm trọng* ở _bước 2_ và +ngay+.", "Lỗi nghiêm trọng ở bước 2 và ngay."],
    ["dấu rời {*}", "{*}đậm{*} xong", "đậm xong"],
    ["màu", "{color:#ff0000}gấp{color} lắm", "gấp lắm"],
    ["link trần", "xem [https://reqs.frt.vn/browse/TADS-1]", "xem https://reqs.frt.vn/browse/TADS-1"],
    ["link có nhãn", "[Hướng dẫn|https://confluence.frt.vn/x/1]", "Hướng dẫn (https://confluence.frt.vn/x/1)"],
    ["ảnh nhúng", "lỗi như ảnh !image-2026.png|thumbnail! nhé", "lỗi như ảnh [IMG image-2026.png] nhé"],
    ["danh sách *", "* một\n* hai", "• một\n• hai"],
    ["danh sách # đánh số, đặt lại sau dòng khác", "# a\n# b\nx\n# c", "1. a\n2. b\nx\n1. c"],
  ])("%s", (_n, input, out) => {
    expect(one(input)).toBe(out);
  });

  it.each([
    ["dấu lẻ giữa chữ", "2*3*4 và tên_file_x.log"],
    ["tên file có dấu bao + đuôi", "sửa __init__.py và _config_.yaml"],
    ["URL có _ và +", "https://x.vn/a_b_c?q=a+b+c"],
    ["tiêu đề hN. (<1%) giữ nguyên", "h1. Tiêu đề"],
    ["HTML giữ nguyên chữ", "<b>x</b>"],
    ["mention (đo được 0) giữ nguyên", "[~000001]"],
  ])("%s", (_n, input) => {
    expect(one(input)).toBe(input);
  });
});
