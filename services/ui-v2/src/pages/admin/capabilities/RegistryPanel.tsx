/**
 * "Danh mục năng lực" (T-4): những gì router có thể giao việc tới trong chuỗi — quy trình,
 * nhân viên số, kỹ năng, công cụ — đọc từ `GET /capabilities/registry` (đã lọc theo quyền của
 * chính người xem). Chỉ đọc; lọc theo loại là tham số server `?kind=`.
 */
import { useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { AdminTable } from "@/components/admin/adminUi";
import {
  capabilitiesApi, capabilityErrorMessage, capabilityKeys, type RegistryKind,
} from "@/lib/capabilitiesApi";
import { FilterTabs } from "./reviewShared";
import { t, type MessageDescriptor } from "@/lib/i18n";
import { CAP_MSG as M } from "./capabilities.messages";

type KindFilter = RegistryKind | "";
const KIND_TEXT: Record<RegistryKind, MessageDescriptor> = {
  workflow: M.kindWorkflow, worker: M.kindWorker, skill: M.kindSkill, tool: M.kindTool,
};
const KIND_FILTERS: { id: KindFilter; message: MessageDescriptor }[] = [
  { id: "", message: M.all },
  { id: "workflow", message: KIND_TEXT.workflow },
  { id: "worker", message: KIND_TEXT.worker },
  { id: "skill", message: KIND_TEXT.skill },
  { id: "tool", message: KIND_TEXT.tool },
];

export function RegistryPanel() {
  const [kind, setKind] = useState<KindFilter>("");
  const q = useInfiniteQuery({
    queryKey: capabilityKeys.registry(kind),
    queryFn: ({ pageParam }) => capabilitiesApi.registry({ kind: kind || undefined, cursor: pageParam }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.has_more ? last.next_cursor : undefined),
  });
  const items = q.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <section className="flex flex-col gap-4" aria-labelledby="registry-heading">
      <h2 id="registry-heading" className="text-base font-semibold text-ink">{t(M.tabRegistry)}</h2>
      <FilterTabs label={t(M.kindFilterLabel)} options={KIND_FILTERS.map((o) => ({ id: o.id, label: t(o.message) }))}
        value={kind} onChange={setKind} />
      {q.isLoading && <Spinner label={t(M.loadingRegistry)} />}
      {q.isError && <ErrorNote message={capabilityErrorMessage(q.error, t(M.registryError))} />}
      {q.isSuccess && items.length === 0 && <EmptyState title={t(M.registryEmpty)} />}
      {items.length > 0 && (
        <AdminTable caption={t(M.tabRegistry)}
          columns={[t(M.colCapability), t(M.colKind), t(M.colVersion), t(M.colInputs), t(M.colStatus)]}>
          {items.map((i) => (
            <tr key={`${i.kind}:${i.id}`} className="border-t border-line-soft align-top">
              <td className="px-4 py-3 text-ink" data-i18n="user-content">{i.name}<p className="text-xs text-muted">{i.purpose}</p></td>
              <td className="px-4 py-3 text-muted">{t(KIND_TEXT[i.kind])}</td>
              <td className="break-all px-4 py-3 text-xs text-muted">{i.ref}</td>
              <td className="px-4 py-3 text-xs text-muted">{i.inputs.map((x) => x.name).join(", ") || "—"}</td>
              <td className="px-4 py-3 text-muted">{i.status}</td>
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
