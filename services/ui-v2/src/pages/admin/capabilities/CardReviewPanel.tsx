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
  CARD_KIND_LABEL, CARD_STATUS_LABEL, capabilitiesApi, capabilityErrorMessage, capabilityKeys,
  type CardKind, type CardStatus,
} from "@/lib/capabilitiesApi";
import { CardReviewItem } from "./CardReviewItem";
import { FilterTabs } from "./reviewShared";
import { t, type MessageDescriptor } from "@/lib/i18n";
import { CAP_MSG as M } from "./capabilities.messages";

type StatusFilter = CardStatus | "";
const STATUS_FILTERS: { id: StatusFilter; message: MessageDescriptor }[] = [
  { id: "draft", message: CARD_STATUS_LABEL.draft.message },
  { id: "approved", message: CARD_STATUS_LABEL.approved.message },
  { id: "retired", message: CARD_STATUS_LABEL.retired.message },
  { id: "", message: M.all },
];

function CoverageBanner() {
  const q = useQuery({ queryKey: capabilityKeys.coverage, queryFn: () => capabilitiesApi.coverage() });
  if (q.isError) return <ErrorNote message={capabilityErrorMessage(q.error, t(M.coverageError))} />;
  if (!q.data) return null;
  const { missing_examples: missing, uncovered_cards: uncovered } = q.data;
  if (missing.length === 0 && uncovered.length === 0) {
    return <SavedNote message={t(M.coverageOk)} />;
  }
  return (
    <div role="status" className="rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn">
      {uncovered.length > 0 && <p>{t(M.uncovered, { n: uncovered.length, list: uncovered.join(", ") })}</p>}
      {missing.length > 0 && <p>{t(M.missingExamples, { n: missing.length, list: missing.join(", ") })}</p>}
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
      setMessage(t(M.generated));
    },
  });
  const items = useMemo(() => {
    const all = cards.data?.pages.flatMap((p) => p.items) ?? [];
    return kind ? all.filter((c) => c.kind === kind) : all;
  }, [cards.data, kind]);
  return (
    <section className="flex flex-col gap-4" aria-labelledby="cards-heading">
      <h2 id="cards-heading" className="sr-only">{t(M.tabCards)}</h2>
      <CoverageBanner />
      <div className="flex flex-wrap items-end justify-between gap-3">
        <FilterTabs label={t(M.statusFilterLabel)} options={STATUS_FILTERS.map((o) => ({ id: o.id, label: t(o.message) }))} value={status}
          onChange={(v) => { setStatus(v); setMessage(""); }} />
        <div className="flex flex-wrap items-end gap-3">
          <Field label={t(M.kind)} id="cards-kind">
            <SelectInput id="cards-kind" value={kind} onChange={(e) => setKind(e.target.value as CardKind | "")}>
              <option value="">{t(M.anyKind)}</option>
              {(Object.keys(CARD_KIND_LABEL) as CardKind[]).map((k) => (
                <option key={k} value={k}>{t(CARD_KIND_LABEL[k])}</option>
              ))}
            </SelectInput>
          </Field>
          <Button variant="ghost" disabled={generate.isPending} onClick={() => generate.mutate()}>
            {t(M.generate)}
          </Button>
        </div>
      </div>
      <SavedNote message={message} />
      {generate.isError && <ErrorNote message={capabilityErrorMessage(generate.error, t(M.generateFailed))} />}
      {cards.isLoading && <Spinner label={t(M.loadingCards)} />}
      {cards.isError && <ErrorNote message={capabilityErrorMessage(cards.error, t(M.cardsError))} />}
      {cards.isSuccess && items.length === 0 && (
        <EmptyState title={t(M.noCards)}
          hint={status === "draft" ? t(M.noCardsHint) : undefined} />
      )}
      {items.map((c) => <CardReviewItem key={c.id} card={c} onMessage={setMessage} />)}
      {cards.hasNextPage && (
        <Button variant="ghost" className="self-center" disabled={cards.isFetchingNextPage} onClick={() => cards.fetchNextPage()}>
          {t(M.loadMore)}
        </Button>
      )}
    </section>
  );
}
