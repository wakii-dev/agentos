/**
 * UC11 — sửa ngày hiệu lực / hết hiệu lực của một văn bản theo vòng đời (spec
 * kb-doc-faq-lifecycle R-13, BR-07, BR-13).
 *
 * Chỉ gửi ngày ĐÃ ĐỔI (server chỉ kiểm lại ngày đã đổi). BR-07 kiểm trước ở FE để báo
 * sớm; câu của server (`message_vi`, 422 `VALIDATION_ERROR` / 403 `LEAD_ONLY` …) luôn
 * được hiện nguyên văn. Dời ngày hiệu lực sang tương lai khi văn bản đang tra cứu ⇒
 * báo trước "Văn bản sẽ rời tra cứu" (mockup UC11).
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
        next ? `Đã lưu ngày — văn bản chuyển sang “${docLifecycleLabel(next).text}”.` : "Đã lưu ngày.",
      );
      onChanged();
    },
    onError: (err) => {
      const out = docWriteError(err, "Không lưu được ngày — vui lòng thử lại.");
      setError(out.message);
      if (out.stale) onChanged();
    },
  });

  const submit = () => {
    // v2 R-28: ngày hiệu lực bắt buộc — sửa ngày được chọn quá khứ nhưng không xoá được.
    if (!from) {
      setError("Ngày hiệu lực bắt buộc — được chọn ngày quá khứ nhưng không để trống.");
      return;
    }
    const msg = validateDocDates(from, clearTo ? "" : to, today, toChanged || fromChanged);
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
      title="Sửa ngày hiệu lực"
      footer={
        result == null ? (
          <>
            <Button variant="ghost" onClick={onClose}>Huỷ</Button>
            <Button onClick={submit} disabled={save.isPending || nothing}>
              {save.isPending ? "Đang lưu…" : "Lưu ngày"}
            </Button>
          </>
        ) : (
          <Button onClick={onClose}>Đóng</Button>
        )
      }
    >
      <div className="flex flex-col gap-3 text-sm text-ink">
        <p className="font-semibold">{doc.display_code ? `${doc.display_code} · ` : ""}{doc.title}</p>
        {result == null ? (
          <>
            <Field label="Hiệu lực từ *" id={fromId} hint="Bắt buộc. Được chọn ngày trong quá khứ.">
              <TextInput id={fromId} type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
            </Field>
            <Field label="Hết hiệu lực" id={toId} hint="Phải sau hôm nay và sau ngày hiệu lực.">
              <TextInput
                id={toId} type="date" value={clearTo ? "" : to} disabled={clearTo}
                onChange={(e) => setTo(e.target.value)}
              />
            </Field>
            {doc.effective_to && (
              <label htmlFor={clearId} className="flex items-center gap-2 text-xs text-ink">
                <input id={clearId} type="checkbox" checked={clearTo} onChange={(e) => setClearTo(e.target.checked)} />
                Bỏ ngày hết hiệu lực (còn hiệu lực vô hạn)
              </label>
            )}
            {leavesServing && (
              <p className="rounded-xl bg-status-warn-bg px-3 py-2 text-status-warn" role="status">
                Văn bản sẽ rời tra cứu: ngày hiệu lực mới ở tương lai nên văn bản về “Chờ hiệu lực”
                cho tới ngày đó.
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
