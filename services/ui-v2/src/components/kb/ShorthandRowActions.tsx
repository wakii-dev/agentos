/**
 * Thao tác trên một dòng từ điển: duyệt · bỏ · điền nghĩa · phân loại lại
 * (spec kb-feedback-wave **R-8**). Tách khỏi `DictionaryTab` vì ngân sách 300 LOC.
 *
 * Hàng **dùng chung** (`shared`, `tenant_id IS NULL`) chỉ đọc: backend trả 409
 * `SHORTHAND_SHARED_READONLY`. Thay vì để người dùng bấm rồi nhận lỗi, dòng đó
 * hiện ngay hướng dẫn — một admin không bao giờ tưởng mình vừa đổi thứ không đổi.
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { kbShorthandApi, shorthandKindLabel } from "@/lib/kbShorthandApi";
import type { KbShorthand, KbShorthandKind, KbShorthandStatus } from "@/lib/kbShorthandTypes";
import { Button, TextInput } from "@/components/ui";

export function ShorthandRowActions({ row }: { row: KbShorthand }) {
  const qc = useQueryClient();
  const [error, setError] = useState("");
  const [expansion, setExpansion] = useState(row.expansion ?? "");

  const patch = useMutation({
    mutationFn: (body: { status?: KbShorthandStatus; expansion?: string; kind?: KbShorthandKind }) =>
      kbShorthandApi.patchShorthand(row.id, body),
    onMutate: () => setError(""),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["kb", "shorthand"] }),
    onError: (err) => setError(faqErrorMessage(err, "Không cập nhật được mục này.")),
  });

  if (row.shared) {
    return (
      <div className="text-xs text-muted">
        <p>Dùng chung — chỉ đọc.</p>
        <p>Thêm mục cùng từ ở biểu mẫu trên để tạo bản riêng của đơn vị.</p>
      </div>
    );
  }

  const otherKind: KbShorthandKind = row.kind === "abbreviation" ? "synonym" : "abbreviation";

  return (
    <div className="flex flex-col gap-1">
      {/* Hàng do mining đề xuất có nghĩa RỖNG — điền tại chỗ rồi duyệt (HITL). */}
      {row.status === "proposed" && (
        <TextInput
          className="w-48"
          aria-label={`Nghĩa đầy đủ cho ${row.term}`}
          value={expansion}
          maxLength={200}
          placeholder="Điền nghĩa rồi bấm Duyệt"
          onChange={(e) => setExpansion(e.target.value)}
        />
      )}
      <div className="flex flex-wrap gap-1">
        {row.status !== "active" && (
          <Button
            variant="ghost"
            className="px-2 py-1 text-xs"
            disabled={patch.isPending}
            onClick={() => patch.mutate({ status: "active", expansion: expansion.trim() })}
            aria-label={`Duyệt mục từ điển ${row.term}`}
          >
            Duyệt
          </Button>
        )}
        {row.status !== "rejected" && (
          <Button
            variant="ghost"
            className="px-2 py-1 text-xs"
            disabled={patch.isPending}
            onClick={() => patch.mutate({ status: "rejected" })}
            aria-label={`Bỏ mục từ điển ${row.term}`}
          >
            Bỏ
          </Button>
        )}
        <Button
          variant="ghost"
          className="px-2 py-1 text-xs"
          disabled={patch.isPending}
          onClick={() => patch.mutate({ kind: otherKind })}
          aria-label={`Chuyển ${row.term} sang ${shorthandKindLabel(otherKind)}`}
        >
          → {shorthandKindLabel(otherKind)}
        </Button>
      </div>
      {error && <p className="max-w-xs text-xs text-status-err">{error}</p>}
    </div>
  );
}
