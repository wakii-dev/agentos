/**
 * Tab "Từ điển" v2 (spec kb-doc-faq-lifecycle **R-51**; luật R-42…R-47, ADR-0098; nghiệp vụ
 * §10.5). ORCHESTRATOR: giữ bộ lọc + 2 query + bố cục; trình bày giao cho
 * `DictionaryAddForm` · `DictionaryToolbar` · `DictionaryTools` · `DictionaryTable`.
 *
 * - Viết tắt (1 từ ↔ 1 nghĩa) = dòng `kb_shorthand` (`listShorthand`); bộ đồng nghĩa (2–10 từ
 *   ngang nhau) = `listSynonymSets` — bộ là của SERVER (`group_id`), FE không gom cạnh nữa.
 * - Cấp từ `my_level` của backend (R-47): Cấp 1 chỉ "Gửi đề xuất"; Cấp 2 / Quản trị thêm,
 *   duyệt, sửa, dùng lại và dùng công cụ. Không có cấp ⇒ 403 `DICTIONARY_FORBIDDEN`.
 * - Lọc "Đề xuất" gồm cả bộ đang dùng có đề xuất thêm (`setMatchesStatus`).
 * - Lỗi `SYNONYM_TERM_TAKEN` mở bộ đang giữ từ (`DictionaryShowSetContext`).
 */
import { useCallback, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { faqErrorCode, faqErrorMessage } from "@/lib/kbFaqApi";
import {
  dictionaryCanReview, dictionaryLevelLabel, type DictionaryShowSet, DictionaryShowSetContext,
  kbShorthandApi, setMatchesStatus, setMetaByGroup,
} from "@/lib/kbShorthandApi";
import type { KbShorthandKind, KbShorthandStatus } from "@/lib/kbShorthandTypes";
import { useDebouncedValue } from "@/lib/kbDebounce";
import { EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { DictionaryAddForm } from "@/components/kb/DictionaryAddForm";
import { DictionaryToolbar } from "@/components/kb/DictionaryToolbar";
import { DictionaryTools } from "@/components/kb/DictionaryTools";
import { DictionaryTable } from "@/components/kb/DictionaryTable";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  noLevel: { id: "kb.dictionary-tab.no-level", defaultMessage: "Anh chị chưa có cấp để dùng từ điển.", description: "Lỗi thiếu cấp" },
  level: { id: "kb.dictionary-tab.level", defaultMessage: "Cấp của anh chị trong từ điển: <b>{level}</b>. Từ điển dùng chung toàn công ty; mục dùng chung chỉ đọc.", description: "Cấp của người xem; <b> in đậm" },
  loading: { id: "kb.dictionary-tab.loading", defaultMessage: "Đang tải từ điển…", description: "Spinner" },
  loadError: { id: "kb.dictionary-tab.load-error", defaultMessage: "Không tải được từ điển.", description: "Lỗi" },
  noneFound: { id: "kb.dictionary-tab.none-found", defaultMessage: "Không tìm thấy mục nào", description: "Rỗng khi tìm" },
  noneMatch: { id: "kb.dictionary-tab.none-match", defaultMessage: "Không có mục khớp bộ lọc", description: "Rỗng khi lọc" },
  noneFoundHint: { id: "kb.dictionary-tab.none-found-hint", defaultMessage: "Không có từ nào khớp “{q}”. Thử từ khoá ngắn hơn hoặc xoá ô tìm.", description: "Gợi ý rỗng khi tìm" },
  noneMatchHint: { id: "kb.dictionary-tab.none-match-hint", defaultMessage: "Thêm cách gọi của nhân viên để chatbot hiểu đúng câu hỏi.", description: "Gợi ý rỗng" },
});

