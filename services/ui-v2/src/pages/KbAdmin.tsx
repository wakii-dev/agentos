/**
 * Trang "Quản trị kho văn bản" (spec kb-policy-chatbot T-7 · R-01, R-02, R-07, R-17).
 *
 * Quyền THỰC SỰ do backend quyết (`require_permission("kb.admin")`); ở đây chỉ
 * bật/tắt hiển thị theo `capabilities` và nói rõ khi không có quyền — màn không
 * bao giờ im lặng trống rỗng.
 */
import { useCallback, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { kbApi } from "@/lib/kbApi";
import { useCapability } from "@/lib/useCapability";
import { cn } from "@/lib/format";
import { ErrorNote, PageHeader } from "@/components/ui";
import { DocumentUploadForm } from "@/components/kb/DocumentUploadForm";
import { DocumentsTable } from "@/components/kb/DocumentsTable";
import { ScopesTab } from "@/components/kb/ScopesTab";
import { SourcesTab } from "@/components/kb/SourcesTab";
import { UnansweredTab } from "@/components/kb/UnansweredTab";
import { FaqTab } from "@/components/kb/FaqTab";
import { GateLogTab } from "@/components/kb/GateLogTab";
import { refreshAfterIngest } from "@/components/kb/kbIngestRefresh";

const TABS = [
  { id: "documents", label: "Văn bản" },
  { id: "sources", label: "Nguồn đồng bộ" },
  { id: "faq", label: "FAQ" },
  { id: "gate", label: "Nhật ký cổng" },
  { id: "scopes", label: "Phạm vi" },
  { id: "unanswered", label: "Câu chưa trả lời được" },
] as const;

type TabId = (typeof TABS)[number]["id"];

function DocumentsPanel() {
  const qc = useQueryClient();
  const documents = useQuery({ queryKey: ["kb", "documents"], queryFn: () => kbApi.listDocuments() });
  const scopes = useQuery({ queryKey: ["kb", "scopes"], queryFn: () => kbApi.listScopes(true) });

  const refresh = useCallback(() => refreshAfterIngest(qc), [qc]);

  return (
    <div className="flex flex-col gap-5">
      <DocumentUploadForm scopes={(scopes.data ?? []).filter((s) => s.status === "active")} onIngested={refresh} />
      <DocumentsTable documents={documents.data ?? []} loading={documents.isLoading} error={documents.error} />
    </div>
  );
}

export function KbAdminPage() {
  const [tab, setTab] = useState<TabId>("documents");
  const capability = useCapability("kb.admin");

  return (
    <>
      <PageHeader
        title="Quản trị kho văn bản"
        desc="Nạp văn bản, khai hiệu lực · phạm vi áp dụng · quyền xem; sửa FAQ tự sinh và theo dõi cổng xuất bản, mâu thuẫn, câu hỏi chưa trả lời được."
      />

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message="Bạn chưa được cấp quyền quản trị kho văn bản (kb.admin). Liên hệ quản trị nền tảng để được cấp quyền — các thao tác bên dưới sẽ bị từ chối." />
        </div>
      )}

      <div role="tablist" aria-label="Khu vực quản trị" className="mb-5 flex gap-1 overflow-x-auto">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`kb-tab-${t.id}`}
            aria-selected={tab === t.id}
            aria-controls={`kb-panel-${t.id}`}
            onClick={() => setTab(t.id)}
            className={cn(
              "shrink-0 rounded-xl px-4 py-2 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              tab === t.id ? "bg-gradient-ai text-on-ai glow-ai" : "bg-card text-muted hover:text-ink",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`kb-panel-${tab}`} aria-labelledby={`kb-tab-${tab}`}>
        {tab === "documents" && <DocumentsPanel />}
        {tab === "sources" && <SourcesTab />}
        {tab === "faq" && <FaqTab />}
        {tab === "gate" && <GateLogTab />}
        {tab === "scopes" && <ScopesTab />}
        {tab === "unanswered" && <UnansweredTab />}
      </div>
    </>
  );
}
