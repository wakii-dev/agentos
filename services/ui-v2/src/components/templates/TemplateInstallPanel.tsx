/**
 * Khối "Cài mẫu vào đơn vị" của màn `/templates/:id/run`.
 *
 * Hợp đồng thật (`routes_marketplace.py::install_listing`): cài mẫu CHỈ ghi một hàng
 * `marketplace_install` cho tenant — **không** sinh ra quy trình chạy được. Nên màn
 * nói đúng điều đó bằng chữ và chỉ đường sang `/workflows`; FE KHÔNG tự suy
 * `workflow_id` từ `pack_id` (chưa có hợp đồng nào nối hai thứ — xem handoff OQ-D1).
 *
 * Không có endpoint "mẫu nào tenant tôi đã cài" (store có `list_tenant_installs`
 * nhưng chưa có route) ⇒ trạng thái "đã cài" chỉ biết sau khi bấm cài và nhận 409.
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ApiError } from "@/lib/http";
import { Button, Card, ErrorNote } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { templatesApi, templatesErrorMessage, type TemplateDetail, type TemplateInstall } from "@/lib/templatesApi";

export function TemplateInstallPanel({
  listing, onInstalled,
}: {
  listing: TemplateDetail;
  onInstalled?: () => void;
}) {
  const [alreadyInstalled, setAlreadyInstalled] = useState(false);

  const install = useMutation<TemplateInstall>({
    mutationFn: () => templatesApi.install(listing.id),
    onSuccess: () => onInstalled?.(),
    onError: (e) => {
      // 409 không phải "lỗi của người dùng": mẫu đã có trong đơn vị rồi.
      if (e instanceof ApiError && e.status === 409) setAlreadyInstalled(true);
    },
  });

  const installed = install.isSuccess || alreadyInstalled;
  const publishable = listing.status === "published";

  return (
    <Card className="mb-4">
      <h2 className="text-sm font-semibold text-ink">Dùng mẫu này</h2>
      <p className="mt-1 text-sm leading-6 text-muted">
        Cài mẫu sẽ thêm mẫu vào đơn vị của bạn (bản {listing.version}). Sau khi cài, mẫu được dựng thành quy trình để
        chạy — mở tab <span className="font-semibold text-ink">Chạy quy trình</span> để chọn và chạy.
      </p>

      {!publishable && (
        <div className="mt-3">
          <ErrorNote message="Mẫu này chưa được phát hành nên chưa cài được." />
        </div>
      )}

      {install.isError && !alreadyInstalled && (
        <div className="mt-3">
          <ErrorNote message={templatesErrorMessage(install.error, "Không cài được mẫu — vui lòng thử lại.")} />
        </div>
      )}

      {installed && (
        <div className="mt-3 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">
          {alreadyInstalled
            ? "Mẫu này đã có trong đơn vị của bạn."
            : `Đã cài vào đơn vị${install.data?.installed_at ? ` lúc ${fmtDateTime(install.data.installed_at)}` : ""}.`}
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <Button disabled={!publishable || install.isPending || installed} onClick={() => install.mutate()}>
          {install.isPending ? "Đang cài…" : installed ? "Đã cài" : "Cài vào đơn vị"}
        </Button>
        <Link
          to="/workflows"
          className="inline-flex items-center rounded-xl border border-line bg-card px-4 py-2 text-sm font-semibold text-ink hover:bg-card-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          Sang Chạy quy trình
        </Link>
      </div>
    </Card>
  );
}
