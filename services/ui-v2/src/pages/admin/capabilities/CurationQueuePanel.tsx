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
import { t } from "@/lib/i18n";
import { CAP_MSG as M } from "./capabilities.messages";

function SuggestionActions({ item, onDone }: { item: Suggestion; onDone: (m: string) => void }) {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: capabilityKeys.curation });
  const approve = useMutation({
    mutationFn: () => capabilitiesApi.approveSuggestion(item.event_id),
    onSuccess: (r) => { refresh(); onDone(t(M.addedExample, { text: item.text, label: r.label })); },
  });
  const reject = useMutation({
    mutationFn: (reason: string) => capabilitiesApi.rejectSuggestion(item.event_id, reason),
    onSuccess: () => { refresh(); onDone(t(M.rejectedCard, { name: item.text })); },
  });
  const error = approve.error ?? reject.error;
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-start gap-2">
        <Button disabled={approve.isPending} onClick={() => approve.mutate()}
          aria-label={t(M.addExampleAria, { text: item.text })}>
          {t(M.addExample)}
        </Button>
        <RejectControl id={`reject-sg-${item.event_id}`} subject={t(M.suggestionSubject, { text: item.text })}
          pending={reject.isPending} onReject={(reason) => reject.mutate(reason)} />
      </div>
      {error && <ErrorNote message={capabilityErrorMessage(error, t(M.actionFailed))} />}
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
      <h2 id="curation-heading" className="text-base font-semibold text-ink">{t(M.tabCuration)}</h2>
      <p className="text-sm text-muted">{t(M.curationIntro)}</p>
      <SavedNote message={message} />
      {q.isLoading && <Spinner label={t(M.loadingQueue)} />}
      {q.isError && <ErrorNote message={capabilityErrorMessage(q.error, t(M.queueError))} />}
      {q.isSuccess && items.length === 0 && <EmptyState title={t(M.queueEmpty)} />}
      {items.length > 0 && (
        <AdminTable caption={t(M.queueCaption)}
          columns={[t(M.colUserText), t(M.colLabel), t(M.colSignal), t(M.colActions)]}>
          {items.map((s) => (
            <tr key={s.event_id} className="border-t border-line-soft align-top">
              <td className="px-4 py-3 text-ink"><span data-i18n="user-content">{s.text}</span><p className="text-xs text-muted">{fmtDateTime(s.created_at)}</p></td>
              <td className="break-all px-4 py-3 text-muted">{s.label}</td>
              <td className="px-4 py-3">
                {s.verdict === "corrected" ? (
                  <Badge className="bg-status-warn-bg text-status-warn">{t(M.corrected, { target: s.routed_target ?? "—" })}</Badge>
                ) : (
                  <Badge className="bg-status-ok-bg text-status-ok">{t(M.confirmed)}</Badge>
                )}
              </td>
              <td className="px-4 py-3"><SuggestionActions item={s} onDone={setMessage} /></td>
            </tr>
          ))}
        </AdminTable>
      )}
      {q.hasNextPage && (
        <Button variant="ghost" className="self-center" disabled={q.isFetchingNextPage} onClick={() => q.fetchNextPage()}>
          {t(M.loadMore)}
        </Button>
      )}
    </section>
  );
}
