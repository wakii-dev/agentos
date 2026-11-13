/**
 * Một thẻ năng lực trong hàng duyệt: trạng thái, phiên bản, mã băm, bản vi / en cạnh nhau,
 * slot, và thao tác Duyệt · Sửa · Từ chối. Duyệt thẻ quy trình bị từ chối 409 khi phiên bản
 * đang chạy đã đổi (R-1, `card_stale`) ⇒ hiện nút "Sinh lại thẻ" (generate cho đúng quy trình).
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Card, ErrorNote } from "@/components/ui";
import { fmtDateTime, fmtVersion } from "@/lib/format";
import {
  CARD_KIND_LABEL, CARD_STATUS_LABEL, capabilitiesApi, capabilityErrorMessage, capabilityKeys,
  isConflict, workflowIdOf, type CapabilityCard,
} from "@/lib/capabilitiesApi";
import { CardLangView } from "./CardLangView";
import { CardEditForm } from "./CardEditForm";
import { RejectControl } from "./reviewShared";
import { t } from "@/lib/i18n";
import { enumLabel, enumTitle } from "@/lib/enumLabel";
import { CAP_MSG as M } from "./capabilities.messages";

function shortHash(hash: string): string {
  return hash.replace(/^sha256:/, "").slice(0, 12);
}

export function CardReviewItem({ card, onMessage }: { card: CapabilityCard; onMessage: (m: string) => void }) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: capabilityKeys.all });
  const approve = useMutation({
    mutationFn: () => capabilitiesApi.approve(card.id),
    onSuccess: (r) => {
      refresh();
      onMessage(t(r.indexed ? M.approvedIndexed : M.approvedNotIndexed, { name: card.body.vi.name }));
    },
  });
  const retire = useMutation({
    mutationFn: (reason: string) => capabilitiesApi.retire(card.id, reason),
    onSuccess: () => { refresh(); onMessage(t(M.rejectedCard, { name: card.body.vi.name })); },
  });
  const workflowId = workflowIdOf(card);
  const regenerate = useMutation({
    mutationFn: () => capabilitiesApi.generate({ workflow_ids: [workflowId as string] }),
    onSuccess: () => { refresh(); approve.reset(); onMessage(t(M.regenerated)); },
  });
  const status = CARD_STATUS_LABEL[card.status];
  const live = card.status !== "retired";
  const headingId = `card-${card.id}-title`;
  return (
    <Card className="flex flex-col gap-4">
      <article aria-labelledby={headingId} className="flex flex-col gap-4">
        <header className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 id={headingId} className="text-base font-semibold text-ink" data-i18n="user-content">{card.body.vi.name || card.label}</h3>
            <p className="break-all text-xs text-muted">{card.label}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge className="bg-status-info-bg text-status-info" title={enumTitle(card.kind)}>{enumLabel(CARD_KIND_LABEL, card.kind, "CARD_KIND_LABEL")}</Badge>
            <Badge className={status.cls}>{t(status.message)}</Badge>
          </div>
        </header>
        <dl className="grid gap-x-6 gap-y-1 text-xs text-muted sm:grid-cols-2">
          <div><dt className="inline">{t(M.metaCard)}</dt><dd className="inline text-ink">{fmtVersion(card.card_version)} · {shortHash(card.card_hash)}</dd></div>
          <div><dt className="inline">{t(M.metaVersion)}</dt><dd className="inline text-ink">{card.version_ref || "—"}{card.version_hash && ` · ${shortHash(card.version_hash)}`}</dd></div>
          <div><dt className="inline">{t(M.metaGenerated)}</dt><dd className="inline text-ink">{card.generated_by ?? "—"} · {fmtDateTime(card.created_at)}</dd></div>
          {card.approved_by && <div><dt className="inline">{t(M.metaApproved)}</dt><dd className="inline text-ink">{card.approved_by} · {fmtDateTime(card.approved_at)}</dd></div>}
          {card.retired_reason && <div><dt className="inline">{t(M.metaRetired)}</dt><dd className="inline text-ink" data-i18n="user-content">{card.retired_reason}</dd></div>}
        </dl>
        {editing ? (
          <CardEditForm card={card} onCancel={() => setEditing(false)}
            onDone={(m) => { setEditing(false); onMessage(m); }} />
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            <CardLangView title={t(M.langVi)} lang="vi" part={card.body.vi} />
            <CardLangView title={t(M.langEn)} lang="en" part={card.body.en} />
          </div>
        )}
        {card.body.slots.length > 0 && (
          <p className="text-xs text-muted">
            {t(M.slotsLine, {
              slots: card.body.slots.map((s) => t(s.required ? M.slotRequired : M.slot, { name: s.name, type: s.type })).join(" · "),
            })}
          </p>
        )}
        {approve.isError && (
          <div className="flex flex-col gap-2">
            <ErrorNote message={capabilityErrorMessage(approve.error, t(M.approveFailed))} />
            {isConflict(approve.error) && workflowId && (
              <Button variant="ghost" className="self-start" disabled={regenerate.isPending} onClick={() => regenerate.mutate()}>
                {t(M.regenerate)}
              </Button>
            )}
          </div>
        )}
        {(retire.isError || regenerate.isError) && (
          <ErrorNote message={capabilityErrorMessage(retire.error ?? regenerate.error, t(M.actionFailed))} />
        )}
        {live && !editing && (
          <div className="flex flex-wrap items-start gap-2">
            <Button onClick={() => approve.mutate()} disabled={approve.isPending}
              aria-label={t(card.status === "approved" ? M.resyncAria : M.approveAria, { name: card.body.vi.name })}>
              {t(card.status === "approved" ? M.resync : M.approve)}
            </Button>
            <Button variant="ghost" onClick={() => setEditing(true)} aria-label={t(M.editAria, { name: card.body.vi.name })}>{t(M.edit)}</Button>
            <RejectControl id={`reject-${card.id}`} subject={t(M.cardSubject, { name: card.body.vi.name })}
              pending={retire.isPending} onReject={(reason) => retire.mutate(reason)} />
          </div>
        )}
      </article>
    </Card>
  );
}
