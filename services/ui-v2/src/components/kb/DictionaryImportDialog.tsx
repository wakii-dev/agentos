/**
 * Nhập hàng loạt từ điển từ tệp CSV/XLSX (spec kb-quality-wave-2 **R-18**, #2).
 *
 * Hai bước, không có bước nào ngầm: bấm **Xem trước** gọi `POST
 * /kb/shorthand/import` với `dry_run=true` (thuần đọc, backend không ghi gì) và
 * hiện lại từng dòng đã được hiểu thế nào — thêm mới, **ghi đè nghĩa đang dùng**,
 * đã có nên bỏ qua, hay lỗi kèm **số dòng trong Excel**. Chỉ khi người nhập xác
 * nhận mới gọi lại cùng endpoint với `dry_run=false` để ghi.
 *
 * Vì sao phải có bước xem trước: `update` ghi đè nghĩa Tím ĐANG dùng để hiểu câu
 * hỏi của nhân viên. Nhập một tệp 50 dòng mà im lặng đổi 2 nghĩa cũ là cách làm sai
 * lệch câu trả lời mà không ai thấy. Dòng lỗi được BỎ QUA (đã báo rõ) thay vì chặn
 * cả tệp, và nhập lại cùng tệp không thêm gì (backend idempotent).
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { kbShorthandApi, shorthandImportActionLabel, shorthandKindLabel } from "@/lib/kbShorthandApi";
import type { KbShorthandImportResult, KbShorthandImportRow } from "@/lib/kbShorthandTypes";
import { Badge, Button, ErrorNote } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";

/** Đuôi tệp backend nhận (`_kb_shorthand_import.ALLOWED_SUFFIXES`). */
const ACCEPT = ".csv,.tsv,.txt,.xlsx,.xlsm,.xls";

/** Số dòng hiện trong bảng xem trước — tệp được phép tới 2000 dòng. */
const PREVIEW_ROWS = 50;

/** Dòng cần người xem trước tiên: lỗi, rồi ghi đè, rồi phần còn lại. */
const ROW_PRIORITY: Record<string, number> = { error: 0, update: 1, new: 2, duplicate: 3 };

function sortedForReview(rows: KbShorthandImportRow[]): KbShorthandImportRow[] {
  return [...rows].sort((a, b) =>
    (ROW_PRIORITY[a.action] ?? 9) - (ROW_PRIORITY[b.action] ?? 9) || a.line - b.line);
}

