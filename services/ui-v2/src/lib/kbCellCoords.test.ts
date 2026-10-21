import { describe, expect, it } from "vitest";
import { hasCellCoords, withoutCellCoords } from "@/lib/kbCellCoords";

/**
 * Chắn hiển thị R-5 ở FE — mirror `services/runtime/ai/kb_cell_coords.py ::
 * without_coords`. Mọi kỳ vọng dưới đây đối chiếu với docstring + hành vi của
 * module backend (xem `tmp/kb-wave2-3a/coords_parity.json`: cùng 20 chuỗi, cùng
 * kết quả hai phía). Lệch là lệch hai phía ⇒ đỏ ở đây.
 */

describe("withoutCellCoords — bỏ địa chỉ ô (R-5)", () => {
  it("lá bảng tính cũ mất toạ độ, giữ tên sheet", () => {
    expect(withoutCellCoords("Bảng tổng hợp hỏi đáp · dòng 154"))
      .toBe("Bảng tổng hợp hỏi đáp");
  });

  it("lá CHỈ có toạ độ ⇒ rỗng, không bịa tên thay thế", () => {
    expect(withoutCellCoords("dòng 12")).toBe("");
    expect(withoutCellCoords("cột A")).toBe("");
    expect(withoutCellCoords("sheet 2")).toBe("");
  });

  it("cả thang mục: dấu phân cách mồ côi được cắt", () => {
    expect(withoutCellCoords("Bảng phí › dòng 12")).toBe("Bảng phí");
    // Hai toạ độ liền nhau ⇒ backend để lại MỘT dấu "·" treo (luật cắt dấu cuối
    // chạy TRƯỚC luật gộp dấu đôi trong `_LABEL_TIDY`). Mirror đúng hành vi đó
    // thay vì "đẹp hơn backend": nhãn hiển thị phải GIỐNG hai phía, và bất biến
    // R-5 (không còn toạ độ) vẫn giữ — xem assert dưới.
    expect(withoutCellCoords("Phụ cấp › Bảng lương · dòng 7 · cột B"))
      .toBe("Phụ cấp › Bảng lương ·");
  });

  it("giữ con số của nội dung, chỉ bỏ địa chỉ + giới từ dẫn vào nó", () => {
    expect(withoutCellCoords("Mức phụ cấp ghi ở dòng 4 là 1.500.000 đồng."))
      .toBe("Mức phụ cấp ghi là 1.500.000 đồng.");
  });

  it("một CHUỖI địa chỉ là MỘT lần bỏ", () => {
    expect(withoutCellCoords("xem cột A, dòng 2 để biết mức"))
      .toBe("để biết mức");
  });

  it("TÊN cột KHÔNG BAO GIỜ bị đụng (R-3 — đó là cách người ta gọi dữ liệu)", () => {
    const keep = "Xem cột Mức (VNĐ) của bảng";
    expect(withoutCellCoords(keep)).toBe(keep);
    expect(hasCellCoords(keep)).toBe(false);
  });

  it("`dòng`/`sheet` theo sau là CHỮ, không phải số ⇒ để nguyên", () => {
    expect(withoutCellCoords("dòng cuối của bảng")).toBe("dòng cuối của bảng");
    expect(withoutCellCoords("sheet Phụ cấp")).toBe("sheet Phụ cấp");
  });

  it("ranh giới từ theo UNICODE, không phải \\b của JS", () => {
    // `ã` là ký tự chữ ⇒ không có ranh giới ⇒ không cắt (giống Python `re`).
    // `\b` của JS chỉ biết ASCII và sẽ cắt sai ở đây.
    expect(withoutCellCoords("mãdòng 5")).toBe("mãdòng 5");
    expect(withoutCellCoords("cột Aư")).toBe("cột Aư");
  });

  it("idempotent — chạy hai lần ra đúng một kết quả", () => {
    const once = withoutCellCoords("Bảng phí › dòng 12 · cột C");
    expect(withoutCellCoords(once)).toBe(once);
  });

  it("chuỗi sạch được trả về NGUYÊN VĂN (không tidy oan)", () => {
    for (const clean of [
      "Phụ cấp · Trực đêm",
      "Chương II › Điều 5",
      "2. Nhân viên thử việc: được nghỉ 6 ngày.",
      "Liên hệ: hr@company.invalid",
    ]) {
      expect(withoutCellCoords(clean)).toBe(clean);
    }
  });

  it("rỗng / null / undefined ⇒ chuỗi rỗng, không nổ", () => {
    expect(withoutCellCoords("")).toBe("");
    expect(withoutCellCoords(null)).toBe("");
    expect(withoutCellCoords(undefined)).toBe("");
  });
});

