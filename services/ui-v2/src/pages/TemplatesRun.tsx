/**
 * Màn "Dùng mẫu" — `/templates/:id/run` (parity v2 `/templates/:id/run`).
 *
 * v2 route này là redirect sang `/workflows/:id/run`. Trên v3, id trên URL là id của
 * **mẫu** (`marketplace_listing`), không phải id quy trình — nên màn mở chi tiết mẫu,
 * cài vào đơn vị, rồi chỉ đường sang `/workflows` để chạy (xem `TemplateInstallPanel`).
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { BadgeCheck, Download, Star } from "lucide-react";
import { Badge, Button, Card, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { TemplateInstallPanel } from "@/components/templates/TemplateInstallPanel";
import { TemplateReviews } from "@/components/templates/TemplateReviews";
import {
  listingStatusLabel, pricingLabel, templatesApi, templatesErrorMessage, verticalLabel,
} from "@/lib/templatesApi";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  back: { id: "misc.templates.run.back", defaultMessage: "← Mẫu quy trình", description: "Nút quay lại danh sách mẫu" },
  title: { id: "misc.templates.run.title", defaultMessage: "Dùng mẫu", description: "Tiêu đề trang dùng mẫu khi chưa có dữ liệu" },
  missingId: { id: "misc.templates.run.missing-id", defaultMessage: "Thiếu mã mẫu trên đường dẫn.", description: "Lỗi thiếu mã mẫu trên URL" },
  loading: { id: "misc.templates.run.loading", defaultMessage: "Đang tải mẫu…", description: "Spinner khi tải mẫu" },
  openError: { id: "misc.templates.run.open-error", defaultMessage: "Không mở được mẫu này.", description: "Lỗi mở mẫu" },
  version: { id: "misc.templates.run.version", defaultMessage: "Bản {version}", description: "Huy hiệu phiên bản; {version} = số phiên bản" },
  verified: { id: "misc.templates.run.verified", defaultMessage: "Đã kiểm duyệt", description: "Huy hiệu mẫu đã kiểm duyệt" },
  info: { id: "misc.templates.run.info", defaultMessage: "Thông tin mẫu", description: "Tiêu đề thẻ thông tin mẫu" },
  pack: { id: "misc.templates.run.pack", defaultMessage: "Mã gói", description: "Nhãn mã gói" },
  publisher: { id: "misc.templates.run.publisher", defaultMessage: "Đơn vị phát hành", description: "Nhãn đơn vị phát hành" },
  region: { id: "misc.templates.run.region", defaultMessage: "Khu vực", description: "Nhãn khu vực" },
  reviews: { id: "misc.templates.run.reviews", defaultMessage: "Đánh giá", description: "Nhãn đánh giá" },
  rating: { id: "misc.templates.run.rating", defaultMessage: "{rating} / 5 · {count} đánh giá", description: "Điểm đánh giá; {rating} = điểm 1 chữ số thập phân, {count} = số đánh giá" },
  noRating: { id: "misc.templates.run.no-rating", defaultMessage: "Chưa có đánh giá", description: "Mẫu chưa có đánh giá" },
  installs: { id: "misc.templates.run.installs", defaultMessage: "Số lần cài", description: "Nhãn số lần cài" },
  published: { id: "misc.templates.run.published", defaultMessage: "Phát hành", description: "Nhãn ngày phát hành" },
  updated: { id: "misc.templates.run.updated", defaultMessage: "Cập nhật", description: "Nhãn ngày cập nhật" },
  note: { id: "misc.templates.run.note", defaultMessage: "Mẫu đã cài sẽ xuất hiện trong danh sách quy trình của đơn vị. Nếu chưa thấy, xem <link>Chạy quy trình</link> hoặc hỏi quản trị nền tảng.", description: "Ghi chú cuối thẻ; <link> = liên kết sang trang Chạy quy trình" },
});

export function TemplatesRunPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const listingId = id ?? "";

  const detail = useQuery({
    queryKey: ["templates", "listing", listingId],
    queryFn: () => templatesApi.get(listingId),
    enabled: Boolean(listingId),
  });

  const back = (
    <Button variant="ghost" onClick={() => navigate("/templates")}>{t(MSG.back)}</Button>
  );

  if (!listingId) {
    return (
      <div className="ao-rise">
        <PageHeader title={t(MSG.title)} actions={back} />
        <ErrorNote message={t(MSG.missingId)} />
      </div>
    );
  }

  if (detail.isLoading) {
    return (
      <div className="ao-rise">
        <PageHeader title={t(MSG.title)} actions={back} />
        <Spinner label={t(MSG.loading)} />
      </div>
    );
  }

  if (detail.isError || !detail.data) {
    return (
      <div className="ao-rise">
        <PageHeader title={t(MSG.title)} actions={back} />
        <ErrorNote message={templatesErrorMessage(detail.error, t(MSG.openError))} />
      </div>
    );
  }

  const listing = detail.data;
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["templates"] });

  return (
    <div className="ao-rise">
      <PageHeader title={listing.name} titleIsUserContent desc={listing.description || undefined} descIsUserContent actions={back} />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Badge className="bg-tab-teams-bg text-tab-teams">{verticalLabel(listing.vertical)}</Badge>
        <Badge className="bg-line-soft text-muted">{t(MSG.version, { version: listing.version })}</Badge>
        <Badge className="bg-line-soft text-muted">{pricingLabel(listing)}</Badge>
        <Badge className="bg-line-soft text-muted">{listingStatusLabel(listing.status)}</Badge>
        {listing.fpt_verified && (
          <Badge className="inline-flex items-center gap-1 bg-status-ok-bg text-status-ok">
            <BadgeCheck className="h-3.5 w-3.5" aria-hidden="true" />
            {t(MSG.verified)}
          </Badge>
        )}
      </div>

      <TemplateInstallPanel listing={listing} onInstalled={refresh} />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="text-sm font-semibold text-ink">{t(MSG.info)}</h2>
          <dl className="mt-3 grid grid-cols-[9rem_1fr] gap-y-2 text-sm">
            <dt className="text-muted">{t(MSG.pack)}</dt>
            <dd className="font-mono text-xs text-ink">{listing.pack_id}</dd>
            <dt className="text-muted">{t(MSG.publisher)}</dt>
            <dd className="text-ink">{listing.publisher_id}</dd>
            <dt className="text-muted">{t(MSG.region)}</dt>
            <dd className="text-ink">{listing.region_code?.toUpperCase() || "—"}</dd>
            <dt className="text-muted">{t(MSG.reviews)}</dt>
            <dd className="flex items-center gap-1.5 text-ink">
              <Star className="h-3.5 w-3.5 text-status-warn" aria-hidden="true" />
              {listing.ratings_count > 0
                ? t(MSG.rating, { rating: (listing.ratings_avg ?? 0).toFixed(1), count: listing.ratings_count })
                : t(MSG.noRating)}
            </dd>
            <dt className="text-muted">{t(MSG.installs)}</dt>
            <dd className="flex items-center gap-1.5 text-ink">
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              {listing.install_count ?? 0}
            </dd>
            <dt className="text-muted">{t(MSG.published)}</dt>
            <dd className="text-ink">{fmtDateTime(listing.created_at)}</dd>
            <dt className="text-muted">{t(MSG.updated)}</dt>
            <dd className="text-ink">{fmtDateTime(listing.updated_at)}</dd>
          </dl>
          <p className="mt-4 border-t border-line-soft pt-3 text-xs leading-5 text-muted">
            {tNode(MSG.note, {
              link: (chunks) => <Link to="/workflows" className="font-semibold text-accent hover:underline">{chunks}</Link>,
            })}
          </p>
        </Card>

        <TemplateReviews listingId={listing.id} reviews={listing.reviews ?? []} onReviewed={refresh} />
      </div>
    </div>
  );
}
