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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  reason: { id: "kb.faq-history-dialog.reason", defaultMessage: "lý do: {v}", description: "Phần lý do vượt cổng; {v} = lý do" },
  verdict: { id: "kb.faq-history-dialog.verdict", defaultMessage: "cổng: {v}", description: "Phần verdict cổng; {v} = verdict" },
  status: { id: "kb.faq-history-dialog.status", defaultMessage: "Trạng thái", description: "Nhãn dòng thông tin" },
  statusValue: { id: "kb.faq-history-dialog.status-value", defaultMessage: "{status} · bản {rev}", description: "Giá trị trạng thái; {status} = nhãn, {rev} = số bản" },
  origin: { id: "kb.faq-history-dialog.origin", defaultMessage: "Nguồn sinh", description: "Nhãn dòng thông tin" },
  modelPrompt: { id: "kb.faq-history-dialog.model-prompt", defaultMessage: "Model / prompt", description: "Nhãn dòng thông tin (phiên bản model / prompt)" },
  manualFaq: { id: "kb.faq-history-dialog.manual-faq", defaultMessage: "— (FAQ thêm lẻ)", description: "Không có model vì FAQ thêm tay" },
  sourceKind: { id: "kb.faq-history-dialog.source-kind", defaultMessage: "Loại nguồn", description: "Nhãn dòng thông tin" },
  document: { id: "kb.faq-history-dialog.document", defaultMessage: "Văn bản", description: "Nhãn dòng thông tin" },
  firstDecision: { id: "kb.faq-history-dialog.first-decision", defaultMessage: "Quyết định đầu", description: "Nhãn dòng thông tin" },
  lastEdit: { id: "kb.faq-history-dialog.last-edit", defaultMessage: "Sửa gần nhất", description: "Nhãn dòng thông tin" },
  cancelInfo: { id: "kb.faq-history-dialog.cancel-info", defaultMessage: "Thông tin huỷ", description: "Nhãn dòng thông tin" },
  cancelBy: { id: "kb.faq-history-dialog.cancel-by", defaultMessage: "Bởi {who}", description: "Phần thông tin huỷ; {who} = ai huỷ" },
  cancelAtPending: { id: "kb.faq-history-dialog.cancel-at-pending", defaultMessage: "ở Chờ duyệt", description: "Huỷ khi FAQ đang Chờ duyệt" },
  cancelAtOpen: { id: "kb.faq-history-dialog.cancel-at-open", defaultMessage: "ở Mở", description: "Huỷ khi FAQ đang Mở" },
  cancelCode: { id: "kb.faq-history-dialog.cancel-code", defaultMessage: "mã {code}", description: "Mã lý do huỷ; {code} = mã" },
  cancelNote: { id: "kb.faq-history-dialog.cancel-note", defaultMessage: "ghi chú: {note}", description: "Ghi chú huỷ; {note} = ghi chú người dùng" },
  cancelRev: { id: "kb.faq-history-dialog.cancel-rev", defaultMessage: "bản bị huỷ: {rev}", description: "Số bản bị huỷ" },
  editedYes: { id: "kb.faq-history-dialog.edited-yes", defaultMessage: "đã sửa trước khi huỷ: Có", description: "Đã sửa trước khi huỷ" },
  editedNo: { id: "kb.faq-history-dialog.edited-no", defaultMessage: "đã sửa trước khi huỷ: Không", description: "Chưa sửa trước khi huỷ" },
  removal: { id: "kb.faq-history-dialog.removal", defaultMessage: "Lý do gỡ", description: "Nhãn dòng thông tin" },
  override: { id: "kb.faq-history-dialog.override", defaultMessage: "Vượt cổng", description: "Nhãn dòng thông tin" },
  yes: { id: "kb.faq-history-dialog.yes", defaultMessage: "Có", description: "Giá trị có" },
  journal: { id: "kb.faq-history-dialog.journal", defaultMessage: "Nhật ký duyệt", description: "Tiêu đề khối nhật ký duyệt" },
  journalCount: { id: "kb.faq-history-dialog.journal-count", defaultMessage: "Nhật ký duyệt ({n})", description: "Tiêu đề nhật ký kèm số dòng" },
  noJournal: { id: "kb.faq-history-dialog.no-journal", defaultMessage: "Chưa có quyết định nào được ghi.", description: "Nhật ký rỗng" },
  system: { id: "kb.faq-history-dialog.system", defaultMessage: "hệ thống", description: "Tác nhân khi không có người" },
  stage: { id: "kb.faq-history-dialog.stage", defaultMessage: " · bước {stage}", description: "Hậu tố tên bước duyệt (giữ dấu cách đầu)" },
  truncated: { id: "kb.faq-history-dialog.truncated", defaultMessage: "Chỉ hiện {n} dòng mới nhất — nhật ký dài hơn.", description: "Nhật ký bị cắt" },
  versions: { id: "kb.faq-history-dialog.versions", defaultMessage: "Các phiên bản", description: "aria-label khối phiên bản" },
  versionsCount: { id: "kb.faq-history-dialog.versions-count", defaultMessage: "Phiên bản ({n})", description: "Tiêu đề khối phiên bản kèm số" },
  noVersions: { id: "kb.faq-history-dialog.no-versions", defaultMessage: "Chưa có phiên bản nào được lưu.", description: "Không có phiên bản" },
  version: { id: "kb.faq-history-dialog.version", defaultMessage: "Bản {rev}", description: "Số phiên bản" },
  q: { id: "kb.faq-history-dialog.q", defaultMessage: "H:", description: "Viết tắt Hỏi" },
  a: { id: "kb.faq-history-dialog.a", defaultMessage: "Đ:", description: "Viết tắt Đáp" },
  title: { id: "kb.faq-history-dialog.title", defaultMessage: "Lịch sử {code}", description: "Tiêu đề hộp thoại; {code} = mã FAQ" },
  close: { id: "kb.faq-history-dialog.close", defaultMessage: "Đóng", description: "Nút đóng" },
  loading: { id: "kb.faq-history-dialog.loading", defaultMessage: "Đang tải lịch sử…", description: "Spinner" },
  loadError: { id: "kb.faq-history-dialog.load-error", defaultMessage: "Không tải được FAQ này.", description: "Lỗi tải FAQ" },
  historyError: { id: "kb.faq-history-dialog.history-error", defaultMessage: "Không tải được lịch sử của FAQ này.", description: "Lỗi tải lịch sử" },
});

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
  return [pick("by"), pick("reason") && t(MSG.reason, { v: pick("reason") }), pick("verdict") && t(MSG.verdict, { v: pick("verdict") })]
    .filter(Boolean).join(" · ");
}

