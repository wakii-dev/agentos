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
import { defineMessages, t } from "@/lib/i18n";
import type { SessionItem, SessionRemediation } from "@/lib/types";

const MSG = defineMessages({
  rebindTitle: { id: "work.sessions.remediation.rebind-title", defaultMessage: "Gắn lại phiên cho ràng buộc", description: "Tiêu đề panel khi hành động khắc phục là gắn lại phiên" },
  title: { id: "work.sessions.remediation.title", defaultMessage: "Khắc phục phiên đăng nhập", description: "Tiêu đề panel khắc phục phiên" },
  portal: { id: "work.sessions.remediation.portal", defaultMessage: "Cổng: {portal}", description: "Cổng của yêu cầu khắc phục; {portal} là mã cổng" },
  closeAria: { id: "work.sessions.remediation.close-aria", defaultMessage: "Đóng panel khắc phục", description: "aria-label nút đóng panel khắc phục" },
  close: { id: "work.sessions.remediation.close", defaultMessage: "Đóng", description: "Nút đóng panel khắc phục" },
  loading: { id: "work.sessions.remediation.loading", defaultMessage: "Đang tải yêu cầu khắc phục…", description: "Spinner khi tải yêu cầu khắc phục" },
  loadError: { id: "work.sessions.remediation.load-error", defaultMessage: "Không tải được yêu cầu khắc phục.", description: "Lỗi tải yêu cầu khắc phục" },
  applied: { id: "work.sessions.remediation.applied", defaultMessage: "Đã áp dụng khắc phục. Các ràng buộc đã trỏ sang phiên đích.", description: "Thông báo sau khi áp dụng khắc phục" },
  destLabel: { id: "work.sessions.remediation.dest-label", defaultMessage: "Phiên đích", description: "Nhãn ô chọn phiên đích" },
  destHint: { id: "work.sessions.remediation.dest-hint", defaultMessage: "Chọn một phiên đăng nhập còn hiệu lực cùng cổng.", description: "Gợi ý dưới ô chọn phiên đích" },
  destPlaceholder: { id: "work.sessions.remediation.dest-placeholder", defaultMessage: "— Chọn phiên đích —", description: "Lựa chọn trống của ô phiên đích" },
  noDest: { id: "work.sessions.remediation.no-dest", defaultMessage: "Chưa có phiên đích phù hợp. Hãy tạo một phiên đăng nhập mới cho cổng này.", description: "Khi không có phiên đích phù hợp" },
  applyError: { id: "work.sessions.remediation.apply-error", defaultMessage: "Áp dụng khắc phục thất bại. Thử lại.", description: "Lỗi khi áp dụng khắc phục" },
  applying: { id: "work.sessions.remediation.applying", defaultMessage: "Đang áp dụng…", description: "Nút áp dụng khi đang chạy" },
  apply: { id: "work.sessions.remediation.apply", defaultMessage: "Áp dụng", description: "Nút áp dụng khắc phục" },
  newSession: { id: "work.sessions.remediation.new-session", defaultMessage: "Tạo phiên mới", description: "Nút tạo phiên đăng nhập mới từ panel khắc phục" },
});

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
              {t(action === "rebind" ? MSG.rebindTitle : MSG.title)}
            </p>
            {snapshot?.description && (
              <p className="mt-0.5 text-xs text-muted" data-i18n="user-content">{snapshot.description}</p>
            )}
            {!snapshot?.description && snapshot?.source_system && (
              <p className="mt-0.5 text-xs text-muted">{t(MSG.portal, { portal: snapshot.source_system })}</p>
            )}
          </div>
        </div>
        <Button variant="ghost" className="px-2 py-1" aria-label={t(MSG.closeAria)} onClick={onDismiss}>
          {t(MSG.close)}
        </Button>
      </div>

      <div className="mt-3">
        {isLoading && <Spinner label={t(MSG.loading)} />}
        {error && <ErrorNote message={t(MSG.loadError)} />}

        {applied && (
          <p className="rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">
            {t(MSG.applied)}
          </p>
        )}

        {!isLoading && !error && !applied && snapshot && (
          <div className="space-y-3">
            <Field label={t(MSG.destLabel)} id="remediation-dest" hint={t(MSG.destHint)}>
              <select
                id="remediation-dest"
                value={dest}
                onChange={(e) => setDest(e.target.value)}
                disabled={applyMutation.isPending || destinations.length === 0}
                className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
              >
                <option value="">{t(MSG.destPlaceholder)}</option>
                {destinations.map((s) => (
                  <option key={s.session_id} value={s.session_id}>
                    {s.name || s.session_id}
                  </option>
                ))}
              </select>
            </Field>

            {destinations.length === 0 && (
              <p className="text-xs text-muted">
                {t(MSG.noDest)}
              </p>
            )}

            {applyMutation.isError && <ErrorNote message={t(MSG.applyError)} />}

            <div className="flex flex-wrap items-center gap-2">
              <Button
                onClick={() => dest && applyMutation.mutate(dest)}
                disabled={!dest || applyMutation.isPending}
              >
                {applyMutation.isPending ? t(MSG.applying) : t(MSG.apply)}
              </Button>
              <Button variant="ghost" onClick={onCaptureNew} disabled={applyMutation.isPending}>
                {t(MSG.newSession)}
              </Button>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
