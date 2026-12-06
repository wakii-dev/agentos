/**
 * Danh sách cảnh báo vòng đời (spec kb-doc-faq-lifecycle R-15) — mỗi dòng một văn bản +
 * loại cảnh báo + mốc thời gian; "Mở văn bản" đưa sang tab "Văn bản" bằng router
 * (`?tab=documents&doc=<id>`, xem `kbDocumentSearch`), không tự dựng nút ghi ở đây: các
 * thao tác xử lý nằm ở `DocumentLifecycleActions` của văn bản đó (cần `row_version`).
 */
import { useNavigate } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { warningKindLabel } from "@/lib/kbLabels";
import type { KbWarningItem, KbWarningKind } from "@/lib/kbLifecycleTypes";
import { Badge, Button, EmptyState } from "@/components/ui";
import { kbDocumentSearch } from "@/components/kb/DocLifecycleShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  supersedes: { id: "kb.warnings-list.supersedes", defaultMessage: "Thay cho: {code}", description: "Văn bản mới thay cho văn bản cũ; {code} là mã văn bản cũ" },
  emptyTitle: { id: "kb.warnings-list.empty-title", defaultMessage: "Không có cảnh báo", description: "Rỗng" },
  emptyHint: { id: "kb.warnings-list.empty-hint", defaultMessage: "Mọi văn bản trong phạm vi của bạn đang ổn.", description: "Rỗng" },
  list: { id: "kb.warnings-list.list", defaultMessage: "Danh sách cảnh báo", description: "aria-label" },
  aiNoFaq: { id: "kb.warnings-list.ai-no-faq", defaultMessage: "AI không sinh FAQ", description: "Badge" },
  uploadedBy: { id: "kb.warnings-list.uploaded-by", defaultMessage: " · tải lên bởi {user}", description: "Hậu tố người tải lên (giữ dấu cách đầu)" },
  pending: { id: "kb.warnings-list.pending", defaultMessage: "Còn {n} FAQ chưa duyệt:", description: "Số FAQ chưa duyệt" },
  openAria: { id: "kb.warnings-list.open-aria", defaultMessage: "Mở văn bản: {title}", description: "aria-label" },
  unmatchedGroup: { id: "kb.warnings-list.unmatched-group", defaultMessage: "Nhóm «{v}»", description: "Nhóm trong quyền xem không có trong danh bạ" },
  unmatchedRole: { id: "kb.warnings-list.unmatched-role", defaultMessage: "Vai trò «{v}»", description: "Vai trò trong quyền xem không có trong danh bạ" },
  audienceUnavailable: { id: "kb.warnings-list.audience-unavailable", defaultMessage: "Chưa kiểm được quyền xem của văn bản (danh bạ không phản hồi).", description: "Ghi chú khi danh bạ không phản hồi nên bỏ qua cảnh báo quyền xem" },
  open: { id: "kb.warnings-list.open", defaultMessage: "Mở văn bản", description: "Nút mở văn bản" },
});

function sinceText(since: string | null): string {
  return since ? since.slice(0, 10) : "—";
}

export function WarningsList({
  items, unavailable,
}: { items: KbWarningItem[]; unavailable?: KbWarningKind[] }) {
  const navigate = useNavigate();
  const audienceUnchecked = !!unavailable?.includes("audience_unmatched");
  const note = audienceUnchecked && (
    <p className="mb-2 text-xs text-status-warn" role="status">{t(MSG.audienceUnavailable)}</p>
  );
  if (items.length === 0) {
    // Có loại không kiểm được ⇒ "ổn" là nói quá: chỉ nói phần đã kiểm.
    if (audienceUnchecked) return <div>{note}</div>;
    return <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint)} />;
  }
  return (
    <div>
    {note}
    <ul className="flex flex-col gap-2" aria-label={t(MSG.list)}>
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
                {it.ai_no_faq && <Badge className="bg-line-soft text-muted">{t(MSG.aiNoFaq)}</Badge>}
                <span className="text-sm font-semibold text-ink" data-i18n="user-content">
                  {it.display_code ? `${it.display_code} · ` : ""}{it.title}
                </span>
              </div>
              <p className="mt-1 text-xs text-muted">
                {label.since}: {sinceText(it.since)}
                {it.department_slug ? ` · ${it.department_slug}` : ""}
                {it.uploader_username ? t(MSG.uploadedBy, { user: it.uploader_username }) : ""}
              </p>
              {label.hint && <p className="mt-1 text-xs text-muted">{label.hint}</p>}
              {it.kind === "cutover_overdue" && (
                <div className="mt-1 text-xs text-ink">
                  {it.supersedes_display_code && <p>{t(MSG.supersedes, { code: it.supersedes_display_code })}</p>}
                  {(it.pending_faq?.length ?? 0) > 0 && (
                    <p>
                      {t(MSG.pending, { n: it.pending_faq?.length })}{" "}
                      {it.pending_faq?.map((f) => f.question).join(" · ")}
                    </p>
                  )}
                </div>
              )}
              {it.kind === "audience_unmatched" && (it.unmatched?.length ?? 0) > 0 && (
                <p className="mt-1 text-xs text-ink" data-i18n="user-content">
                  {it.unmatched?.map((u) => t(u.kind === "role" ? MSG.unmatchedRole : MSG.unmatchedGroup, { v: u.value })).join(" · ")}
                </p>
              )}
            </div>
            <Button
              variant="ghost"
              className="px-3 py-1.5 text-xs"
              onClick={() => navigate({ search: kbDocumentSearch(it.document_id) })}
              aria-label={t(MSG.openAria, { title: it.title })}
            >
              {t(MSG.open)}
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </li>
        );
      })}
    </ul>
    </div>
  );
}
