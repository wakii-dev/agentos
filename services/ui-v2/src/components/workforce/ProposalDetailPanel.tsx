/**
 * Chi tiết một đề xuất: so khuôn cấu hình ĐANG dùng với khuôn ĐỀ XUẤT, và lịch sử
 * trạng thái. Nguồn: `GET /skill-type-proposals/{id}` → `{proposal, existing_skill_type}`
 * (`existing_skill_type = null` khi mã hoàn toàn mới).
 *
 * So sánh ở đây là so KHOÁ cấp 1 của schema (thêm / bỏ / đổi) + hiện nguyên văn
 * hai bên — đủ để người duyệt thấy đề xuất thay đổi gì, và không giả vờ là một
 * trình diff đầy đủ.
 */
import { useQuery } from "@tanstack/react-query";
import { Clock } from "lucide-react";
import { Badge, ErrorNote, Spinner } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { defineMessages, t, tNode } from "@/lib/i18n";
import { skillTypeName } from "@/lib/skillTypeLabels";
import {
  delegationLabel, proposalActionLabel, type SkillTypeProposal, workforceErrorMessage, workforceApi,
} from "@/lib/workforceApi";

const MSG = defineMessages({
  loading: { id: "work.workforce.proposal-detail.loading", defaultMessage: "Đang tải chi tiết đề xuất…", description: "Spinner khi tải chi tiết đề xuất" },
  loadError: { id: "work.workforce.proposal-detail.load-error", defaultMessage: "Không tải được chi tiết đề xuất.", description: "Lỗi tải chi tiết đề xuất" },
  existing: { id: "work.workforce.proposal-detail.existing", defaultMessage: "Loại kỹ năng đang dùng: <b>{name}</b>", description: "Tên loại kỹ năng hiện có cùng mã; {name} in đậm qua thẻ <b>" },
  defaultTools: { id: "work.workforce.proposal-detail.default-tools", defaultMessage: "· Công cụ mặc định:", description: "Nhãn danh sách công cụ mặc định (giữ dấu chấm giữa ở đầu)" },
  newCode: { id: "work.workforce.proposal-detail.new-code", defaultMessage: "Mã này chưa tồn tại — duyệt sẽ tạo một loại kỹ năng mới.", description: "Khi mã đề xuất hoàn toàn mới" },
  noChange: { id: "work.workforce.proposal-detail.no-change", defaultMessage: "Khuôn cấu hình không đổi ở cấp trường.", description: "Khi khuôn cấu hình không đổi trường nào" },
  current: { id: "work.workforce.proposal-detail.current-schema", defaultMessage: "Khuôn đang dùng", description: "Tiêu đề khối khuôn cấu hình hiện tại" },
  currentEmpty: { id: "work.workforce.proposal-detail.current-empty", defaultMessage: "Chưa có loại kỹ năng nào mang mã này.", description: "Khi chưa có loại kỹ năng với mã này" },
  proposed: { id: "work.workforce.proposal-detail.proposed-schema", defaultMessage: "Khuôn đề xuất", description: "Tiêu đề khối khuôn cấu hình đề xuất" },
  history: { id: "work.workforce.proposal-detail.history", defaultMessage: "Lịch sử", description: "Tiêu đề lịch sử đề xuất" },
  noHistory: { id: "work.workforce.proposal-detail.no-history", defaultMessage: "Chưa có mốc lịch sử nào.", description: "Khi lịch sử đề xuất trống" },
  editedFields: { id: "work.workforce.proposal-detail.edited-fields", defaultMessage: " · sửa: {fields}", description: "Các trường đã sửa (giữ dấu cách và dấu chấm giữa ở đầu); {fields} = danh sách trường" },
});

/** Khoá cấp 1 khác nhau giữa hai schema — thuần, không phụ thuộc thứ tự khoá. */
export function schemaKeyDelta(before: Record<string, unknown>, after: Record<string, unknown>): {
  added: string[]; removed: string[]; changed: string[];
} {
  const b = (before?.properties ?? {}) as Record<string, unknown>;
  const a = (after?.properties ?? {}) as Record<string, unknown>;
  const bKeys = Object.keys(b);
  const aKeys = Object.keys(a);
  return {
    added: aKeys.filter((k) => !bKeys.includes(k)),
    removed: bKeys.filter((k) => !aKeys.includes(k)),
    changed: aKeys.filter((k) => bKeys.includes(k) && JSON.stringify(b[k]) !== JSON.stringify(a[k])),
  };
}

