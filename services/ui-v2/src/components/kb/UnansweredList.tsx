/**
 * Danh sách câu chưa trả lời được — thân của tab cũ (spec kb-quality-wave-2 **R-26**: lọc ·
 * xuất · "Tạo câu hỏi đáp"; v2 R-37 / R-52: phòng ban, "Đã tạo VB-…-Fnnn"), nay thêm vòng tự
 * học (spec kb-learning-loop):
 *  - **R-2** cột + ô lọc **nhóm nguyên nhân** (`?group=`, backend lọc) và bảng đếm theo nhóm ×
 *    ngày (`UnansweredGroupSummary`); nhãn nhóm là DỮ LIỆU của bộ luật, không copy ở FE;
 *  - **R-1** "Chẩn đoán" mở trace của một dòng; **R-3** "Đánh dấu ca kiểm";
 *  - **R-5** cùng danh sách với nhóm CỐ ĐỊNH (`fixedGroup = content_gap`) là màn "Lỗ hổng nội
 *    dung" cho chủ tài liệu — không có backend mới. Cấp 1 / Cấp 2 chỉ thấy phòng mình (server
 *    chốt); Quản trị có ô Phòng ban để thu hẹp danh mục.
 *
 * Câu hỏi đã được redact PII trước khi lưu (R-08). Từ vựng lý do lấy từ `reasons` của phản hồi.
 */
import { useId, useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { kbApi } from "@/lib/kbApi";
import { faqErrorMessage, kbFaqApi } from "@/lib/kbFaqApi";
import type { KbUnansweredFilters, KbUnansweredRow } from "@/lib/kbFaqTypes";
import { kbLearningApi } from "@/lib/kbLearningApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { departmentLabel, readScopeNote } from "@/lib/kbQualityLabels";
import { EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { FaqEditDialog } from "@/components/kb/FaqEditDialog";
import { FaqHistoryDialog } from "@/components/kb/FaqHistoryDialog";
import { useCanConfigure } from "@/components/kb/LifecycleConfigShared";
import { BacklogFilters, ExportButtons, SELECT_CLS } from "@/components/kb/UnansweredFilters";
import { UnansweredTable } from "@/components/kb/UnansweredTable";
import { UnansweredGroupSummary } from "@/components/kb/UnansweredGroupSummary";
import { UnansweredDiagnosisDialog } from "@/components/kb/UnansweredDiagnosisDialog";
import { RegressionCaseDialog } from "@/components/kb/RegressionCaseDialog";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  groupsError: { id: "kb.unanswered-list.groups-error", defaultMessage: "Không tải được bảng nhóm nguyên nhân.", description: "Lỗi" },
  dept: { id: "kb.unanswered-list.dept", defaultMessage: "Phòng ban", description: "Nhãn" },
  anyDept: { id: "kb.unanswered-list.any-dept", defaultMessage: "Mọi phòng ban", description: "Lựa chọn" },
  pickCategory: { id: "kb.unanswered-list.pick-category", defaultMessage: "Chọn một danh mục của phòng {dept} để chỉ xem câu của phòng đó.", description: "Gợi ý chọn danh mục" },
  total: { id: "kb.unanswered-list.total", defaultMessage: "{n} câu khớp bộ lọc", description: "Số câu khớp" },
  showing: { id: "kb.unanswered-list.showing", defaultMessage: " · đang xem {n} câu mới nhất", description: "Hậu tố (giữ dấu cách đầu)" },
  saved: { id: "kb.unanswered-list.saved", defaultMessage: "Đã lưu ca kiểm #{id} — xem ở mục \"Ca kiểm hồi quy\".", description: "Thông báo" },
  loading: { id: "kb.unanswered-list.loading", defaultMessage: "Đang tải backlog…", description: "Spinner" },
  loadError: { id: "kb.unanswered-list.load-error", defaultMessage: "Không tải được backlog — có thể bạn thiếu quyền kb.admin.", description: "Lỗi" },
  emptyTitle: { id: "kb.unanswered-list.empty-title", defaultMessage: "Không có câu hỏi nào khớp bộ lọc", description: "Rỗng" },
  emptyHint: { id: "kb.unanswered-list.empty-hint", defaultMessage: "Mỗi lần Tím không đủ căn cứ để trả lời, câu hỏi sẽ xuất hiện ở đây.", description: "Rỗng" },
});

