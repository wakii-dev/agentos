/**
 * Danh sách cảnh báo vòng đời (spec kb-doc-faq-lifecycle R-15) — mỗi dòng một văn bản +
 * loại cảnh báo + mốc thời gian; "Mở văn bản" đưa sang tab "Văn bản" bằng router
 * (`?tab=documents&doc=<id>`, xem `kbDocumentSearch`), không tự dựng nút ghi ở đây: các
 * thao tác xử lý nằm ở `DocumentLifecycleActions` của văn bản đó (cần `row_version`).
 */
import { useNavigate } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { warningKindLabel } from "@/lib/kbLabels";
import type { KbWarningItem } from "@/lib/kbLifecycleTypes";
import { Badge, Button, EmptyState } from "@/components/ui";
import { kbDocumentSearch } from "@/components/kb/DocLifecycleShared";

function sinceText(since: string | null): string {
  return since ? since.slice(0, 10) : "—";
}

export function WarningsList({ items }: { items: KbWarningItem[] }) {
  const navigate = useNavigate();
  if (items.length === 0) {
    return <EmptyState title="Không có cảnh báo" hint="Mọi văn bản trong phạm vi của bạn đang ổn." />;
  }
  return (
    <ul className="flex flex-col gap-2" aria-label="Danh sách cảnh báo">
      {items.map((it) => {
        const label = warningKindLabel(it.kind);
        return (
          <li
            key={`${it.kind}-${it.document_id}`}
            className="flex flex-wrap items-start gap-3 rounded-2xl border border-line bg-card px-4 py-3"
          >
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <Badge className="bg-status-warn-bg text-status-warn">{label.text}</Badge>
                {it.ai_no_faq && <Badge className="bg-line-soft text-muted">AI không sinh FAQ</Badge>}
                <span className="text-sm font-semibold text-ink">
                  {it.display_code ? `${it.display_code} · ` : ""}{it.title}
                </span>
              </div>
              <p className="mt-1 text-xs text-muted">
                {label.since}: {sinceText(it.since)}
                {it.department_slug ? ` · ${it.department_slug}` : ""}
                {it.uploader_username ? ` · tải lên bởi ${it.uploader_username}` : ""}
              </p>
              {label.hint && <p className="mt-1 text-xs text-muted">{label.hint}</p>}
              {it.kind === "cutover_overdue" && (
                <div className="mt-1 text-xs text-ink">
                  {it.supersedes_display_code && <p>Thay cho: {it.supersedes_display_code}</p>}
                  {(it.pending_faq?.length ?? 0) > 0 && (
                    <p>
                      Còn {it.pending_faq?.length} FAQ chưa duyệt:{" "}
                      {it.pending_faq?.map((f) => f.question).join(" · ")}
                    </p>
                  )}
                </div>
              )}
            </div>
            <Button
              variant="ghost"
              className="px-3 py-1.5 text-xs"
              onClick={() => navigate({ search: kbDocumentSearch(it.document_id) })}
              aria-label={`Mở văn bản: ${it.title}`}
            >
              Mở văn bản
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </li>
        );
      })}
    </ul>
  );
}
