/**
 * UC11 — sửa ngày hiệu lực / hết hiệu lực của một văn bản theo vòng đời (spec
 * kb-doc-faq-lifecycle R-13, BR-07, BR-13).
 *
 * Chỉ gửi ngày ĐÃ ĐỔI (server chỉ kiểm lại ngày đã đổi). BR-07 kiểm trước ở FE để báo
 * sớm; câu của server (`message_vi`, 422 `VALIDATION_ERROR` / 403 `LEAD_ONLY` …) luôn
 * được hiện nguyên văn. Dời ngày hiệu lực sang tương lai khi văn bản đang tra cứu ⇒
 * báo trước "Văn bản sẽ rời tra cứu" (mockup UC11).
 *
 * #2778 (góp ý HR 3.3): văn bản "Bị thay thế" chỉ sửa ngày hết hiệu lực (Cấp 2), được
 * chọn ngày quá khứ; server chặn ngày sau ngày hiệu lực của văn bản thay thế. Ngày hết
 * hiệu lực là ngày đầu tiên văn bản không còn hiệu lực (BR-07), nên được TRÙNG ngày hiệu lực
 * của văn bản thay thế (quyết định B 2026-12-08) — gợi ý dưới ô ngày nói rõ điều đó.
 */
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { docLifecycleLabel } from "@/lib/kbLabels";
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";
import type { KbDocumentDatesInput } from "@/lib/kbLifecycleTypes";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { docWriteError, todayLocal, validateDocDates } from "@/components/kb/DocLifecycleShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  savedState: { id: "kb.doc-dates-dialog.saved-state", defaultMessage: "Đã lưu ngày — văn bản chuyển sang “{state}”.", description: "Kết quả" },
  saved: { id: "kb.doc-dates-dialog.saved", defaultMessage: "Đã lưu ngày.", description: "Kết quả" },
  saveError: { id: "kb.doc-dates-dialog.save-error", defaultMessage: "Không lưu được ngày — vui lòng thử lại.", description: "Lỗi" },
  needFrom: { id: "kb.doc-dates-dialog.need-from", defaultMessage: "Ngày hiệu lực bắt buộc — được chọn ngày quá khứ nhưng không để trống.", description: "Lỗi" },
  title: { id: "kb.doc-dates-dialog.title", defaultMessage: "Sửa ngày hiệu lực", description: "Tiêu đề" },
  titleEnd: { id: "kb.doc-dates-dialog.title-end", defaultMessage: "Sửa ngày hết hiệu lực", description: "Tiêu đề khi văn bản đã bị thay thế" },
  cancel: { id: "kb.doc-dates-dialog.cancel", defaultMessage: "Huỷ", description: "Nút" },
  saving: { id: "kb.doc-dates-dialog.saving", defaultMessage: "Đang lưu…", description: "Đang lưu" },
  save: { id: "kb.doc-dates-dialog.save", defaultMessage: "Lưu ngày", description: "Nút" },
  close: { id: "kb.doc-dates-dialog.close", defaultMessage: "Đóng", description: "Nút" },
  from: { id: "kb.doc-dates-dialog.from", defaultMessage: "Hiệu lực từ *", description: "Nhãn" },
  fromHint: { id: "kb.doc-dates-dialog.from-hint", defaultMessage: "Bắt buộc. Được chọn ngày trong quá khứ.", description: "Gợi ý" },
  to: { id: "kb.doc-dates-dialog.to", defaultMessage: "Hết hiệu lực", description: "Nhãn" },
  toMeaning: { id: "kb.doc-dates-dialog.to-meaning", defaultMessage: "Là ngày đầu tiên văn bản không còn hiệu lực.", description: "Gợi ý: nghĩa của ngày hết hiệu lực (BR-07)" },
  toHint: { id: "kb.doc-dates-dialog.to-hint", defaultMessage: "Phải sau hôm nay và sau ngày hiệu lực.", description: "Gợi ý" },
  clearTo: { id: "kb.doc-dates-dialog.clear-to", defaultMessage: "Bỏ ngày hết hiệu lực (còn hiệu lực vô hạn)", description: "Ô chọn" },
  replacedHint: { id: "kb.doc-dates-dialog.replaced-hint", defaultMessage: "Được chọn ngày quá khứ. Phải sau ngày hiệu lực và không sau ngày hiệu lực của văn bản thay thế.", description: "Gợi ý ngày hết hiệu lực của văn bản bị thay thế" },
  replacedEmpty: { id: "kb.doc-dates-dialog.replaced-empty", defaultMessage: "Văn bản bị thay thế phải có ngày hết hiệu lực — không bỏ trống.", description: "Lỗi: bỏ trống ngày hết hiệu lực của văn bản bị thay thế" },
  replacedNote: { id: "kb.doc-dates-dialog.replaced-note", defaultMessage: "Văn bản đã bị thay thế: chỉ sửa được ngày hết hiệu lực, không đổi trạng thái.", description: "Ghi chú văn bản bị thay thế" },
  leaves: { id: "kb.doc-dates-dialog.leaves", defaultMessage: "Văn bản sẽ rời tra cứu: ngày hiệu lực mới ở tương lai nên văn bản về “Chờ hiệu lực” cho tới ngày đó.", description: "Cảnh báo" },
});

