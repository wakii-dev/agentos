/**
 * Bộ ca hồi quy của đơn vị (spec kb-learning-loop R-3, OQ-1/OQ-2) — `GET /kb/regression/cases`.
 * Sửa kỳ vọng (PATCH) qua `RegressionCaseDialog`; "Gỡ khỏi bộ" = DELETE (soft delete, ca giữ lại
 * ở trạng thái "Đã gỡ"), có hộp xác nhận. Câu đã che dữ liệu cá nhân; không sửa được chữ.
 */
import { useState } from "react";
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { kbLearningApi } from "@/lib/kbLearningApi";
import type { KbRegressionCase, KbUnansweredGroupDef } from "@/lib/kbLearningTypes";
import { fmtDateTime } from "@/lib/format";
import { expectedKindLabel, groupLabel, learningErrorMessage } from "@/lib/kbLearningLabels";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { RegressionCaseDialog } from "@/components/kb/RegressionCaseDialog";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  active: { id: "kb.regression-cases-section.active", defaultMessage: "Đang dùng", description: "Lọc trạng thái ca kiểm" },
  retired: { id: "kb.regression-cases-section.retired", defaultMessage: "Đã gỡ", description: "Lọc trạng thái ca kiểm" },
  all: { id: "kb.regression-cases-section.all", defaultMessage: "Tất cả", description: "Lọc trạng thái ca kiểm" },
  retireError: { id: "kb.regression-cases-section.retire-error", defaultMessage: "Không gỡ được ca kiểm.", description: "Lỗi" },
  title: { id: "kb.regression-cases-section.title", defaultMessage: "Bộ ca kiểm", description: "Tiêu đề" },
  filter: { id: "kb.regression-cases-section.filter", defaultMessage: "Lọc theo trạng thái ca", description: "aria-label" },
  loading: { id: "kb.regression-cases-section.loading", defaultMessage: "Đang tải bộ ca kiểm…", description: "Spinner" },
  loadError: { id: "kb.regression-cases-section.load-error", defaultMessage: "Không tải được bộ ca kiểm.", description: "Lỗi" },
  emptyTitle: { id: "kb.regression-cases-section.empty-title", defaultMessage: "Chưa có ca kiểm nào", description: "Rỗng" },
  emptyHint: { id: "kb.regression-cases-section.empty-hint", defaultMessage: "Ở \"Danh sách câu\", bấm \"Đánh dấu ca kiểm\" trên một câu để đưa nó vào bộ chạy lại hằng đêm.", description: "Rỗng" },
  caption: { id: "kb.regression-cases-section.caption", defaultMessage: "Bộ ca kiểm hồi quy", description: "Caption" },
  colCase: { id: "kb.regression-cases-section.col-case", defaultMessage: "Ca", description: "Tiêu đề cột" },
  colQ: { id: "kb.regression-cases-section.col-q", defaultMessage: "Câu hỏi (đã che)", description: "Tiêu đề cột" },
  colExpected: { id: "kb.regression-cases-section.col-expected", defaultMessage: "Kỳ vọng", description: "Tiêu đề cột" },
  colGroup: { id: "kb.regression-cases-section.col-group", defaultMessage: "Nhóm gốc", description: "Tiêu đề cột" },
  colBy: { id: "kb.regression-cases-section.col-by", defaultMessage: "Tạo bởi", description: "Tiêu đề cột" },
  colActions: { id: "kb.regression-cases-section.col-actions", defaultMessage: "Thao tác", description: "Tiêu đề cột" },
  doc: { id: "kb.regression-cases-section.doc", defaultMessage: "Văn bản", description: "Tên mặc định văn bản" },
  retiredAt: { id: "kb.regression-cases-section.retired-at", defaultMessage: "Đã gỡ {at}", description: "Badge ca đã gỡ" },
  editAria: { id: "kb.regression-cases-section.edit-aria", defaultMessage: "Sửa kỳ vọng ca #{id}", description: "aria-label" },
  edit: { id: "kb.regression-cases-section.edit", defaultMessage: "Sửa kỳ vọng", description: "Nút" },
  retireAria: { id: "kb.regression-cases-section.retire-aria", defaultMessage: "Gỡ ca #{id} khỏi bộ", description: "aria-label" },
  retire: { id: "kb.regression-cases-section.retire", defaultMessage: "Gỡ khỏi bộ", description: "Nút" },
  more: { id: "kb.regression-cases-section.more", defaultMessage: "Xem thêm", description: "Nút" },
  retireTitle: { id: "kb.regression-cases-section.retire-title", defaultMessage: "Gỡ ca #{id} khỏi bộ?", description: "Tiêu đề hộp thoại" },
  back: { id: "kb.regression-cases-section.back", defaultMessage: "Quay lại", description: "Nút" },
  retireNote: { id: "kb.regression-cases-section.retire-note", defaultMessage: "Ca không còn được chạy lại hằng đêm. Kết quả các lần chạy cũ vẫn giữ.", description: "Ghi chú" },
});

type CaseStatus = "active" | "retired" | "all";
const STATUS_FILTERS: { id: CaseStatus; label: string }[] = [
  { id: "active", get label(): string { return t(MSG.active); } },
  { id: "retired", get label(): string { return t(MSG.retired); } },
  { id: "all", get label(): string { return t(MSG.all); } },
];

