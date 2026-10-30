/**
 * Xét lại cờ mâu thuẫn khi luật cổng đổi (spec kb-learning-loop R-4) — phần của tab "Nhật ký
 * cổng". Job hằng ngày tự LẬP KẾ HOẠCH (dry-run, không đổi dữ liệu) khi `rules_version` đổi; người
 * quản trị xem kế hoạch rồi mới ÁP DỤNG (HITL, có hộp xác nhận) ⇒ đóng cờ giả + khôi phục dữ kiện,
 * ghi nhật ký cổng `restored`. Kế hoạch cũ (`stale`, hoặc 409 `RECONCILE_PLAN_STALE`) không áp
 * dụng được — màn mời lập lại, KHÔNG tự áp. Mọi số do server tính.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { kbLearningApi } from "@/lib/kbLearningApi";
import type { KbReconcilePlan, KbReconcileReport } from "@/lib/kbLearningTypes";
import { fmtDateTime } from "@/lib/format";
import {
  fakeReasonLabel, learningErrorCode, learningErrorMessage, reconcileOutcomeLabel, reconcileSkipLabel,
} from "@/lib/kbLearningLabels";
import { Badge, Button, Card, ErrorNote, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";

/** Số id mẫu hiện trên màn — đủ để tra, không biến thẻ thành bảng. */
const SAMPLE_IDS = 20;
const LATEST_KEY = ["kb", "conflicts", "reconcile"] as const;

function Breakdown({ title, data, label }: {
  title: string; data: Record<string, number>; label: (code: string) => string;
}) {
  const entries = Object.entries(data).filter(([, n]) => n > 0);
  if (entries.length === 0) return null;
  return (
    <div>
      <h4 className="text-xs font-semibold text-ink">{title}</h4>
      <ul className="mt-1 flex flex-wrap gap-2 text-xs">
        {entries.map(([code, n]) => (
          <li key={code} className="rounded-full bg-card-2 px-2 py-0.5 text-muted">{label(code)}: <strong className="text-ink">{n}</strong></li>
        ))}
      </ul>
    </div>
  );
}

export function ReconcileReportView({ report }: { report: KbReconcileReport }) {
  const c = report.counts;
  const sample = report.conflict_ids.slice(0, SAMPLE_IDS);
  return (
    <div className="flex flex-col gap-3 text-sm">
      <p className="text-ink">
        {c.open_fact_conflicts} cờ đang mở · <strong>{c.fake}</strong> cờ giả · {c.real_left_open} mâu thuẫn thật giữ nguyên ·
        {` sẽ đóng ${c.closed} · khôi phục ${c.restored_facts} dữ kiện`}
        {c.rolled_back > 0 && ` · ${c.rolled_back} hoàn tác`}{c.failed > 0 && ` · ${c.failed} lỗi`}
      </p>
      <Breakdown title="Theo lý do cờ giả" data={report.by_fake_reason} label={fakeReasonLabel} />
      <Breakdown title="Kết cục" data={report.outcomes} label={reconcileOutcomeLabel} />
      <Breakdown title="Dữ kiện không khôi phục" data={report.skipped} label={reconcileSkipLabel} />
      <p className="text-xs text-muted">
        Cờ sẽ xử lý (mẫu): {sample.length ? sample.map((n) => `#${n}`).join(", ") : "—"}
        {report.conflict_ids.length > sample.length && ` … (+${report.conflict_ids.length - sample.length})`}
      </p>
    </div>
  );
}

