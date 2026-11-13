/**
 * Gửi đề xuất một loại kỹ năng mới (`POST /skill-type-proposals`).
 *
 * Form sở hữu mutation + lỗi inline của chính nó, rồi gọi `onProposed()` để trang
 * làm mới danh sách (một chỗ invalidate). Hai chốt trước khi gửi, khớp 422/409 của
 * backend: thiếu mã ⇒ chặn; JSON sai ⇒ chặn; mã đã có đề xuất chờ duyệt ⇒ hiện
 * ngay dưới trường mã.
 */
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Lightbulb, Send } from "lucide-react";
import { Badge, Button, Card, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";
import { skillTypeName } from "@/lib/skillTypeLabels";
import {
  proposalErrorCode, type SkillType, workforceApi, workforceErrorMessage,
} from "@/lib/workforceApi";

const MSG = defineMessages({
  duplicate: { id: "work.workforce.propose.duplicate", defaultMessage: "Mã này đang có một đề xuất chờ duyệt hoặc đã tồn tại — chọn mã khác.", description: "Lỗi khi mã loại kỹ năng đã có đề xuất chờ duyệt hoặc đã tồn tại" },
  sendError: { id: "work.workforce.propose.send-error", defaultMessage: "Không gửi được đề xuất — vui lòng thử lại.", description: "Lỗi chung khi gửi đề xuất" },
  needId: { id: "work.workforce.propose.need-id", defaultMessage: "Nhập mã cho loại kỹ năng mới.", description: "Lỗi khi chưa nhập mã loại kỹ năng" },
  badJson: { id: "work.workforce.propose.bad-json", defaultMessage: "Khuôn cấu hình không phải JSON hợp lệ — kiểm tra lại dấu ngoặc và dấu phẩy.", description: "Lỗi khi khuôn cấu hình không phải JSON" },
  title: { id: "work.workforce.propose.title", defaultMessage: "Đề xuất loại kỹ năng mới", description: "Tiêu đề form đề xuất loại kỹ năng" },
  intro: { id: "work.workforce.propose.intro", defaultMessage: "Khi không có loại kỹ năng nào đúng với việc cần làm, gửi đề xuất ở đây. Người duyệt xem xét rồi loại kỹ năng mới sẽ xuất hiện trong lúc dựng quy trình.", description: "Giới thiệu form đề xuất loại kỹ năng" },
  baseLabel: { id: "work.workforce.propose.base-label", defaultMessage: "Dựa trên loại kỹ năng đang có", description: "Nhãn ô chọn loại kỹ năng làm gốc" },
  baseHint: { id: "work.workforce.propose.base-hint", defaultMessage: "Không bắt buộc — chọn để lấy sẵn khuôn cấu hình làm điểm khởi đầu.", description: "Gợi ý ô chọn loại kỹ năng làm gốc" },
  loadingCatalog: { id: "work.workforce.propose.loading-catalog", defaultMessage: "Đang tải danh mục loại kỹ năng…", description: "Spinner khi tải danh mục loại kỹ năng" },
  blank: { id: "work.workforce.propose.blank", defaultMessage: "Bắt đầu từ khuôn trống", description: "Lựa chọn bắt đầu từ khuôn cấu hình trống" },
  prefilled: { id: "work.workforce.propose.prefilled", defaultMessage: "Đã lấy khuôn từ “{name}” và ghi đè nội dung bạn đang sửa.", description: "Cảnh báo đã ghi đè khuôn; {name} = tên loại kỹ năng gốc" },
  idLabel: { id: "work.workforce.propose.id-label", defaultMessage: "Mã loại kỹ năng", description: "Nhãn ô mã loại kỹ năng" },
  idHint: { id: "work.workforce.propose.id-hint", defaultMessage: "Chữ không dấu, nối bằng dấu gạch dưới. Ví dụ: tax_reconcile.", description: "Gợi ý cách đặt mã loại kỹ năng" },
  reasonLabel: { id: "work.workforce.propose.reason-label", defaultMessage: "Lý do cần loại kỹ năng này", description: "Nhãn ô lý do đề xuất" },
  reasonPlaceholder: { id: "work.workforce.propose.reason-placeholder", defaultMessage: "Việc gì đang không làm được với các loại kỹ năng hiện có…", description: "Placeholder ô lý do đề xuất" },
  schemaLabel: { id: "work.workforce.propose.schema-label", defaultMessage: "Khuôn cấu hình (JSON)", description: "Nhãn ô khuôn cấu hình JSON" },
  schemaHint: { id: "work.workforce.propose.schema-hint", defaultMessage: "Cần có “type” và “properties”.", description: "Gợi ý: khuôn cấu hình cần khoá type và properties" },
  sent: { id: "work.workforce.propose.sent", defaultMessage: "Đã gửi đề xuất — chờ người duyệt xem xét.", description: "Thông báo đã gửi đề xuất" },
  sending: { id: "work.workforce.propose.sending", defaultMessage: "Đang gửi…", description: "Nút gửi khi đang gửi" },
  submit: { id: "work.workforce.propose.submit", defaultMessage: "Gửi đề xuất", description: "Nút gửi đề xuất" },
});

const DEFAULT_SCHEMA = '{\n  "type": "object",\n  "properties": {}\n}';
const BASE_NONE = "";

const TEXTAREA_CLASS =
  "w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition placeholder:text-muted " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

/**
 * Ví dụ mã loại kỹ năng ở ô nhập. Mã là ĐỊNH DANH máy đọc (tiếng Anh, `[a-z0-9_]`, rules G4) chứ không phải chữ
 * hiển thị nên KHÔNG dịch qua t(); trước đây là slug Việt không dấu `vi_du_ky_nang_moi` (#1714).
 */
const ID_PLACEHOLDER = "new_skill_type";

const SELECT_CLASS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function ProposeSkillTypeForm({ onProposed }: { onProposed: () => void }) {
  const [baseId, setBaseId] = useState(BASE_NONE);
  const [proposedId, setProposedId] = useState("");
  const [reason, setReason] = useState("");
  const [schemaText, setSchemaText] = useState(DEFAULT_SCHEMA);
  const [formError, setFormError] = useState<string | null>(null);
  const [prefilledFrom, setPrefilledFrom] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const catalog = useQuery({ queryKey: ["skill-types"], queryFn: () => workforceApi.listSkillTypes() });
  const types: SkillType[] = catalog.data ?? [];
  const base = types.find((st) => st.type_id === baseId);

  const propose = useMutation({
    mutationFn: () =>
      workforceApi.proposeSkillType({
        proposed_id: proposedId.trim(),
        reason: reason.trim(),
        suggested_config_schema: JSON.parse(schemaText) as Record<string, unknown>,
      }),
    onSuccess: () => {
      onProposed();
      setProposedId("");
      setReason("");
      setSchemaText(DEFAULT_SCHEMA);
      setBaseId(BASE_NONE);
      setPrefilledFrom(null);
      setFormError(null);
      setDone(true);
    },
    onError: (error: unknown) => {
      setDone(false);
      if (proposalErrorCode(error) === "PROPOSAL_INVALID") {
        setFormError(t(MSG.duplicate));
        return;
      }
      setFormError(workforceErrorMessage(error, t(MSG.sendError)));
    },
  });

  /**
   * Lấy khuôn của loại kỹ năng đang có làm điểm khởi đầu. Ghi đè KHÔNG im lặng:
   * nếu người dùng đã sửa khuôn thì hiện dòng "đã lấy khuôn từ …" để họ biết.
   */
  const pickBase = (value: string) => {
    setBaseId(value);
    if (!value) {
      setPrefilledFrom(null);
      return;
    }
    const picked = types.find((st) => st.type_id === value);
    if (!picked) return;
    const pristine = schemaText.trim() === "" || schemaText === DEFAULT_SCHEMA;
    setSchemaText(JSON.stringify(picked.config_schema ?? {}, null, 2));
    setPrefilledFrom(pristine ? null : skillTypeName(picked.type_id, picked.display_name));
  };

  const submit = () => {
    setDone(false);
    if (!proposedId.trim()) {
      setFormError(t(MSG.needId));
      return;
    }
    try {
      JSON.parse(schemaText);
    } catch {
      setFormError(t(MSG.badJson));
      return;
    }
    setFormError(null);
    propose.mutate();
  };

  return (
    <Card>
      <div className="flex items-start gap-3">
        <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-accent/10 text-accent">
          <Lightbulb className="h-5 w-5" aria-hidden="true" />
        </div>
        <div>
          <h2 className="text-base font-semibold text-ink">{t(MSG.title)}</h2>
          <p className="mt-1 text-sm leading-6 text-muted">
            {t(MSG.intro)}
          </p>
        </div>
      </div>

      <div className="mt-5 flex flex-col gap-4">
        <Field
          label={t(MSG.baseLabel)}
          id="propose-base"
          hint={t(MSG.baseHint)}
        >
          {catalog.isLoading ? (
            <Spinner label={t(MSG.loadingCatalog)} />
          ) : (
            <select id="propose-base" className={SELECT_CLASS} value={baseId} onChange={(e) => pickBase(e.target.value)}>
              <option value={BASE_NONE}>{t(MSG.blank)}</option>
              {types.map((st) => (
                <option key={st.type_id} value={st.type_id}>{skillTypeName(st.type_id, st.display_name)}</option>
              ))}
            </select>
          )}
        </Field>

        {base && base.default_tools.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {base.default_tools.map((tool) => (
              <Badge wrap key={tool} className="bg-line-soft text-[11px] text-muted">{tool}</Badge>
            ))}
          </div>
        )}
        {prefilledFrom && (
          <p role="status" className="text-xs text-status-warn">
            {t(MSG.prefilled, { name: prefilledFrom })}
          </p>
        )}

        <Field label={t(MSG.idLabel)} id="propose-id" hint={t(MSG.idHint)}>
          <TextInput
            id="propose-id"
            className="font-mono"
            value={proposedId}
            onChange={(e) => setProposedId(e.target.value)}
            placeholder={base ? `${base.type_id}_custom` : ID_PLACEHOLDER}
          />
        </Field>

        <Field label={t(MSG.reasonLabel)} id="propose-reason">
          <textarea
            id="propose-reason"
            className={TEXTAREA_CLASS}
            rows={3}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder={t(MSG.reasonPlaceholder)}
          />
        </Field>

        <Field label={t(MSG.schemaLabel)} id="propose-schema" hint={t(MSG.schemaHint)}>
          <textarea
            id="propose-schema"
            className={`${TEXTAREA_CLASS} font-mono`}
            rows={8}
            spellCheck={false}
            value={schemaText}
            onChange={(e) => setSchemaText(e.target.value)}
          />
        </Field>

        {formError && <ErrorNote message={formError} />}
        {done && (
          <p role="status" className="text-sm text-status-ok">{t(MSG.sent)}</p>
        )}

        <div>
          <Button onClick={submit} disabled={!proposedId.trim() || propose.isPending}>
            <Send className="h-4 w-4" aria-hidden="true" />
            {propose.isPending ? t(MSG.sending) : t(MSG.submit)}
          </Button>
        </div>
      </div>
    </Card>
  );
}
