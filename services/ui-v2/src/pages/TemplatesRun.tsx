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
    <Button variant="ghost" onClick={() => navigate("/templates")}>← Mẫu quy trình</Button>
  );

  if (!listingId) {
    return (
      <div className="ao-rise">
        <PageHeader title="Dùng mẫu" actions={back} />
        <ErrorNote message="Thiếu mã mẫu trên đường dẫn." />
      </div>
    );
  }

  if (detail.isLoading) {
    return (
      <div className="ao-rise">
        <PageHeader title="Dùng mẫu" actions={back} />
        <Spinner label="Đang tải mẫu…" />
      </div>
    );
  }

  if (detail.isError || !detail.data) {
    return (
      <div className="ao-rise">
        <PageHeader title="Dùng mẫu" actions={back} />
        <ErrorNote message={templatesErrorMessage(detail.error, "Không mở được mẫu này.")} />
      </div>
    );
  }

  const listing = detail.data;
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["templates"] });

  return (
    <div className="ao-rise">
      <PageHeader title={listing.name} desc={listing.description || undefined} actions={back} />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Badge className="bg-tab-teams-bg text-tab-teams">{verticalLabel(listing.vertical)}</Badge>
        <Badge className="bg-line-soft text-muted">Bản {listing.version}</Badge>
        <Badge className="bg-line-soft text-muted">{pricingLabel(listing)}</Badge>
        <Badge className="bg-line-soft text-muted">{listingStatusLabel(listing.status)}</Badge>
        {listing.fpt_verified && (
          <Badge className="inline-flex items-center gap-1 bg-status-ok-bg text-status-ok">
            <BadgeCheck className="h-3.5 w-3.5" aria-hidden="true" />
            Đã kiểm duyệt
          </Badge>
        )}
      </div>

      <TemplateInstallPanel listing={listing} onInstalled={refresh} />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="text-sm font-semibold text-ink">Thông tin mẫu</h2>
          <dl className="mt-3 grid grid-cols-[9rem_1fr] gap-y-2 text-sm">
            <dt className="text-muted">Mã gói</dt>
            <dd className="font-mono text-xs text-ink">{listing.pack_id}</dd>
            <dt className="text-muted">Đơn vị phát hành</dt>
            <dd className="text-ink">{listing.publisher_id}</dd>
            <dt className="text-muted">Khu vực</dt>
            <dd className="text-ink">{listing.region_code?.toUpperCase() || "—"}</dd>
            <dt className="text-muted">Đánh giá</dt>
            <dd className="flex items-center gap-1.5 text-ink">
              <Star className="h-3.5 w-3.5 text-status-warn" aria-hidden="true" />
              {listing.ratings_count > 0
                ? `${(listing.ratings_avg ?? 0).toFixed(1)} / 5 · ${listing.ratings_count} đánh giá`
                : "Chưa có đánh giá"}
            </dd>
            <dt className="text-muted">Số lần cài</dt>
            <dd className="flex items-center gap-1.5 text-ink">
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              {listing.install_count ?? 0}
            </dd>
            <dt className="text-muted">Phát hành</dt>
            <dd className="text-ink">{fmtDateTime(listing.created_at)}</dd>
            <dt className="text-muted">Cập nhật</dt>
            <dd className="text-ink">{fmtDateTime(listing.updated_at)}</dd>
          </dl>
          <p className="mt-4 border-t border-line-soft pt-3 text-xs leading-5 text-muted">
            Mẫu đã cài sẽ xuất hiện trong danh sách quy trình của đơn vị. Nếu chưa thấy, xem{" "}
            <Link to="/workflows" className="font-semibold text-accent hover:underline">Chạy quy trình</Link> hoặc hỏi
            quản trị nền tảng.
          </p>
        </Card>

        <TemplateReviews listingId={listing.id} reviews={listing.reviews ?? []} onReviewed={refresh} />
      </div>
    </div>
  );
}
