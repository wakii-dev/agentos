/**
 * Thẻ cảnh báo trùng (spec work-intake T-17, R-15, §Design "Kiểm trùng"; không có trong prototype — bảng lệch #8,
 * OQ-14: cùng kiểu `.wi-card`, đầu danh sách). Ba trạng thái theo kết quả server:
 *  - có ứng viên (ok + possible/strong): "Khác, vẫn gửi" (bắt buộc ghi khác ở điểm nào — AD-24), "Dùng quy trình
 *    có sẵn" (ứng viên quy trình), "Gộp vào phiếu này" (ứng viên phiếu, AD-29);
 *  - không thấy (ok + none): thẻ đã xong, không cần chọn;
 *  - chưa kiểm được (unavailable): chỉ "Vẫn gửi, nhờ team kiểm giúp".
 * Đã trả lời cho ĐÚNG `check_id` ⇒ thẻ xong (`duplicateAckPending`). Nút "Xem phiếu 6 RÕ" không bị chặn.
 * Thẻ cần chọn (có ứng viên / chưa kiểm được) mang dấu `*`: BE `submit` chặn khi chưa trả lời (#3332);
 * 6 câu hỏi lại không bắt buộc nên không có dấu.
 * "Dùng quy trình có sẵn" / "Gộp vào phiếu này" khoá phiếu không quay lại được (AD-29: withdrawn / duplicate) ⇒ hỏi
 * xác nhận trước (`ConfirmDialog`, portal ngoài `.wi-root`). Trạng thái ứng viên hiện bằng nhãn (phiếu: nhãn trạng
 * thái phiếu; quy trình: nhãn trạng thái quy trình), không in mã máy. Sau lần gửi đầu (`need_info`) không còn
 * "Gộp vào phiếu này" (D30: `merge_into` chỉ trước khi gửi).
 */
import { useState } from "react";
import { ConfirmDialog } from "@/components/sessions/ConfirmDialog";
import { ReqMark } from "@/components/workIntake/FieldMarks";
import { statusLabel } from "@/components/workIntake/workIntakePortal";
import { duplicateAckPending } from "@/components/workIntake/workIntakeModel";
import { defineMessages, t } from "@/lib/i18n";
import { workflowStatusLabel } from "@/lib/labels";
import type {
  DuplicateCandidate, DuplicateCheck, WorkIntakeDuplicateAck, WorkIntakeDuplicateAckPost,
} from "@/lib/workIntakeTypes";