export function UnansweredList({ fixedGroup, emptyHint }: {
  /** Nhóm cố định (R-5 "Lỗ hổng nội dung") — ẩn ô lọc nhóm và bảng đếm nhóm. */
  fixedGroup?: string;
  emptyHint?: string;
}) {
  const ids = useId();
  const [filters, setFilters] = useState<KbUnansweredFilters>({});
  const [department, setDepartment] = useState("");
  const [creating, setCreating] = useState<KbUnansweredRow | null>(null);
  const [faq, setFaq] = useState<{ id: number; code: string } | null>(null);
  const [diagnosing, setDiagnosing] = useState<KbUnansweredRow | null>(null);
  const [marking, setMarking] = useState<KbUnansweredRow | null>(null);
  const [notice, setNotice] = useState("");
  const isAdmin = useCanConfigure();
  // D-15: Quản trị không là thành viên phòng ban ⇒ chỉ xem (không có nút tạo FAQ).
  const me = useQuery({
    queryKey: ["kb", "me", "permissions"], queryFn: () => kbLifecycleApi.myPermissions(), staleTime: 5 * 60_000,
  });
  const canCreate = !me.data?.admin_read_only;
  const applied: KbUnansweredFilters = fixedGroup ? { ...filters, group: fixedGroup } : filters;

  const backlog = useQuery({
    queryKey: ["kb", "unanswered", applied],
    queryFn: () => kbFaqApi.listUnanswered(applied),
    // Giữ trang trước trong lúc đổi bộ lọc: `reasons` (từ vựng ô lọc) đi kèm dữ liệu.
    placeholderData: keepPreviousData,
  });
  const groups = useQuery({ queryKey: ["kb", "unanswered", "groups"], queryFn: () => kbLearningApi.unansweredGroups() });
  const categories = useQuery({ queryKey: ["kb", "categories"], queryFn: () => kbApi.listCategories() });

  const active = useMemo(
    () => (categories.data?.categories ?? []).filter((c) => c.status === "active"), [categories.data],
  );
  const departments = useMemo(
    () => [...new Set(active.map((c) => c.owner_department_slug).filter((d): d is string => !!d))].sort(),
    [active],
  );
  const shownCategories = department ? active.filter((c) => c.owner_department_slug === department) : active;
  const vocab = groups.data?.groups ?? [];
  const rows = backlog.data?.unanswered ?? [];
  const total = backlog.data?.total ?? 0;

  return (
    <div className="flex flex-col gap-4">
      {!fixedGroup && groups.data && (
        <UnansweredGroupSummary
          data={groups.data} selected={filters.group}
          onSelect={(group) => setFilters({ ...filters, group })}
        />
      )}
      {groups.isError && <ErrorNote message={t(MSG.groupsError)} />}

      <div className="flex flex-wrap items-end gap-3">
        {fixedGroup && isAdmin && departments.length > 0 && (
          <div className="flex flex-col gap-1">
            <label htmlFor={`${ids}-dept`} className="text-xs font-medium text-ink">{t(MSG.dept)}</label>
            <select
              id={`${ids}-dept`} className={SELECT_CLS} value={department}
              onChange={(e) => { setDepartment(e.target.value); setFilters({ ...filters, category_id: undefined }); }}
            >
              <option value="">{t(MSG.anyDept)}</option>
              {departments.map((d) => <option key={d} value={d}>{departmentLabel(d)}</option>)}
            </select>
          </div>
        )}
        <BacklogFilters
          value={filters} onChange={setFilters} reasons={backlog.data?.reasons ?? []}
          categories={shownCategories} groups={fixedGroup ? undefined : vocab}
        />
      </div>
      {fixedGroup && department && !filters.category_id && (
        <p className="text-xs text-muted" role="note">
          {t(MSG.pickCategory, { dept: departmentLabel(department) })}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <p className="text-sm text-muted">
          {t(MSG.total, { n: total })}
          {rows.length < total && t(MSG.showing, { n: rows.length })}
          {` · ${readScopeNote(isAdmin)}`}
        </p>
        <div className="ml-auto"><ExportButtons filters={applied} /></div>
      </div>
      {notice && <p className="text-sm text-status-ok" role="status">{notice}</p>}

      {creating && (
        <FaqEditDialog faqId={null} defaultQuestion={creating.question_redacted}
          sourceUnansweredId={creating.id} onClose={() => setCreating(null)} />
      )}
      {faq && <FaqHistoryDialog faqId={faq.id} code={faq.code} onClose={() => setFaq(null)} />}
      {diagnosing && (
        <UnansweredDiagnosisDialog
          rowId={diagnosing.id} groups={vocab} onClose={() => setDiagnosing(null)}
          onMarkCase={() => { setMarking(diagnosing); setDiagnosing(null); }}
        />
      )}
      {marking && (
        <RegressionCaseDialog
          target={{ mode: "create", unansweredId: marking.id, question: marking.question_redacted }}
          onClose={() => setMarking(null)}
          onSaved={(c) => setNotice(t(MSG.saved, { id: c.id }))}
        />
      )}

      {backlog.isLoading && <Spinner label={t(MSG.loading)} />}
      {backlog.isError && (
        <ErrorNote message={faqErrorMessage(backlog.error, t(MSG.loadError))} />
      )}
      {!backlog.isLoading && !backlog.isError && rows.length === 0 && (
        <EmptyState
          title={t(MSG.emptyTitle)}
          hint={emptyHint ?? t(MSG.emptyHint)}
        />
      )}
      {rows.length > 0 && (
        <UnansweredTable
          rows={rows} groups={vocab} canCreate={canCreate}
          onCreate={setCreating} onOpenFaq={(id, code) => setFaq({ id, code })}
          onDiagnose={setDiagnosing} onMarkCase={(r) => { setNotice(""); setMarking(r); }}
        />
      )}
    </div>
  );
}