/**
 * BẢNG PARITY — 20 chuỗi chạy qua `kb_cell_coords.without_coords` THẬT (venv,
 * 2026-10-16) rồi dán kết quả vào đây. Đây là bằng chứng mirror khớp backend, kể
 * cả hai chỗ backend để lại dấu phân cách hơi lệch; nếu một phía đổi luật mà phía
 * kia không đổi thì test này đỏ — đó là mục đích của nó.
 */
const BE_PARITY: readonly [string, string][] = [
  ["Bảng tổng hợp hỏi đáp · dòng 154", "Bảng tổng hợp hỏi đáp"],
  ["dòng 12", ""],
  ["cột A", ""],
  ["sheet 2", ""],
  ["Bảng phí › dòng 12", "Bảng phí"],
  ["Phụ cấp › Bảng lương · dòng 7 · cột B", "Phụ cấp › Bảng lương ·"],
  ["Mức phụ cấp ghi ở dòng 4 là 1.500.000 đồng.", "Mức phụ cấp ghi là 1.500.000 đồng."],
  ["xem cột A, dòng 2 để biết mức", "để biết mức"],
  ["Xem cột Mức (VNĐ) của bảng", "Xem cột Mức (VNĐ) của bảng"],
  ["dòng cuối của bảng", "dòng cuối của bảng"],
  ["sheet Phụ cấp", "sheet Phụ cấp"],
  ["mãdòng 5", "mãdòng 5"],
  ["cột Aư", "cột Aư"],
  ["Phụ cấp · Trực đêm", "Phụ cấp · Trực đêm"],
  ["Chương II › Điều 5", "Chương II › Điều 5"],
  ["2. Nhân viên thử việc: được nghỉ 6 ngày.", "2. Nhân viên thử việc: được nghỉ 6 ngày."],
  ["Liên hệ: hr@company.invalid", "Liên hệ: hr@company.invalid"],
  ["", ""],
  [
    "Nhân viên trực cuối tuần được phụ cấp 1.500.000 đồng mỗi tháng.",
    "Nhân viên trực cuối tuần được phụ cấp 1.500.000 đồng mỗi tháng.",
  ],
  ["Bảng tổng hợp hỏi đáp · dòng 154 · Mức phụ cấp", "Bảng tổng hợp hỏi đáp· Mức phụ cấp"],
];

describe("parity với kb_cell_coords.without_coords (backend là nguồn sự thật)", () => {
  it.each(BE_PARITY)("%j ⇒ %j", (input, expected) => {
    expect(withoutCellCoords(input)).toBe(expected);
  });
});

describe("hasCellCoords — không phụ thuộc lần gọi trước", () => {
  it("gọi nhiều lần trên cùng chuỗi luôn cho cùng kết quả (regex không giữ lastIndex)", () => {
    const text = "Bảng phí › dòng 12";
    expect(hasCellCoords(text)).toBe(true);
    expect(hasCellCoords(text)).toBe(true);
    expect(hasCellCoords(text)).toBe(true);
  });

  it("bỏ xong thì không còn toạ độ nào (bất biến đầu ra của R-5)", () => {
    for (const leaky of [
      "Bảng tổng hợp hỏi đáp · dòng 154",
      "Phụ cấp › Bảng lương · dòng 7 · cột B",
      "xem cột A, dòng 2 để biết mức",
      "dòng 12",
    ]) {
      expect(hasCellCoords(withoutCellCoords(leaky))).toBe(false);
    }
  });
});
