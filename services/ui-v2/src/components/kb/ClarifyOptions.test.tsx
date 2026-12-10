import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ClarifyOptions } from "@/components/kb/ClarifyOptions";
import { CLARIFY_ESCAPE_LABEL, TIM } from "@/lib/kbLabels";
import {
  CLARIFY_ESCAPE_SECTION_ID, isClarifyEscape, type KbClarifyOption,
} from "@/lib/kbTypes";

/**
 * Hỏi lại theo Ý ĐỊNH, không bằng kết quả tìm kiếm (spec kb-clarify-intent-first
 * R-3/R-4). Hai tính chất của FE được chốt ở đây:
 *
 *  1. nhãn nút là chữ backend trả về — FE KHÔNG tự dựng nhãn từ tiêu đề mục, nên
 *     "từ phân biệt" (R-3) do một chỗ duy nhất quyết định (`kb_clarify.detect`);
 *  2. lối thoát R-4 luôn bấm được và gửi ĐÚNG sentinel `section_id`, tức là đi
 *     cùng một hợp đồng với một lựa chọn thật (không field/endpoint mới).
 *
 * Giá trị sentinel được pin ở hai phía: `kb_clarify.ESCAPE_SECTION_ID` (python)
 * và `CLARIFY_ESCAPE_SECTION_ID` (ở đây) — lệch nhau là lối thoát câm.
 */

/** Đúng shape backend trả: hai trường hợp + lối thoát ở CUỐI (R-4). */
const CASES: KbClarifyOption[] = [
  { section_id: 1, label: "nhân sự chính thức", document_title: "Nội quy trực cuối tuần" },
  { section_id: 2, label: "cộng tác viên thời vụ", document_title: "Nội quy trực cuối tuần" },
];
const ESCAPE: KbClarifyOption = {
  section_id: CLARIFY_ESCAPE_SECTION_ID,
  label: "Không phải mấy trường hợp trên — Tím trả lời theo mục sát nhất nha",
  document_title: "",
};

function renderOptions(options: KbClarifyOption[], disabled = false) {
  const onPick = vi.fn();
  render(<ClarifyOptions options={options} onPick={onPick} disabled={disabled} />);
  return onPick;
}

describe("ClarifyOptions — hỏi lại theo trường hợp (R-3)", () => {
  it("nút là TỪ PHÂN BIỆT của trường hợp, tên văn bản chỉ là chú thích phụ", () => {
    renderOptions([...CASES, ESCAPE]);

    expect(screen.getByText(TIM.clarifyTitle)).toBeTruthy();
    expect(screen.getByRole("button", { name: /nhân sự chính thức/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /cộng tác viên thời vụ/ })).toBeTruthy();
    // Tên văn bản hiện kèm, nhưng KHÔNG phải nhãn chính.
    expect(screen.getAllByText("(Nội quy trực cuối tuần)")).toHaveLength(2);
    // Không có tiêu đề kỹ thuật nào lọt lên nút (số Điều, tên sheet, số dòng).
    expect(screen.queryByText(/Điều \d|· dòng \d/)).toBeNull();
  });

  it("hiển thị NGUYÊN nhãn backend trả — FE không tự rút gọn", () => {
    const long = "cộng tác viên thời vụ ký hợp đồng dưới 3 tháng";
    renderOptions([{ section_id: 7, label: long, document_title: "Nội quy" }, ESCAPE]);
    expect(screen.getByRole("button", { name: new RegExp(long) })).toBeTruthy();
  });

  it("bấm một trường hợp trả về đúng lựa chọn đó", () => {
    const onPick = renderOptions([...CASES, ESCAPE]);
    fireEvent.click(screen.getByRole("button", { name: /cộng tác viên thời vụ/ }));
    expect(onPick).toHaveBeenCalledWith(CASES[1]);
  });

  it("nhãn dài xuống dòng, không bị cắt chữ trên màn hình hẹp (kb-chat-clarify-pick R-5)", () => {
    renderOptions([...CASES, ESCAPE]);
    for (const button of screen.getAllByRole("button")) {
      expect(button.className).toContain("whitespace-normal");
      expect(button.className).not.toContain("whitespace-nowrap");
    }
  });

  it("không có lựa chọn nào ⇒ không hiện gì (không khung rỗng)", () => {
    renderOptions([]);
    expect(screen.queryByText(TIM.clarifyTitle)).toBeNull();
  });
});

