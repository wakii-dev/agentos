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
import {
  proposalErrorCode, type SkillType, workforceApi, workforceErrorMessage,
} from "@/lib/workforceApi";

const DEFAULT_SCHEMA = '{\n  "type": "object",\n  "properties": {}\n}';
const BASE_NONE = "";

const TEXTAREA_CLASS =
  "w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition placeholder:text-muted " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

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
  const base = types.find((t) => t.type_id === baseId);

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
        setFormError("Mã này đang có một đề xuất chờ duyệt hoặc đã tồn tại — chọn mã khác.");
        return;
      }
      setFormError(workforceErrorMessage(error, "Không gửi được đề xuất — vui lòng thử lại."));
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
    const picked = types.find((t) => t.type_id === value);
    if (!picked) return;
    const pristine = schemaText.trim() === "" || schemaText === DEFAULT_SCHEMA;
    setSchemaText(JSON.stringify(picked.config_schema ?? {}, null, 2));
    setPrefilledFrom(pristine ? null : picked.display_name);
  };

  const submit = () => {
    setDone(false);
    if (!proposedId.trim()) {
      setFormError("Nhập mã cho loại kỹ năng mới.");
      return;
    }
    try {
      JSON.parse(schemaText);
    } catch {
      setFormError("Khuôn cấu hình không phải JSON hợp lệ — kiểm tra lại dấu ngoặc và dấu phẩy.");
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
          <h2 className="text-base font-semibold text-ink">Đề xuất loại kỹ năng mới</h2>
          <p className="mt-1 text-sm leading-6 text-muted">
            Khi không có loại kỹ năng nào đúng với việc cần làm, gửi đề xuất ở đây. Người duyệt xem xét rồi loại kỹ năng mới sẽ xuất hiện trong lúc dựng quy trình.
          </p>
        </div>
      </div>

      <div className="mt-5 flex flex-col gap-4">
        <Field
          label="Dựa trên loại kỹ năng đang có"
          id="propose-base"
          hint="Không bắt buộc — chọn để lấy sẵn khuôn cấu hình làm điểm khởi đầu."
        >
          {catalog.isLoading ? (
            <Spinner label="Đang tải danh mục loại kỹ năng…" />
          ) : (
            <select id="propose-base" className={SELECT_CLASS} value={baseId} onChange={(e) => pickBase(e.target.value)}>
              <option value={BASE_NONE}>Bắt đầu từ khuôn trống</option>
              {types.map((t) => (
                <option key={t.type_id} value={t.type_id}>{t.display_name}</option>
              ))}
            </select>
          )}
        </Field>

        {base && base.default_tools.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {base.default_tools.map((tool) => (
              <Badge key={tool} className="bg-line-soft text-[11px] text-muted">{tool}</Badge>
            ))}
          </div>
        )}
        {prefilledFrom && (
          <p role="status" className="text-xs text-status-warn">
            Đã lấy khuôn từ “{prefilledFrom}” và ghi đè nội dung bạn đang sửa.
          </p>
        )}

        <Field label="Mã loại kỹ năng" id="propose-id" hint="Chữ không dấu, nối bằng dấu gạch dưới. Ví dụ: tax_reconcile.">
          <TextInput
            id="propose-id"
            className="font-mono"
            value={proposedId}
            onChange={(e) => setProposedId(e.target.value)}
            placeholder={base ? `${base.type_id}_custom` : "vi_du_ky_nang_moi"}
          />
        </Field>

        <Field label="Lý do cần loại kỹ năng này" id="propose-reason">
          <textarea
            id="propose-reason"
            className={TEXTAREA_CLASS}
            rows={3}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Việc gì đang không làm được với các loại kỹ năng hiện có…"
          />
        </Field>

        <Field label="Khuôn cấu hình (JSON)" id="propose-schema" hint="Cần có “type” và “properties”.">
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
          <p role="status" className="text-sm text-status-ok">Đã gửi đề xuất — chờ người duyệt xem xét.</p>
        )}

        <div>
          <Button onClick={submit} disabled={!proposedId.trim() || propose.isPending}>
            <Send className="h-4 w-4" aria-hidden="true" />
            {propose.isPending ? "Đang gửi…" : "Gửi đề xuất"}
          </Button>
        </div>
      </div>
    </Card>
  );
}
