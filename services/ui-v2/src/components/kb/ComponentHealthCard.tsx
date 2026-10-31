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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "kb.component-health-card.title", defaultMessage: "Sức khoẻ thành phần tra cứu", description: "Tiêu đề" },
  failing: { id: "kb.component-health-card.failing", defaultMessage: "Có thành phần lỗi", description: "Badge" },
  recheck: { id: "kb.component-health-card.recheck", defaultMessage: "Kiểm tra lại", description: "Nút" },
  checking: { id: "kb.component-health-card.checking", defaultMessage: "Đang kiểm tra…", description: "Spinner" },
  loadError: { id: "kb.component-health-card.load-error", defaultMessage: "Không đọc được sức khoẻ thành phần.", description: "Lỗi" },
  recheckError: { id: "kb.component-health-card.recheck-error", defaultMessage: "Kiểm tra lại không thành công.", description: "Lỗi" },
  misconfigured: { id: "kb.component-health-card.misconfigured", defaultMessage: " — kiểm lại cấu hình triển khai.", description: "Hậu tố (giữ dấu cách đầu)" },
  degraded: { id: "kb.component-health-card.degraded", defaultMessage: " — máy chủ tạm thời không phản hồi hoặc chậm.", description: "Hậu tố" },
  checkedAt: { id: "kb.component-health-card.checked-at", defaultMessage: " · kiểm lúc {at}", description: "Hậu tố" },
  failures: { id: "kb.component-health-card.failures", defaultMessage: " · lỗi liên tiếp {n}", description: "Hậu tố" },
  lastOk: { id: "kb.component-health-card.last-ok", defaultMessage: " · ổn gần nhất {at}", description: "Hậu tố" },
});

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
          <h3 id="kb-component-health" className="text-sm font-semibold text-ink">{t(MSG.title)}</h3>
          {data && (
            <Badge className={COMPONENT_STATUS_TONE[data.status] ?? "bg-card-2 text-muted"}>
              {failing ? t(MSG.failing) : componentStatusLabel(data.status)}
            </Badge>
          )}
          <Button variant="ghost" className="ml-auto px-3 py-1 text-xs" disabled={recheck.isPending}
            onClick={() => recheck.mutate()}>
            <RefreshCw className="h-3 w-3" aria-hidden="true" /> {t(MSG.recheck)}
          </Button>
        </div>
        {health.isLoading && <Spinner label={t(MSG.checking)} />}
        {health.isError && <ErrorNote message={learningErrorMessage(health.error, t(MSG.loadError))} />}
        {recheck.isError && <ErrorNote message={learningErrorMessage(recheck.error, t(MSG.recheckError))} />}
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
                  {c.status === "misconfigured" && t(MSG.misconfigured)}
                  {c.status === "degraded" && t(MSG.degraded)}
                </p>
                <p className="mt-1 text-muted">
                  {[c.backend, c.model].filter(Boolean).join(" · ") || "—"}
                  {c.checked_at && t(MSG.checkedAt, { at: fmtDateTime(c.checked_at) })}
                  {(c.consecutive_failures ?? 0) > 0 && t(MSG.failures, { n: c.consecutive_failures })}
                  {c.last_ok_at && t(MSG.lastOk, { at: fmtDateTime(c.last_ok_at) })}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </Card>
  );
}