export function RegressionCasesSection({ groups }: { groups: readonly KbUnansweredGroupDef[] }) {
  const qc = useQueryClient();
  const [status, setStatus] = useState<CaseStatus>("active");
  const [editing, setEditing] = useState<KbRegressionCase | null>(null);
  const [retiring, setRetiring] = useState<KbRegressionCase | null>(null);
  const [error, setError] = useState("");

  const cases = useInfiniteQuery({
    queryKey: ["kb", "regression", "cases", status],
    queryFn: ({ pageParam }) => kbLearningApi.listCases(status, pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => (last.has_more ? last.next_cursor ?? undefined : undefined),
  });
  const retire = useMutation({
    mutationFn: (id: number) => kbLearningApi.retireCase(id),
    onMutate: () => setError(""),
    onSuccess: () => { setRetiring(null); void qc.invalidateQueries({ queryKey: ["kb", "regression", "cases"] }); },
    onError: (err) => setError(learningErrorMessage(err, t(MSG.retireError))),
  });
  const rows = (cases.data?.pages ?? []).flatMap((p) => p.cases);

  return (
    <section aria-labelledby="kb-regression-cases" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <h3 id="kb-regression-cases" className="text-sm font-semibold text-ink">{t(MSG.title)}</h3>
        <div role="group" aria-label={t(MSG.filter)} className="flex gap-1">
          {STATUS_FILTERS.map((f) => (
            <Button key={f.id} variant={status === f.id ? "primary" : "ghost"} className="px-3 py-1 text-xs"
              aria-pressed={status === f.id} onClick={() => setStatus(f.id)}>
              {f.label}
            </Button>
          ))}
        </div>
      </div>
      {error && <ErrorNote message={error} />}
      {cases.isLoading && <Spinner label={t(MSG.loading)} />}
      {cases.isError && <ErrorNote message={learningErrorMessage(cases.error, t(MSG.loadError))} />}
      {!cases.isLoading && !cases.isError && rows.length === 0 && (
        <EmptyState title={t(MSG.emptyTitle)}
          hint={t(MSG.emptyHint)} />
      )}
      {rows.length > 0 && (
        <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[56rem] text-left text-sm">
            <caption className="sr-only">{t(MSG.caption)}</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                <th scope="col" className="px-4 py-3">{t(MSG.colCase)}</th>
                <th scope="col" className="px-4 py-3">{t(MSG.colQ)}</th>
                <th scope="col" className="px-4 py-3">{t(MSG.colExpected)}</th>
                <th scope="col" className="px-4 py-3">{t(MSG.colGroup)}</th>
                <th scope="col" className="px-4 py-3">{t(MSG.colBy)}</th>
                <th scope="col" className="px-4 py-3">{t(MSG.colActions)}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className="border-t border-line-soft align-top">
                  <td className="px-4 py-3 text-xs text-muted">#{c.id}</td>
                  <td className="px-4 py-3 text-ink" data-i18n="user-content">{c.question_redacted}</td>
                  <td className="px-4 py-3 text-xs text-ink">
                    <p>{expectedKindLabel(c.expected_kind)}</p>
                    {c.expected_document_id != null && (
                      <p className="text-muted">{c.expected_document_title || t(MSG.doc)} · #{c.expected_document_id}</p>
                    )}
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">{groupLabel(c.source_group, groups)}</td>
                  <td className="px-4 py-3 text-xs text-muted">
                    <p>{c.created_by}</p>
                    <p>{fmtDateTime(c.created_at)}</p>
                  </td>
                  <td className="px-4 py-3">
                    {c.status === "retired" ? (
                      <Badge className="bg-card-2 text-muted">{t(MSG.retiredAt, { at: fmtDateTime(c.retired_at) })}</Badge>
                    ) : (
                      <div className="flex gap-2">
                        <Button variant="ghost" className="px-2 py-1 text-xs" onClick={() => setEditing(c)}
                          aria-label={t(MSG.editAria, { id: c.id })}>{t(MSG.edit)}</Button>
                        <Button variant="danger" className="px-2 py-1 text-xs" onClick={() => setRetiring(c)}
                          aria-label={t(MSG.retireAria, { id: c.id })}>{t(MSG.retire)}</Button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {cases.hasNextPage && (
        <Button variant="ghost" className="self-start" disabled={cases.isFetchingNextPage}
          onClick={() => void cases.fetchNextPage()}>
          {t(MSG.more)}
        </Button>
      )}

      {editing && <RegressionCaseDialog target={{ mode: "edit", case: editing }} onClose={() => setEditing(null)} />}
      {retiring && (
        <Modal
          open onClose={() => setRetiring(null)} title={t(MSG.retireTitle, { id: retiring.id })}
          footer={
            <>
              <Button variant="ghost" onClick={() => setRetiring(null)}>{t(MSG.back)}</Button>
              <Button variant="danger" disabled={retire.isPending} onClick={() => retire.mutate(retiring.id)}>
                {t(MSG.retire)}
              </Button>
            </>
          }
        >
          <p className="text-sm text-ink" data-i18n="user-content">{retiring.question_redacted}</p>
          <p className="mt-2 text-xs text-muted">{t(MSG.retireNote)}</p>
          {error && <div className="mt-2"><ErrorNote message={error} /></div>}
        </Modal>
      )}
    </section>
  );
}
