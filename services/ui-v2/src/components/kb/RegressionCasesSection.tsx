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

type CaseStatus = "active" | "retired" | "all";
const STATUS_FILTERS: { id: CaseStatus; label: string }[] = [
  { id: "active", label: "Đang dùng" },
  { id: "retired", label: "Đã gỡ" },
  { id: "all", label: "Tất cả" },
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
    onError: (err) => setError(learningErrorMessage(err, "Không gỡ được ca kiểm.")),
  });
  const rows = (cases.data?.pages ?? []).flatMap((p) => p.cases);

  return (
    <section aria-labelledby="kb-regression-cases" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <h3 id="kb-regression-cases" className="text-sm font-semibold text-ink">Bộ ca kiểm</h3>
        <div role="group" aria-label="Lọc theo trạng thái ca" className="flex gap-1">
          {STATUS_FILTERS.map((f) => (
            <Button key={f.id} variant={status === f.id ? "primary" : "ghost"} className="px-3 py-1 text-xs"
              aria-pressed={status === f.id} onClick={() => setStatus(f.id)}>
              {f.label}
            </Button>
          ))}
        </div>
      </div>
      {error && <ErrorNote message={error} />}
      {cases.isLoading && <Spinner label="Đang tải bộ ca kiểm…" />}
      {cases.isError && <ErrorNote message={learningErrorMessage(cases.error, "Không tải được bộ ca kiểm.")} />}
      {!cases.isLoading && !cases.isError && rows.length === 0 && (
        <EmptyState title="Chưa có ca kiểm nào"
          hint={'Ở "Danh sách câu", bấm "Đánh dấu ca kiểm" trên một câu để đưa nó vào bộ chạy lại hằng đêm.'} />
      )}
      {rows.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[56rem] text-left text-sm">
            <caption className="sr-only">Bộ ca kiểm hồi quy</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                <th scope="col" className="px-4 py-3">Ca</th>
                <th scope="col" className="px-4 py-3">Câu hỏi (đã che)</th>
                <th scope="col" className="px-4 py-3">Kỳ vọng</th>
                <th scope="col" className="px-4 py-3">Nhóm gốc</th>
                <th scope="col" className="px-4 py-3">Tạo bởi</th>
                <th scope="col" className="px-4 py-3">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className="border-t border-line-soft align-top">
                  <td className="px-4 py-3 text-xs text-muted">#{c.id}</td>
                  <td className="px-4 py-3 text-ink">{c.question_redacted}</td>
                  <td className="px-4 py-3 text-xs text-ink">
                    <p>{expectedKindLabel(c.expected_kind)}</p>
                    {c.expected_document_id != null && (
                      <p className="text-muted">{c.expected_document_title || "Văn bản"} · #{c.expected_document_id}</p>
                    )}
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">{groupLabel(c.source_group, groups)}</td>
                  <td className="px-4 py-3 text-xs text-muted">
                    <p>{c.created_by}</p>
                    <p>{fmtDateTime(c.created_at)}</p>
                  </td>
                  <td className="px-4 py-3">
                    {c.status === "retired" ? (
                      <Badge className="bg-card-2 text-muted">Đã gỡ {fmtDateTime(c.retired_at)}</Badge>
                    ) : (
                      <div className="flex gap-2">
                        <Button variant="ghost" className="px-2 py-1 text-xs" onClick={() => setEditing(c)}
                          aria-label={`Sửa kỳ vọng ca #${c.id}`}>Sửa kỳ vọng</Button>
                        <Button variant="danger" className="px-2 py-1 text-xs" onClick={() => setRetiring(c)}
                          aria-label={`Gỡ ca #${c.id} khỏi bộ`}>Gỡ khỏi bộ</Button>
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
          Xem thêm
        </Button>
      )}

      {editing && <RegressionCaseDialog target={{ mode: "edit", case: editing }} onClose={() => setEditing(null)} />}
      {retiring && (
        <Modal
          open onClose={() => setRetiring(null)} title={`Gỡ ca #${retiring.id} khỏi bộ?`}
          footer={
            <>
              <Button variant="ghost" onClick={() => setRetiring(null)}>Quay lại</Button>
              <Button variant="danger" disabled={retire.isPending} onClick={() => retire.mutate(retiring.id)}>
                Gỡ khỏi bộ
              </Button>
            </>
          }
        >
          <p className="text-sm text-ink">{retiring.question_redacted}</p>
          <p className="mt-2 text-xs text-muted">Ca không còn được chạy lại hằng đêm. Kết quả các lần chạy cũ vẫn giữ.</p>
          {error && <div className="mt-2"><ErrorNote message={error} /></div>}
        </Modal>
      )}
    </section>
  );
}
