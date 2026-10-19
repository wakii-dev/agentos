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
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { Button, EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { TemplateCard } from "@/components/templates/TemplateCard";
import {
  EMPTY_TEMPLATE_FILTERS, TemplateFilters, type TemplateFilterState,
} from "@/components/templates/TemplateFilters";
import { templatesApi, templatesErrorMessage, type TemplateListing } from "@/lib/templatesApi";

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
    <div className="ao-rise">
      <PageHeader
        title="Mẫu quy trình"
        desc="Các mẫu quy trình đã phát hành. Chọn một mẫu để xem chi tiết và cài vào đơn vị của bạn, sau đó chạy ở tab Chạy quy trình."
      />

      <TemplateFilters
        value={filters}
        onChange={(next) => {
          setFilters(next);
          setOffset(0);
        }}
      />

      {!filtered && offset === 0 && discovery.data && (
        <>
          <DiscoveryRow
            title="Mẫu được kiểm duyệt"
            hint="Mẫu do nền tảng xác nhận nội dung."
            listings={discovery.data.featured}
          />
          <DiscoveryRow
            title="Được dùng nhiều trong 7 ngày"
            hint="Số lần cài gần đây cao nhất."
            listings={discovery.data.trending}
          />
          <DiscoveryRow
            title="Điểm đánh giá cao"
            hint="Từ 4,5 sao và có ít nhất 5 đánh giá."
            listings={discovery.data.top_rated}
          />
        </>
      )}

      <section aria-labelledby="tpl-all-heading">
        <h2 id="tpl-all-heading" className="mb-3 text-base font-semibold text-ink">
          {filtered ? "Kết quả tìm kiếm" : "Tất cả mẫu"}
        </h2>

        {listings.isLoading && <Spinner label="Đang tải danh sách mẫu…" />}
        {listings.isError && (
          <ErrorNote message={templatesErrorMessage(listings.error, "Không tải được danh sách mẫu quy trình.")} />
        )}

        {!listings.isLoading && !listings.isError && items.length === 0 && (
          <EmptyState
            title={filtered ? "Không có mẫu nào khớp bộ lọc" : "Chưa có mẫu quy trình nào được phát hành"}
            hint={
              filtered
                ? "Thử bỏ một vài điều kiện lọc."
                : "Khi có mẫu được phát hành cho đơn vị của bạn, mẫu sẽ xuất hiện ở đây."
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
              ← Trang trước
            </Button>
            <Button variant="ghost" disabled={!hasNext} onClick={() => setOffset(offset + PAGE_SIZE)}>
              Trang sau →
            </Button>
          </div>
        )}
      </section>
    </div>
  );
}