const MSG = defineMessages({
  from: { id: "work.intake.dup-card.from", defaultMessage: "Kiểm tra việc đã có", description: "Nhãn nguồn của thẻ trùng (cùng vị trí nhãn nguồn câu hỏi)" },
  found: { id: "work.intake.dup-card.found", defaultMessage: "Việc này có thể đã có người làm hoặc đã có quy trình. Anh/chị xem trước khi gửi:", description: "Câu của thẻ trùng khi có ứng viên" },
  foundStrong: { id: "work.intake.dup-card.found-strong", defaultMessage: "Việc này rất giống một việc đã có. Anh/chị xem trước khi gửi:", description: "Câu của thẻ trùng khi mức trùng mạnh" },
  none: { id: "work.intake.dup-card.none", defaultMessage: "Chưa thấy việc nào giống việc này trên AgentOS.", description: "Câu của thẻ trùng khi không thấy ứng viên" },
  unavailable: { id: "work.intake.dup-card.unavailable", defaultMessage: "Chưa kiểm được việc này đã có chưa.", description: "Câu của thẻ trùng khi kiểm trùng lỗi (degrade)" },
  candidate: { id: "work.intake.dup-card.candidate", defaultMessage: "{name} · {unit} · {status}{pct, select, none {} other { · giống {pct}%}}", description: "Một ứng viên trùng; {pct} = % giống hoặc 'none'" },
  workflow: { id: "work.intake.dup-card.kind.workflow", defaultMessage: "quy trình", description: "Loại ứng viên: quy trình đã có" },
  intake: { id: "work.intake.dup-card.kind.intake", defaultMessage: "phiếu", description: "Loại ứng viên: phiếu đăng ký khác" },
  different: { id: "work.intake.dup-card.choice.different", defaultMessage: "Khác, vẫn gửi", description: "Lựa chọn: việc này khác ứng viên, vẫn gửi" },
  differentNote: { id: "work.intake.dup-card.choice.different-note", defaultMessage: "Khác ở điểm nào?", description: "Nhãn/gợi ý ô bắt buộc khi chọn 'Khác, vẫn gửi' (AD-24)" },
  differentSend: { id: "work.intake.dup-card.choice.different-send", defaultMessage: "Xác nhận khác", description: "Nút gửi lựa chọn 'Khác, vẫn gửi' kèm ghi chú" },
  useExisting: { id: "work.intake.dup-card.choice.use-existing-named", defaultMessage: "Dùng quy trình có sẵn: {name}", description: "Lựa chọn: dùng quy trình ứng viên; {name} = tên quy trình" },
  mergeInto: { id: "work.intake.dup-card.choice.merge-into-named", defaultMessage: "Gộp vào phiếu này: {name}", description: "Lựa chọn: gộp vào phiếu ứng viên; {name} = tên phiếu" },
  useExistingTitle: { id: "work.intake.dup-card.confirm.use-existing.title", defaultMessage: "Dùng quy trình có sẵn?", description: "Tiêu đề hộp xác nhận dùng quy trình ứng viên (AD-29)" },
  useExistingBody: { id: "work.intake.dup-card.confirm.use-existing.body", defaultMessage: "Phiếu này sẽ được rút (không gửi cho team AI nữa) và anh/chị được đưa tới quy trình \"{name}\". Không mở lại phiếu được.", description: "Nội dung hộp xác nhận dùng quy trình ứng viên; {name} = tên quy trình" },
  useExistingOk: { id: "work.intake.dup-card.confirm.use-existing.ok", defaultMessage: "Rút phiếu, dùng quy trình", description: "Nút đồng ý dùng quy trình ứng viên" },
  mergeTitle: { id: "work.intake.dup-card.confirm.merge-into.title", defaultMessage: "Gộp vào phiếu đã có?", description: "Tiêu đề hộp xác nhận gộp vào phiếu ứng viên (AD-29)" },
  mergeBody: { id: "work.intake.dup-card.confirm.merge-into.body", defaultMessage: "Phiếu này sẽ được đánh dấu trùng với phiếu \"{name}\" và không gửi riêng nữa; phiếu kia nhận thêm một lượt cần. Không mở lại phiếu được.", description: "Nội dung hộp xác nhận gộp vào phiếu ứng viên; {name} = tên phiếu" },
  mergeOk: { id: "work.intake.dup-card.confirm.merge-into.ok", defaultMessage: "Gộp phiếu", description: "Nút đồng ý gộp vào phiếu ứng viên" },
  sendAnyway: { id: "work.intake.dup-card.choice.send-anyway", defaultMessage: "Vẫn gửi, nhờ team kiểm giúp", description: "Lựa chọn khi chưa kiểm được trùng" },
  acked: { id: "work.intake.dup-card.acked", defaultMessage: "Đã ghi nhận lựa chọn của anh/chị.", description: "Thẻ trùng đã trả lời" },
});

/** Trạng thái ứng viên ⇒ nhãn (phiếu: vốn từ trạng thái phiếu; quy trình: vốn từ `workflows.status`). */
/** Thẻ đòi người gửi chọn trước khi xác nhận phiếu (BE `WorkIntakeDuplicateAckRequired`); "không thấy" thì không. */
export const duplicateNeedsChoice = (check: DuplicateCheck | null): boolean =>
  check !== null && (check.status === "unavailable" || (check.status === "ok" && check.level !== "none"));
export const candidateStatus = (c: DuplicateCandidate): string =>
  (c.kind === "workflow" ? workflowStatusLabel(c.status) : statusLabel(c.status));

function CandidateLine({ c }: { c: DuplicateCandidate }) {
  const pct = c.similarity === null ? "none" : String(Math.round(c.similarity * 100));
  return (
    <li>
      <span className="wi-opt">{t(c.kind === "workflow" ? MSG.workflow : MSG.intake)}</span>{" "}
      {t(MSG.candidate, { name: c.name, unit: c.tenant_name ?? c.tenant_id, status: candidateStatus(c), pct })}
    </li>
  );
}

