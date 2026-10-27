/**
 * Chi tiết + lịch sử MỘT FAQ (spec kb-doc-faq-lifecycle R-18 truy vết nguồn sinh, R-20,
 * R-24 audit, BR-14). Hai nguồn server, không ghép tay:
 *  - `GET /kb/faq/{id}` — thuộc tính truy vết: nguồn sinh, model / prompt, loại nguồn,
 *    quyết định đầu, huỷ (ai · cấp · mã · ghi chú · bản bị huỷ · đã sửa trước khi huỷ),
 *    gỡ, vượt cổng.
 *  - `GET /kb/faq/{id}/history` (`faqHistory`) — các phiên bản + nhật ký duyệt (ai, vai,
 *    bước, quyết định, lý do, lúc), mới nhất trước; nhật ký bị cắt ⇒ màn nói rõ.
 *  - FAQ Huỷ ⇒ so sánh bản gốc ↔ bản bị huỷ (`FaqCompareView`).
 */
import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { faqErrorMessage, faqStatusLabel, kbFaqApi } from "@/lib/kbFaqApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbFaqDetail } from "@/lib/kbFaqTypes";
import type { KbFaqHistory, KbFaqHistoryRevision } from "@/lib/kbLifecycleTypes";
import {
  faqCancelLevelLabel, faqOriginKindLabel, faqRemovalCodeLabel, gateDecisionLabel, gateReasonLabel,
} from "@/lib/kbFaqLabels";
import { fmtDateTime } from "@/lib/format";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { FaqCompareView } from "@/components/kb/FaqCompareView";

/** Bản gốc + bản bị huỷ của một FAQ Huỷ; thiếu dữ liệu ⇒ `null` (không so sánh bịa). */
export function cancelledPair(
  d: KbFaqDetail, revisions: KbFaqHistoryRevision[],
): [KbFaqHistoryRevision, KbFaqHistoryRevision] | null {
  if (d.status !== "rejected" || !d.cancel_reason_code) return null;
  const revs = [...revisions].sort((a, b) => a.revision - b.revision);
  if (revs.length === 0) return null;
  const target = revs.find((r) => r.revision === d.cancel_revision) ?? revs[revs.length - 1];
  return [revs[0], target];
}

function overrideText(o: Record<string, unknown>): string {
  const pick = (k: string) => (typeof o[k] === "string" ? (o[k] as string) : "");
  return [pick("by"), pick("reason") && `lý do: ${pick("reason")}`, pick("verdict") && `cổng: ${pick("verdict")}`]
    .filter(Boolean).join(" · ");
}

function facts(d: KbFaqDetail): [string, ReactNode][] {
  const out: [string, ReactNode][] = [
    ["Trạng thái", `${faqStatusLabel(d.status)} · bản ${d.revision}`],
    ["Nguồn sinh", d.origin_kind ? faqOriginKindLabel(d.origin_kind) : d.origin],
    ["Model / prompt", d.ai_model_version ? `${d.ai_model_version} · ${d.prompt_version ?? "—"}` : "— (FAQ thêm lẻ)"],
    ["Loại nguồn", d.source_kind ?? "—"],
    ["Văn bản", d.doc_code || d.document_title || "—"],
    ["Quyết định đầu", d.first_decided_at
      ? `${faqStatusLabel(d.first_decision ?? "")} · ${fmtDateTime(d.first_decided_at)}` : "—"],
    ["Sửa gần nhất", d.edited_by ? `${d.edited_by} · ${fmtDateTime(d.edited_at)}` : "—"],
  ];
  if (d.cancel_reason_code) {
    out.push(["Thông tin huỷ", [
      `Bởi ${faqCancelLevelLabel(d.cancel_by_level)}`,
      `ở ${d.cancel_stage === 2 ? "Chờ duyệt" : "Mở"}`,
      `mã ${d.cancel_reason_code}`,
      d.cancel_note ? `ghi chú: ${d.cancel_note}` : "",
      d.cancel_revision != null ? `bản bị huỷ: ${d.cancel_revision}` : "",
      d.cancel_edited_before == null ? "" : `đã sửa trước khi huỷ: ${d.cancel_edited_before ? "Có" : "Không"}`,
    ].filter(Boolean).join(" · ")]);
  }
  if (d.removal_code) {
    out.push(["Lý do gỡ", `${d.removal_code} — ${faqRemovalCodeLabel(d.removal_code)}`
      + (d.removal_note ? `: ${d.removal_note}` : "")]);
  }
  if (d.gate_override) out.push(["Vượt cổng", overrideText(d.gate_override) || "Có"]);
  return out;
}

