/**
 * Hàng chờ phê duyệt FAQ — MỘT tab cho mỗi bước, dựng từ dữ liệu (spec
 * kb-quality-wave-2 **R-19** · D-2 · spec kb-harness-wave-3 **R-13**).
 *
 * Mọi thứ trên màn đến từ `GET /kb/approval/chain`: số bước, nhãn bước, vai được
 * quyết, mức duyệt, bước nào là cuối. FE **không** đếm bước và **không** đặt tên
 * bước — HR chuyển 3 cấp → 2 cấp chỉ là sửa `kb_approval_stage`, nên một bản copy
 * trong code sẽ sai ngay hôm sau. `stages: []` (chưa cấu hình chuỗi) ⇒ ẩn hẳn: FAQ
 * vẫn theo đường phát hành trực tiếp như trước, không khoá cứng bề mặt quản trị.
 *
 * R-13 thêm ba thứ, và cả ba đều là để màn KHÔNG nói sai:
 *  - **khoá tab là cặp `(stage_key, category_slug)`**: chuỗi gắn theo danh mục
 *    nghiệp vụ, nên cùng một `stage_key` tồn tại ở nhiều chuỗi — đổi danh mục là
 *    dựng lại hàng chờ với đúng `?category=`;
 *  - **biểu ngữ D-A2** (`warnings[]`): bước mà vai của nó đã mất quyền
 *    `kb.faq.edit` ⇒ hiện cảnh báo kèm số FAQ đang đóng băng, ở chỗ sửa được;
 *  - **trạng thái thứ ba của hàng chờ**: "bước này hiện KHÔNG AI quyết được" ≠
 *    "hết việc". Hàng chờ rỗng mà bước đang hỏng thì nói đúng lý do, vì đọc nhầm
 *    thành "xong" là cách im lặng nhất để một hàng chờ bị đóng băng cả tháng.
 */
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { faqErrorMessage, faqSectionLabel, kbFaqApi } from "@/lib/kbFaqApi";
import type { KbApprovalStage, KbApprovalWarning, KbFaq } from "@/lib/kbFaqTypes";
import { Badge, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import {
  type ApprovalActionProps, DocumentRelease, FaqStatusBadge, QuestionActions, docLabel,
} from "@/components/kb/FaqApprovalActions";

const TAB = "flex items-center gap-2 rounded-xl px-3 py-2 text-sm font-semibold transition " +
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

/** Cảnh báo D-A2 của ĐÚNG một bước, hoặc `undefined` khi bước đó bình thường. */
function warningFor(warnings: KbApprovalWarning[], stageKey: string): KbApprovalWarning | undefined {
  return warnings.find((w) => w.stage_key === stageKey);
}

/**
 * Biểu ngữ "không ai quyết được" — hiện NGUYÊN VĂN `message_vi` của backend.
 *
 * Câu đó đã nêu đủ ba đường ra (cấp lại quyền cho vai · đổi vai của bước · gỡ bước
 * khỏi chuỗi); viết lại ở FE là mở một nguồn chữ thứ hai sẽ lệch dần.
 */
function ChainWarningBanner({ warnings }: { warnings: KbApprovalWarning[] }) {
  if (warnings.length === 0) return null;
  const frozen = warnings.reduce((sum, w) => sum + (w.pending ?? 0), 0);
  return (
    <div className="flex flex-col gap-1 rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="alert">
      <p className="font-semibold">
        Chuỗi phê duyệt đang có {warnings.length} bước không ai quyết được
        {frozen > 0 ? ` — ${frozen} FAQ đang bị đóng băng` : ""}.
      </p>
      {warnings.map((w) => (
        <p key={w.stage_id} className="text-xs leading-5">{w.message_vi}</p>
      ))}
    </div>
  );
}

/** Danh sách chờ của MỘT bước + thao tác đúng mức duyệt của bước đó. */
function StageQueue({ stageKey, category, warning, onEdit, onRequestChanges }: ApprovalActionProps & {
  stageKey: string; category: string; warning?: KbApprovalWarning;
}) {
  const queue = useQuery({
    queryKey: ["kb", "approval", "queue", category, stageKey],
    queryFn: () => kbFaqApi.approvalQueue({ stage: stageKey, category }),
  });

  const data = queue.data?.faq;
  const rows = useMemo(() => data ?? [], [data]);
  const stage = queue.data?.stage;

  /** Nhóm theo văn bản cho bước `per_document` — một quyết định cho cả bộ. */
  const groups = useMemo(() => {
    const byDoc = new Map<number | null, KbFaq[]>();
    for (const row of rows) {
      const key = row.source_document_id ?? null;
      byDoc.set(key, [...(byDoc.get(key) ?? []), row]);
    }
    return [...byDoc.entries()];
  }, [rows]);

  if (queue.isLoading) return <Spinner label="Đang tải hàng chờ duyệt…" />;
  if (queue.isError || !stage) return <ErrorNote message={faqErrorMessage(queue.error, "Không tải được hàng chờ duyệt.")} />;
  if (rows.length === 0) {
    // Trạng thái thứ ba (R-13): rỗng VÌ BỊ ĐÓNG BĂNG, không phải vì hết việc.
    return warning ? (
      <EmptyState
        title={`Bước “${stage.label}” hiện không ai quyết được`}
        hint={warning.message_vi}
      />
    ) : (
      <EmptyState title={`Không có câu nào chờ ở bước “${stage.label}”`}
        hint="FAQ mới (do Tím sinh hoặc người soạn thêm) sẽ vào bước đầu của chuỗi duyệt." />
    );
  }
  const perDocument = stage.granularity === "per_document";

  return (
    <div className="flex flex-col gap-2">
      {warning && <ErrorNote message={warning.message_vi} />}
      {!stage.can_act && !warning && (
        <p className="text-xs text-muted">
          Bước “{stage.label}” do vai <code>{stage.role}</code> quyết — anh chị đang xem để
          theo dõi, chưa duyệt được ở đây.
        </p>
      )}
      <div className="overflow-x-auto rounded-2xl border border-line">
        <table className="w-full min-w-[52rem] text-left text-sm">
          <caption className="sr-only">Hàng chờ duyệt — bước {stage.label}</caption>
          <thead className="bg-card-2 text-xs uppercase text-muted">
            <tr>
              <th scope="col" className="px-4 py-3">Câu hỏi / đáp án</th>
              <th scope="col" className="px-4 py-3">Nguồn</th>
              <th scope="col" className="px-4 py-3">Trạng thái</th>
              {!perDocument && <th scope="col" className="px-4 py-3">Thao tác</th>}
            </tr>
          </thead>
          {groups.map(([documentId, docRows]) => (
            <tbody key={String(documentId)}>
              {perDocument && (
                <tr><td colSpan={3} className="p-0">
                  <DocumentRelease stage={stage} documentId={documentId}
                    label={docLabel(docRows[0])} count={docRows.length} />
                </td></tr>
              )}
              {docRows.map((row) => (
                <tr key={row.id} className="border-t border-line-soft align-top">
                  <td className="px-4 py-3">
                    <p className="font-medium text-ink">{row.question}</p>
                    <p className="mt-1 line-clamp-2 text-xs text-muted">{row.answer}</p>
                    {/* Hàng bị cấp trên gửi lại vẫn chờ ở đây — ghi chú phải thấy được. */}
                    {row.review_note && (
                      <p className="mt-1 rounded-lg bg-status-warn-bg px-2 py-1 text-xs text-status-warn">
                        Yêu cầu chỉnh sửa: {row.review_note}
                      </p>
                    )}
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">
                    <p>{docLabel(row)}</p>
                    <p>{faqSectionLabel(row.section_label, row.section_path) || "—"}</p>
                    {/* Danh mục = chuỗi duyệt mà câu này đi qua (R-13) — người duyệt
                        phải thấy mình đang ở chuỗi nào, nhất là khi có nhiều chuỗi. */}
                    <p>{row.category_label || "Không danh mục"}</p>
                  </td>
                  <td className="px-4 py-3"><FaqStatusBadge status={row.status} /></td>
                  {!perDocument && (
                    <td className="px-4 py-3">
                      <QuestionActions row={row} stage={stage} onEdit={onEdit}
                        onRequestChanges={onRequestChanges} />
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          ))}
        </table>
      </div>
    </div>
  );
}

export function FaqApprovalBar({ onEdit, onRequestChanges }: ApprovalActionProps) {
  /**
   * Danh mục nào có chuỗi riêng: đọc từ CẤU HÌNH (`/kb/approval/stages`), không đoán
   * từ danh sách danh mục — một danh mục không có bước nào thì nó đi theo chuỗi đáy
   * và không đáng có tab riêng.
   */
  const config = useQuery({
    queryKey: ["kb", "approval", "stages", "scopes"],
    queryFn: () => kbFaqApi.listApprovalStages(),
  });
  const [category, setCategory] = useState("");
  const [picked, setPicked] = useState("");

  const scopes = useMemo(() => {
    const seen = new Map<string, string>([["", "Dùng chung (mọi danh mục)"]]);
    for (const row of config.data?.stages ?? []) {
      if (row.category_slug) {
        seen.set(row.category_slug, row.category_label || row.category_slug);
      }
    }
    return [...seen.entries()];
  }, [config.data]);

  const chain = useQuery({
    queryKey: ["kb", "approval", "chain", category],
    queryFn: () => kbFaqApi.approvalChain(category),
  });

  const stages: KbApprovalStage[] = chain.data?.stages ?? [];
  const warnings = chain.data?.warnings ?? [];
  /**
   * Bước đang xem: SUY RA, không đồng bộ bằng `useEffect` (effect ghi state chạy
   * sau lần render đầu ⇒ có một nhịp hiện sai bước). Mặc định là bước đầu tiên
   * người này được quyết — việc của họ nằm ở đó.
   */
  const fallback = stages.find((s) => s.can_act)?.stage_key ?? stages[0]?.stage_key ?? "";
  const activeKey = stages.some((s) => s.stage_key === picked) ? picked : fallback;

  if (chain.isLoading) return <Spinner label="Đang tải chuỗi phê duyệt…" />;
  if (chain.isError) return <ErrorNote message={faqErrorMessage(chain.error, "Không tải được chuỗi phê duyệt FAQ.")} />;
  // Chưa cấu hình chuỗi ⇒ ẩn hẳn bề mặt duyệt (đường phát hành trực tiếp cũ), TRỪ
  // khi có cảnh báo: im lặng đúng lúc chuỗi hỏng là điều R-13 cấm.
  if (stages.length === 0 && warnings.length === 0 && (chain.data?.ambiguous ?? []).length === 0) {
    return null;
  }

  return (
    <section className="flex flex-col gap-3 rounded-2xl border border-line bg-card p-4">
      <div>
        <h3 className="text-base font-semibold text-ink">Hàng chờ phê duyệt</h3>
        <p className="mt-1 text-xs text-muted">
          FAQ chỉ được dùng để trả lời sau khi qua bước cuối. Mỗi quyết định đều được ghi
          nhật ký kèm vai, người và thời điểm.
        </p>
      </div>

      <ChainWarningBanner warnings={warnings} />

      {/* Danh mục KHÔNG có chuỗi nào tự có: backend không chọn hộ (409
          STAGE_AMBIGUOUS ở đường quyết định) — màn nói đúng câu đó. */}
      {(chain.data?.ambiguous ?? []).map((a) => (
        <ErrorNote key={a.stage_key} message={a.message_vi} />
      ))}

      {scopes.length > 1 && (
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="kb-approval-category" className="text-xs font-medium text-ink">
            Chuỗi của danh mục
          </label>
          <select
            id="kb-approval-category" value={category}
            onChange={(e) => { setCategory(e.target.value); setPicked(""); }}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
          >
            {scopes.map(([slug, label]) => (
              <option key={slug} value={slug}>{label}</option>
            ))}
          </select>
        </div>
      )}

      <div role="tablist" aria-label="Bước phê duyệt" className="flex flex-wrap gap-1">
        {stages.map((s) => (
          <button
            // Khoá tab = cặp (stage_key, category_slug): cùng một mã bước tồn tại ở
            // nhiều chuỗi, nên dùng mỗi stage_key là trộn hai chuỗi vào một tab.
            key={`${s.stage_key}::${s.category_slug ?? ""}`} type="button" role="tab"
            onClick={() => setPicked(s.stage_key)}
            aria-selected={s.stage_key === activeKey}
            className={`${TAB} ${s.stage_key === activeKey
              ? "bg-gradient-ai text-on-ai" : "bg-card-2 text-muted hover:text-ink"}`}
          >
            {s.label}
            {warningFor(warnings, s.stage_key) && (
              <Badge className="bg-status-err-bg text-status-err">không ai quyết</Badge>
            )}
            {(s.pending_total ?? 0) > 0 && (
              <Badge className="bg-status-info-bg text-status-info">{s.pending_total}</Badge>
            )}
          </button>
        ))}
      </div>
      {/* `key` ép dựng lại khi đổi bước/danh mục: state nội bộ (ô lý do đang mở)
          thuộc về MỘT bước, mang sang bước khác là sai ngữ cảnh. */}
      {activeKey && (
        <div role="tabpanel" aria-label={`Hàng chờ bước ${activeKey}`}>
          <StageQueue key={`${category}::${activeKey}`} stageKey={activeKey}
            category={category} warning={warningFor(warnings, activeKey)}
            onEdit={onEdit} onRequestChanges={onRequestChanges} />
        </div>
      )}
    </section>
  );
}