export function DocDatesDialog({
  doc, onClose, onChanged,
}: { doc: KbLifecycleDocument; onClose: () => void; onChanged: () => void }) {
  const fromId = useId();
  const toId = useId();
  const clearId = useId();
  const [from, setFrom] = useState(doc.effective_from ?? "");
  const [to, setTo] = useState(doc.effective_to ?? "");
  const [clearTo, setClearTo] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<string | null>(null);

  const today = todayLocal();
  const replaced = doc.lifecycle_status === "superseded";
  const fromChanged = from !== (doc.effective_from ?? "");
  const toChanged = !clearTo && to !== (doc.effective_to ?? "");
  const nothing = !fromChanged && !toChanged && !(clearTo && doc.effective_to);
  const leavesServing = !!doc.serving && fromChanged && !!from && from > today;

  const save = useMutation({
    mutationFn: () => {
      const body: KbDocumentDatesInput = { row_version: doc.row_version ?? 0 };
      if (fromChanged && from) body.effective_from = from;
      if (clearTo) body.clear_effective_to = true;
      else if (toChanged && to) body.effective_to = to;
      return kbLifecycleApi.editDates(doc.id, body);
    },
    onMutate: () => setError(""),
    onSuccess: (out) => {
      const next = out.result.transition?.to;
      setResult(
        next ? t(MSG.savedState, { state: docLifecycleLabel(next).text }) : t(MSG.saved),
      );
      onChanged();
    },
    onError: (err) => {
      const out = docWriteError(err, t(MSG.saveError));
      setError(out.message);
      if (out.stale) onChanged();
    },
  });

  const submit = () => {
    // v2 R-28: ngày hiệu lực bắt buộc — sửa ngày được chọn quá khứ nhưng không xoá được.
    if (!from && !replaced) {
      setError(t(MSG.needFrom));
      return;
    }
    if (replaced && !to) {
      setError(t(MSG.replacedEmpty));
      return;
    }
    // #2778: văn bản bị thay thế được chọn ngày quá khứ — chỉ còn kiểm "sau ngày hiệu lực".
    const msg = replaced
      ? validateDocDates(from, to, "", toChanged)
      : validateDocDates(from, clearTo ? "" : to, today, toChanged || fromChanged);
    if (msg) {
      setError(msg);
      return;
    }
    save.mutate();
  };

  return (
    <Modal
      open
      onClose={onClose}
      title={t(replaced ? MSG.titleEnd : MSG.title)}
      footer={
        result == null ? (
          <>
            <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
            <Button onClick={submit} disabled={save.isPending || nothing}>
              {save.isPending ? t(MSG.saving) : t(MSG.save)}
            </Button>
          </>
        ) : (
          <Button onClick={onClose}>{t(MSG.close)}</Button>
        )
      }
    >
      <div className="flex flex-col gap-3 text-sm text-ink">
        <p className="font-semibold" data-i18n="user-content">{doc.display_code ? `${doc.display_code} · ` : ""}{doc.title}</p>
        {result == null ? (
          <>
            <Field label={t(MSG.from)} id={fromId} hint={t(MSG.fromHint)}>
              <TextInput id={fromId} type="date" value={from} disabled={replaced}
                onChange={(e) => setFrom(e.target.value)} />
            </Field>
            {replaced && <p className="text-xs text-muted">{t(MSG.replacedNote)}</p>}
            <Field label={t(MSG.to)} id={toId} hint={`${t(MSG.toMeaning)} ${t(replaced ? MSG.replacedHint : MSG.toHint)}`}>
              <TextInput
                id={toId} type="date" value={clearTo ? "" : to} disabled={clearTo}
                onChange={(e) => setTo(e.target.value)}
              />
            </Field>
            {doc.effective_to && !replaced && (
              <label htmlFor={clearId} className="flex items-center gap-2 text-xs text-ink">
                <input id={clearId} type="checkbox" checked={clearTo} onChange={(e) => setClearTo(e.target.checked)} />
                {t(MSG.clearTo)}
              </label>
            )}
            {leavesServing && (
              <p className="rounded-xl bg-status-warn-bg px-3 py-2 text-status-warn" role="status">
                {t(MSG.leaves)}
              </p>
            )}
            {error && <ErrorNote message={error} />}
          </>
        ) : (
          <p className="rounded-xl bg-status-ok-bg px-3 py-2 text-status-ok" role="status">{result}</p>
        )}
      </div>
    </Modal>
  );
}
