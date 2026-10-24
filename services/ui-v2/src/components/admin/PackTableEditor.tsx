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

/** Ô nháp → giá trị gửi server. `undefined` = không đọc được (số sai) ⇒ chặn lưu sớm. */
export function cellValue(type: PackTableColumn["type"], raw: string | boolean): PackTableCell | undefined {
  if (type === "boolean") return raw === true;
  const text = String(raw).trim();
  if (type === "array") return text ? text.split(",").map((s) => s.trim()).filter(Boolean) : [];
  if (type === "number" || type === "integer") {
    if (!text) return null;
    const n = Number(text.replace(",", "."));
    if (!Number.isFinite(n) || (type === "integer" && !Number.isInteger(n))) return undefined;
    return n;
  }
  return text;
}

const TYPE_HINT: Record<PackTableColumn["type"], string> = {
  string: "chữ", number: "số", integer: "số nguyên", boolean: "đúng/sai", array: "danh sách, cách nhau dấu phẩy",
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
          setProblem(`Dòng ${i + 1}, cột “${c.name}”: cần ${TYPE_HINT[c.type]}.`);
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
      <AdminTable caption={`Các dòng của bảng ${name}`} columns={[...columns.map((c) => `${c.name} (${TYPE_HINT[c.type]})`), ""]} minWidth="40rem">
        {draft.map((r, i) => (
          <tr key={i} className="border-t border-line">
            {columns.map((c) => {
              const id = `pt-${name}-${i}-${c.name}`;
              const label = `Dòng ${i + 1} — ${c.name}`;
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
              <Button variant="ghost" aria-label={`Xoá dòng ${i + 1}`} disabled={draft.length <= 1}
                onClick={() => setDraft((d) => d.filter((_, j) => j !== i))}>Xoá</Button>
            </td>
          </tr>
        ))}
      </AdminTable>
      {problem && <p className="text-sm text-status-err" role="alert">{problem}</p>}
      <div className="flex flex-wrap gap-2">
        <Button variant="ghost" onClick={() => setDraft((d) => [...d, empty()])}>Thêm dòng</Button>
        <Button onClick={save} disabled={busy}>Lưu thành phiên bản mới</Button>
      </div>
      <p className="text-xs text-muted">
        Đang sửa trên phiên bản {version}. Lưu sẽ tạo phiên bản kế tiếp; quy trình đã phát hành giữ dữ liệu cũ cho tới khi được phát hành lại.
      </p>
    </div>
  );
}
