/**
 * Panel khắc phục phiên (opaque-id flow của v1) — hiển thị khi URL có
 * `?remediation=<id>`. Nạp snapshot qua getSessionRemediation, cho chọn phiên đích
 * cùng cổng rồi applySessionRemediation (server re-point mọi ràng buộc trong 1 giao
 * dịch). Chỉ render server-state; không tự suy diễn hành động khắc phục.
 */
import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Wrench } from "lucide-react";
import { api } from "@/lib/api";
import { Button, ErrorNote, Field, Spinner } from "@/components/ui";
import type { SessionItem, SessionRemediation } from "@/lib/types";

type RemediationSnapshot = SessionRemediation & {
  source_system?: string;
  source_session_key?: string;
  description?: string;
  state?: string;
};

export function RemediationPanel({
  remediationId,
  sessions,
  onCaptureNew,
  onDismiss,
}: {
  remediationId: string;
  sessions: SessionItem[];
  onCaptureNew: () => void;
  onDismiss: () => void;
}) {
  const qc = useQueryClient();
  const [dest, setDest] = useState("");
  const [applied, setApplied] = useState(false);

  const { data, isLoading, error } = useQuery({
    queryKey: ["session-remediation", remediationId],
    queryFn: () => api.getSessionRemediation(remediationId),
    retry: false,
    staleTime: 0,
  });
  const snapshot = (data?.data ?? null) as RemediationSnapshot | null;
  const action = snapshot?.action;

  // Ứng viên: cùng source_system (nếu snapshot có), chưa thu hồi, khác phiên nguồn.
  const destinations = useMemo(
    () =>
      sessions.filter(
        (s) =>
          s.status !== "revoked" &&
          (!snapshot?.source_system || s.source_system === snapshot.source_system) &&
          s.session_id !== snapshot?.source_session_key,
      ),
    [sessions, snapshot],
  );

  const applyMutation = useMutation({
    mutationFn: (destKey: string) => api.applySessionRemediation(remediationId, destKey),
    onSuccess: () => {
      setApplied(true);
      void qc.invalidateQueries({ queryKey: ["sessions"] });
    },
  });

  return (
    <section
      aria-labelledby="remediation-title"
      className="mb-5 rounded-2xl border border-accent bg-status-info-bg p-4"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <Wrench className="mt-0.5 h-5 w-5 shrink-0 text-accent" aria-hidden="true" />
          <div>
            <p id="remediation-title" className="text-sm font-semibold text-ink">
              {action === "rebind" ? "Gắn lại phiên cho ràng buộc" : "Khắc phục phiên đăng nhập"}
            </p>
            {snapshot?.description && (
              <p className="mt-0.5 text-xs text-muted">{snapshot.description}</p>
            )}
            {!snapshot?.description && snapshot?.source_system && (
              <p className="mt-0.5 text-xs text-muted">Cổng: {snapshot.source_system}</p>
            )}
          </div>
        </div>
        <Button variant="ghost" className="px-2 py-1" aria-label="Đóng panel khắc phục" onClick={onDismiss}>
          Đóng
        </Button>
      </div>

      <div className="mt-3">
        {isLoading && <Spinner label="Đang tải yêu cầu khắc phục…" />}
        {error && <ErrorNote message="Không tải được yêu cầu khắc phục." />}

        {applied && (
          <p className="rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">
            Đã áp dụng khắc phục. Các ràng buộc đã trỏ sang phiên đích.
          </p>
        )}

        {!isLoading && !error && !applied && snapshot && (
          <div className="space-y-3">
            <Field label="Phiên đích" id="remediation-dest" hint="Chọn một phiên đăng nhập còn hiệu lực cùng cổng.">
              <select
                id="remediation-dest"
                value={dest}
                onChange={(e) => setDest(e.target.value)}
                disabled={applyMutation.isPending || destinations.length === 0}
                className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
              >
                <option value="">— Chọn phiên đích —</option>
                {destinations.map((s) => (
                  <option key={s.session_id} value={s.session_id}>
                    {s.name || s.session_id}
                  </option>
                ))}
              </select>
            </Field>

            {destinations.length === 0 && (
              <p className="text-xs text-muted">
                Chưa có phiên đích phù hợp. Hãy tạo một phiên đăng nhập mới cho cổng này.
              </p>
            )}

            {applyMutation.isError && <ErrorNote message="Áp dụng khắc phục thất bại. Thử lại." />}

            <div className="flex flex-wrap items-center gap-2">
              <Button
                onClick={() => dest && applyMutation.mutate(dest)}
                disabled={!dest || applyMutation.isPending}
              >
                {applyMutation.isPending ? "Đang áp dụng…" : "Áp dụng"}
              </Button>
              <Button variant="ghost" onClick={onCaptureNew} disabled={applyMutation.isPending}>
                Tạo phiên mới
              </Button>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