function facts(d: KbFaqDetail): [string, ReactNode][] {
  const out: [string, ReactNode][] = [
    [t(MSG.status), t(MSG.statusValue, { status: faqStatusLabel(d.status), rev: d.revision })],
    [t(MSG.origin), d.origin_kind ? faqOriginKindLabel(d.origin_kind) : d.origin],
    [t(MSG.modelPrompt), d.ai_model_version ? `${d.ai_model_version} · ${d.prompt_version ?? "—"}` : t(MSG.manualFaq)],
    [t(MSG.sourceKind), d.source_kind ?? "—"],
    [t(MSG.document), d.doc_code || d.document_title || "—"],
    [t(MSG.firstDecision), d.first_decided_at
      ? `${faqStatusLabel(d.first_decision ?? "")} · ${fmtDateTime(d.first_decided_at)}` : "—"],
    [t(MSG.lastEdit), d.edited_by ? `${d.edited_by} · ${fmtDateTime(d.edited_at)}` : "—"],
  ];
  if (d.cancel_reason_code) {
    out.push([t(MSG.cancelInfo), [
      t(MSG.cancelBy, { who: faqCancelLevelLabel(d.cancel_by_level) }),
      t(d.cancel_stage === 2 ? MSG.cancelAtPending : MSG.cancelAtOpen),
      t(MSG.cancelCode, { code: d.cancel_reason_code }),
      d.cancel_note ? t(MSG.cancelNote, { note: d.cancel_note }) : "",
      d.cancel_revision != null ? t(MSG.cancelRev, { rev: d.cancel_revision }) : "",
      d.cancel_edited_before == null ? "" : t(d.cancel_edited_before ? MSG.editedYes : MSG.editedNo),
    ].filter(Boolean).join(" · ")]);
  }
  if (d.removal_code) {
    out.push([t(MSG.removal), `${d.removal_code} — ${faqRemovalCodeLabel(d.removal_code)}`
      + (d.removal_note ? `: ${d.removal_note}` : "")]);
  }
  if (d.gate_override) out.push([t(MSG.override), overrideText(d.gate_override) || t(MSG.yes)]);
  return out;
}