export function DictionaryImportDialog(
  { onClose, conflict = "keep" }: { onClose: () => void; conflict?: "keep" | "upsert" },
) {
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [plan, setPlan] = useState<KbShorthandImportResult | null>(null);
  const [error, setError] = useState("");

  const run = useMutation({
    mutationFn: (dryRun: boolean) => kbShorthandApi.importShorthand(file as File, dryRun, conflict),
    onMutate: () => setError(""),
    onSuccess: (result) => {
      setPlan(result);
      if (!result.dry_run) qc.invalidateQueries({ queryKey: ["kb", "shorthand"] });
    },
    onError: (err) => setError(faqErrorMessage(err, "Không đọc được tệp — vui lòng thử lại.")),
  });

  const summary = plan?.summary;
  const writable = (summary?.new ?? 0) + (summary?.update ?? 0);
  const applied = plan?.applied ?? null;
  const rows = plan ? sortedForReview(plan.rows) : [];
  const hidden = Math.max(0, rows.length - PREVIEW_ROWS);

  return (
    <Modal
      open
      size="lg"
      onClose={onClose}
      title="Nhập từ điển từ tệp"
      footer={
        applied ? (
          <Button onClick={onClose}>Đóng</Button>
        ) : (
          <>
            <Button variant="ghost" onClick={onClose}>Huỷ</Button>
            {plan == null ? (
              <Button disabled={!file || run.isPending} onClick={() => run.mutate(true)}>
                {run.isPending ? "Đang đọc tệp…" : "Xem trước"}
              </Button>
            ) : (
              <Button disabled={writable === 0 || run.isPending} onClick={() => run.mutate(false)}>
                {run.isPending ? "Đang nhập…" : `Nhập ${writable} dòng`}
              </Button>
            )}
          </>
        )
      }
    >
      <div className="flex flex-col gap-3 text-sm text-ink">
        <div className="flex flex-col gap-1">
          <label htmlFor="kb-sh-import-file" className="text-xs font-medium text-ink">
            Tệp danh sách
          </label>
          <input
            id="kb-sh-import-file"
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
            CSV hoặc Excel, tối đa 2000 dòng. Cột cần có: <strong>Thuật ngữ</strong> ·{" "}
            <strong>Nghĩa đầy đủ</strong>; cột tuỳ chọn: <strong>Loại</strong> (viết tắt | đồng nghĩa) ·{" "}
            <strong>Phạm vi</strong> (để trống = đơn vị của bạn) · <strong>Ghi chú</strong>.
          </p>
        </div>

        {error && <ErrorNote message={error} />}

        {/* Đã GHI: nói đúng số thật backend trả, không tự đếm lại từ bảng xem trước. */}
        {applied && (
          <div className="rounded-xl bg-status-ok-bg px-3 py-2 text-status-ok" role="status">
            <p className="font-semibold">Đã nhập {applied.written} mục vào từ điển.</p>
            <p className="mt-1 text-xs">
              Bỏ qua {applied.skipped} dòng đã có · {applied.errors} dòng lỗi không nhập. Các mục mới
              có hiệu lực ngay ở lượt hỏi sau.
            </p>
          </div>
        )}

        {summary && !applied && (
          <div className="rounded-xl bg-card-2 px-3 py-2">
            <p>
              <span className="font-semibold">{plan?.filename}</span> · {summary.total} dòng:{" "}
              {summary.new} thêm mới · {summary.update} ghi đè · {summary.duplicate} đã có ·{" "}
              {summary.error} lỗi.
            </p>
            {summary.update > 0 && (
              <p className="mt-1 text-xs text-status-warn">
                {summary.update} dòng sẽ GHI ĐÈ nghĩa Tím đang dùng — kiểm lại cột “Nghĩa đang dùng”
                trước khi nhập.
              </p>
            )}
            {/* R-24 — số dòng sẽ bị bỏ qua theo policy đã chọn (duplicate + update khi giữ nghĩa cũ). */}
            {summary.would_skip != null && (
              <p className="mt-1 text-xs text-muted">
                {summary.conflict === "upsert"
                  ? `Policy: ghi đè nghĩa đang dùng · sẽ bỏ qua ${summary.would_skip} dòng (chỉ các dòng đã có y nguyên).`
                  : `Policy: giữ nghĩa đang dùng · sẽ bỏ qua ${summary.would_skip} dòng (đã có + dòng trùng nghĩa cũ), ghi ${summary.would_write ?? 0} dòng.`}
              </p>
            )}
            <p className="mt-1 text-xs text-muted">
              Cột đọc được: {Object.entries(plan?.columns ?? {}).map(([k, v]) => `${k} ← “${v}”`).join(" · ")}
            </p>
          </div>
        )}

        {plan && rows.length > 0 && (
          <div className="max-h-80 overflow-auto rounded-xl border border-line">
            <table className="w-full min-w-[40rem] text-left text-xs">
              <caption className="sr-only">Xem trước từng dòng của tệp nhập từ điển</caption>
              <thead className="bg-card-2 uppercase text-muted">
                <tr>
                  <th scope="col" className="px-3 py-2">Dòng</th>
                  <th scope="col" className="px-3 py-2">Thuật ngữ</th>
                  <th scope="col" className="px-3 py-2">Nghĩa đầy đủ</th>
                  <th scope="col" className="px-3 py-2">Loại</th>
                  <th scope="col" className="px-3 py-2">Kết quả</th>
                </tr>
              </thead>
              <tbody>
                {rows.slice(0, PREVIEW_ROWS).map((row) => {
                  const action = shorthandImportActionLabel(row.action);
                  return (
                    <tr key={row.line} className="border-t border-line-soft align-top">
                      <td className="px-3 py-2 text-muted">{row.line}</td>
                      <td className="px-3 py-2 font-medium">{row.term || "—"}</td>
                      <td className="px-3 py-2">
                        {row.expansion || "—"}
                        {row.current_expansion != null && (
                          <p className="mt-0.5 text-muted">
                            Nghĩa đang dùng: {row.current_expansion || "(trống)"}
                          </p>
                        )}
                      </td>
                      <td className="px-3 py-2">{shorthandKindLabel(row.kind)}</td>
                      <td className="px-3 py-2">
                        <Badge className={action.cls}>{action.text}</Badge>
                        {/* Lý do lỗi là câu của backend — hiện nguyên văn, kèm số dòng. */}
                        {row.error && <p className="mt-0.5 text-status-err">{row.error}</p>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {hidden > 0 && (
              <p className="border-t border-line-soft px-3 py-2 text-xs text-muted">
                … và {hidden} dòng nữa (các dòng cần xem — lỗi và ghi đè — đã hiện ở trên).
              </p>
            )}
          </div>
        )}

        {plan && writable === 0 && !applied && (
          <p className="text-xs text-muted">
            Không có dòng nào để nhập: tệp chỉ gồm mục đã có hoặc dòng lỗi.
          </p>
        )}
      </div>
    </Modal>
  );
}
