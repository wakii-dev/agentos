/**
 * Lưới sửa một bảng tra cứu (màn "Bảng tra cứu", factory S1e TD-1976).
 *
 * Trình bày + bản nháp cục bộ của các ô; không gọi API (panel cha lưu). Mỗi cột theo kiểu của
 * nó: chữ / số → ô nhập, đúng/sai → ô chọn, danh sách (vd Label Jira) → các giá trị cách nhau
 * bằng dấu phẩy. Lưu ⇒ một PHIÊN BẢN MỚI (không ghi đè); server là cổng kiểm duy nhất.
 */
import { SearchBox } from "@/components/SearchBox";
import { useEffect, useId, useRef, useState } from "react";
import { Button, Field, TextInput } from "@/components/ui";
import { AdminTable, SelectInput } from "@/components/admin/adminUi";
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
  search: { id: "admin.pack-tables.search", defaultMessage: "Tìm trong bảng", description: "Nhãn ô tìm trong các cột chữ" },
  filter: { id: "admin.pack-tables.filter-column", defaultMessage: "Lọc theo {column}", description: "Nhãn lọc theo cột đúng/sai" },
  all: { id: "admin.pack-tables.filter-all", defaultMessage: "Tất cả", description: "Hiện mọi giá trị của cột" },
  on: { id: "admin.pack-tables.filter-on", defaultMessage: "Đã bật", description: "Lọc các ô đã bật" },
  off: { id: "admin.pack-tables.filter-off", defaultMessage: "Đã tắt", description: "Lọc các ô đã tắt" },
  noMatches: { id: "admin.pack-tables.no-matches", defaultMessage: "Không có dòng phù hợp.", description: "Không có dòng khớp bộ lọc và từ khoá" },
});

type Draft = Record<string, string | boolean>;
type DraftRow = { id: number; cells: Draft; added?: boolean };
type BooleanFilter = "all" | "on" | "off";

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

function makeDraft(columns: PackTableColumn[], rows: PackTableRow[]): DraftRow[] {
  return rows.map((row, id) => ({ id, cells: toDraft(columns, row) }));
}

function searchText(value: string): string {
  return value.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/g, "d");
}

/** Giống `pack_tables.py` (kiểu `account_list`): chỉ account, không '@'; quy trình tự thêm tên miền. */
const ACCOUNT_RE = /^[a-z0-9._-]{1,64}$/;

