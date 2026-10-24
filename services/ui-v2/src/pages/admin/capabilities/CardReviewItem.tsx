/**
 * Một thẻ năng lực trong hàng duyệt: trạng thái, phiên bản, mã băm, bản vi / en cạnh nhau,
 * slot, và thao tác Duyệt · Sửa · Từ chối. Duyệt thẻ quy trình bị từ chối 409 khi phiên bản
 * đang chạy đã đổi (R-1, `card_stale`) ⇒ hiện nút "Sinh lại thẻ" (generate cho đúng quy trình).
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Card, ErrorNote } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import {
  CARD_KIND_LABEL, CARD_STATUS_LABEL, capabilitiesApi, capabilityErrorMessage, capabilityKeys,
  isConflict, workflowIdOf, type CapabilityCard,
} from "@/lib/capabilitiesApi";
import { CardLangView } from "./CardLangView";
import { CardEditForm } from "./CardEditForm";
import { RejectControl } from "./reviewShared";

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
      onMessage(r.indexed
        ? `Đã duyệt "${card.body.vi.name}" — router dùng thẻ này từ bây giờ.`
        : `Đã duyệt "${card.body.vi.name}" nhưng chưa ghi được vào chỉ mục — bấm Duyệt lại để đồng bộ.`);
    },
  });
  const retire = useMutation({
    mutationFn: (reason: string) => capabilitiesApi.retire(card.id, reason),
    onSuccess: () => { refresh(); onMessage(`Đã từ chối "${card.body.vi.name}".`); },
  });
  const workflowId = workflowIdOf(card);
  const regenerate = useMutation({
    mutationFn: () => capabilitiesApi.generate({ workflow_ids: [workflowId as string] }),
    onSuccess: () => { refresh(); approve.reset(); onMessage("Đã sinh lại thẻ theo phiên bản đang chạy."); },
  });
  const status = CARD_STATUS_LABEL[card.status];
  const live = card.status !== "retired";
  const headingId = `card-${card.id}-title`;
  return (
    <Card className="flex flex-col gap-4">
      <article aria-labelledby={headingId} className="flex flex-col gap-4">
        <header className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 id={headingId} className="text-base font-semibold text-ink">{card.body.vi.name || card.label}</h3>
            <p className="break-all text-xs text-muted">{card.label}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge className="bg-status-info-bg text-status-info">{CARD_KIND_LABEL[card.kind]}</Badge>
            <Badge className={status.cls}>{status.text}</Badge>
          </div>
        </header>
        <dl className="grid gap-x-6 gap-y-1 text-xs text-muted sm:grid-cols-2">
          <div><dt className="inline">Thẻ: </dt><dd className="inline text-ink">v{card.card_version} · {shortHash(card.card_hash)}</dd></div>
          <div><dt className="inline">Mô tả phiên bản: </dt><dd className="inline text-ink">{card.version_ref || "—"}{card.version_hash && ` · ${shortHash(card.version_hash)}`}</dd></div>
          <div><dt className="inline">Sinh bởi: </dt><dd className="inline text-ink">{card.generated_by ?? "—"} · {fmtDateTime(card.created_at)}</dd></div>
          {card.approved_by && <div><dt className="inline">Duyệt bởi: </dt><dd className="inline text-ink">{card.approved_by} · {fmtDateTime(card.approved_at)}</dd></div>}
          {card.retired_reason && <div><dt className="inline">Lý do gỡ: </dt><dd className="inline text-ink">{card.retired_reason}</dd></div>}
        </dl>
        {editing ? (
          <CardEditForm card={card} onCancel={() => setEditing(false)}
            onDone={(m) => { setEditing(false); onMessage(m); }} />
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            <CardLangView title="Tiếng Việt" lang="vi" part={card.body.vi} />
            <CardLangView title="English" lang="en" part={card.body.en} />
          </div>
        )}
        {card.body.slots.length > 0 && (
          <p className="text-xs text-muted">
            Thông tin cần hỏi: {card.body.slots.map((s) => `${s.name} (${s.type}${s.required ? ", bắt buộc" : ""})`).join(" · ")}
          </p>
        )}
        {approve.isError && (
          <div className="flex flex-col gap-2">
            <ErrorNote message={capabilityErrorMessage(approve.error, "Không duyệt được thẻ.")} />
            {isConflict(approve.error) && workflowId && (
              <Button variant="ghost" className="self-start" disabled={regenerate.isPending} onClick={() => regenerate.mutate()}>
                Sinh lại thẻ theo phiên bản đang chạy
              </Button>
            )}
          </div>
        )}
        {(retire.isError || regenerate.isError) && (
          <ErrorNote message={capabilityErrorMessage(retire.error ?? regenerate.error, "Không thực hiện được.")} />
        )}
        {live && !editing && (
          <div className="flex flex-wrap items-start gap-2">
            <Button onClick={() => approve.mutate()} disabled={approve.isPending}
              aria-label={`${card.status === "approved" ? "Đồng bộ lại" : "Duyệt"} thẻ ${card.body.vi.name}`}>
              {card.status === "approved" ? "Đồng bộ lại chỉ mục" : "Duyệt"}
            </Button>
            <Button variant="ghost" onClick={() => setEditing(true)} aria-label={`Sửa thẻ ${card.body.vi.name}`}>Sửa</Button>
            <RejectControl id={`reject-${card.id}`} subject={`thẻ ${card.body.vi.name}`}
              pending={retire.isPending} onReject={(reason) => retire.mutate(reason)} />
          </div>
        )}
      </article>
    </Card>
  );
}
