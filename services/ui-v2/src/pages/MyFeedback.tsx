/**
 * "Báo cáo của tôi" (`/feedback`, `/feedback/:feedbackId`) — spec platform-feedback R-9…R-11, AD-11; 1c R-21,
 * AD-37; 1d R-22, R-23.
 * - Tab "Của tôi": báo cáo của chính người dùng, mới nhất trước, "Xem thêm" theo cursor.
 * - Tab "Của mảng" (chỉ khi `capabilities` có `feedback.view_domain`): báo cáo của người cùng mảng, lọc
 *   trạng thái/loại — CHỈ XEM (Modal ẩn form trả lời khi không phải báo cáo của mình). Có `feedback.view_all`
 *   (R-24): cùng tab, nhãn "Tất cả", backend trả mọi báo cáo. Team AI (`feedback.triage`, R-25): tab "Tất cả"
 *   đọc hàng đợi `/feedback/triage` và trả lời được trong Modal.
 * - Khối "Xuất Excel" (chỉ khi có `feedback.triage`).
 * `:feedbackId` mở chi tiết trong Modal trên trang này; tab giữ ở `?tab=domain` để đóng Modal quay đúng tab.
 *
 * Cổng capability ở đây FAIL-CLOSED (`resolved && can(...)`), khác `useCapability` fail-open: trang này mở
 * cho MỌI người báo lỗi, hiện tab/khối của lead/team AI khi `/auth/me` lỗi sẽ đưa người thường vào 403.
 * Backend vẫn là cổng thật (`require_domain_lead`, `require_triage`).
 *
 * IA: không có mục sidebar (không ở `NAV_ITEMS`) — vào từ panel "Báo lỗi" (link "Báo cáo của tôi" và
 * link mã FB-xxxx sau khi gửi). Không thêm route mới. Backend chặn bằng `feedback.submit`.
 */
import { PageFrame } from "@/components/PageFrame";
import { useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { PageHeader } from "@/components/ui";
import { cn } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { useCapabilitySet } from "@/lib/useCapability";
import { feedbackApi } from "@/lib/feedbackApi";
import type { FeedbackListFilters } from "@/lib/feedbackTypes";
import { FEEDBACK_MSG } from "@/components/feedback/feedbackMessages";
import { FeedbackDetailModal } from "@/components/feedback/FeedbackDetailModal";
import { FeedbackExport } from "@/components/feedback/FeedbackExport";
import { FeedbackFilters } from "@/components/feedback/FeedbackFilters";
import { FeedbackList } from "@/components/feedback/FeedbackList";
import { FEEDBACK_KEYS } from "@/components/feedback/useFeedbackSettings";

const MSG = defineMessages({
  desc: { id: "feedback.page.desc", defaultMessage: "Các lỗi và góp ý bạn đã gửi cho team AI. Mở một báo cáo để xem tiến độ, tải tệp và trả lời khi team cần thêm thông tin.", description: "Mô tả trang Báo cáo của tôi" },
  emptyTitle: { id: "feedback.page.empty-title", defaultMessage: "Bạn chưa gửi báo cáo nào", description: "Tiêu đề trạng thái trống" },
  emptyHint: { id: "feedback.page.empty-hint", defaultMessage: "Bấm nút \"Báo lỗi\" ở góc phải dưới màn hình để gửi lỗi hoặc góp ý.", description: "Gợi ý trạng thái trống" },
  table: { id: "feedback.page.table", defaultMessage: "Danh sách báo cáo của tôi", description: "aria-label bảng báo cáo" },
  tabs: { id: "feedback.page.tabs", defaultMessage: "Phạm vi báo cáo", description: "aria-label dải tab Của tôi / Của mảng" },
  tabMine: { id: "feedback.page.tab-mine", defaultMessage: "Của tôi", description: "Tab báo cáo do chính người dùng gửi" },
  tabDomain: { id: "feedback.page.tab-domain", defaultMessage: "Của mảng", description: "Tab báo cáo của người cùng mảng (chỉ lead mảng thấy)" },
  domainDesc: { id: "feedback.page.domain-desc", defaultMessage: "Báo cáo do người cùng mảng nghiệp vụ với bạn gửi, trong cùng pháp nhân. Bạn trả lời được, nhưng không đổi trạng thái.", description: "Giải thích tab Của mảng" },
  domainTable: { id: "feedback.page.domain-table", defaultMessage: "Danh sách báo cáo của mảng", description: "aria-label bảng báo cáo của mảng" },
  domainEmpty: { id: "feedback.page.domain-empty", defaultMessage: "Chưa có báo cáo nào của mảng khớp bộ lọc", description: "Trạng thái trống tab Của mảng" },
  tabAll: { id: "feedback.page.tab-all", defaultMessage: "Tất cả", description: "Tab mọi báo cáo (người có quyền xem mọi báo lỗi)" },
  allDesc: { id: "feedback.page.all-desc", defaultMessage: "Mọi báo cáo của mọi mảng và pháp nhân. Bạn trả lời được, nhưng không đổi trạng thái.", description: "Giải thích tab Tất cả" },
  allTable: { id: "feedback.page.all-table", defaultMessage: "Danh sách mọi báo cáo", description: "aria-label bảng mọi báo cáo" },
  triageDesc: { id: "feedback.page.triage-desc", defaultMessage: "Mọi báo cáo của mọi mảng và pháp nhân. Mở một báo cáo để trả lời người báo.", description: "Giải thích tab Tất cả cho team AI" },
  allEmpty: { id: "feedback.page.all-empty", defaultMessage: "Chưa có báo cáo nào khớp bộ lọc", description: "Trạng thái trống tab Tất cả" },
});

type TabId = "mine" | "domain";
const TAB_PARAM = "tab";

function DomainTab({ viewAll, triage }: { viewAll: boolean; triage: boolean }) {
  const [filters, setFilters] = useState<FeedbackListFilters>({});
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted">{t(triage ? MSG.triageDesc : viewAll ? MSG.allDesc : MSG.domainDesc)}</p>
      <FeedbackFilters value={filters} onChange={setFilters} />
      <FeedbackList
        queryKey={triage ? FEEDBACK_KEYS.triage(filters) : FEEDBACK_KEYS.domain(filters)}
        fetchPage={(cursor) => (triage ? feedbackApi.listTriage : feedbackApi.listDomain)({ ...filters, cursor })}
        tableLabel={t(viewAll ? MSG.allTable : MSG.domainTable)}
        emptyTitle={t(viewAll ? MSG.allEmpty : MSG.domainEmpty)}
        showReporter
        linkSearch={`?${TAB_PARAM}=domain`}
      />
    </div>
  );
}

