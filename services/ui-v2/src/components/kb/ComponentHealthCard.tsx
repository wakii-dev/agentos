/**
 * Sức khoẻ thành phần tra cứu (spec kb-learning-loop R-6) — thẻ đầu tab "Dashboard AI".
 * `GET /kb/quality/health`: trạng thái bộ xếp hạng lại + embedding của pod đang phục vụ (backend
 * thăm dò lại khi quan sát cũ hơn `ttl_s`). Tự hỏi lại mỗi 60 s; "Kiểm tra lại" gửi `refresh=true`.
 * `misconfigured` = lỗi triển khai (kiểm cấu hình), `degraded` = lỗi tạm thời — cả hai tô đỏ để
 * không còn "chết âm thầm".
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { kbLearningApi } from "@/lib/kbLearningApi";
import { fmtDateTime } from "@/lib/format";
import {
  COMPONENT_STATUS_TONE, componentLabel, componentStatusLabel, healthReasonLabel, learningErrorMessage,
} from "@/lib/kbLearningLabels";
import { Badge, Button, Card, ErrorNote, Spinner } from "@/components/ui";

/** Handoff R-6: hỏi ≥ 60 s/lần là đủ (khớp TTL thăm dò của backend). */
export const HEALTH_POLL_MS = 60_000;
const HEALTH_KEY = ["kb", "quality", "health"] as const;

export function ComponentHealthCard() {
  const qc = useQueryClient();
  const health = useQuery({
    queryKey: HEALTH_KEY, queryFn: () => kbLearningApi.health(), refetchInterval: HEALTH_POLL_MS, retry: false,
  });
  const recheck = useMutation({
    mutationFn: () => kbLearningApi.health(true),
    onSuccess: (data) => qc.setQueryData(HEALTH_KEY, data),
  });
  const data = health.data;
  const failing = data?.status === "degraded";

  return (
    <Card className={failing ? "border-status-err" : undefined}>
      <section aria-labelledby="kb-component-health" className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <h3 id="kb-component-health" className="text-sm font-semibold text-ink">Sức khoẻ thành phần tra cứu</h3>
          {data && (
            <Badge className={COMPONENT_STATUS_TONE[data.status] ?? "bg-card-2 text-muted"}>
              {failing ? "Có thành phần lỗi" : componentStatusLabel(data.status)}
            </Badge>
          )}
          <Button variant="ghost" className="ml-auto px-3 py-1 text-xs" disabled={recheck.isPending}
            onClick={() => recheck.mutate()}>
            <RefreshCw className="h-3 w-3" aria-hidden="true" /> Kiểm tra lại
          </Button>
        </div>
        {health.isLoading && <Spinner label="Đang kiểm tra…" />}
        {health.isError && <ErrorNote message={learningErrorMessage(health.error, "Không đọc được sức khoẻ thành phần.")} />}
        {recheck.isError && <ErrorNote message={learningErrorMessage(recheck.error, "Kiểm tra lại không thành công.")} />}
        {data && (
          <ul className="grid gap-3 sm:grid-cols-2" aria-live="polite">
            {data.components.map((c) => (
              <li key={c.component} className="rounded-xl border border-line px-3 py-2 text-xs">
                <div className="flex items-center gap-2">
                  <span className="font-semibold text-ink">{componentLabel(c.component)}</span>
                  <Badge className={COMPONENT_STATUS_TONE[c.status] ?? "bg-card-2 text-muted"}>
                    {componentStatusLabel(c.status)}
                  </Badge>
                </div>
                <p className="mt-1 text-ink">
                  {healthReasonLabel(c.reason)}
                  {c.status === "misconfigured" && " — kiểm lại cấu hình triển khai."}
                  {c.status === "degraded" && " — máy chủ tạm thời không phản hồi hoặc chậm."}
                </p>
                <p className="mt-1 text-muted">
                  {[c.backend, c.model].filter(Boolean).join(" · ") || "—"}
                  {c.checked_at && ` · kiểm lúc ${fmtDateTime(c.checked_at)}`}
                  {(c.consecutive_failures ?? 0) > 0 && ` · lỗi liên tiếp ${c.consecutive_failures}`}
                  {c.last_ok_at && ` · ổn gần nhất ${fmtDateTime(c.last_ok_at)}`}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </Card>
  );
}
