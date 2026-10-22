/**
 * Danh sách tham số của bước lặp (R-7 · R-20).
 *
 *   • Bảng: một cột mỗi tham số `iterate`, ô theo KIỂU (một chỗ: `paramRules.htmlInputType`);
 *     sửa ⇒ bản nháp mới qua `onChange` (reducer là writer duy nhất).
 *   • Lưu: bền trước kích hoạt qua `form_draft.paramSets` (`teachFormDraft.test.ts`); cửa kích
 *     hoạt của server lưu thành danh sách của quy trình — client không PUT sau kích hoạt nữa.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { TeachParamSetTable } from "@/components/teach/TeachParamSetTable";
import {
  addRow, EMPTY_PARAM_SET, paramSetProblem, setRowLabel, setRowValue, typedValues,
} from "@/components/teach/teachParamSetModel";
import type { RecordingParam } from "@/lib/teachParamSetApi";

const PARAMS: RecordingParam[] = [
  { key: "branch", label: "Chi nhánh", type: "enum", mode: "iterate", required: true, enum_values: ["HN", "DN"] },
  { key: "limit", label: "Giới hạn", type: "integer", mode: "iterate", required: false },
  { key: "from", label: "Từ ngày", type: "date", mode: "iterate", required: false },
];

describe("teachParamSetModel", () => {
  it("giá trị mẫu của một dòng có kiểu (số là số), ô trống bị bỏ", () => {
    let set = addRow(EMPTY_PARAM_SET);
    set = setRowLabel(set, 0, "  Hà Nội ");
    set = setRowValue(set, 0, "branch", "HN");
    set = setRowValue(set, 0, "limit", "12");
    expect(typedValues(set.rows[0], PARAMS)).toEqual({ branch: "HN", limit: 12 });
  });

  it("nói rõ vì sao chưa lưu được: không dòng, thiếu nhãn, trùng nhãn, thiếu cột bắt buộc", () => {
    expect(paramSetProblem(EMPTY_PARAM_SET, PARAMS)).toContain("Chưa có dòng");
    const one = addRow(EMPTY_PARAM_SET);
    expect(paramSetProblem(one, PARAMS)).toContain("nhãn");
    const twice = setRowLabel(setRowLabel(addRow(one), 0, "A"), 1, "A");
    expect(paramSetProblem(twice, PARAMS)).toContain("trùng nhãn");
    expect(paramSetProblem(setRowLabel(one, 0, "A"), PARAMS)).toContain("Chi nhánh");
    const bad = setRowValue(setRowValue(setRowLabel(one, 0, "A"), 0, "branch", "HN"), 0, "limit", "1.5");
    expect(paramSetProblem(bad, PARAMS)).toContain("Dòng 1, cột “Giới hạn”");
  });
});

describe("TeachParamSetTable", () => {
  it("ô theo kiểu (danh sách chọn, số, ngày) và mỗi lần sửa trả bản nháp mới", () => {
    const onChange = vi.fn();
    const value = setRowLabel(addRow(EMPTY_PARAM_SET), 0, "Hà Nội");
    render(<TeachParamSetTable idBase="t" params={PARAMS} value={value} onChange={onChange} />);
    expect(screen.getByLabelText("Chi nhánh — dòng 1").tagName).toBe("SELECT");
    expect((screen.getByLabelText("Giới hạn — dòng 1") as HTMLInputElement).type).toBe("number");
    expect((screen.getByLabelText("Từ ngày — dòng 1") as HTMLInputElement).type).toBe("date");
    fireEvent.change(screen.getByLabelText("Chi nhánh — dòng 1"), { target: { value: "DN" } });
    expect(onChange).toHaveBeenLastCalledWith(setRowValue(value, 0, "branch", "DN"));
    fireEvent.click(screen.getByRole("radio", { name: /dùng chung một lần đăng nhập/ }));
    expect(onChange).toHaveBeenLastCalledWith({ ...value, loginPolicy: "shared" });
  });
});