export function MyFeedbackPage() {
  const { feedbackId } = useParams<{ feedbackId?: string }>();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const caps = useCapabilitySet();
  const canExport = caps.resolved && caps.can("feedback.triage");
  const canViewAll = canExport || (caps.resolved && caps.can("feedback.view_all"));
  const canViewDomain = canViewAll || (caps.resolved && caps.can("feedback.view_domain"));
  const tab: TabId = canViewDomain && params.get(TAB_PARAM) === "domain" ? "domain" : "mine";
  const tabs: { id: TabId; label: string }[] = [
    { id: "mine", label: t(MSG.tabMine) },
    { id: "domain", label: t(canViewAll ? MSG.tabAll : MSG.tabDomain) },
  ];
  const listPath = tab === "domain" ? `/feedback?${TAB_PARAM}=domain` : "/feedback";

  return (
    <PageFrame className="ao-rise" head={(
      <>
      <PageHeader title={t(FEEDBACK_MSG.myReports)} desc={t(MSG.desc)} />
      {canExport && <FeedbackExport />}
      {canViewDomain && (
        <div role="tablist" aria-label={t(MSG.tabs)} className="mb-4 flex flex-wrap gap-1">
          {tabs.map((x) => (
            <button
              key={x.id} type="button" role="tab" id={`feedback-tab-${x.id}`}
              aria-selected={tab === x.id} aria-controls={`feedback-panel-${x.id}`}
              onClick={() => navigate(x.id === "domain" ? `/feedback?${TAB_PARAM}=domain` : "/feedback")}
              className={cn(
                "rounded-xl px-3 py-1.5 text-xs font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                tab === x.id ? "bg-gradient-ai text-on-ai" : "bg-card text-muted hover:text-ink",
              )}
            >
              {x.label}
            </button>
          ))}
        </div>
      )}
      </>
    )}>
      <div
        role={canViewDomain ? "tabpanel" : undefined}
        id={`feedback-panel-${tab}`}
        aria-labelledby={canViewDomain ? `feedback-tab-${tab}` : undefined}
      >
        {tab === "domain" ? (
          <DomainTab viewAll={canViewAll} triage={canExport} />
        ) : (
          <FeedbackList
            queryKey={FEEDBACK_KEYS.mine}
            fetchPage={(cursor) => feedbackApi.listMine({ cursor })}
            tableLabel={t(MSG.table)}
            emptyTitle={t(MSG.emptyTitle)}
            emptyHint={t(MSG.emptyHint)}
          />
        )}
      </div>
      {feedbackId && (
        <FeedbackDetailModal
          key={feedbackId} feedbackId={feedbackId} onClose={() => navigate(listPath)}
          viewerSub={caps.username} othersReport={tab === "domain"} canTriage={canExport}
        />
      )}
    </PageFrame>
  );
}
