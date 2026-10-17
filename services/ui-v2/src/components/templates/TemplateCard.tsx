/**
 * Thẻ một mẫu quy trình trong danh sách "Mẫu quy trình".
 *
 * Chỉ hiển thị — mọi số liệu (điểm đánh giá, số lần cài) do backend tính
 * (`marketplace_listing`). Màu qua semantic token (rules §3.7).
 */
import { Link } from "react-router-dom";
import { ArrowRight, BadgeCheck, Download, Star } from "lucide-react";
import { Badge, Card } from "@/components/ui";
import {
  listingStatusLabel, pricingLabel, verticalLabel, type TemplateListing,
} from "@/lib/templatesApi";

export function TemplateCard({ listing }: { listing: TemplateListing }) {
  const rating = listing.ratings_avg ?? 0;
  const published = listing.status === "published";
  return (
    <Link to={`/templates/${encodeURIComponent(listing.id)}/run`} className="block">
      <Card className="neon-hover group h-full p-6 hover:-translate-y-1 hover:border-accent/45 hover:shadow-[var(--shadow-card-hover)]">
        <div className="flex h-full flex-col">
          <div className="flex items-start justify-between gap-3">
            <Badge className="bg-tab-teams-bg text-tab-teams">{verticalLabel(listing.vertical)}</Badge>
            <div className="flex shrink-0 items-center gap-1.5">
              {listing.fpt_verified && (
                <Badge className="inline-flex items-center gap-1 bg-status-ok-bg text-status-ok">
                  <BadgeCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  Đã kiểm duyệt
                </Badge>
              )}
              {!published && <Badge className="bg-status-warn-bg text-status-warn">{listingStatusLabel(listing.status)}</Badge>}
            </div>
          </div>

          <div className="mt-4">
            <h2 className="text-lg font-semibold tracking-tight text-ink">{listing.name}</h2>
            <p className="mt-1 text-xs text-muted">
              Bản {listing.version} · {pricingLabel(listing)}
            </p>
            {listing.description && (
              <p className="mt-2 line-clamp-3 text-sm leading-6 text-muted">{listing.description}</p>
            )}
          </div>

          <div className="mt-auto flex items-end justify-between gap-4 border-t border-line-soft pt-4 text-xs text-muted">
            <div className="space-y-1.5">
              <span className="flex items-center gap-1.5">
                <Star className="h-3.5 w-3.5" aria-hidden="true" />
                {listing.ratings_count > 0 ? `${rating.toFixed(1)} / 5 · ${listing.ratings_count} đánh giá` : "Chưa có đánh giá"}
              </span>
              <span className="flex items-center gap-1.5">
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                {listing.install_count ?? 0} lần cài
                {listing.recent_installs != null && ` · ${listing.recent_installs} lần trong 7 ngày`}
              </span>
            </div>
            <span className="inline-flex items-center gap-1 font-semibold text-accent">
              Dùng mẫu <ArrowRight className="h-3.5 w-3.5 transition group-hover:translate-x-0.5" aria-hidden="true" />
            </span>
          </div>
        </div>
      </Card>
    </Link>
  );
}
