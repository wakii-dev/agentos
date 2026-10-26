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

type KindFilter = RegistryKind | "";
const KIND_FILTERS: { id: KindFilter; label: string }[] = [
  { id: "", label: "Tất cả" },
  { id: "workflow", label: "Quy trình" },
  { id: "worker", label: "Nhân viên số" },
  { id: "skill", label: "Kỹ năng" },
  { id: "tool", label: "Công cụ" },
];
const KIND_TEXT: Record<RegistryKind, string> = {
  workflow: "Quy trình", worker: "Nhân viên số", skill: "Kỹ năng", tool: "Công cụ",
};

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
      <h2 id="registry-heading" className="text-base font-semibold text-ink">Danh mục năng lực</h2>
      <FilterTabs label="Lọc theo loại năng lực" options={KIND_FILTERS} value={kind} onChange={setKind} />
      {q.isLoading && <Spinner label="Đang tải danh mục…" />}
      {q.isError && <ErrorNote message={capabilityErrorMessage(q.error, "Không tải được danh mục năng lực.")} />}
      {q.isSuccess && items.length === 0 && <EmptyState title="Chưa có năng lực nào trong nhóm này" />}
      {items.length > 0 && (
        <AdminTable caption="Danh mục năng lực" columns={["Năng lực", "Loại", "Phiên bản", "Thông tin cần", "Trạng thái"]}>
          {items.map((i) => (
            <tr key={`${i.kind}:${i.id}`} className="border-t border-line-soft align-top">
              <td className="px-4 py-3 text-ink">{i.name}<p className="text-xs text-muted">{i.purpose}</p></td>
              <td className="px-4 py-3 text-muted">{KIND_TEXT[i.kind]}</td>
              <td className="break-all px-4 py-3 text-xs text-muted">{i.ref}</td>
              <td className="px-4 py-3 text-xs text-muted">{i.inputs.map((x) => x.name).join(", ") || "—"}</td>
              <td className="px-4 py-3 text-muted">{i.status}</td>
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
