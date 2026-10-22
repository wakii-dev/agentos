/**
 * Bảng "danh sách tham số" của một bước lặp (spec `teach-recorded-workflow-e2e` R-7 · R-20).
 *
 * Mỗi dòng = một lượt chạy của bước máy (vd mỗi chi nhánh một tài khoản). Cột = các tham số
 * `iterate` của bản ghi thân bước, ô nhập theo KIỂU (ngày → date picker, số → ô số, danh sách
 * chọn → select). Dòng là DỮ LIỆU — không bao giờ nhân N bước copy.
 *
 * Trình bày thuần: bản nháp các dòng nằm ở `teachReducer.state.form.paramSets` (writer duy
 * nhất); mỗi lần sửa gọi `onChange` với bản nháp mới (hàm thuần `teachParamSetModel`).
 * Bền trước kích hoạt qua `form_draft.paramSets`; cửa kích hoạt của server lưu thành danh sách
 * của quy trình — nói rõ trên bảng.
 */
import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui";
import type { LoginPolicy, RecordingParam } from "@/lib/teachParamSetApi";
import { htmlInputType } from "@/components/recording/paramRules";
import {
  addRow, paramSetProblem, removeRow, setRowLabel, setRowValue, type TeachParamSetDraft,
} from "@/components/teach/teachParamSetModel";

const CELL_CLS =
  "w-full min-w-[7rem] rounded-lg border border-line bg-card-2 px-2 py-1.5 text-xs text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

const POLICIES: ReadonlyArray<{ value: LoginPolicy; label: string }> = [
  { value: "fresh", label: "Mỗi dòng một tài khoản — đăng nhập riêng từng dòng (hồ sơ trình duyệt riêng)" },
  { value: "shared", label: "Mọi dòng dùng chung một lần đăng nhập" },
];

function Cell({ idBase, row, param, value, onChange }: {
  idBase: string; row: number; param: RecordingParam; value: string; onChange: (value: string) => void;
}) {
  const id = `${idBase}-r${row}-${param.key}`;
  const label = <label htmlFor={id} className="sr-only">{`${param.label || param.key} — dòng ${row + 1}`}</label>;
  if (param.type === "enum" || param.type === "boolean") {
    const options = param.type === "boolean" ? ["true", "false"] : (param.enum_values ?? []);
    return (
      <>{label}
        <select id={id} className={CELL_CLS} value={value} onChange={(e) => onChange(e.target.value)}>
          <option value="">—</option>
          {options.map((option) => (
            <option key={option} value={option}>{param.type === "boolean" ? (option === "true" ? "Có" : "Không") : option}</option>
          ))}
        </select>
      </>
    );
  }
  return (
    <>{label}
      <input id={id} className={CELL_CLS} type={htmlInputType(param.type)} value={value}
        step={param.type === "integer" ? 1 : undefined} min={param.min ?? undefined} max={param.max ?? undefined}
        onChange={(e) => onChange(e.target.value)} />
    </>
  );
}

const TEACH_NOTE = "Mỗi dòng là một lượt chạy bước này. Danh sách được lưu vào bản nháp ngay khi bạn gõ và thành danh sách của quy trình lúc kích hoạt.";

export function TeachParamSetTable({
  idBase, params, value, onChange, note = TEACH_NOTE,
}: {
  idBase: string;
  /** Dòng giải thích dưới tiêu đề (mặc định: lúc dạy). */
  note?: string;
  /** Tham số `iterate` của bản ghi thân bước — mỗi cái một cột. */
  params: RecordingParam[];
  value: TeachParamSetDraft;
  onChange: (next: TeachParamSetDraft) => void;
}) {
  const problem = paramSetProblem(value, params);
  return (
    <section className="mt-3 flex flex-col gap-2" aria-label="Danh sách tham số của bước lặp">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted">Chạy lặp theo danh sách</p>
      <p className="text-xs leading-5 text-muted">{note}</p>
      {params.length === 0 && (
        <p className="text-xs text-status-warn">Bản ghi chưa có tham số nào đánh dấu “lặp theo dòng” — đánh dấu trong danh sách bước.</p>
      )}
      <div className="overflow-x-auto">
        <table className="min-w-full text-xs">
          <thead className="text-muted">
            <tr>
              <th scope="col" className="px-1 py-1 text-left font-medium">Nhãn dòng</th>
              {params.map((param) => (
                <th key={param.key} scope="col" className="px-1 py-1 text-left font-medium">
                  {param.label || param.key}{param.required ? " *" : ""}
                </th>
              ))}
              <th scope="col" className="sr-only">Xoá dòng</th>
            </tr>
          </thead>
          <tbody>
            {value.rows.map((row, index) => (
              <tr key={index}>
                <td className="px-1 py-1">
                  <label htmlFor={`${idBase}-r${index}-label`} className="sr-only">{`Nhãn dòng ${index + 1}`}</label>
                  <input id={`${idBase}-r${index}-label`} className={CELL_CLS} value={row.label} maxLength={120}
                    placeholder="VD: Đà Nẵng" onChange={(e) => onChange(setRowLabel(value, index, e.target.value))} />
                </td>
                {params.map((param) => (
                  <td key={param.key} className="px-1 py-1">
                    <Cell idBase={idBase} row={index} param={param} value={row.values[param.key] ?? ""}
                      onChange={(next) => onChange(setRowValue(value, index, param.key, next))} />
                  </td>
                ))}
                <td className="px-1 py-1">
                  <button type="button" aria-label={`Xoá dòng ${index + 1}`} onClick={() => onChange(removeRow(value, index))}
                    className="grid h-7 w-7 place-items-center rounded-lg border border-line text-muted hover:text-status-err focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
                    <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div>
        <Button variant="ghost" onClick={() => onChange(addRow(value))}>
          <Plus className="h-4 w-4" aria-hidden="true" /> Thêm dòng
        </Button>
      </div>
      <fieldset className="flex flex-col gap-1">
        <legend className="text-xs font-medium text-ink">Đăng nhập</legend>
        {POLICIES.map((policy) => (
          <label key={policy.value} className="flex cursor-pointer items-center gap-2 text-xs text-ink">
            <input type="radio" name={`${idBase}-login-policy`} value={policy.value} className="accent-accent"
              checked={value.loginPolicy === policy.value}
              onChange={() => onChange({ ...value, loginPolicy: policy.value })} />
            {policy.label}
          </label>
        ))}
      </fieldset>
      {problem && <p className="text-xs text-status-warn" role="status">{problem}</p>}
    </section>
  );
}
