/**
 * Trang "Nhật ký" (`/audit`) — parity v2 `pages-next/AuditTimeline.tsx`.
 *
 * Toàn hệ thống, hoặc lọc theo một ca làm qua `?run_id=…` (v2 cũng nhận cả
 * `/runs/:id/audit` và `/audit?run_id=`; ở v3 route param do App.tsx quyết —
 * xem INTEGRATION REQUEST trong handoff). Dòng thời gian + bộ lọc + xuất CSV
 * nằm trong `components/audit/AuditTimeline.tsx` để chi tiết ca làm nhúng lại
 * đúng một component, không dựng bản thứ hai.
 */
import { Link, useParams, useSearchParams } from "react-router-dom";
import { PageHeader, ErrorNote } from "@/components/ui";
import { AuditTimeline } from "@/components/audit/AuditTimeline";
import { useCapability } from "@/lib/useCapability";

export function AuditPage() {
  // Nhận cả hai đường: `/runs/:id/audit` (route param) và `/audit?run_id=…`.
  const { id: runIdParam } = useParams<{ id: string }>();
  const [searchParams] = useSearchParams();
  const runId = runIdParam || searchParams.get("run_id") || undefined;
  const capability = useCapability("audit.read");

  return (
    <>
      <PageHeader
        title="Nhật ký"
        desc={
          runId
            ? "Mọi thao tác đã ghi lại cho ca làm này — ai làm, lúc nào, kết quả ra sao."
            : "Mọi thao tác quan trọng trong hệ thống: đăng nhập, chạy quy trình, duyệt phiếu, tải dữ liệu. Chỉ đọc, không sửa được."
        }
      />

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message="Bạn chưa được cấp quyền đọc nhật ký (audit.read). Liên hệ quản trị nền tảng." />
        </div>
      )}

      {runId && (
        <p className="mb-4 flex flex-wrap items-center gap-3 text-sm text-muted">
          <span>
            Đang xem nhật ký của ca làm <span className="font-mono text-ink">{runId}</span>
          </span>
          <Link
            to={`/runs/${runId}`}
            className="rounded text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            ← Về chi tiết ca làm
          </Link>
        </p>
      )}

      <AuditTimeline runId={runId} />
    </>
  );
}
