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
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  counts: { id: "kb.conflict-reconcile-panel.counts", defaultMessage: "{open} cờ đang mở · <b>{fake}</b> cờ giả · {real} mâu thuẫn thật giữ nguyên · sẽ đóng {closed} · khôi phục {restored} dữ kiện", description: "Tóm tắt kế hoạch; <b> in đậm" },
  rolledBack: { id: "kb.conflict-reconcile-panel.rolled-back", defaultMessage: " · {n} hoàn tác", description: "Hậu tố" },
  failed: { id: "kb.conflict-reconcile-panel.failed", defaultMessage: " · {n} lỗi", description: "Hậu tố" },
  byFake: { id: "kb.conflict-reconcile-panel.by-fake", defaultMessage: "Theo lý do cờ giả", description: "Tiêu đề khối" },
  outcomes: { id: "kb.conflict-reconcile-panel.outcomes", defaultMessage: "Kết cục", description: "Tiêu đề khối" },
  skipped: { id: "kb.conflict-reconcile-panel.skipped", defaultMessage: "Dữ kiện không khôi phục", description: "Tiêu đề khối" },
  sample: { id: "kb.conflict-reconcile-panel.sample", defaultMessage: "Cờ sẽ xử lý (mẫu): {ids}", description: "Danh sách mẫu" },
  planError: { id: "kb.conflict-reconcile-panel.plan-error", defaultMessage: "Không lập được kế hoạch.", description: "Lỗi" },
  alreadyApplied: { id: "kb.conflict-reconcile-panel.already-applied", defaultMessage: "Kế hoạch này đã được áp dụng trước đó — không đổi gì thêm.", description: "Kết quả" },
  applied: { id: "kb.conflict-reconcile-panel.applied", defaultMessage: "Đã đóng {closed} cờ giả, khôi phục {restored} dữ kiện.", description: "Kết quả" },
  applyError: { id: "kb.conflict-reconcile-panel.apply-error", defaultMessage: "Không áp dụng được kế hoạch.", description: "Lỗi" },
  title: { id: "kb.conflict-reconcile-panel.title", defaultMessage: "Xét lại cờ mâu thuẫn theo luật mới", description: "Tiêu đề" },
  desc: { id: "kb.conflict-reconcile-panel.desc", defaultMessage: "Khi luật cổng đổi, hệ thống lập kế hoạch chạy thử (không đổi dữ liệu). Áp dụng sẽ đóng cờ giả và đưa dữ kiện bị chặn nhầm trở lại.", description: "Mô tả" },
  replan: { id: "kb.conflict-reconcile-panel.replan", defaultMessage: "Lập kế hoạch lại", description: "Nút" },
  apply: { id: "kb.conflict-reconcile-panel.apply", defaultMessage: "Áp dụng", description: "Nút" },
  loading: { id: "kb.conflict-reconcile-panel.loading", defaultMessage: "Đang tải kế hoạch…", description: "Spinner" },
  loadError: { id: "kb.conflict-reconcile-panel.load-error", defaultMessage: "Không tải được kế hoạch xét lại.", description: "Lỗi" },
  noPlan: { id: "kb.conflict-reconcile-panel.no-plan", defaultMessage: "Chưa có kế hoạch nào. Bấm \"Lập kế hoạch lại\" để chạy thử.", description: "Rỗng" },
  planLine: { id: "kb.conflict-reconcile-panel.plan-line", defaultMessage: "Kế hoạch #{id} · {at} · {who} · luật {rules}", description: "Dòng kế hoạch" },
  dailyJob: { id: "kb.conflict-reconcile-panel.daily-job", defaultMessage: "job hằng ngày", description: "Tác nhân: job ngày" },
  stale: { id: "kb.conflict-reconcile-panel.stale", defaultMessage: "Đã cũ — lập lại", description: "Badge" },
  appliedAt: { id: "kb.conflict-reconcile-panel.applied-at", defaultMessage: "Đã áp dụng {at}", description: "Badge" },
  partial: { id: "kb.conflict-reconcile-panel.partial", defaultMessage: "Một phần lỗi", description: "Badge" },
  confirmTitle: { id: "kb.conflict-reconcile-panel.confirm-title", defaultMessage: "Áp dụng kế hoạch #{id}?", description: "Tiêu đề" },
  back: { id: "kb.conflict-reconcile-panel.back", defaultMessage: "Quay lại", description: "Nút" },
  confirm: { id: "kb.conflict-reconcile-panel.confirm", defaultMessage: "Xác nhận áp dụng", description: "Nút" },
  willDo: { id: "kb.conflict-reconcile-panel.will-do", defaultMessage: "Sẽ đóng {closed} cờ giả và khôi phục {restored} dữ kiện.", description: "Xác nhận" },
  note: { id: "kb.conflict-reconcile-panel.note", defaultMessage: "Từng cờ được kiểm lại lúc áp dụng; dữ kiện nào sẽ tạo mâu thuẫn mới thì được hoàn tác. Mọi thay đổi ghi vào nhật ký cổng dưới tên anh chị.", description: "Ghi chú" },
});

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
        {tNode(MSG.counts, {
          open: c.open_fact_conflicts, fake: c.fake, real: c.real_left_open, closed: c.closed,
          restored: c.restored_facts, b: (x) => <strong>{x}</strong>,
        })}
        {c.rolled_back > 0 && t(MSG.rolledBack, { n: c.rolled_back })}{c.failed > 0 && t(MSG.failed, { n: c.failed })}
      </p>
      <Breakdown title={t(MSG.byFake)} data={report.by_fake_reason} label={fakeReasonLabel} />
      <Breakdown title={t(MSG.outcomes)} data={report.outcomes} label={reconcileOutcomeLabel} />
      <Breakdown title={t(MSG.skipped)} data={report.skipped} label={reconcileSkipLabel} />
      <p className="text-xs text-muted">
        {t(MSG.sample, { ids: sample.length ? sample.map((n) => `#${n}`).join(", ") : "—" })}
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
    onError: (err) => setError(learningErrorMessage(err, t(MSG.planError))),
  });
  const apply = useMutation({
    mutationFn: (planId: number) => kbLearningApi.applyReconcile(planId),
    onMutate: () => setError(""),
    onSuccess: (out) => {
      const c = out.result.counts;
      setNotice(out.result.already_applied
        ? t(MSG.alreadyApplied)
        : t(MSG.applied, { closed: c.closed, restored: c.restored_facts }));
      setConfirming(null);
      void refresh();
      void qc.invalidateQueries({ queryKey: ["kb", "conflicts"] });
    },
    onError: (err) => {
      setConfirming(null);
      setError(learningErrorMessage(err, t(MSG.applyError)));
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
            <h3 id="kb-reconcile" className="text-sm font-semibold text-ink">{t(MSG.title)}</h3>
            <p className="text-xs text-muted">
              {t(MSG.desc)}
            </p>
          </div>
          <Button variant="ghost" disabled={plan.isPending} onClick={() => plan.mutate()}>{t(MSG.replan)}</Button>
          <Button disabled={!canApply || apply.isPending} onClick={() => p && setConfirming(p)}>{t(MSG.apply)}</Button>
        </div>
        {error && <ErrorNote message={error} />}
        {notice && <p className="text-sm text-status-ok" role="status">{notice}</p>}
        {latest.isLoading && <Spinner label={t(MSG.loading)} />}
        {latest.isError && <ErrorNote message={learningErrorMessage(latest.error, t(MSG.loadError))} />}
        {latest.data && !p && <p className="text-sm text-muted">{t(MSG.noPlan)}</p>}
        {p && (
          <>
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
              <span>{t(MSG.planLine, { id: p.plan_id, at: fmtDateTime(p.created_at), who: p.trigger === "schedule" ? t(MSG.dailyJob) : p.actor, rules: p.rules_version })}</span>
              {p.stale && <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.stale)}</Badge>}
              {p.applied && (
                <Badge className="bg-status-ok-bg text-status-ok">
                  {t(MSG.appliedAt, { at: fmtDateTime(p.applied.applied_at) })}{p.applied.actor ? ` · ${p.applied.actor}` : ""}
                </Badge>
              )}
              {p.outcome === "partial" && <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.partial)}</Badge>}
            </div>
            <ReconcileReportView report={p} />
          </>
        )}
      </section>

      {confirming && (
        <Modal
          open onClose={() => setConfirming(null)} title={t(MSG.confirmTitle, { id: confirming.plan_id })}
          footer={
            <>
              <Button variant="ghost" onClick={() => setConfirming(null)}>{t(MSG.back)}</Button>
              <Button disabled={apply.isPending} onClick={() => apply.mutate(confirming.plan_id)}>{t(MSG.confirm)}</Button>
            </>
          }
        >
          <div className="flex flex-col gap-2 text-sm text-ink">
            <p>{t(MSG.willDo, { closed: confirming.counts.closed, restored: confirming.counts.restored_facts })}</p>
            <p className="text-xs text-muted">
              {t(MSG.note)}
            </p>
          </div>
        </Modal>
      )}
    </Card>
  );
}
