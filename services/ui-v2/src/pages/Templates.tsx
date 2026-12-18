/**
 * Màn "Mẫu quy trình" — `/templates` (parity v2 `/templates`).
 *
 * v2 route `/templates` chỉ là redirect sang `/workflows` (catalog quy trình — v3 đã
 * có). Nên màn này mang nội dung mà v3 thực sự còn thiếu: **mẫu cài được** từ
 * marketplace (`docs/project/v2-v3-gap.md` §2 → T-38), KHÔNG nhân bản `/workflows`.
 *
 * Phân trang bằng `limit/offset` vì `count` của backend là số phần tử của TRANG
 * (`len(results)`), không phải tổng số mẫu — không hiện "x/y" để không nói sai số.
 */
import { PageFrame } from "@/components/PageFrame";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { Button, EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { TemplateCard } from "@/components/templates/TemplateCard";
import {
  EMPTY_TEMPLATE_FILTERS, TemplateFilters, type TemplateFilterState,
} from "@/components/templates/TemplateFilters";
import { templatesApi, templatesErrorMessage, type TemplateListing } from "@/lib/templatesApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "misc.templates.page.title", defaultMessage: "Mẫu quy trình", description: "Tiêu đề trang Mẫu quy trình" },
  desc: { id: "misc.templates.page.desc", defaultMessage: "Các mẫu quy trình đã phát hành. Chọn một mẫu để xem chi tiết và cài cho pháp nhân của bạn, sau đó chạy ở tab Chạy quy trình.", description: "Mô tả trang Mẫu quy trình" },
  featured: { id: "misc.templates.page.featured.title", defaultMessage: "Mẫu được kiểm duyệt", description: "Hàng mẫu nổi bật: đã kiểm duyệt" },
  featuredHint: { id: "misc.templates.page.featured.hint", defaultMessage: "Mẫu do nền tảng xác nhận nội dung.", description: "Gợi ý hàng mẫu kiểm duyệt" },
  trending: { id: "misc.templates.page.trending.title", defaultMessage: "Được dùng nhiều trong 7 ngày", description: "Hàng mẫu: dùng nhiều 7 ngày" },
  trendingHint: { id: "misc.templates.page.trending.hint", defaultMessage: "Số lần cài gần đây cao nhất.", description: "Gợi ý hàng mẫu dùng nhiều" },
  topRated: { id: "misc.templates.page.top-rated.title", defaultMessage: "Điểm đánh giá cao", description: "Hàng mẫu: điểm cao" },
  topRatedHint: { id: "misc.templates.page.top-rated.hint", defaultMessage: "Từ 4,5 sao và có ít nhất 5 đánh giá.", description: "Gợi ý hàng mẫu điểm cao" },
  results: { id: "misc.templates.page.results", defaultMessage: "Kết quả tìm kiếm", description: "Tiêu đề danh sách khi có lọc" },
  all: { id: "misc.templates.page.all", defaultMessage: "Tất cả mẫu", description: "Tiêu đề danh sách khi không lọc" },
  loading: { id: "misc.templates.page.loading", defaultMessage: "Đang tải danh sách mẫu…", description: "Spinner khi tải danh sách mẫu" },
  loadError: { id: "misc.templates.page.load-error", defaultMessage: "Không tải được danh sách mẫu quy trình.", description: "Lỗi tải danh sách mẫu" },
  noMatch: { id: "misc.templates.page.no-match", defaultMessage: "Không có mẫu nào khớp bộ lọc", description: "Trạng thái rỗng khi có lọc" },
  none: { id: "misc.templates.page.none", defaultMessage: "Chưa có mẫu quy trình nào được phát hành", description: "Trạng thái rỗng khi không có mẫu" },
  noMatchHint: { id: "misc.templates.page.no-match-hint", defaultMessage: "Thử bỏ một vài điều kiện lọc.", description: "Gợi ý khi không khớp lọc" },
  noneHint: { id: "misc.templates.page.none-hint", defaultMessage: "Khi có mẫu được phát hành cho pháp nhân của bạn, mẫu sẽ xuất hiện ở đây.", description: "Gợi ý khi chưa có mẫu" },
  prev: { id: "misc.templates.page.prev", defaultMessage: "← Trang trước", description: "Nút trang trước" },
  next: { id: "misc.templates.page.next", defaultMessage: "Trang sau →", description: "Nút trang sau" },
});

