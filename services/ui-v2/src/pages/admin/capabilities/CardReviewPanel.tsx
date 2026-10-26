/**
 * Hàng duyệt thẻ năng lực (T-4b): dải độ phủ (quy trình thiếu câu ví dụ / thiếu thẻ đã duyệt),
 * lọc theo trạng thái (server-side, `?status=`) và loại (trên các trang đã tải), tải thêm theo
 * con trỏ, và nút sinh thẻ cho mọi quy trình đã phát hành + thẻ hệ thống.
 */
import { useMemo, useState } from "react";
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, EmptyState, ErrorNote, Field, Spinner } from "@/components/ui";
import { SavedNote, SelectInput } from "@/components/admin/adminUi";
import {
  CARD_KIND_LABEL, capabilitiesApi, capabilityErrorMessage, capabilityKeys,
  type CardKind, type CardStatus,
} from "@/lib/capabilitiesApi";
import { CardReviewItem } from "./CardReviewItem";
import { FilterTabs } from "./reviewShared";

type StatusFilter = CardStatus | "";
const STATUS_FILTERS: { id: StatusFilter; label: string }[] = [
  { id: "draft", label: "Chờ duyệt" },
  { id: "approved", label: "Đã duyệt" },
  { id: "retired", label: "Đã gỡ" },
  { id: "", label: "Tất cả" },
];

function CoverageBanner() {
  const q = useQuery({ queryKey: capabilityKeys.coverage, queryFn: () => capabilitiesApi.coverage() });
  if (q.isError) return <ErrorNote message={capabilityErrorMessage(q.error, "Không tải được độ phủ.")} />;
  if (!q.data) return null;
  const { missing_examples: missing, uncovered_cards: uncovered } = q.data;
  if (missing.length === 0 && uncovered.length === 0) {
    return <SavedNote message="Mọi quy trình đã phát hành đều có câu ví dụ và thẻ đã duyệt đúng phiên bản đang chạy." />;
  }
  return (
    <div role="status" className="rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn">
      {uncovered.length > 0 && <p>{uncovered.length} quy trình chưa có thẻ đã duyệt cho phiên bản đang chạy: {uncovered.join(", ")}.</p>}
      {missing.length > 0 && <p>{missing.length} quy trình chưa có câu ví dụ nào — router chưa thể giao việc tới: {missing.join(", ")}.</p>}
    </div>
  );
}

export function CardReviewPanel() {
  const qc = useQueryClient();
  const [status, setStatus] = useState<StatusFilter>("draft");
  const [kind, setKind] = useState<CardKind | "">("");
  const [message, setMessage] = useState("");
  const cards = useInfiniteQuery({
    queryKey: capabilityKeys.cards(status),
    queryFn: ({ pageParam }) => capabilitiesApi.listCards({ status: status || undefined, cursor: pageParam }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.has_more ? last.next_cursor : undefined),
  });
  const generate = useMutation({
    mutationFn: () => capabilitiesApi.generate({ system: true }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: capabilityKeys.all });
      setMessage("Đã sinh bản nháp cho các thẻ còn thiếu hoặc đã đổi.");
    },
  });
  const items = useMemo(() => {
    const all = cards.data?.pages.flatMap((p) => p.items) ?? [];
    return kind ? all.filter((c) => c.kind === kind) : all;
  }, [cards.data, kind]);
  return (
    <section className="flex flex-col gap-4" aria-labelledby="cards-heading">
      <h2 id="cards-heading" className="sr-only">Thẻ năng lực</h2>
      <CoverageBanner />
      <div className="flex flex-wrap items-end justify-between gap-3">
        <FilterTabs label="Lọc theo trạng thái" options={STATUS_FILTERS} value={status}
          onChange={(v) => { setStatus(v); setMessage(""); }} />
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Loại" id="cards-kind">
            <SelectInput id="cards-kind" value={kind} onChange={(e) => setKind(e.target.value as CardKind | "")}>
              <option value="">Mọi loại</option>
              {(Object.keys(CARD_KIND_LABEL) as CardKind[]).map((k) => (
                <option key={k} value={k}>{CARD_KIND_LABEL[k]}</option>
              ))}
            </SelectInput>
          </Field>
          <Button variant="ghost" disabled={generate.isPending} onClick={() => generate.mutate()}>
            Sinh thẻ còn thiếu
          </Button>
        </div>
      </div>
      <SavedNote message={message} />
      {generate.isError && <ErrorNote message={capabilityErrorMessage(generate.error, "Không sinh được thẻ.")} />}
      {cards.isLoading && <Spinner label="Đang tải thẻ năng lực…" />}
      {cards.isError && <ErrorNote message={capabilityErrorMessage(cards.error, "Không tải được thẻ năng lực.")} />}
      {cards.isSuccess && items.length === 0 && (
        <EmptyState title="Không có thẻ nào khớp bộ lọc"
          hint={status === "draft" ? "Bấm “Sinh thẻ còn thiếu” để tạo bản nháp từ các quy trình đã phát hành." : undefined} />
      )}
      {items.map((c) => <CardReviewItem key={c.id} card={c} onMessage={setMessage} />)}
      {cards.hasNextPage && (
        <Button variant="ghost" className="self-center" disabled={cards.isFetchingNextPage} onClick={() => cards.fetchNextPage()}>
          Tải thêm
        </Button>
      )}
    </section>
  );
}
