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
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  heading: { id: "misc.templates.install.heading", defaultMessage: "Dùng mẫu này", description: "Tiêu đề khối cài mẫu" },
  intro: { id: "misc.templates.install.intro", defaultMessage: "Cài mẫu sẽ thêm mẫu cho pháp nhân của bạn (bản {version}). Sau khi cài, mẫu được dựng thành quy trình để chạy — mở tab <b>Chạy quy trình</b> để chọn và chạy.", description: "Giải thích cài mẫu; {version} = phiên bản; <b> = tên tab in đậm" },
  notPublished: { id: "misc.templates.install.not-published", defaultMessage: "Mẫu này chưa được phát hành nên chưa cài được.", description: "Mẫu chưa phát hành" },
  installError: { id: "misc.templates.install.install-error", defaultMessage: "Không cài được mẫu — vui lòng thử lại.", description: "Lỗi chung khi cài mẫu" },
  already: { id: "misc.templates.install.already", defaultMessage: "Mẫu này đã được cài cho pháp nhân của bạn.", description: "Mẫu đã cài trước đó (409)" },
  installedAt: { id: "misc.templates.install.installed-at", defaultMessage: "Đã cài cho pháp nhân lúc {at}.", description: "Đã cài, kèm thời điểm; {at} = ngày giờ" },
  installed: { id: "misc.templates.install.installed", defaultMessage: "Đã cài cho pháp nhân.", description: "Đã cài, không có thời điểm" },
  installing: { id: "misc.templates.install.installing", defaultMessage: "Đang cài…", description: "Nút cài khi đang cài" },
  installedBtn: { id: "misc.templates.install.installed-button", defaultMessage: "Đã cài", description: "Nút cài sau khi đã cài" },
  install: { id: "misc.templates.install.install", defaultMessage: "Cài cho pháp nhân", description: "Nút cài mẫu" },
  goRun: { id: "misc.templates.install.go-run", defaultMessage: "Sang Chạy quy trình", description: "Liên kết sang trang Chạy quy trình" },
});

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
      <h2 className="text-sm font-semibold text-ink">{t(MSG.heading)}</h2>
      <p className="mt-1 text-sm leading-6 text-muted">
        {tNode(MSG.intro, { version: listing.version, b: (chunks) => <span className="font-semibold text-ink">{chunks}</span> })}
      </p>

      {!publishable && (
        <div className="mt-3">
          <ErrorNote message={t(MSG.notPublished)} />
        </div>
      )}

      {install.isError && !alreadyInstalled && (
        <div className="mt-3">
          <ErrorNote message={templatesErrorMessage(install.error, t(MSG.installError))} />
        </div>
      )}

      {installed && (
        <div className="mt-3 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">
          {alreadyInstalled
            ? t(MSG.already)
            : install.data?.installed_at
              ? t(MSG.installedAt, { at: fmtDateTime(install.data.installed_at) })
              : t(MSG.installed)}
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <Button disabled={!publishable || install.isPending || installed} onClick={() => install.mutate()}>
          {install.isPending ? t(MSG.installing) : installed ? t(MSG.installedBtn) : t(MSG.install)}
        </Button>
        <Link
          to="/workflows"
          className="inline-flex items-center rounded-xl border border-line bg-card px-4 py-2 text-sm font-semibold text-ink hover:bg-card-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          {t(MSG.goRun)}
        </Link>
      </div>
    </Card>
  );
}
