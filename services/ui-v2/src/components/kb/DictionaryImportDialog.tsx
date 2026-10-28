/**
 * Nhập hàng loạt từ điển từ tệp CSV/XLSX (R-44, ADR-0098 §6). Mỗi dòng `từ | nghĩa` là
 * viết tắt, `từ ; từ ; từ` là bộ đồng nghĩa.
 *
 * Hai bước, không bước nào ngầm: **Xem trước** gọi `importDictionary(dryRun=true)` (thuần
 * đọc) và hiện từng dòng với 4 kết quả — thêm mới / ghi đè – gộp / bỏ qua / lỗi — kèm lý
 * do; chỉ khi bấm **Xác nhận nhập** mới gọi lại với `dryRun=false` (một transaction). Chế độ
 * Giữ / Ghi đè chọn ở thanh công cụ; dòng mới luôn vào Đề xuất; mục dùng chung không bao giờ
 * bị chạm ("bỏ qua — mục dùng chung").
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import {
  DICTIONARY_IMPORT_MODES, dictionaryImportActionLabel, dictionaryImportReasonLabel, kbShorthandApi,
} from "@/lib/kbShorthandApi";
import type {
  KbDictionaryImportMode, KbDictionaryImportPlan, KbDictionaryImportRow,
} from "@/lib/kbShorthandTypes";
import { Badge, Button, ErrorNote } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";

/** Đuôi tệp backend nhận (`_kb_shorthand_import`). */
const ACCEPT = ".csv,.tsv,.txt,.xlsx,.xlsm,.xls";
/** Số dòng hiện trong bảng xem trước (lỗi + ghi đè lên đầu). */
const PREVIEW_ROWS = 50;
const ROW_PRIORITY: Record<string, number> = { error: 0, overwrite: 1, new: 2, skip: 3 };

function sortedForReview(rows: KbDictionaryImportRow[]): KbDictionaryImportRow[] {
  return [...rows].sort((a, b) =>
    (ROW_PRIORITY[a.action] ?? 9) - (ROW_PRIORITY[b.action] ?? 9) || a.line - b.line);
}

/** Lý do của một dòng: nhãn mã + phần cụ thể (nghĩa cũ, bộ đang có, từ được gộp). */
function rowReason(r: KbDictionaryImportRow): string {
  const parts = [dictionaryImportReasonLabel(r.reason)];
  if (r.current_expansion != null) parts.push(`nghĩa đang dùng: “${r.current_expansion || "(trống)"}”`);
  if (r.merge_terms?.length) parts.push(`gộp ${r.merge_terms.join(", ")} vào bộ #${r.group_id}`);
  else if (r.group_id != null) parts.push(`bộ #${r.group_id}${r.current_terms?.length ? ` (${r.current_terms.join(" · ")})` : ""}`);
  if (r.code) parts.push(r.code);
  return parts.filter(Boolean).join(" · ");
}

