/**
 * Phiên bản của một bản ghi: liệt kê (`/versions`), so sánh (`/diff?compare_to=`), và
 * quay về bản cũ (`POST /rollback`).
 *
 * Rollback **lan xuống dưới**: backend trả `upgrade_proposals` + `dependents_notified`
 * (số quy trình đang ghim bản ghi này được đề nghị chuyển). Màn nói rõ con số đó —
 * một lần quay bản mà người dùng không biết nó đổi những gì chính là lỗ hổng T-31 đã
 * đóng, FE không được che lại.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Card, ErrorNote, Spinner } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import {
  recordingApi, recordingErrorMessage, recordingStatusLabel, type RecordingRollbackResult,
} from "@/lib/recordingApi";

function DiffView({ skillId, recordingId, compareTo }: { skillId: string; recordingId: string; compareTo: string }) {
  const diff = useQuery({
    queryKey: ["recording", "diff", skillId, recordingId, compareTo],
    queryFn: () => recordingApi.diff(skillId, recordingId, compareTo),
  });

  if (diff.isLoading) return <Spinner label="Đang so sánh…" />;
  if (diff.isError) return <ErrorNote message={recordingErrorMessage(diff.error, "Không so sánh được hai bản ghi.")} />;
  const d = diff.data;
  if (!d) return null;

  const unchanged = d.added.length === 0 && d.removed.length === 0 && d.changed.length === 0;

  return (
    <div className="mt-3 flex flex-col gap-2 text-sm">
      {unchanged && <p className="text-muted">Hai bản ghi có các bước giống nhau.</p>}
      {d.added.length > 0 && (
        <p className="text-status-ok">Thêm {d.added.length} bước: {d.added.map((s) => s.description_auto).join(" · ")}</p>
      )}
      {d.removed.length > 0 && (
        <p className="text-status-err">Bỏ {d.removed.length} bước: {d.removed.map((s) => s.description_auto).join(" · ")}</p>
      )}
      {d.changed.length > 0 && (
        <ul role="list" className="flex flex-col gap-1">
          {d.changed.map((c, i) => (
            <li key={`${c.seq}-${c.field}-${i}`} className="text-muted">
              Bước {c.seq + 1} · <span className="font-mono text-xs">{c.field}</span>: {String(c.old ?? "—")} →{" "}
              <span className="text-ink">{String(c.new ?? "—")}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function RecordingVersionsPanel({ skillId, recordingId }: { skillId: string; recordingId: string }) {
  const [compareTo, setCompareTo] = useState<string | null>(null);
  const queryClient = useQueryClient();

  const versions = useQuery({
    queryKey: ["recording", "versions", skillId, recordingId],
    queryFn: () => recordingApi.versions(skillId, recordingId),
  });

  const rollback = useMutation<RecordingRollbackResult, unknown, string>({
    mutationFn: (targetId: string) => recordingApi.rollback(skillId, targetId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["recording"] });
      queryClient.invalidateQueries({ queryKey: ["recordings", skillId] });
    },
  });

  const items = versions.data ?? [];

  return (
    <Card className="mb-4">
      <h2 className="text-sm font-semibold text-ink">Các bản của kỹ năng này</h2>

      {versions.isLoading && <Spinner label="Đang tải phiên bản…" />}
      {versions.isError && <ErrorNote message={recordingErrorMessage(versions.error, "Không tải được danh sách bản.")} />}

      {rollback.isError && (
        <div className="mt-3">
          <ErrorNote message={recordingErrorMessage(rollback.error, "Không quay về bản này được.")} />
        </div>
      )}
      {rollback.isSuccess && (
        <div className="mt-3 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">
          Đã chuyển bản v{rollback.data?.version ?? "?"} thành bản đang dùng.{" "}
          {rollback.data?.dependents_notified
            ? `${rollback.data.dependents_notified} quy trình đang dùng bản ghi này được đề nghị chuyển theo.`
            : "Không có quy trình nào đang ghim bản ghi này."}
        </div>
      )}

      {items.length > 0 && (
        <ul role="list" className="mt-3 divide-y divide-line-soft">
          {items.map((v) => {
            const status = recordingStatusLabel(v.status);
            const current = v.id === recordingId;
            return (
              <li key={v.id} className="flex flex-wrap items-center gap-3 py-2.5">
                <span className="font-semibold text-ink">v{v.version}</span>
                <Badge className={status.cls}>{status.text}</Badge>
                {current && <Badge className="bg-accent/10 text-accent">Đang mở</Badge>}
                <span className="text-xs text-muted">{fmtDateTime(v.recorded_at)}</span>
                <span className="text-xs text-muted">{v.recorded_by ?? "—"}</span>
                <span className="ml-auto flex gap-2">
                  {!current && (
                    <Button variant="ghost" onClick={() => setCompareTo(compareTo === v.id ? null : v.id)}>
                      {compareTo === v.id ? "Ẩn so sánh" : "So với bản đang mở"}
                    </Button>
                  )}
                  {v.status !== "active" && (
                    <Button variant="ghost" disabled={rollback.isPending} onClick={() => rollback.mutate(v.id)}>
                      Dùng bản này
                    </Button>
                  )}
                </span>
              </li>
            );
          })}
        </ul>
      )}

      {compareTo && <DiffView skillId={skillId} recordingId={recordingId} compareTo={compareTo} />}
    </Card>
  );
}