const PAGE_SIZE = 24;

function DiscoveryRow({ title, hint, listings }: { title: string; hint: string; listings: TemplateListing[] }) {
  if (listings.length === 0) return null;
  return (
    <section className="mb-8" aria-labelledby={`tpl-row-${title}`}>
      <div className="mb-3">
        <h2 id={`tpl-row-${title}`} className="flex items-center gap-2 text-base font-semibold text-ink">
          <Sparkles className="h-4 w-4 text-accent" aria-hidden="true" />
          {title}
        </h2>
        <p className="mt-1 text-sm text-muted">{hint}</p>
      </div>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {listings.slice(0, 3).map((l) => (
          <TemplateCard key={`${title}-${l.id}`} listing={l} />
        ))}
      </div>
    </section>
  );
}

export function TemplatesPage() {
  const [filters, setFilters] = useState<TemplateFilterState>(EMPTY_TEMPLATE_FILTERS);
  const [offset, setOffset] = useState(0);

  const query = {
    search: filters.search || undefined,
    vertical: filters.vertical || undefined,
    pricing_model: filters.pricing_model || undefined,
    min_rating: filters.min_rating ? Number(filters.min_rating) : undefined,
    limit: PAGE_SIZE,
    offset,
  };

  const listings = useQuery({
    queryKey: ["templates", "listings", query],
    queryFn: () => templatesApi.list(query),
  });

  const discovery = useQuery({
    queryKey: ["templates", "discovery"],
    queryFn: () => templatesApi.discovery(),
  });

  const items = listings.data?.listings ?? [];
  const filtered = Boolean(filters.search || filters.vertical || filters.pricing_model || filters.min_rating);
  const hasNext = items.length === PAGE_SIZE;

  return (
    <PageFrame className="ao-rise" head={(
      <>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
      />

      <TemplateFilters
        value={filters}
        onChange={(next) => {
          setFilters(next);
          setOffset(0);
        }}
      />
      </>
    )}>
      {!filtered && offset === 0 && discovery.data && (
        <>
          <DiscoveryRow
            title={t(MSG.featured)}
            hint={t(MSG.featuredHint)}
            listings={discovery.data.featured}
          />
          <DiscoveryRow
            title={t(MSG.trending)}
            hint={t(MSG.trendingHint)}
            listings={discovery.data.trending}
          />
          <DiscoveryRow
            title={t(MSG.topRated)}
            hint={t(MSG.topRatedHint)}
            listings={discovery.data.top_rated}
          />
        </>
      )}

      <section aria-labelledby="tpl-all-heading">
        <h2 id="tpl-all-heading" className="mb-3 text-base font-semibold text-ink">
          {filtered ? t(MSG.results) : t(MSG.all)}
        </h2>

        {listings.isLoading && <Spinner label={t(MSG.loading)} />}
        {listings.isError && (
          <ErrorNote message={templatesErrorMessage(listings.error, t(MSG.loadError))} />
        )}

        {!listings.isLoading && !listings.isError && items.length === 0 && (
          <EmptyState
            title={filtered ? t(MSG.noMatch) : t(MSG.none)}
            hint={
              filtered
                ? t(MSG.noMatchHint)
                : t(MSG.noneHint)
            }
          />
        )}

        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {items.map((l) => (
            <TemplateCard key={l.id} listing={l} />
          ))}
        </div>

        {(offset > 0 || hasNext) && (
          <div className="mt-6 flex items-center gap-3">
            <Button variant="ghost" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
              {t(MSG.prev)}
            </Button>
            <Button variant="ghost" disabled={!hasNext} onClick={() => setOffset(offset + PAGE_SIZE)}>
              {t(MSG.next)}
            </Button>
          </div>
        )}
      </section>
    </PageFrame>
  );
}