export function DuplicateCard({ check, ack, busy, canMerge = true, onAck }: {
  check: DuplicateCheck | null;
  ack: WorkIntakeDuplicateAck | null;
  busy: boolean;
  /** Phiếu chưa gửi lần nào (`isPreSubmit`, D30): sau đó BE không nhận `merge_into` ⇒ không hiện "Gộp vào phiếu này". */
  canMerge?: boolean;
  onAck: (body: WorkIntakeDuplicateAckPost) => void;
}) {
  const [noting, setNoting] = useState(false);
  const [note, setNote] = useState("");
  const [asking, setAsking] = useState<DuplicateCandidate | null>(null);
  if (check === null) return null;
  const pending = duplicateAckPending(check, ack);
  const hasCandidates = check.status === "ok" && check.level !== "none";
  const text = check.status === "unavailable" ? MSG.unavailable : !hasCandidates ? MSG.none : check.level === "strong" ? MSG.foundStrong : MSG.found;
  const send = (choice: WorkIntakeDuplicateAckPost["choice"], extra: Partial<WorkIntakeDuplicateAckPost> = {}) =>
    onAck({ check_id: check.check_id, choice, ...extra });
  return (
    <div className={`wi-card${pending ? "" : " wi-done"}`} data-testid="wi-dup-card">
      <div className="wi-from">{t(MSG.from)}</div>
      <div className="wi-ask-q">{check.note?.trim() || t(text)}{duplicateNeedsChoice(check) ? <> <ReqMark /></> : null}</div>
      {hasCandidates && (
        <ul className="wi-next" style={{ marginBottom: 12 }}>
          {check.candidates.map((c) => <CandidateLine key={`${c.kind}:${c.ref}`} c={c} />)}
        </ul>
      )}
      {pending && hasCandidates && (
        <div className="wi-chips">
          <button type="button" className="wi-chip" aria-pressed={noting} disabled={busy} onClick={() => setNoting(true)}>{t(MSG.different)}</button>
          {check.candidates.filter((c) => canMerge || c.kind === "workflow").map((c) => (
            <button
              key={`${c.kind}:${c.ref}`} type="button" className="wi-chip" disabled={busy}
              onClick={() => setAsking(c)}
            >
              {t(c.kind === "workflow" ? MSG.useExisting : MSG.mergeInto, { name: c.name })}
            </button>
          ))}
        </div>
      )}
      {pending && hasCandidates && noting && (
        <>
          <input type="text" value={note} placeholder={t(MSG.differentNote)} aria-label={t(MSG.differentNote)} onChange={(e) => setNote(e.target.value)} />
          <button
            type="button" className="wi-btn wi-sm" style={{ marginTop: 10 }} disabled={busy || note.trim() === ""}
            onClick={() => send("proceed_different", { note: note.trim() })}
          >{t(MSG.differentSend)}</button>
        </>
      )}
      {pending && check.status === "unavailable" && (
        <div className="wi-chips">
          <button type="button" className="wi-chip" disabled={busy} onClick={() => send("proceed_different")}>{t(MSG.sendAnyway)}</button>
        </div>
      )}
      {!pending && ack && <p className="wi-note" style={{ margin: 0 }}>{t(MSG.acked)}</p>}
      <ConfirmDialog
        open={asking !== null}
        title={t(asking?.kind === "workflow" ? MSG.useExistingTitle : MSG.mergeTitle)}
        confirmLabel={t(asking?.kind === "workflow" ? MSG.useExistingOk : MSG.mergeOk)}
        onClose={() => setAsking(null)}
        onConfirm={() => { if (asking) send(asking.kind === "workflow" ? "use_existing" : "merge_into", { target_ref: asking.ref }); }}
      >
        {t(asking?.kind === "workflow" ? MSG.useExistingBody : MSG.mergeBody, { name: asking?.name ?? "" })}
      </ConfirmDialog>
    </div>
  );
}
