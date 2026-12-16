/**
 * Trang "Nhật ký" (`/audit`) — parity v2 `pages-next/AuditTimeline.tsx`.
 *
 * Toàn hệ thống, hoặc lọc theo một ca làm qua `?run_id=…` (v2 cũng nhận cả
 * `/runs/:id/audit` và `/audit?run_id=`; ở v3 route param do App.tsx quyết —
 * xem INTEGRATION REQUEST trong handoff). Dòng thời gian + bộ lọc + xuất CSV
 * nằm trong `components/audit/AuditTimeline.tsx` để chi tiết ca làm nhúng lại
 * đúng một component, không dựng bản thứ hai.
 */
import { PageFrame } from "@/components/PageFrame";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { PageHeader, ErrorNote } from "@/components/ui";
import { AuditTimeline } from "@/components/audit/AuditTimeline";
import { useCapability } from "@/lib/useCapability";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "admin.audit.page.title", defaultMessage: "Nhật ký", description: "Tiêu đề trang Nhật ký" },
  descRun: { id: "admin.audit.page.desc-run", defaultMessage: "Mọi thao tác đã ghi lại cho ca làm này — ai làm, lúc nào, kết quả ra sao.", description: "Mô tả trang khi lọc theo một ca làm" },
  descAll: { id: "admin.audit.page.desc-all", defaultMessage: "Mọi thao tác quan trọng trong hệ thống: đăng nhập, chạy quy trình, duyệt phiếu, tải dữ liệu. Chỉ đọc, không sửa được.", description: "Mô tả trang nhật ký toàn hệ thống" },
  noAccess: { id: "admin.audit.page.no-access", defaultMessage: "Bạn chưa được cấp quyền đọc nhật ký (audit.read). Liên hệ quản trị nền tảng.", description: "Cảnh báo thiếu quyền audit.read" },
  viewingRun: { id: "admin.audit.page.viewing-run", defaultMessage: "Đang xem nhật ký của ca làm <code>{runId}</code>", description: "Dòng cho biết đang lọc theo ca làm; <code> bọc mã ca làm" },
  backToRun: { id: "admin.audit.page.back-to-run", defaultMessage: "← Về chi tiết ca làm", description: "Liên kết về trang chi tiết ca làm" },
});

export function AuditPage() {
  // Nhận cả hai đường: `/runs/:id/audit` (route param) và `/audit?run_id=…`.
  const { id: runIdParam } = useParams<{ id: string }>();
  const [searchParams] = useSearchParams();
  const runId = runIdParam || searchParams.get("run_id") || undefined;
  const capability = useCapability("audit.read");

  return (
    <PageFrame head={(
      <>
      <PageHeader
        title={t(MSG.title)}
        desc={
          runId
            ? t(MSG.descRun)
            : t(MSG.descAll)
        }
      />

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message={t(MSG.noAccess)} />
        </div>
      )}
      </>
    )}>

      {runId && (
        <p className="mb-4 flex flex-wrap items-center gap-3 text-sm text-muted">
          <span>
            {tNode(MSG.viewingRun, { runId, code: (chunks) => <span className="font-mono text-ink">{chunks}</span> })}
          </span>
          <Link
            to={`/runs/${runId}`}
            className="rounded text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            {t(MSG.backToRun)}
          </Link>
        </p>
      )}

      <AuditTimeline runId={runId} />
    </PageFrame>
  );
}