function SchemaBlock({ title, value, emptyHint }: { title: string; value: unknown; emptyHint?: string }) {
  const text = JSON.stringify(value ?? {}, null, 2);
  const isEmpty = text === "{}" && !!emptyHint;
  return (
    <div className="min-w-0">
      <h4 className="text-xs font-semibold uppercase tracking-wide text-muted">{title}</h4>
      {isEmpty ? (
        <p className="mt-2 text-sm leading-6 text-muted">{emptyHint}</p>
      ) : (
        <pre className="mt-2 max-h-72 scrollbar-ui overflow-auto rounded-xl border border-line-soft bg-card-2 p-3 text-xs leading-5 text-ink">
          {text}
        </pre>
      )}
    </div>
  );
}

export function ProposalDetailPanel({ proposal }: { proposal: SkillTypeProposal }) {
  const detail = useQuery({
    queryKey: ["skill-type-proposals", "detail", proposal.id],
    queryFn: () => workforceApi.getProposal(proposal.id),
  });

  if (detail.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (detail.isError) return <ErrorNote message={workforceErrorMessage(detail.error, t(MSG.loadError))} />;

  // Bản từ `GET /{id}` là bản chuẩn; thẻ trong danh sách là bản dự phòng.
  const current = detail.data?.proposal ?? proposal;
  const existing = detail.data?.existing_skill_type ?? null;
  const delta = schemaKeyDelta(
    (existing?.config_schema ?? {}) as Record<string, unknown>,
    (current.suggested_config_schema ?? {}) as Record<string, unknown>,
  );
  const history = current.history ?? [];

  return (
    <div className="flex flex-col gap-5">
      {existing ? (
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
          {existing.display_name && (
            <span>{tNode(MSG.existing, { name: skillTypeName(current.proposed_id, existing.display_name), b: (chunks) => <strong className="font-medium text-ink">{chunks}</strong> })}</span>
          )}
          <span>· {delegationLabel(existing.delegation_level)}</span>
          {existing.default_tools.length > 0 && (
            <span className="flex flex-wrap items-center gap-1">
              {t(MSG.defaultTools)}
              {existing.default_tools.map((tool) => (
                <Badge wrap key={tool} className="bg-line-soft text-[11px] text-muted">{tool}</Badge>
              ))}
            </span>
          )}
        </div>
      ) : (
        <p className="text-xs text-muted">{t(MSG.newCode)}</p>
      )}

      {existing && (
        <div className="flex flex-wrap gap-1.5">
          {delta.added.map((k) => (
            <Badge key={`a-${k}`} className="bg-status-ok-bg text-status-ok">+ {k}</Badge>
          ))}
          {delta.removed.map((k) => (
            <Badge key={`r-${k}`} className="bg-status-err-bg text-status-err">− {k}</Badge>
          ))}
          {delta.changed.map((k) => (
            <Badge key={`c-${k}`} className="bg-status-warn-bg text-status-warn">~ {k}</Badge>
          ))}
          {delta.added.length === 0 && delta.removed.length === 0 && delta.changed.length === 0 && (
            <span className="text-xs text-muted">{t(MSG.noChange)}</span>
          )}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <SchemaBlock
          title={t(MSG.current)}
          value={existing?.config_schema}
          emptyHint={t(MSG.currentEmpty)}
        />
        <SchemaBlock title={t(MSG.proposed)} value={current.suggested_config_schema} />
      </div>

      <div>
        <h4 className="text-xs font-semibold uppercase tracking-wide text-muted">{t(MSG.history)}</h4>
        {history.length === 0 ? (
          <p className="mt-2 text-sm text-muted">{t(MSG.noHistory)}</p>
        ) : (
          <ol className="mt-2 flex flex-col gap-2 border-l border-line-soft pl-4">
            {history.map((h, i) => (
              <li key={`${h.action}-${h.at}-${i}`} className="relative">
                <span className="absolute -left-[21px] top-1 text-muted">
                  <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                </span>
                <div className="text-sm text-ink">
                  {proposalActionLabel(h.action)}
                  <span className="text-muted"> — {h.by}</span>
                </div>
                <div className="text-xs text-muted">
                  {fmtDateTime(h.at)}
                  {h.reason && <span data-i18n="user-content"> · {h.reason}</span>}
                  {h.fields && h.fields.length > 0 && <span>{t(MSG.editedFields, { fields: h.fields.join(", ") })}</span>}
                </div>
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  );
}
