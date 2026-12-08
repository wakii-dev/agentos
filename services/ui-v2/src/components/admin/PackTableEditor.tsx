/**
 * Lưới sửa một bảng tra cứu (màn "Bảng tra cứu", factory S1e TD-1976).
 *
 * Trình bày + bản nháp cục bộ của các ô; không gọi API (panel cha lưu). Mỗi cột theo kiểu của
 * nó: chữ / số → ô nhập, đúng/sai → ô chọn, danh sách (vd Label Jira) → các giá trị cách nhau
 * bằng dấu phẩy. Lưu ⇒ một PHIÊN BẢN MỚI (không ghi đè); server là cổng kiểm duy nhất.
 */
import { useEffect, useState } from "react";
import { Button, TextInput } from "@/components/ui";
import { AdminTable } from "@/components/admin/adminUi";
import type { PackTableCell, PackTableColumn, PackTableRow } from "@/lib/adminPackTablesApi";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  typeString: { id: "admin.pack-tables.type-string", defaultMessage: "chữ", description: "Kiểu cột: chữ" },
  typeNumber: { id: "admin.pack-tables.type-number", defaultMessage: "số", description: "Kiểu cột: số" },
  typeInteger: { id: "admin.pack-tables.type-integer", defaultMessage: "số nguyên", description: "Kiểu cột: số nguyên" },
  typeBoolean: { id: "admin.pack-tables.type-boolean", defaultMessage: "đúng/sai", description: "Kiểu cột: đúng/sai" },
  typeArray: { id: "admin.pack-tables.type-array", defaultMessage: "danh sách, cách nhau dấu phẩy", description: "Kiểu cột: danh sách" },
  typeAccountList: { id: "admin.pack-tables.type-account-list", defaultMessage: "account, cách nhau dấu phẩy — không nhập @fpt.com", description: "Kiểu cột: danh sách account mail (không kèm tên miền)" },
  problem: { id: "admin.pack-tables.cell-problem", defaultMessage: "Dòng {row}, cột “{column}”: cần {type}.", description: "Lỗi ô không đọc được; {row} = số dòng, {column} = tên cột, {type} = kiểu cột (chữ thường)" },
  caption: { id: "admin.pack-tables.rows-caption", defaultMessage: "Các dòng của bảng {name}", description: "Caption lưới sửa bảng" },
  colHeader: { id: "admin.pack-tables.column-header", defaultMessage: "{column} ({type})", description: "Tiêu đề cột kèm kiểu" },
  cellLabel: { id: "admin.pack-tables.cell-label", defaultMessage: "Dòng {row} — {column}", description: "aria-label ô sửa" },
  deleteAria: { id: "admin.pack-tables.delete-row-aria", defaultMessage: "Xoá dòng {row}", description: "aria-label nút xoá dòng" },
  delete: { id: "admin.pack-tables.delete-row", defaultMessage: "Xoá", description: "Nút xoá dòng" },
  addRow: { id: "admin.pack-tables.add-row", defaultMessage: "Thêm dòng", description: "Nút thêm dòng" },
  saveVersion: { id: "admin.pack-tables.save-version", defaultMessage: "Lưu thành phiên bản mới", description: "Nút lưu thành phiên bản mới" },
  note: { id: "admin.pack-tables.editing-note", defaultMessage: "Đang sửa trên phiên bản {version}. Lưu sẽ tạo phiên bản kế tiếp; quy trình đã phát hành giữ dữ liệu cũ cho tới khi được phát hành lại.", description: "Ghi chú phiên bản đang sửa" },
});

type Draft = Record<string, string | boolean>;

function toDraft(columns: PackTableColumn[], row: PackTableRow): Draft {
  const out: Draft = {};
  for (const c of columns) {
    const v = row[c.name];
    if (c.type === "boolean") out[c.name] = v === true;
    else if (Array.isArray(v)) out[c.name] = v.join(", ");
    else out[c.name] = v === null || v === undefined ? "" : String(v);
  }
  return out;
}

/** Giống `pack_tables.py` (kiểu `account_list`): chỉ account, không '@'; quy trình tự thêm tên miền. */
const ACCOUNT_RE = /^[a-z0-9._-]{1,64}$/;

