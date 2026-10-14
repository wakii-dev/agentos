/**
 * Tab "Văn bản": danh sách + trạng thái + phạm vi + khoảng hiệu lực, và gỡ (archive).
 * Gỡ là soft-delete (R-02): bản ghi vẫn xem được ở đây, chỉ không còn được retrieve.
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Archive } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { audienceLabel, docStatusLabel, effectiveWindow } from "@/lib/kbLabels";
import type { KbDocument } from "@/lib/kbTypes";
import { Badge, EmptyState, ErrorNote, Spinner } from "@/components/ui";

export function DocumentsTable({
  documents, loading, error,
}: { documents: KbDocument[]; loading: boolean; error: unknown }) {
  const qc = useQueryClient();
  const archive = useMutation({
    mutationFn: (id: number) => kbApi.archiveDocument(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["kb", "documents"] }),
  });

  if (loading) return <Spinner label="Đang tải danh sách văn bản…" />;
  if (error) return <ErrorNote message="Không tải được danh sách văn bản — có thể bạn thiếu quyền kb.admin." />;
  if (documents.length === 0) {
    return <EmptyState title="Chưa có văn bản" hint="Tải văn bản đầu tiên lên bằng biểu mẫu phía trên." />;
  }

  return (
    <div className="overflow-x-auto rounded-2xl border border-line">
      <table className="w-full min-w-[56rem] text-left text-sm">
        <caption className="sr-only">Danh sách văn bản trong kho</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            <th scope="col" className="px-4 py-3">Văn bản</th>
            <th scope="col" className="px-4 py-3">Trạng thái</th>
            <th scope="col" className="px-4 py-3">Phạm vi áp dụng</th>
            <th scope="col" className="px-4 py-3">Hiệu lực</th>
            <th scope="col" className="px-4 py-3">Quyền xem</th>
            <th scope="col" className="px-4 py-3">Thao tác</th>
          </tr>
        </thead>
        <tbody>
          {documents.map((d) => {
            const status = docStatusLabel(d.status);
            return (
              <tr key={d.id} className="border-t border-line-soft align-top">
                <td className="px-4 py-3">
                  <p className="font-medium text-ink">{d.title}</p>
                  <p className="text-xs text-muted">
                    #{d.id}
                    {d.doc_code ? ` · ${d.doc_code}` : ""}
                    {d.version != null ? ` · bản ${d.version}` : ""}
                    {d.chunk_count ? ` · ${d.chunk_count} đoạn` : ""}
                  </p>
                </td>
                <td className="px-4 py-3">
                  <Badge className={status.cls}>{status.text}</Badge>
                  {d.error_code && <p className="mt-1 text-xs text-status-err">{d.error_code}</p>}
                </td>
                <td className="px-4 py-3">
                  {d.scopes.length === 0 ? (
                    <span className="text-xs text-status-warn">Chưa khai phạm vi</span>
                  ) : (
                    <span className="flex flex-wrap gap-1">
                      {d.scopes.map((s) => (
                        <Badge key={s.id} className="bg-status-info-bg text-status-info">{s.label}</Badge>
                      ))}
                    </span>
                  )}
                </td>
                <td className="px-4 py-3 text-xs text-muted">{effectiveWindow(d.effective_from, d.effective_to)}</td>
                <td className="px-4 py-3 text-xs text-muted">{audienceLabel(d.audience)}</td>
                <td className="px-4 py-3">
                  {d.status !== "archived" && (
                    <button
                      type="button"
                      onClick={() => archive.mutate(d.id)}
                      disabled={archive.isPending}
                      className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-semibold text-muted transition hover:bg-status-err-bg hover:text-status-err focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
                    >
                      <Archive className="h-3.5 w-3.5" aria-hidden="true" />
                      Gỡ
                    </button>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {archive.isError && <div className="p-3"><ErrorNote message="Không gỡ được văn bản — vui lòng thử lại." /></div>}
    </div>
  );
}