export function ConflictReconcilePanel() {
  const qc = useQueryClient();
  const [confirming, setConfirming] = useState<KbReconcilePlan | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const latest = useQuery({ queryKey: LATEST_KEY, queryFn: () => kbLearningApi.latestReconcile() });
  const refresh = () => qc.invalidateQueries({ queryKey: LATEST_KEY });

  const plan = useMutation({
    mutationFn: () => kbLearningApi.planReconcile(),
    onMutate: () => { setError(""); setNotice(""); },
    onSuccess: (out) => qc.setQueryData(LATEST_KEY, { plan: out.plan, current_rules_version: out.plan.current_rules_version }),
    onError: (err) => setError(learningErrorMessage(err, "Không lập được kế hoạch.")),
  });
  const apply = useMutation({
    mutationFn: (planId: number) => kbLearningApi.applyReconcile(planId),
    onMutate: () => setError(""),
    onSuccess: (out) => {
      const c = out.result.counts;
      setNotice(out.result.already_applied
        ? "Kế hoạch này đã được áp dụng trước đó — không đổi gì thêm."
        : `Đã đóng ${c.closed} cờ giả, khôi phục ${c.restored_facts} dữ kiện.`);
      setConfirming(null);
      void refresh();
      void qc.invalidateQueries({ queryKey: ["kb", "conflicts"] });
    },
    onError: (err) => {
      setConfirming(null);
      setError(learningErrorMessage(err, "Không áp dụng được kế hoạch."));
      const code = learningErrorCode(err);
      if (code === "RECONCILE_PLAN_STALE" || code === "RECONCILE_PLAN_NOT_FOUND") void refresh();
    },
  });

  const p = latest.data?.plan ?? null;
  const canApply = !!p && !p.stale && !p.applied && p.conflict_ids.length > 0;

  return (
    <Card>
      <section aria-labelledby="kb-reconcile" className="flex flex-col gap-3">
        <div className="flex flex-wrap items-start gap-3">
          <div className="min-w-0 flex-1">
            <h3 id="kb-reconcile" className="text-sm font-semibold text-ink">Xét lại cờ mâu thuẫn theo luật mới</h3>
            <p className="text-xs text-muted">
              Khi luật cổng đổi, hệ thống lập kế hoạch chạy thử (không đổi dữ liệu). Áp dụng sẽ đóng cờ giả và đưa dữ kiện bị chặn nhầm trở lại.
            </p>
          </div>
          <Button variant="ghost" disabled={plan.isPending} onClick={() => plan.mutate()}>Lập kế hoạch lại</Button>
          <Button disabled={!canApply || apply.isPending} onClick={() => p && setConfirming(p)}>Áp dụng</Button>
        </div>
        {error && <ErrorNote message={error} />}
        {notice && <p className="text-sm text-status-ok" role="status">{notice}</p>}
        {latest.isLoading && <Spinner label="Đang tải kế hoạch…" />}
        {latest.isError && <ErrorNote message={learningErrorMessage(latest.error, "Không tải được kế hoạch xét lại.")} />}
        {latest.data && !p && <p className="text-sm text-muted">Chưa có kế hoạch nào. Bấm "Lập kế hoạch lại" để chạy thử.</p>}
        {p && (
          <>
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
              <span>Kế hoạch #{p.plan_id} · {fmtDateTime(p.created_at)} · {p.trigger === "schedule" ? "job hằng ngày" : p.actor} · luật {p.rules_version}</span>
              {p.stale && <Badge className="bg-status-warn-bg text-status-warn">Đã cũ — lập lại</Badge>}
              {p.applied && (
                <Badge className="bg-status-ok-bg text-status-ok">
                  Đã áp dụng {fmtDateTime(p.applied.applied_at)}{p.applied.actor ? ` · ${p.applied.actor}` : ""}
                </Badge>
              )}
              {p.outcome === "partial" && <Badge className="bg-status-warn-bg text-status-warn">Một phần lỗi</Badge>}
            </div>
            <ReconcileReportView report={p} />
          </>
        )}
      </section>

      {confirming && (
        <Modal
          open onClose={() => setConfirming(null)} title={`Áp dụng kế hoạch #${confirming.plan_id}?`}
          footer={
            <>
              <Button variant="ghost" onClick={() => setConfirming(null)}>Quay lại</Button>
              <Button disabled={apply.isPending} onClick={() => apply.mutate(confirming.plan_id)}>Xác nhận áp dụng</Button>
            </>
          }
        >
          <div className="flex flex-col gap-2 text-sm text-ink">
            <p>Sẽ đóng {confirming.counts.closed} cờ giả và khôi phục {confirming.counts.restored_facts} dữ kiện.</p>
            <p className="text-xs text-muted">
              Từng cờ được kiểm lại lúc áp dụng; dữ kiện nào sẽ tạo mâu thuẫn mới thì được hoàn tác. Mọi thay đổi ghi vào nhật ký cổng dưới tên anh chị.
            </p>
          </div>
        </Modal>
      )}
    </Card>
  );
}
