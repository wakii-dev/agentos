/**
 * Nhãn cho các loại sự kiện nhật ký `trigger.ticket.*` của chặn quét ticket và ca làm lỗi của ticket (#2352):
 * `block_kept` / `unblocked` (`ticket_scan_block.py`), `failed_run_rerun` / `failed_run_resolved`
 * (`failed_run_rerun.py`). Cùng mẫu với `auditEventCatalogExtra.ts` (tách file để `auditEventCatalog.ts` giữ ≤ 500
 * dòng); `auditEventCatalogExtra.ts` trải `TICKET_EVENT_META` vào `EXTRA_EVENT_META`, và `auditEventCatalog.ts` trải
 * `EXTRA_EVENT_META` vào `CATALOG_EVENT_META`. Hợp đồng: `auditEventCatalog.test.ts`.
 * Bản dịch EN: `src/i18n/en/admin.json`.
 */
import { defineMessages } from "@/lib/i18n";
import type { CatalogSeverity } from "@/lib/auditEventCatalog";

const M = defineMessages({
  triggerTicketBlockKept: { id: "admin.audit.event.trigger-ticket-block-kept", defaultMessage: "Giữ nguyên chặn quét ticket", description: "Nhãn loại sự kiện nhật ký `trigger.ticket.block_kept`" },
  triggerTicketFailedRunRerun: { id: "admin.audit.event.trigger-ticket-failed-run-rerun", defaultMessage: "Chạy lại ca làm lỗi của ticket", description: "Nhãn loại sự kiện nhật ký `trigger.ticket.failed_run_rerun`" },
  triggerTicketFailedRunResolved: { id: "admin.audit.event.trigger-ticket-failed-run-resolved", defaultMessage: "Đánh dấu ca làm lỗi đã xử lý tay", description: "Nhãn loại sự kiện nhật ký `trigger.ticket.failed_run_resolved`" },
  triggerTicketUnblocked: { id: "admin.audit.event.trigger-ticket-unblocked", defaultMessage: "Cho quét lại ticket", description: "Nhãn loại sự kiện nhật ký `trigger.ticket.unblocked`" },
});

export const TICKET_EVENT_META = {
  "trigger.ticket.block_kept": { label: M.triggerTicketBlockKept, severity: "warn" },
  "trigger.ticket.failed_run_rerun": { label: M.triggerTicketFailedRunRerun, severity: "ok" },
  "trigger.ticket.failed_run_resolved": { label: M.triggerTicketFailedRunResolved, severity: "ok" },
  "trigger.ticket.unblocked": { label: M.triggerTicketUnblocked, severity: "ok" },
} satisfies Record<string, { label: (typeof M)[keyof typeof M]; severity: CatalogSeverity }>;