function Journal({ h }: { h: KbFaqHistory }) {
  return (
    <section aria-label="Nhật ký duyệt">
      <h4 className="text-sm font-semibold text-ink">Nhật ký duyệt ({h.journal.length})</h4>
      {h.journal.length === 0 && <p className="text-xs text-muted">Chưa có quyết định nào được ghi.</p>}
      <ol className="mt-2 flex flex-col gap-1">
        {h.journal.map((j) => (
          <li key={j.id} className="rounded-xl border border-line-soft px-3 py-2 text-xs">
            <span className="font-semibold text-ink">{gateDecisionLabel(j.decision)}</span>
            {" · "}{j.actor || "hệ thống"}{j.actor_role ? ` (${j.actor_role})` : ""}
            {j.stage_label ? ` · bước ${j.stage_label}` : ""}
            {" · "}<span className="text-muted">{fmtDateTime(j.at)}</span>
            {(j.reason_code || j.detail) && (
              <p className="text-muted">{[j.reason_code && gateReasonLabel(j.reason_code), j.detail].filter(Boolean).join(" — ")}</p>
            )}
          </li>
        ))}
      </ol>
      {h.journal_truncated && (
        <p className="mt-1 text-xs text-status-warn">Chỉ hiện {h.journal.length} dòng mới nhất — nhật ký dài hơn.</p>
      )}
    </section>
  );
}

function Versions({ versions }: { versions: KbFaqHistoryRevision[] }) {
  return (
    <section aria-label="Các phiên bản">
      <h4 className="text-sm font-semibold text-ink">Phiên bản ({versions.length})</h4>
      {versions.length === 0 && <p className="text-xs text-muted">Chưa có phiên bản nào được lưu.</p>}
      <ol className="mt-2 flex flex-col gap-2">
        {versions.map((v) => (
          <li key={v.id} className="rounded-xl border border-line-soft p-3">
            <p className="text-xs text-muted">
              <strong className="text-ink">Bản {v.revision}</strong> · {faqStatusLabel(v.status)}
              {" · "}{v.edited_by || "—"} · {fmtDateTime(v.created_at)}
              {v.note ? ` · ${v.note}` : ""}
            </p>
            <p className="mt-1 text-ink"><span className="font-semibold">H:</span> {v.question}</p>
            <p className="text-ink"><span className="font-semibold">Đ:</span> {v.answer}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function FaqHistoryDialog({ faqId, code, onClose }: {
  faqId: number; code: string; onClose: () => void;
}) {
  const detail = useQuery({ queryKey: ["kb", "faq", faqId], queryFn: () => kbFaqApi.getFaq(faqId) });
  const history = useQuery({
    queryKey: ["kb", "faq", faqId, "history"],
    queryFn: () => kbLifecycleApi.faqHistory(faqId),
  });
  const d = detail.data;
  const h = history.data;
  const pair = d && h ? cancelledPair(d, h.revisions) : null;
  const versions = [...(h?.revisions ?? [])].sort((a, b) => b.revision - a.revision);

  return (
    <Modal open onClose={onClose} size="lg" title={`Lịch sử ${code}`}
      footer={<Button variant="ghost" onClick={onClose}>Đóng</Button>}>
      <div className="flex flex-col gap-4 text-sm">
        {(detail.isLoading || history.isLoading) && <Spinner label="Đang tải lịch sử…" />}
        {detail.isError && <ErrorNote message={faqErrorMessage(detail.error, "Không tải được FAQ này.")} />}
        {history.isError && (
          <ErrorNote message={faqErrorMessage(history.error, "Không tải được lịch sử của FAQ này.")} />
        )}
        {d && (
          <>
            <div className="rounded-xl bg-card-2 p-3">
              <p className="font-medium text-ink">{d.question}</p>
              <p className="mt-1 whitespace-pre-wrap text-muted">{d.answer}</p>
            </div>
            <dl className="grid grid-cols-[auto,1fr] gap-x-4 gap-y-1 text-xs">
              {facts(d).map(([k, v]) => (
                <div key={k} className="contents">
                  <dt className="text-muted">{k}</dt>
                  <dd className="text-ink">{v}</dd>
                </div>
              ))}
            </dl>
            {pair && (
              <FaqCompareView original={pair[0]} cancelled={pair[1]} editedBefore={d.cancel_edited_before} />
            )}
          </>
        )}
        {h && <Journal h={h} />}
        {h && <Versions versions={versions} />}
      </div>
    </Modal>
  );
}