describe("ClarifyOptions — luôn có lối thoát (R-4)", () => {
  it("lối thoát bấm được và gửi ĐÚNG sentinel section_id", () => {
    const onPick = renderOptions([...CASES, ESCAPE]);

    const wayOut = screen.getByRole("button", { name: /Không phải mấy trường hợp trên/ });
    fireEvent.click(wayOut);
    expect(onPick).toHaveBeenCalledWith(ESCAPE);
    expect(onPick.mock.calls[0][0].section_id).toBe(9007199254740991);
  });

  it("lối thoát KHÔNG bị tính là một trường hợp quy định", () => {
    renderOptions([...CASES, ESCAPE]);
    // 2 trường hợp + 1 lối thoát; lối thoát không mang tên văn bản.
    expect(screen.getAllByRole("button")).toHaveLength(3);
    expect(isClarifyEscape(ESCAPE)).toBe(true);
    expect(CASES.map(isClarifyEscape)).toEqual([false, false]);
  });

  it("đang stream ⇒ mọi nút (kể cả lối thoát) bị khoá", () => {
    renderOptions([...CASES, ESCAPE], true);
    for (const button of screen.getAllByRole("button")) {
      expect((button as HTMLButtonElement).disabled).toBe(true);
    }
  });

  it("sentinel đúng bằng Number.MAX_SAFE_INTEGER (khớp ESCAPE_SECTION_ID ở backend)", () => {
    expect(CLARIFY_ESCAPE_SECTION_ID).toBe(9007199254740991);
    expect(CLARIFY_ESCAPE_SECTION_ID).toBe(2 ** 53 - 1);
    // Round-trip JSON không mất chính xác — nếu mất, backend nhận số khác và
    // lối thoát biến thành "mục không tồn tại" (lượt bị từ chối).
    expect(JSON.parse(JSON.stringify({ id: CLARIFY_ESCAPE_SECTION_ID })).id)
      .toBe(CLARIFY_ESCAPE_SECTION_ID);
  });
});

/**
 * `kb-quality-wave-2`: R-7 ("không bao giờ là đường cùng") + R-5 (f) ("một nút
 * không bao giờ là địa chỉ ô") ở phía HIỂN THỊ.
 *
 * Backend vẫn là chỗ sửa thật — `kb_clarify` tự thêm lối thoát ở cả hai chỗ phát
 * hỏi lại (`kb_clarify.py:316,388`) và `may_ask` chặn tập rỗng; `scrub_frame` dọn
 * `clarify_options.label` trước khi ghi. Khối này chốt hành vi với những dòng FE
 * vẫn đọc được mà backend không còn chạm tới: hội thoại ghi TRƯỚC đợt này.
 */
describe("R-7 — danh sách đóng không bao giờ là đường cùng", () => {
  it("dòng CŨ thiếu lối thoát ⇒ FE thêm lại, đúng sentinel + đúng câu persona", () => {
    const onPick = renderOptions(CASES);

    const wayOut = screen.getByRole("button", { name: /Không phải mấy trường hợp trên/ });
    expect(screen.getAllByRole("button")).toHaveLength(3);
    expect(wayOut.textContent).toBe(CLARIFY_ESCAPE_LABEL);

    fireEvent.click(wayOut);
    expect(onPick.mock.calls[0][0].section_id).toBe(CLARIFY_ESCAPE_SECTION_ID);
  });

  it("lối thoát backend gửi được DÙNG NGUYÊN, không bị thay bằng bản FE dựng", () => {
    const sent: KbClarifyOption = {
      section_id: CLARIFY_ESCAPE_SECTION_ID,
      label: "Không phải mấy trường hợp trên — Tím tra theo mục chung nha",
      document_title: "",
    };
    const onPick = renderOptions([...CASES, sent]);

    fireEvent.click(screen.getByRole("button", { name: /mục chung/ }));
    expect(onPick).toHaveBeenCalledWith(sent);
  });

  it("KHÔNG còn trường hợp thật nào ⇒ không hiện mỗi lối thoát (lựa chọn giả)", () => {
    renderOptions([ESCAPE]);
    expect(screen.queryByText(TIM.clarifyTitle)).toBeNull();
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });
});

describe("R-5 (f) — một nút không bao giờ là địa chỉ ô", () => {
  it("nhãn trường hợp mang toạ độ ⇒ hiện bản đã sạch", () => {
    renderOptions([
      { section_id: 11, label: "Bảng phụ cấp · dòng 8", document_title: "Biểu phụ cấp" },
      ...CASES, ESCAPE,
    ]);

    expect(screen.getByRole("button", { name: /Bảng phụ cấp/ })).toBeTruthy();
    expect(screen.queryByText(/dòng 8/)).toBeNull();
  });

  it("nhãn CHỈ là toạ độ ⇒ bỏ nút đó (nút trắng thì bấm được mà không đọc được)", () => {
    renderOptions([
      { section_id: 12, label: "dòng 154", document_title: "Bảng tổng hợp" },
      ...CASES, ESCAPE,
    ]);

    // 2 trường hợp thật + 1 lối thoát; nút "dòng 154" không được render.
    expect(screen.getAllByRole("button")).toHaveLength(3);
    expect(screen.queryByText(/dòng 154/)).toBeNull();
  });

  it("MỌI nhãn đều rỗng sau khi dọn ⇒ không hiện khung hỏi lại", () => {
    renderOptions([
      { section_id: 13, label: "dòng 1", document_title: "Bảng A" },
      { section_id: 14, label: "cột B", document_title: "Bảng A" },
      ESCAPE,
    ]);

    expect(screen.queryByText(TIM.clarifyTitle)).toBeNull();
  });

  it("tên văn bản kèm theo cũng sạch toạ độ", () => {
    renderOptions([
      { section_id: 15, label: "nhân sự chính thức", document_title: "Bảng lương · dòng 3" },
      ESCAPE,
    ]);

    expect(screen.getByText("(Bảng lương)")).toBeTruthy();
    expect(screen.queryByText(/dòng 3/)).toBeNull();
  });
});