/** Ô nháp → giá trị gửi server. `undefined` = không đọc được (số sai) ⇒ chặn lưu sớm. */
export function cellValue(type: PackTableColumn["type"], raw: string | boolean): PackTableCell | undefined {
  if (type === "boolean") return raw === true;
  const text = String(raw).trim();
  if (type === "array" || type === "account_list") {
    const list = text ? text.split(",").map((s) => s.trim()).filter(Boolean) : [];
    if (type === "account_list" && (list.length > 20 || !list.every((a) => ACCOUNT_RE.test(a)))) return undefined;
    return list;
  }
  if (type === "number" || type === "integer") {
    if (!text) return null;
    const n = Number(text.replace(",", "."));
    if (!Number.isFinite(n) || (type === "integer" && !Number.isInteger(n))) return undefined;
    return n;
  }
  return text;
}

const TYPE_HINT: Record<PackTableColumn["type"], MessageDescriptor> = {
  string: MSG.typeString, number: MSG.typeNumber, integer: MSG.typeInteger, boolean: MSG.typeBoolean, array: MSG.typeArray,
  account_list: MSG.typeAccountList,
};

export function PackTableEditor({
  name, version, columns, rows, busy, onSave,
}: {
  name: string;
  version: string;
  columns: PackTableColumn[];
  rows: PackTableRow[];
  busy: boolean;
  onSave: (rows: PackTableRow[]) => void;
}) {
  const [draft, setDraft] = useState<Draft[]>(() => rows.map((r) => toDraft(columns, r)));
  const [problem, setProblem] = useState("");
  useEffect(() => { setDraft(rows.map((r) => toDraft(columns, r))); setProblem(""); }, [rows, columns, version]);

  const setCell = (i: number, col: string, value: string | boolean) =>
    setDraft((d) => d.map((r, j) => (j === i ? { ...r, [col]: value } : r)));
  const empty = (): Draft => toDraft(columns, {});

  const save = () => {
    const out: PackTableRow[] = [];
    for (const [i, r] of draft.entries()) {
      const row: PackTableRow = {};
      for (const c of columns) {
        const v = cellValue(c.type, r[c.name]);
        if (v === undefined) {
          setProblem(t(MSG.problem, { row: i + 1, column: c.name, type: t(TYPE_HINT[c.type]) }));
          return;
        }
        row[c.name] = v;
      }
      out.push(row);
    }
    setProblem("");
    onSave(out);
  };

  return (
    <div className="flex flex-col gap-3">
      <AdminTable caption={t(MSG.caption, { name })} columns={[...columns.map((c) => t(MSG.colHeader, { column: c.name, type: t(TYPE_HINT[c.type]) })), ""]} minWidth="40rem">
        {draft.map((r, i) => (
          <tr key={i} className="border-t border-line">
            {columns.map((c) => {
              const id = `pt-${name}-${i}-${c.name}`;
              const label = t(MSG.cellLabel, { row: i + 1, column: c.name });
              return (
                <td key={c.name} className="px-4 py-2 align-top">
                  {c.type === "boolean" ? (
                    <input id={id} type="checkbox" aria-label={label} checked={r[c.name] === true}
                      onChange={(e) => setCell(i, c.name, e.target.checked)}
                      className="h-4 w-4 rounded border-line text-accent focus:ring-accent" />
                  ) : (
                    <TextInput id={id} aria-label={label} value={String(r[c.name] ?? "")}
                      onChange={(e) => setCell(i, c.name, e.target.value)} className="w-full" />
                  )}
                </td>
              );
            })}
            <td className="px-4 py-2 align-top">
              <Button variant="ghost" aria-label={t(MSG.deleteAria, { row: i + 1 })} disabled={draft.length <= 1}
                onClick={() => setDraft((d) => d.filter((_, j) => j !== i))}>{t(MSG.delete)}</Button>
            </td>
          </tr>
        ))}
      </AdminTable>
      {problem && <p className="text-sm text-status-err" role="alert">{problem}</p>}
      <div className="flex flex-wrap gap-2">
        <Button variant="ghost" onClick={() => setDraft((d) => [...d, empty()])}>{t(MSG.addRow)}</Button>
        <Button onClick={save} disabled={busy}>{t(MSG.saveVersion)}</Button>
      </div>
      <p className="text-xs text-muted">
        {t(MSG.note, { version })}
      </p>
    </div>
  );
}
