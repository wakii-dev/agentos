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
import { fmtDateTime, fmtVersion } from "@/lib/format";
import {
  recordingApi, recordingErrorMessage, recordingStatusLabel, type RecordingRollbackResult,
} from "@/lib/recordingApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  comparing: { id: "teach.recording-versions-panel.comparing", defaultMessage: "Đang so sánh…", description: "Spinner khi so sánh hai bản" },
  diffError: { id: "teach.recording-versions-panel.diff-error", defaultMessage: "Không so sánh được hai bản ghi.", description: "Lỗi so sánh hai bản ghi" },
  same: { id: "teach.recording-versions-panel.same", defaultMessage: "Hai bản ghi có các bước giống nhau.", description: "Kết quả so sánh: không khác" },
  added: { id: "teach.recording-versions-panel.added", defaultMessage: "Thêm {n, plural, other {# bước}}: {steps}", description: "Các bước được thêm; {n} = số bước, {steps} = mô tả các bước nối bằng ·" },
  removed: { id: "teach.recording-versions-panel.removed", defaultMessage: "Bỏ {n, plural, other {# bước}}: {steps}", description: "Các bước bị bỏ; {n} = số bước, {steps} = mô tả các bước nối bằng ·" },
  stepN: { id: "teach.recording-versions-panel.step-n", defaultMessage: "Bước {n}", description: "Số thứ tự bước trong dòng thay đổi; {n} bắt đầu từ 1" },
  title: { id: "teach.recording-versions-panel.title", defaultMessage: "Các bản của kỹ năng này", description: "Tiêu đề thẻ phiên bản" },
  loading: { id: "teach.recording-versions-panel.loading", defaultMessage: "Đang tải phiên bản…", description: "Spinner khi tải phiên bản" },
  loadError: { id: "teach.recording-versions-panel.load-error", defaultMessage: "Không tải được danh sách bản.", description: "Lỗi tải danh sách phiên bản" },
  rollbackError: { id: "teach.recording-versions-panel.rollback-error", defaultMessage: "Không quay về bản này được.", description: "Lỗi quay về bản cũ" },
  rollbackDone: { id: "teach.recording-versions-panel.rollback-done", defaultMessage: "Đã chuyển bản v{version} thành bản đang dùng.", description: "Thông báo đã quay về bản; {version} = số phiên bản" },
  dependents: { id: "teach.recording-versions-panel.dependents", defaultMessage: "{n, plural, other {# quy trình đang dùng bản ghi này được đề nghị chuyển theo.}}", description: "Số quy trình được đề nghị chuyển theo bản mới; {n} = số quy trình" },
  noDependents: { id: "teach.recording-versions-panel.no-dependents", defaultMessage: "Không có quy trình nào đang ghim bản ghi này.", description: "Không có quy trình nào ghim bản ghi" },
  open: { id: "teach.recording-versions-panel.open", defaultMessage: "Đang mở", description: "Huy hiệu bản đang mở" },
  hideCompare: { id: "teach.recording-versions-panel.hide-compare", defaultMessage: "Ẩn so sánh", description: "Nút ẩn so sánh" },
  compare: { id: "teach.recording-versions-panel.compare", defaultMessage: "So với bản đang mở", description: "Nút so sánh với bản đang mở" },
  use: { id: "teach.recording-versions-panel.use", defaultMessage: "Dùng bản này", description: "Nút quay về dùng bản này" },
});

function DiffView({ skillId, recordingId, compareTo }: { skillId: string; recordingId: string; compareTo: string }) {
  const diff = useQuery({
    queryKey: ["recording", "diff", skillId, recordingId, compareTo],
    queryFn: () => recordingApi.diff(skillId, recordingId, compareTo),
  });

  if (diff.isLoading) return <Spinner label={t(MSG.comparing)} />;
  if (diff.isError) return <ErrorNote message={recordingErrorMessage(diff.error, t(MSG.diffError))} />;
  const d = diff.data;
  if (!d) return null;

  const unchanged = d.added.length === 0 && d.removed.length === 0 && d.changed.length === 0;

  return (
    <div className="mt-3 flex flex-col gap-2 text-sm">
      {unchanged && <p className="text-muted">{t(MSG.same)}</p>}
      {d.added.length > 0 && (
        <p className="text-status-ok">{t(MSG.added, { n: d.added.length, steps: d.added.map((s) => s.description_auto).join(" · ") })}</p>
      )}
      {d.removed.length > 0 && (
        <p className="text-status-err">{t(MSG.removed, { n: d.removed.length, steps: d.removed.map((s) => s.description_auto).join(" · ") })}</p>
      )}
      {d.changed.length > 0 && (
        <ul role="list" className="flex flex-col gap-1">
          {d.changed.map((c, i) => (
            <li key={`${c.seq}-${c.field}-${i}`} className="text-muted">
              {t(MSG.stepN, { n: c.seq + 1 })} · <span className="font-mono text-xs">{c.field}</span>: {String(c.old ?? "—")} →{" "}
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
      <h2 className="text-sm font-semibold text-ink">{t(MSG.title)}</h2>

      {versions.isLoading && <Spinner label={t(MSG.loading)} />}
      {versions.isError && <ErrorNote message={recordingErrorMessage(versions.error, t(MSG.loadError))} />}

      {rollback.isError && (
        <div className="mt-3">
          <ErrorNote message={recordingErrorMessage(rollback.error, t(MSG.rollbackError))} />
        </div>
      )}
      {rollback.isSuccess && (
        <div className="mt-3 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">
          {t(MSG.rollbackDone, { version: String(rollback.data?.version ?? "?") })}{" "}
          {rollback.data?.dependents_notified
            ? t(MSG.dependents, { n: rollback.data.dependents_notified })
            : t(MSG.noDependents)}
        </div>
      )}

      {items.length > 0 && (
        <ul role="list" className="mt-3 divide-y divide-line-soft">
          {items.map((v) => {
            const status = recordingStatusLabel(v.status);
            const current = v.id === recordingId;
            return (
              <li key={v.id} className="flex flex-wrap items-center gap-3 py-2.5">
                <span className="font-semibold text-ink">{fmtVersion(v.version)}</span>
                <Badge className={status.cls}>{status.text}</Badge>
                {current && <Badge className="bg-accent/10 text-accent">{t(MSG.open)}</Badge>}
                <span className="text-xs text-muted">{fmtDateTime(v.recorded_at)}</span>
                <span className="text-xs text-muted" data-i18n="user-content">{v.recorded_by ?? "—"}</span>
                <span className="ml-auto flex gap-2">
                  {!current && (
                    <Button variant="ghost" onClick={() => setCompareTo(compareTo === v.id ? null : v.id)}>
                      {t(compareTo === v.id ? MSG.hideCompare : MSG.compare)}
                    </Button>
                  )}
                  {v.status !== "active" && (
                    <Button variant="ghost" disabled={rollback.isPending} onClick={() => rollback.mutate(v.id)}>
                      {t(MSG.use)}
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