/** Ô nháp → giá trị gửi server. `undefined` = không đọc được (số sai) ⇒ chặn lưu sớm. */
export function cellValue(type: PackTableColumn["type"], raw: string | boolean): PackTableCell | undefined {
  if (type === "boolean") return raw === true;
  const text = String(raw).trim();
  if (type === "array" || type === "account_list") {
    const list = text ? text.split(",").map((s) => s.trim()).filter(Boolean) : [];
    // Account mail không phân biệt hoa thường: «FRT.AMS» lưu thành «frt.ams» (server chỉ nhận chữ thường).
    if (type === "account_list") list.forEach((a, i) => { list[i] = a.toLowerCase(); });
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
  const controlId = useId();
  const nextId = useRef(rows.length);
  const [draft, setDraft] = useState(() => makeDraft(columns, rows));
  const [problem, setProblem] = useState("");
  const [search, setSearch] = useState("");
  const [filters, setFilters] = useState<Record<string, BooleanFilter>>({});
  const [focusedRow, setFocusedRow] = useState<number | null>(null);
  useEffect(() => {
    nextId.current = rows.length;
    setDraft(makeDraft(columns, rows));
    setProblem("");
    setFocusedRow(null);
  }, [rows, columns, version]);

  const setCell = (id: number, col: string, value: string | boolean) =>
    setDraft((d) => d.map((row) => row.id === id
      ? { ...row, cells: { ...row.cells, [col]: value } }
      : row));
  const addRow = () => {
    const row = { id: nextId.current++, cells: toDraft(columns, {}), added: true };
    setDraft((d) => [...d, row]);
  };
  const textColumns = columns.filter((column) => column.type === "string");
  const booleanColumns = columns.filter((column) => column.type === "boolean");
  const query = searchText(search.trim());
  const visibleRows = draft.map((row, index) => ({ ...row, index })).filter((row) => {
    if (row.added || row.id === focusedRow) return true;
    return (!query || textColumns.some(({ name }) => searchText(String(row.cells[name])).includes(query)))
      && booleanColumns.every(({ name }) => {
        const filter = filters[name] ?? "all";
        return filter === "all" || (row.cells[name] === true) === (filter === "on");
      });
  });

  const save = () => {
    const out: PackTableRow[] = [];
    for (const [i, { cells }] of draft.entries()) {
      const row: PackTableRow = {};
      for (const c of columns) {
        const v = cellValue(c.type, cells[c.name]);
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
      <div className="flex flex-wrap items-end gap-3">
        {textColumns.length > 0 && (
          <SearchBox label={t(MSG.search)} value={search} onChange={setSearch} />
        )}
        {booleanColumns.map(({ name }) => {
          const id = `${controlId}-filter-${name}`;
          return (
            <Field key={name} label={t(MSG.filter, { column: name })} id={id}>
              <SelectInput id={id} value={filters[name] ?? "all"}
                onChange={(e) => setFilters({ ...filters, [name]: e.target.value as BooleanFilter })}>
                <option value="all">{t(MSG.all)}</option>
                <option value="on">{t(MSG.on)}</option>
                <option value="off">{t(MSG.off)}</option>
              </SelectInput>
            </Field>
          );
        })}
      </div>
      <AdminTable caption={t(MSG.caption, { name })} columns={[...columns.map((c) => t(MSG.colHeader, { column: c.name, type: t(TYPE_HINT[c.type]) })), ""]} minWidth="40rem">
        {visibleRows.map(({ cells, id: rowId, index }) => (
          <tr key={rowId} className="border-t border-line" onFocus={() => setFocusedRow(rowId)}
            onBlur={(e) => {
              if (!e.currentTarget.contains(e.relatedTarget)) setFocusedRow(null);
            }}>
            {columns.map((c) => {
              const id = `${controlId}-${rowId}-${c.name}`;
              const label = t(MSG.cellLabel, { row: index + 1, column: c.name });
              return (
                <td key={c.name} className="px-4 py-2 align-top">
                  {c.type === "boolean" ? (
                    <input id={id} type="checkbox" aria-label={label} checked={cells[c.name] === true}
                      onChange={(e) => setCell(rowId, c.name, e.target.checked)}
                      className="h-4 w-4 rounded border-line text-accent focus:ring-accent" />
                  ) : (
                    <TextInput id={id} aria-label={label} value={String(cells[c.name] ?? "")}
                      onChange={(e) => setCell(rowId, c.name, e.target.value)} className="w-full" />
                  )}
                </td>
              );
            })}
            <td className="px-4 py-2 align-top">
              <Button variant="ghost" aria-label={t(MSG.deleteAria, { row: index + 1 })} disabled={draft.length <= 1}
                onClick={() => {
                  setDraft((d) => d.filter((row) => row.id !== rowId));
                  setFocusedRow(null);
                }}>{t(MSG.delete)}</Button>
            </td>
          </tr>
        ))}
      </AdminTable>
      {visibleRows.length === 0 && <p className="text-sm text-muted" role="status">{t(MSG.noMatches)}</p>}
      {problem && <p className="text-sm text-status-err" role="alert">{problem}</p>}
      <div className="flex flex-wrap gap-2">
        <Button variant="ghost" onClick={addRow}>{t(MSG.addRow)}</Button>
        <Button onClick={save} disabled={busy}>{t(MSG.saveVersion)}</Button>
      </div>
      <p className="text-xs text-muted">
        {t(MSG.note, { version })}
      </p>
    </div>
  );
}
