/**
 * Công cụ của tab "Từ điển" — CHỈ Cấp 2 / Quản trị (R-47, R-51; nơi gọi không render cho
 * Cấp 1): chế độ "Khi trùng nghĩa đang dùng" (Giữ / Ghi đè, R-44) + nhập hàng loạt từ tệp,
 * "Gợi ý đồng nghĩa từ kho" (AI, R-45) và "Tìm từ mới từ câu chưa trả lời được" (R-46).
 * Cả hai công cụ quét chỉ ghi Đề xuất (HITL); sau khi chạy, tab lọc về hàng chờ tương ứng.
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { FileUp, Search, Sparkles } from "lucide-react";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import {
  DEFAULT_IMPORT_MODE, DICTIONARY_IMPORT_MODES, kbShorthandApi, mineNote, suggestNote,
} from "@/lib/kbShorthandApi";
import type { KbDictionaryImportMode } from "@/lib/kbShorthandTypes";
import { Button, ErrorNote } from "@/components/ui";
import { DictionaryImportDialog } from "@/components/kb/DictionaryImportDialog";
import { DICTIONARY_SELECT_CLS } from "@/components/kb/DictionaryToolbar";

export function DictionaryTools({ onSuggested, onMined, onImported }: {
  onSuggested: () => void; onMined: () => void; onImported: () => void;
}) {
  const [mode, setMode] = useState<KbDictionaryImportMode>(DEFAULT_IMPORT_MODE);
  const [importOpen, setImportOpen] = useState(false);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const reset = () => {
    setNote("");
    setError("");
  };

  const suggest = useMutation({
    mutationFn: () => kbShorthandApi.suggestSynonymSets(),
    onMutate: reset,
    onSuccess: (r) => {
      setNote(suggestNote(r));
      onSuggested();
    },
    onError: (err) => setError(faqErrorMessage(err, "Không lấy được gợi ý đồng nghĩa — vui lòng thử lại.")),
  });

  const mine = useMutation({
    mutationFn: () => kbShorthandApi.mineShorthand(),
    onMutate: reset,
    onSuccess: (r) => {
      setNote(mineNote(r));
      onMined();
    },
    onError: (err) => setError(faqErrorMessage(err, "Không tìm được từ mới — vui lòng thử lại.")),
  });

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-end gap-2">
        <div className="flex flex-col gap-1">
          <label htmlFor="kb-dict-import-mode" className="text-xs font-medium text-ink">
            Khi trùng nghĩa đang dùng
          </label>
          <select
            id="kb-dict-import-mode"
            className={DICTIONARY_SELECT_CLS}
            value={mode}
            onChange={(e) => setMode(e.target.value as KbDictionaryImportMode)}
            aria-describedby="kb-dict-import-mode-hint"
          >
            {DICTIONARY_IMPORT_MODES.map((m) => (
              <option key={m.id} value={m.id}>{m.label}</option>
            ))}
          </select>
        </div>
        <Button variant="ghost" className="px-3 py-1.5 text-xs" onClick={() => setImportOpen(true)}>
          <FileUp className="h-3.5 w-3.5" aria-hidden="true" />
          Nhập hàng loạt từ tệp
        </Button>
        <Button
          variant="ghost"
          className="px-3 py-1.5 text-xs"
          disabled={suggest.isPending}
          onClick={() => suggest.mutate()}
        >
          <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
          {suggest.isPending ? "Đang đọc kho văn bản…" : "Gợi ý đồng nghĩa từ kho"}
        </Button>
        <Button
          variant="ghost"
          className="px-3 py-1.5 text-xs"
          disabled={mine.isPending}
          onClick={() => mine.mutate()}
        >
          <Search className="h-3.5 w-3.5" aria-hidden="true" />
          {mine.isPending ? "Đang quét…" : "Tìm từ mới từ câu chưa trả lời được"}
        </Button>
      </div>
      <p id="kb-dict-import-mode-hint" className="text-xs text-muted">{DICTIONARY_IMPORT_MODES.find((m) => m.id === mode)?.hint}</p>
      {note && (
        <p className="rounded-xl bg-status-info-bg px-4 py-3 text-sm text-status-info" role="status">
          {note}
        </p>
      )}
      {error && <ErrorNote message={error} />}
      {importOpen && (
        <DictionaryImportDialog
          mode={mode}
          onApplied={onImported}
          onClose={() => setImportOpen(false)}
        />
      )}
    </div>
  );
}
