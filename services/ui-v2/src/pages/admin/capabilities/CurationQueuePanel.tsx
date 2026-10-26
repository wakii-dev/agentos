/**
 * Hàng chờ câu ví dụ (spec R-3): mỗi lượt người dùng đã xác nhận (chọn chip) là một ĐỀ XUẤT —
 * `events.confirm` chỉ ghi ví dụ riêng của người đó. Người duyệt chọn "Thêm làm ví dụ chung"
 * (ghi `origin='curated'` cho cả chuỗi, có kiểm toán) hoặc từ chối kèm lý do.
 */
import { useState } from "react";
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { AdminTable, SavedNote } from "@/components/admin/adminUi";
import { fmtDateTime } from "@/lib/format";
import {
  capabilitiesApi, capabilityErrorMessage, capabilityKeys, type Suggestion,
} from "@/lib/capabilitiesApi";
import { RejectControl } from "./reviewShared";

function SuggestionActions({ item, onDone }: { item: Suggestion; onDone: (m: string) => void }) {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: capabilityKeys.curation });
  const approve = useMutation({
    mutationFn: () => capabilitiesApi.approveSuggestion(item.event_id),
    onSuccess: (r) => { refresh(); onDone(`Đã thêm "${item.text}" làm ví dụ chung của ${r.label}.`); },
  });
  const reject = useMutation({
    mutationFn: (reason: string) => capabilitiesApi.rejectSuggestion(item.event_id, reason),
    onSuccess: () => { refresh(); onDone(`Đã từ chối "${item.text}".`); },
  });
  const error = approve.error ?? reject.error;
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-start gap-2">
        <Button disabled={approve.isPending} onClick={() => approve.mutate()}
          aria-label={`Thêm làm ví dụ chung: ${item.text}`}>
          Thêm làm ví dụ chung
        </Button>
        <RejectControl id={`reject-sg-${item.event_id}`} subject={`đề xuất ${item.text}`}
          pending={reject.isPending} onReject={(reason) => reject.mutate(reason)} />
      </div>
      {error && <ErrorNote message={capabilityErrorMessage(error, "Không thực hiện được.")} />}
    </div>
  );
}

export function CurationQueuePanel() {
  const [message, setMessage] = useState("");
  const q = useInfiniteQuery({
    queryKey: capabilityKeys.curation,
    queryFn: ({ pageParam }) => capabilitiesApi.curation(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.has_more ? last.next_cursor : undefined),
  });
  const items = q.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <section className="flex flex-col gap-4" aria-labelledby="curation-heading">
      <h2 id="curation-heading" className="text-base font-semibold text-ink">Câu ví dụ đề xuất</h2>
      <p className="text-sm text-muted">
        Câu người dùng đã xác nhận khi trò chuyện với nhân viên số. Chỉ khi bạn thêm, câu mới giúp
        router cho mọi người trong chuỗi; câu chứa dữ liệu cá nhân đã được che trước khi lưu.
      </p>
      <SavedNote message={message} />
      {q.isLoading && <Spinner label="Đang tải hàng chờ…" />}
      {q.isError && <ErrorNote message={capabilityErrorMessage(q.error, "Không tải được hàng chờ câu ví dụ.")} />}
      {q.isSuccess && items.length === 0 && <EmptyState title="Không còn câu nào chờ duyệt" />}
      {items.length > 0 && (
        <AdminTable caption="Câu ví dụ đề xuất chờ duyệt" columns={["Câu người dùng", "Nhãn", "Tín hiệu", "Thao tác"]}>
          {items.map((s) => (
            <tr key={s.event_id} className="border-t border-line-soft align-top">
              <td className="px-4 py-3 text-ink">{s.text}<p className="text-xs text-muted">{fmtDateTime(s.created_at)}</p></td>
              <td className="break-all px-4 py-3 text-muted">{s.label}</td>
              <td className="px-4 py-3">
                {s.verdict === "corrected" ? (
                  <Badge className="bg-status-warn-bg text-status-warn">Người dùng chọn lại (router đoán {s.routed_target ?? "—"})</Badge>
                ) : (
                  <Badge className="bg-status-ok-bg text-status-ok">Người dùng xác nhận đúng</Badge>
                )}
              </td>
              <td className="px-4 py-3"><SuggestionActions item={s} onDone={setMessage} /></td>
            </tr>
          ))}
        </AdminTable>
      )}
      {q.hasNextPage && (
        <Button variant="ghost" className="self-center" disabled={q.isFetchingNextPage} onClick={() => q.fetchNextPage()}>
          Tải thêm
        </Button>
      )}
    </section>
  );
}
