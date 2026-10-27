/**
 * Thao tác của MỘT bước duyệt: duyệt / sửa / huỷ từng câu · phát hành cả văn bản.
 *
 * Tách khỏi `FaqApprovalBar.tsx` khi R-13 thêm biểu ngữ D-A2 + trạng thái "không ai
 * quyết được" vào đó (file đã ở đúng trần 300 LOC, rules.md §6.2). Ranh giới tách
 * theo đúng chỗ R-13 chạm: **chọn/chẩn đoán bước** ở `FaqApprovalBar`, **thi hành
 * quyết định của bước** ở đây. Không đổi hành vi nào khi tách.
 *
 * Nút của một câu = `row.allowed_actions` của server (spec kb-doc-faq-lifecycle R-12);
 * `granularity` của bước quyết định duyệt từng câu (`per_question`) hay phát hành cả bộ
 * FAQ của một văn bản (`per_document`, `can_act` của bước).
 */
import { useState } from "react";
import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { faqStatusLabel, faqStatusTone, kbFaqApi } from "@/lib/kbFaqApi";
import type { KbApprovalQueue, KbApprovalStage, KbFaq } from "@/lib/kbFaqTypes";
import { Badge, Button } from "@/components/ui";
import { FaqRowActions } from "@/components/kb/FaqRowActions";
import { readWriteError, useFaqRefresh } from "@/components/kb/FaqGateFlow";

export interface ApprovalActionProps {
  /** Mở form sửa FAQ (nút chỉ hiện khi `allowed_actions` có `edit`). */
  onEdit?: (faqId: number, row?: KbFaq) => void;
  /**
   * @deprecated spec kb-doc-faq-lifecycle R-3: chuỗi 2 cấp không trả FAQ về Cấp 1 —
   * không còn nút "Yêu cầu chỉnh sửa". Giữ trong kiểu để nơi gọi cũ vẫn biên dịch.
   */
  onRequestChanges?: (faq: KbFaq) => void;
}

/** Nhãn văn bản nguồn — nhãn do API trả, FE không tự cắt chuỗi. */
export function docLabel(row: KbFaq): string {
  return row.doc_code || row.document_title || `Văn bản #${row.source_document_id ?? "—"}`;
}

/** Làm mới mọi thứ một quyết định duyệt chạm tới: hàng chờ, danh sách FAQ, nhật ký. */
export function useRefreshApproval(): () => void {
  return useFaqRefresh();
}

/** Nhãn trạng thái FAQ — dùng lại thang màu/nhãn chung, không tự đặt. */
export function FaqStatusBadge({ status }: { status: string }) {
  return <Badge className={faqStatusTone(status)}>{faqStatusLabel(status)}</Badge>;
}

/**
 * Thao tác trên MỘT câu ở bước `per_question` — CÙNG nút với cây/tab FAQ
 * (`FaqRowActions`): tập nút đến từ `row.allowed_actions` của hàng chờ (server), không
 * từ `stage.can_act`; mọi lần ghi mang `row_version` (spec kb-doc-faq-lifecycle D-12).
 */
export function QuestionActions({ row, stage, onEdit }: ApprovalActionProps & {
  row: KbFaq; stage: KbApprovalStage;
}) {
  return <FaqRowActions row={row} finalStage={stage.is_final} onEdit={onEdit} />;
}

/**
 * `row_version` của các câu MÀN ĐANG HIỆN của một văn bản ở bước này — đọc từ cache
 * hàng chờ (đúng bản người duyệt đã thấy), để phát hành cả văn bản vẫn chặn được ghi
 * đè (409 `STALE_VERSION`). Không có trong cache ⇒ đọc lại hàng chờ của văn bản.
 */
async function documentRowVersions(
  qc: QueryClient, stageKey: string, documentId: number,
): Promise<Record<number, number>> {
  const out: Record<number, number> = {};
  const collect = (rows: KbFaq[]) => rows
    .filter((r) => r.source_document_id === documentId && r.row_version != null)
    .forEach((r) => { out[r.id] = r.row_version as number; });
  for (const [key, data] of qc.getQueriesData<KbApprovalQueue>({ queryKey: ["kb", "approval", "queue"] })) {
    if (key.at(-1) === stageKey && data) collect(data.faq);
  }
  if (Object.keys(out).length === 0) {
    collect((await kbFaqApi.approvalQueue({ stage: stageKey, document_id: documentId })).faq);
  }
  return out;
}

/** Phát hành cả bộ FAQ của một văn bản — chỉ ở bước `per_document`. */
export function DocumentRelease({ stage, documentId, label, count }: {
  stage: KbApprovalStage; documentId: number | null; label: string; count: number;
}) {
  const refresh = useRefreshApproval();
  const qc = useQueryClient();
  const [error, setError] = useState("");

  const release = useMutation({
    // Gửi kèm `stage` của ĐÚNG bước màn đang hiện: bỏ trống thì backend tự chọn
    // bước thấp nhất người này được quyết — không phải cái người dùng đang nhìn.
    mutationFn: async () => kbFaqApi.approveDocument(documentId as number, {
      stage: stage.stage_key,
      row_versions: await documentRowVersions(qc, stage.stage_key, documentId as number),
    }),
    onMutate: () => setError(""), onSuccess: refresh,
    onError: (err) => {
      const failure = readWriteError(err, "Không phát hành được văn bản này.");
      if (failure.stale) refresh();
      setError(failure.message);
    },
  });

  return (
    <div className="flex flex-wrap items-center gap-2 border-t border-line-soft bg-card-2 px-4 py-2">
      <span className="text-sm font-medium text-ink">{label}</span>
      <span className="text-xs text-muted">{count} câu đang chờ</span>
      {stage.can_act && documentId != null && (
        <Button
          className="ml-auto px-3 py-1 text-xs" disabled={release.isPending}
          onClick={() => release.mutate()}
          aria-label={`${stage.is_final ? "Phát hành" : "Duyệt"} văn bản ${label}`}
        >
          {stage.is_final ? "Phát hành văn bản" : "Duyệt cả văn bản"}
        </Button>
      )}
      {error && <p className="w-full text-xs text-status-err">{error}</p>}
    </div>
  );
}
