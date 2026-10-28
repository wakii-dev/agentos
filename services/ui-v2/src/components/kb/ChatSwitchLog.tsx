/**
 * "Nhật ký bật / tắt" (spec kb-doc-faq-lifecycle v2 R-40 #7): mỗi lần tắt / bật / sửa
 * thông báo một dòng — ai, lúc nào, lý do / ghi chú. Mới nhất trước, phân trang **cursor**
 * (api-contract §3): "Xem thêm" xin trang sau bằng đúng `next_cursor` của trang trước.
 */
import { useInfiniteQuery } from "@tanstack/react-query";
import { fmtDateTime } from "@/lib/format";
import { kbChatSwitchApi } from "@/lib/kbChatSwitchApi";
import {
  CHAT_SWITCH_COPY as COPY, CHAT_SWITCH_KEYS, CHAT_SWITCH_LOG_ACTION_LABEL,
} from "@/lib/kbChatSwitchLabels";
import { configErrorMessage } from "@/components/kb/LifecycleConfigShared";
import { Badge, Button, ErrorNote, Spinner } from "@/components/ui";

export function ChatSwitchLog() {
  const log = useInfiniteQuery({
    queryKey: CHAT_SWITCH_KEYS.log,
    queryFn: ({ pageParam }) => kbChatSwitchApi.listLog({ cursor: pageParam }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.has_more ? last.next_cursor ?? undefined : undefined),
  });
  const entries = (log.data?.pages ?? []).flatMap((p) => p.entries);

  return (
    <section aria-labelledby="kb-chat-switch-log" className="flex flex-col gap-2">
      <h2 id="kb-chat-switch-log" className="text-base font-semibold text-ink">{COPY.logTitle}</h2>
      {log.isLoading && <Spinner label="Đang tải nhật ký…" />}
      {log.isError && !log.isFetchNextPageError && (
        <ErrorNote message={configErrorMessage(log.error, "Không tải được nhật ký.")} />
      )}
      {log.isSuccess && entries.length === 0 && <p className="text-sm text-muted">Chưa có thao tác nào.</p>}
      {entries.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-line">
          <table className="w-full text-left text-sm">
            <thead className="bg-card-2 text-xs text-muted">
              <tr>
                <th scope="col" className="px-3 py-2">Thời điểm</th>
                <th scope="col" className="px-3 py-2">Thao tác</th>
                <th scope="col" className="px-3 py-2">Người thực hiện</th>
                <th scope="col" className="px-3 py-2">Lý do / ghi chú</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((e) => {
                const label = CHAT_SWITCH_LOG_ACTION_LABEL[e.action] ?? { text: e.action, cls: "bg-card-2 text-muted" };
                return (
                  <tr key={e.id} className="border-t border-line">
                    <td className="px-3 py-2 text-xs text-ink">{fmtDateTime(e.created_at)}</td>
                    <td className="px-3 py-2"><Badge className={label.cls}>{label.text}</Badge></td>
                    <td className="px-3 py-2 text-xs text-ink">{e.actor}</td>
                    <td className="px-3 py-2 text-xs text-muted">{e.reason || e.note || "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {log.isFetchNextPageError && <ErrorNote message="Không tải được trang nhật ký tiếp theo." />}
      {log.hasNextPage && (
        <Button
          variant="ghost"
          className="self-start text-xs"
          onClick={() => void log.fetchNextPage()}
          disabled={log.isFetchingNextPage}
        >
          {log.isFetchingNextPage ? "Đang tải…" : "Xem thêm"}
        </Button>
      )}
    </section>
  );
}