function Journal({ h }: { h: KbFaqHistory }) {
  return (
    <section aria-label={t(MSG.journal)}>
      <h4 className="text-sm font-semibold text-ink">{t(MSG.journalCount, { n: h.journal.length })}</h4>
      {h.journal.length === 0 && <p className="text-xs text-muted">{t(MSG.noJournal)}</p>}
      <ol className="mt-2 flex flex-col gap-1">
        {h.journal.map((j) => (
          <li key={j.id} className="rounded-xl border border-line-soft px-3 py-2 text-xs">
            <span className="font-semibold text-ink">{gateDecisionLabel(j.decision)}</span>
            {" · "}{j.actor || t(MSG.system)}{j.actor_role ? ` (${j.actor_role})` : ""}
            {j.stage_label ? t(MSG.stage, { stage: j.stage_label }) : ""}
            {" · "}<span className="text-muted">{fmtDateTime(j.at)}</span>
            {(j.reason_code || j.detail) && (
              <p className="text-muted">{[j.reason_code && gateReasonLabel(j.reason_code), j.detail].filter(Boolean).join(" — ")}</p>
            )}
          </li>
        ))}
      </ol>
      {h.journal_truncated && (
        <p className="mt-1 text-xs text-status-warn">{t(MSG.truncated, { n: h.journal.length })}</p>
      )}
    </section>
  );
}

function Versions({ versions }: { versions: KbFaqHistoryRevision[] }) {
  return (
    <section aria-label={t(MSG.versions)}>
      <h4 className="text-sm font-semibold text-ink">{t(MSG.versionsCount, { n: versions.length })}</h4>
      {versions.length === 0 && <p className="text-xs text-muted">{t(MSG.noVersions)}</p>}
      <ol className="mt-2 flex flex-col gap-2">
        {versions.map((v) => (
          <li key={v.id} className="rounded-xl border border-line-soft p-3">
            <p className="text-xs text-muted">
              <strong className="text-ink">{t(MSG.version, { rev: v.revision })}</strong> · {faqStatusLabel(v.status)}
              {" · "}{v.edited_by || "—"} · {fmtDateTime(v.created_at)}
              {v.note ? ` · ${v.note}` : ""}
            </p>
            <p className="mt-1 text-ink"><span className="font-semibold">{t(MSG.q)}</span> <span data-i18n="user-content">{v.question}</span></p>
            <p className="text-ink"><span className="font-semibold">{t(MSG.a)}</span> <span data-i18n="user-content">{v.answer}</span></p>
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
    <Modal open onClose={onClose} size="lg" title={t(MSG.title, { code })}
      footer={<Button variant="ghost" onClick={onClose}>{t(MSG.close)}</Button>}>
      <div className="flex flex-col gap-4 text-sm">
        {(detail.isLoading || history.isLoading) && <Spinner label={t(MSG.loading)} />}
        {detail.isError && <ErrorNote message={faqErrorMessage(detail.error, t(MSG.loadError))} />}
        {history.isError && (
          <ErrorNote message={faqErrorMessage(history.error, t(MSG.historyError))} />
        )}
        {d && (
          <>
            <div className="rounded-xl bg-card-2 p-3" data-i18n="user-content">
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