export function DictionaryImportDialog({ mode, onClose, onApplied }: {
  mode: KbDictionaryImportMode; onClose: () => void; onApplied: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [plan, setPlan] = useState<KbDictionaryImportPlan | null>(null);
  const [error, setError] = useState("");

  const run = useMutation({
    mutationFn: (dryRun: boolean) => kbShorthandApi.importDictionary(file as File, dryRun, mode),
    onMutate: () => setError(""),
    onSuccess: (result) => {
      setPlan(result);
      if (!result.dry_run) onApplied();
    },
    onError: (err) => setError(faqErrorMessage(err, "Không đọc được tệp — vui lòng thử lại.")),
  });

  const summary = plan?.summary;
  const applied = plan?.applied ?? null;
  const writable = summary?.would_write ?? 0;
  const rows = plan ? sortedForReview(plan.rows) : [];
  const hidden = Math.max(0, rows.length - PREVIEW_ROWS);
  const modeLabel = DICTIONARY_IMPORT_MODES.find((m) => m.id === mode)?.label ?? mode;

  return (
    <Modal
      open
      size="lg"
      onClose={onClose}
      title="Nhập hàng loạt từ tệp"
      footer={applied ? <Button onClick={onClose}>Đóng</Button> : (
        <>
          <Button variant="ghost" onClick={onClose}>Huỷ</Button>
          {plan == null ? (
            <Button disabled={!file || run.isPending} onClick={() => run.mutate(true)}>
              {run.isPending ? "Đang đọc tệp…" : "Xem trước"}
            </Button>
          ) : (
            <Button disabled={writable === 0 || run.isPending} onClick={() => run.mutate(false)}>
              {run.isPending ? "Đang nhập…" : `Xác nhận nhập ${writable} dòng`}
            </Button>
          )}
        </>
      )}
    >
      <div className="flex flex-col gap-3 text-sm text-ink">
        <div className="flex flex-col gap-1">
          <label htmlFor="kb-dict-import-file" className="text-xs font-medium text-ink">Tệp danh sách</label>
          <input
            id="kb-dict-import-file"
            type="file"
            accept={ACCEPT}
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setPlan(null);
              setError("");
            }}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
          <p className="text-xs text-muted">
            CSV hoặc Excel. Viết tắt: <code>từ | nghĩa</code>. Bộ đồng nghĩa: <code>từ ; từ ; từ</code>.
            Khi trùng: <strong>{modeLabel}</strong> (đổi ở ô “Khi trùng nghĩa đang dùng”). Dòng mới vào Đề xuất.
          </p>
        </div>

        {error && <ErrorNote message={error} />}

        {applied && (
          <div className="rounded-xl bg-status-ok-bg px-3 py-2 text-status-ok" role="status">
            <p className="font-semibold">Đã nhập tệp: ghi {applied.written} dòng.</p>
            <p className="mt-1 text-xs">
              {summary?.new ?? 0} mục mới vào hàng Đề xuất · {summary?.overwrite ?? 0} mục ghi đè / gộp (có hiệu
              lực ngay) · {applied.skipped} dòng bỏ qua · {applied.errors} dòng lỗi.
            </p>
          </div>
        )}

        {summary && !applied && (
          <p className="rounded-xl bg-card-2 px-3 py-2">
            <span className="font-semibold">{plan?.filename}</span> · {summary.total} dòng: {summary.new} thêm mới ·{" "}
            {summary.overwrite} ghi đè/gộp · {summary.skip} bỏ qua · {summary.error} lỗi.
          </p>
        )}

        {plan && rows.length > 0 && (
          <div className="max-h-80 overflow-auto rounded-xl border border-line">
            <table className="w-full min-w-[40rem] text-left text-xs">
              <caption className="sr-only">Xem trước từng dòng của tệp nhập từ điển</caption>
              <thead className="bg-card-2 uppercase text-muted">
                <tr>
                  <th scope="col" className="px-3 py-2">Dòng</th>
                  <th scope="col" className="px-3 py-2">Nội dung</th>
                  <th scope="col" className="px-3 py-2">Kết quả</th>
                  <th scope="col" className="px-3 py-2">Lý do</th>
                </tr>
              </thead>
              <tbody>
                {rows.slice(0, PREVIEW_ROWS).map((row) => {
                  const action = dictionaryImportActionLabel(row.action);
                  return (
                    <tr key={row.line} className="border-t border-line-soft align-top">
                      <td className="px-3 py-2 text-muted">{row.line}</td>
                      <td className="px-3 py-2 font-mono">{row.text || "—"}</td>
                      <td className="px-3 py-2"><Badge className={action.cls}>{action.text}</Badge></td>
                      <td className="px-3 py-2 text-muted">{rowReason(row)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {hidden > 0 && (
              <p className="border-t border-line-soft px-3 py-2 text-xs text-muted">
                … và {hidden} dòng nữa (lỗi và ghi đè đã hiện ở trên).
              </p>
            )}
          </div>
        )}

        {plan && writable === 0 && !applied && (
          <p className="text-xs text-muted">Không có dòng nào để nhập: tệp chỉ gồm dòng bỏ qua hoặc lỗi.</p>
        )}
      </div>
    </Modal>
  );
}
