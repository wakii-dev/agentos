/**
 * Tab "Nguồn đồng bộ" — danh sách nguồn + đồng bộ ngay + báo cáo lần gần nhất
 * (spec kb-policy-chatbot R-19 · T-15, T-16).
 *
 * Nguồn khai báo (connector) nạp văn bản qua ĐÚNG đường ingest của tệp tải lên,
 * nên ở đây chỉ còn ba việc của người quản trị: khai/sửa cấu hình, bật tắt, và
 * xem báo cáo mỗi lần đồng bộ (ADR-0055 §2 — không có hàng chờ duyệt nên báo cáo
 * là bề mặt giám sát duy nhất).
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, RotateCcw } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { kbSourceApi, syncErrorMessage } from "@/lib/kbSourceApi";
import type { KbSource } from "@/lib/kbSourceTypes";
import { Badge, Card, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { SourceCreateForm } from "@/components/kb/SourceCreateForm";
import { SyncRunReport, formatRunTime } from "@/components/kb/SyncRunReport";

const STATUS_LABEL: Record<string, string> = {
  active: "Đang dùng",
  paused: "Tạm dừng",
  archived: "Đã lưu trữ",
};

function StatusBadge({ status }: { status: string }) {
  const cls = status === "active"
    ? "bg-status-ok-bg text-status-ok"
    : status === "paused" ? "bg-status-warn-bg text-status-warn" : "bg-line-soft text-muted";
  return <Badge className={cls}>{STATUS_LABEL[status] ?? status}</Badge>;
}

function RowAction({ label, onClick, disabled }: { label: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="rounded-lg px-2 py-1 text-xs font-semibold text-accent transition hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
    >
      {label}
    </button>
  );
}

export function SourcesTab() {
  const qc = useQueryClient();
  const [includeArchived, setIncludeArchived] = useState(false);
  const [actionError, setActionError] = useState("");
  const [openRuns, setOpenRuns] = useState<number | null>(null);

  const sources = useQuery({
    queryKey: ["kb", "sources", includeArchived],
    queryFn: () => kbSourceApi.listSources(includeArchived),
  });
  const scopes = useQuery({ queryKey: ["kb", "scopes"], queryFn: () => kbApi.listScopes(false) });
  const runs = useQuery({
    queryKey: ["kb", "sources", "runs", openRuns],
    queryFn: () => kbSourceApi.listRuns(openRuns as number),
    enabled: openRuns !== null,
  });

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["kb", "sources"] });
  };

  const sync = useMutation({
    mutationFn: (sourceId: number) => kbSourceApi.syncNow(sourceId),
    onSuccess: (started) => {
      setActionError("");
      setOpenRuns(started.source_id);
      invalidate();
    },
    onError: (error) => setActionError(syncErrorMessage(error)),
  });

  const patch = useMutation({
    mutationFn: (vars: { id: number; status?: KbSource["status"]; reset_cursor?: boolean }) =>
      kbSourceApi.patchSource(vars.id, { status: vars.status, reset_cursor: vars.reset_cursor }),
    onSuccess: () => {
      setActionError("");
      invalidate();
    },
    onError: (error) => setActionError(syncErrorMessage(error)),
  });

  const rows = sources.data?.sources ?? [];

  return (
    <div className="flex flex-col gap-5">
      <SourceCreateForm
        scopes={(scopes.data ?? []).map((s) => ({ id: s.id, label: s.label }))}
        onCreated={invalidate}
      />

      {sources.data?.trusted_hosts_source === "env" && (
        <Card className="bg-card-2">
          <p className="text-xs leading-5 text-muted">
            Đang bật allowlist host nội bộ cho connector (biến môi trường). Chỉ host trong allowlist
            được gọi qua HTTP thường và địa chỉ nội bộ; địa chỉ loopback và metadata vẫn bị chặn.
          </p>
        </Card>
      )}

      <div className="flex items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-sm text-muted">
          <input
            type="checkbox"
            checked={includeArchived}
            onChange={(e) => setIncludeArchived(e.target.checked)}
            className="h-4 w-4 rounded border-line text-accent focus:ring-accent"
          />
          Gồm nguồn đã lưu trữ
        </label>
        <RowAction label="Tải lại" onClick={invalidate} disabled={sources.isFetching} />
      </div>

      {actionError && <ErrorNote message={actionError} />}
      {sources.isLoading && <Spinner label="Đang tải nguồn…" />}
      {sources.isError && (
        <ErrorNote message="Không tải được danh sách nguồn — có thể bạn thiếu quyền kb.admin." />
      )}
      {!sources.isLoading && rows.length === 0 && (
        <EmptyState
          title="Chưa khai nguồn nào"
          hint="Khai một nguồn REST/JSON để tự động nạp văn bản theo lịch hoặc theo yêu cầu."
        />
      )}

      {!!rows.length && (
        <div className="overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[52rem] text-left text-sm">
            <caption className="sr-only">Danh sách nguồn đồng bộ</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                <th scope="col" className="px-4 py-3">Nguồn</th>
                <th scope="col" className="px-4 py-3">Trạng thái</th>
                <th scope="col" className="px-4 py-3">Đồng bộ gần nhất</th>
                <th scope="col" className="px-4 py-3">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((source) => (
                <tr key={source.id} className="border-t border-line-soft align-top">
                  <td className="px-4 py-3">
                    <p className="font-medium text-ink">{source.name}</p>
                    <p className="text-xs text-muted">
                      #{source.id} · {source.kind} · {source.config?.base_url ?? "—"}
                    </p>
                    <p className="text-xs text-muted">
                      Kho: {source.collection_name}
                      {source.schedule ? ` · lịch: ${source.schedule}` : ""}
                      {source.credential_ref ? " · có xác thực" : ""}
                    </p>
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge status={source.status} />
                    <p className="mt-1 text-xs text-muted">
                      Mốc: {source.sync_cursor ? source.sync_cursor.slice(0, 19) : "chưa có"}
                    </p>
                  </td>
                  <td className="px-4 py-3">
                    <SyncRunReport run={source.last_run} compact />
                    <p className="mt-1 text-xs text-muted">{formatRunTime(source.last_synced_at)}</p>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex flex-col items-start gap-1">
                      <RowAction
                        label={sync.isPending ? "Đang gửi…" : "Đồng bộ ngay"}
                        onClick={() => sync.mutate(source.id)}
                        disabled={sync.isPending || source.status !== "active"}
                      />
                      <RowAction
                        label={openRuns === source.id ? "Ẩn nhật ký" : "Nhật ký"}
                        onClick={() => setOpenRuns(openRuns === source.id ? null : source.id)}
                      />
                      <RowAction
                        label={source.status === "active" ? "Tạm dừng" : "Dùng lại"}
                        onClick={() => patch.mutate({
                          id: source.id,
                          status: source.status === "active" ? "paused" : "active",
                        })}
                        disabled={patch.isPending}
                      />
                      <RowAction
                        label="Đồng bộ lại từ đầu"
                        onClick={() => patch.mutate({ id: source.id, reset_cursor: true })}
                        disabled={patch.isPending}
                      />
                      {source.status !== "archived" && (
                        <RowAction
                          label="Lưu trữ"
                          onClick={() => patch.mutate({ id: source.id, status: "archived" })}
                          disabled={patch.isPending}
                        />
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {openRuns !== null && (
        <Card>
          <div className="flex items-center justify-between gap-3">
            <h3 className="text-base font-semibold text-ink">Nhật ký đồng bộ · nguồn #{openRuns}</h3>
            <div className="flex items-center gap-1">
              <RowAction
                label="Làm mới"
                onClick={() => qc.invalidateQueries({ queryKey: ["kb", "sources", "runs", openRuns] })}
                disabled={runs.isFetching}
              />
              <RefreshCw className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
            </div>
          </div>
          {runs.isLoading && <div className="mt-3"><Spinner label="Đang tải nhật ký…" /></div>}
          {runs.isError && <div className="mt-3"><ErrorNote message="Không tải được nhật ký đồng bộ." /></div>}
          {runs.data?.length === 0 && <p className="mt-3 text-sm text-muted">Chưa có lần đồng bộ nào.</p>}
          <ul className="mt-3 flex flex-col gap-4">
            {(runs.data ?? []).map((run) => (
              <li key={run.id} className="border-t border-line-soft pt-3 first:border-0 first:pt-0">
                <div className="mb-1 flex items-center gap-2 text-xs text-muted">
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>#{run.id} · {run.trigger}</span>
                </div>
                <SyncRunReport run={run} />
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
