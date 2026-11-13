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
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  current: { id: "kb.dictionary-import-dialog.current", defaultMessage: "nghĩa đang dùng: “{v}”", description: "Nghĩa hiện tại của từ" },
  empty: { id: "kb.dictionary-import-dialog.empty", defaultMessage: "(trống)", description: "Nghĩa rỗng" },
  merge: { id: "kb.dictionary-import-dialog.merge", defaultMessage: "gộp {terms} vào bộ #{id}", description: "Gộp từ vào bộ" },
  set: { id: "kb.dictionary-import-dialog.set", defaultMessage: "bộ #{id}", description: "Tham chiếu bộ" },
  readError: { id: "kb.dictionary-import-dialog.read-error", defaultMessage: "Không đọc được tệp — vui lòng thử lại.", description: "Lỗi đọc tệp" },
  title: { id: "kb.dictionary-import-dialog.title", defaultMessage: "Nhập hàng loạt từ tệp", description: "Tiêu đề hộp thoại" },
  close: { id: "kb.dictionary-import-dialog.close", defaultMessage: "Đóng", description: "Nút đóng" },
  cancel: { id: "kb.dictionary-import-dialog.cancel", defaultMessage: "Huỷ", description: "Nút huỷ" },
  reading: { id: "kb.dictionary-import-dialog.reading", defaultMessage: "Đang đọc tệp…", description: "Đang đọc" },
  preview: { id: "kb.dictionary-import-dialog.preview", defaultMessage: "Xem trước", description: "Nút xem trước" },
  importing: { id: "kb.dictionary-import-dialog.importing", defaultMessage: "Đang nhập…", description: "Đang nhập" },
  confirm: { id: "kb.dictionary-import-dialog.confirm", defaultMessage: "Xác nhận nhập {n} dòng", description: "Nút xác nhận" },
  file: { id: "kb.dictionary-import-dialog.file", defaultMessage: "Tệp danh sách", description: "Nhãn ô tệp" },
  format: { id: "kb.dictionary-import-dialog.format", defaultMessage: "CSV hoặc Excel. Viết tắt: <code>từ | nghĩa</code>. Bộ đồng nghĩa: <code>từ ; từ ; từ</code>. Khi trùng: <b>{mode}</b> (đổi ở ô “Khi trùng nghĩa đang dùng”). Dòng mới vào Đề xuất.", description: "Hướng dẫn định dạng tệp; <code>/<b> là thẻ" },
  done: { id: "kb.dictionary-import-dialog.done", defaultMessage: "Đã nhập tệp: ghi {n} dòng.", description: "Kết quả nhập" },
  doneSummary: { id: "kb.dictionary-import-dialog.done-summary", defaultMessage: "{new} mục mới vào hàng Đề xuất · {overwrite} mục ghi đè / gộp (có hiệu lực ngay) · {skipped} dòng bỏ qua · {errors} dòng lỗi.", description: "Tóm tắt sau nhập" },
  planSummary: { id: "kb.dictionary-import-dialog.plan-summary", defaultMessage: "{total} dòng: {new} thêm mới · {overwrite} ghi đè/gộp · {skip} bỏ qua · {error} lỗi.", description: "Tóm tắt xem trước" },
  caption: { id: "kb.dictionary-import-dialog.caption", defaultMessage: "Xem trước từng dòng của tệp nhập từ điển", description: "Caption" },
  colRow: { id: "kb.dictionary-import-dialog.col-row", defaultMessage: "Dòng", description: "Tiêu đề cột" },
  colContent: { id: "kb.dictionary-import-dialog.col-content", defaultMessage: "Nội dung", description: "Tiêu đề cột" },
  colResult: { id: "kb.dictionary-import-dialog.col-result", defaultMessage: "Kết quả", description: "Tiêu đề cột" },
  colReason: { id: "kb.dictionary-import-dialog.col-reason", defaultMessage: "Lý do", description: "Tiêu đề cột" },
  hidden: { id: "kb.dictionary-import-dialog.hidden", defaultMessage: "… và {n} dòng nữa (lỗi và ghi đè đã hiện ở trên).", description: "Số dòng bị ẩn" },
  nothing: { id: "kb.dictionary-import-dialog.nothing", defaultMessage: "Không có dòng nào để nhập: tệp chỉ gồm dòng bỏ qua hoặc lỗi.", description: "Không có gì để nhập" },
});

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
  if (r.current_expansion != null) parts.push(t(MSG.current, { v: r.current_expansion || t(MSG.empty) }));
  if (r.merge_terms?.length) parts.push(t(MSG.merge, { terms: r.merge_terms.join(", "), id: r.group_id }));
  else if (r.group_id != null) parts.push(`${t(MSG.set, { id: r.group_id })}${r.current_terms?.length ? ` (${r.current_terms.join(" · ")})` : ""}`);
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
    onError: (err) => setError(faqErrorMessage(err, t(MSG.readError))),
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
      title={t(MSG.title)}
      footer={applied ? <Button onClick={onClose}>{t(MSG.close)}</Button> : (
        <>
          <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
          {plan == null ? (
            <Button disabled={!file || run.isPending} onClick={() => run.mutate(true)}>
              {run.isPending ? t(MSG.reading) : t(MSG.preview)}
            </Button>
          ) : (
            <Button disabled={writable === 0 || run.isPending} onClick={() => run.mutate(false)}>
              {run.isPending ? t(MSG.importing) : t(MSG.confirm, { n: writable })}
            </Button>
          )}
        </>
      )}
    >
      <div className="flex flex-col gap-3 text-sm text-ink">
        <div className="flex flex-col gap-1">
          <label htmlFor="kb-dict-import-file" className="text-xs font-medium text-ink">{t(MSG.file)}</label>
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
            {tNode(MSG.format, {
              mode: modeLabel, code: (c) => <code>{c}</code>, b: (c) => <strong>{c}</strong>,
            })}
          </p>
        </div>

        {error && <ErrorNote message={error} />}

        {applied && (
          <div className="rounded-xl bg-status-ok-bg px-3 py-2 text-status-ok" role="status">
            <p className="font-semibold">{t(MSG.done, { n: applied.written })}</p>
            <p className="mt-1 text-xs">
              {t(MSG.doneSummary, {
                new: summary?.new ?? 0, overwrite: summary?.overwrite ?? 0,
                skipped: applied.skipped, errors: applied.errors,
              })}
            </p>
          </div>
        )}

        {summary && !applied && (
          <p className="rounded-xl bg-card-2 px-3 py-2">
            <span className="font-semibold" data-i18n="user-content">{plan?.filename}</span> · {t(MSG.planSummary, {
              total: summary.total, new: summary.new, overwrite: summary.overwrite, skip: summary.skip, error: summary.error,
            })}
          </p>
        )}

        {plan && rows.length > 0 && (
          <div className="max-h-80 scrollbar-ui overflow-auto rounded-xl border border-line">
            <table className="w-full min-w-[40rem] text-left text-xs">
              <caption className="sr-only">{t(MSG.caption)}</caption>
              <thead className="bg-card-2 uppercase text-muted">
                <tr>
                  <th scope="col" className="px-3 py-2">{t(MSG.colRow)}</th>
                  <th scope="col" className="px-3 py-2">{t(MSG.colContent)}</th>
                  <th scope="col" className="px-3 py-2">{t(MSG.colResult)}</th>
                  <th scope="col" className="px-3 py-2">{t(MSG.colReason)}</th>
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
                {t(MSG.hidden, { n: hidden })}
              </p>
            )}
          </div>
        )}

        {plan && writable === 0 && !applied && (
          <p className="text-xs text-muted">{t(MSG.nothing)}</p>
        )}
      </div>
    </Modal>
  );
}
