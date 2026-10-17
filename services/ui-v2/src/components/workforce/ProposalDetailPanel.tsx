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
import {
  delegationLabel, proposalActionLabel, type SkillTypeProposal, workforceErrorMessage, workforceApi,
} from "@/lib/workforceApi";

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
        <pre className="mt-2 max-h-72 overflow-auto rounded-xl border border-line-soft bg-card-2 p-3 text-xs leading-5 text-ink">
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

  if (detail.isLoading) return <Spinner label="Đang tải chi tiết đề xuất…" />;
  if (detail.isError) return <ErrorNote message={workforceErrorMessage(detail.error, "Không tải được chi tiết đề xuất.")} />;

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
            <span>Loại kỹ năng đang dùng: <strong className="font-medium text-ink">{existing.display_name}</strong></span>
          )}
          <span>· {delegationLabel(existing.delegation_level)}</span>
          {existing.default_tools.length > 0 && (
            <span className="flex flex-wrap items-center gap-1">
              · Công cụ mặc định:
              {existing.default_tools.map((t) => (
                <Badge key={t} className="bg-line-soft text-[11px] text-muted">{t}</Badge>
              ))}
            </span>
          )}
        </div>
      ) : (
        <p className="text-xs text-muted">Mã này chưa tồn tại — duyệt sẽ tạo một loại kỹ năng mới.</p>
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
            <span className="text-xs text-muted">Khuôn cấu hình không đổi ở cấp trường.</span>
          )}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <SchemaBlock
          title="Khuôn đang dùng"
          value={existing?.config_schema}
          emptyHint="Chưa có loại kỹ năng nào mang mã này."
        />
        <SchemaBlock title="Khuôn đề xuất" value={current.suggested_config_schema} />
      </div>

      <div>
        <h4 className="text-xs font-semibold uppercase tracking-wide text-muted">Lịch sử</h4>
        {history.length === 0 ? (
          <p className="mt-2 text-sm text-muted">Chưa có mốc lịch sử nào.</p>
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
                  {h.reason && <span> · {h.reason}</span>}
                  {h.fields && h.fields.length > 0 && <span> · sửa: {h.fields.join(", ")}</span>}
                </div>
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  );
}
