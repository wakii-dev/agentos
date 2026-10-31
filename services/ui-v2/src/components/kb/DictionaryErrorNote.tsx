/**
 * Lỗi luật từ điển hiện ĐÚNG lý do (R-51): câu của backend (`message_vi`) hoặc nhãn theo
 * mã. `SYNONYM_TERM_TAKEN` kèm nút mở bộ đang giữ từ đó (ADR-0098 §3: trùng thì chặn,
 * yêu cầu sửa bộ đang có).
 */
import { useContext } from "react";
import { type DictionaryRuleError, DictionaryShowSetContext } from "@/lib/kbShorthandApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  viewSet: { id: "kb.dictionary-error-note.view-set", defaultMessage: "Xem bộ #{id} đang giữ từ này", description: "Nút mở bộ giữ từ" },
});

export function DictionaryErrorNote(
  { error: rule, onNavigate }: { error: DictionaryRuleError; onNavigate?: () => void },
) {
  const showSet = useContext(DictionaryShowSetContext);
  const groupId = rule.code === "SYNONYM_TERM_TAKEN" ? rule.groupId : undefined;
  return (
    <div
      role="alert"
      data-error-code={rule.code ?? undefined}
      className="rounded-xl bg-status-err-bg px-3 py-2 text-sm text-status-err"
    >
      <p>{rule.message}</p>
      {groupId != null && (
        <button
          type="button"
          className="mt-1 text-xs font-semibold underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          onClick={() => {
            onNavigate?.();
            showSet({ groupId, term: rule.term });
          }}
        >
          {t(MSG.viewSet, { id: groupId })}
        </button>
      )}
    </div>
  );
}