export function DictionaryTab() {
  const qc = useQueryClient();
  const [type, setType] = useState<"" | KbShorthandKind>("");
  const [status, setStatus] = useState<"" | KbShorthandStatus>("");
  const [query, setQuery] = useState("");
  const [focusGroupId, setFocusGroupId] = useState<number | null>(null);
  const q = useDebouncedValue(query).trim();

  const refresh = () => qc.invalidateQueries({ queryKey: ["kb", "shorthand"] });

  // Dòng: viết tắt để hiện + thông tin nguồn của thành viên bộ (Set không mang `source`);
  // lọc trạng thái ở FE để nguồn của MỌI bộ đang hiện vẫn có.
  const rows = useQuery({
    queryKey: ["kb", "shorthand", "rows", q],
    queryFn: () => kbShorthandApi.listShorthand({ q: q || undefined }),
  });
  // "Đề xuất" phải gồm đề xuất thêm vào bộ đang dùng ⇒ tải không lọc trạng thái rồi lọc ở FE.
  const sets = useQuery({
    queryKey: ["kb", "shorthand", "sets", status, q],
    queryFn: () => kbShorthandApi.listSynonymSets({
      status: status && status !== "proposed" ? status : undefined, q: q || undefined,
    }),
    enabled: type !== "abbreviation",
  });

  const showSet = useCallback<DictionaryShowSet>(({ groupId, term }) => {
    setType("synonym");
    setStatus("");
    setQuery(term ?? "");
    setFocusGroupId(groupId);
  }, []);

  const level = rows.data?.my_level ?? sets.data?.my_level;
  const abbreviations = type === "synonym" ? []
    : (rows.data?.shorthand ?? []).filter((r) => r.kind === "abbreviation" && (!status || r.status === status));
  const setList = type === "abbreviation" ? []
    : (sets.data?.sets ?? []).filter((s) => setMatchesStatus(s, status));
  const loading = rows.isLoading || (type !== "abbreviation" && sets.isLoading);
  const failed = rows.error ?? sets.error;
  const forbidden = faqErrorCode(failed) === "DICTIONARY_FORBIDDEN";
  const empty = !loading && !failed && abbreviations.length === 0 && setList.length === 0;

  if (forbidden) {
    return <ErrorNote message={faqErrorMessage(failed, t(MSG.noLevel))} />;
  }

  return (
    <DictionaryShowSetContext.Provider value={showSet}>
      <div className="flex flex-col gap-5">
        {level && (
          <p className="text-xs text-muted">
            {tNode(MSG.level, {
              level: dictionaryLevelLabel(level), b: (c) => <strong className="text-ink">{c}</strong>,
            })}
          </p>
        )}
        {level && <DictionaryAddForm level={level} onDone={refresh} />}

        <DictionaryToolbar
          query={query}
          onQueryChange={(v) => {
            setQuery(v);
            setFocusGroupId(null);
          }}
          type={type}
          onTypeChange={setType}
          status={status}
          onStatusChange={setStatus}
        />

        {dictionaryCanReview(level) && (
          <DictionaryTools
            onSuggested={() => {
              setType("synonym");
              setStatus("proposed");
              void refresh();
            }}
            onMined={() => {
              setType("abbreviation");
              setStatus("proposed");
              void refresh();
            }}
            onImported={() => void refresh()}
          />
        )}

        {loading && <Spinner label={t(MSG.loading)} />}
        {failed && <ErrorNote message={faqErrorMessage(failed, t(MSG.loadError))} />}
        {empty && (
          <EmptyState
            title={q ? t(MSG.noneFound) : t(MSG.noneMatch)}
            hint={q
              ? t(MSG.noneFoundHint, { q })
              : t(MSG.noneMatchHint)}
          />
        )}
        {!loading && !empty && level && (
          <DictionaryTable
            level={level}
            abbreviations={abbreviations}
            sets={setList}
            setMeta={setMetaByGroup(rows.data?.shorthand ?? [])}
            focusGroupId={focusGroupId}
          />
        )}
      </div>
    </DictionaryShowSetContext.Provider>
  );
}
