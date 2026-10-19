/**
 * Trích dẫn dưới mỗi câu trả lời (R-04, R-06): "mã văn bản · tiêu đề · mục · hiệu lực".
 * Link gọi `GET /kb/documents/{id}/source` lấy presigned ngắn hạn rồi mở tab mới —
 * URL không được render sẵn vào DOM vì nó là capability dạng bearer.
 */
import { useState } from "react";
import { ExternalLink, FileText, Loader2 } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import type { KbCitation } from "@/lib/kbTypes";
import { ErrorNote } from "@/components/ui";

function citationHead(c: KbCitation): string {
  return [c.doc_code, c.title].filter(Boolean).join(" · ") || "Văn bản không có tiêu đề";
}

function citationMeta(c: KbCitation): string {
  const parts: string[] = [];
  if (c.section_path) parts.push(c.section_path);
  if (c.page_from != null) parts.push(`trang ${c.page_from}`);
  if (c.effective_from) parts.push(`hiệu lực từ ${c.effective_from}`);
  return parts.join(" · ");
}

/** ``openable=false``: the host cannot open the source here (e.g. RAI Cowork,
 * whose webview holds no token) — show the citation without a dead button. */
export function CitationList({ citations, openable = true }: { citations: KbCitation[]; openable?: boolean }) {
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState("");

  if (!citations.length) return null;

  const openSource = async (documentId: number) => {
    setError("");
    setBusy(documentId);
    // Mở tab NGAY trong handler (trước await) để trình duyệt không chặn popup.
    const tab = typeof window !== "undefined" ? window.open("about:blank", "_blank") : null;
    if (tab) tab.opener = null;
    try {
      const source = await kbApi.documentSource(documentId);
      if (tab) tab.location.replace(source.url);
      else window.open(source.url, "_blank", "noopener,noreferrer");
    } catch {
      tab?.close();
      setError("Không mở được văn bản gốc — có thể bạn không thuộc nhóm được xem văn bản này.");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="mt-3 border-t border-line-soft pt-3">
      <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-muted">
        <FileText className="h-3.5 w-3.5" aria-hidden="true" />
        Căn cứ ({citations.length})
      </p>
      <ol className="flex flex-col gap-2">
        {citations.map((c, i) => (
          <li key={`${c.document_id}-${c.chunk_id ?? i}`} className="rounded-xl bg-card-2 px-3 py-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-ink">{citationHead(c)}</p>
                {citationMeta(c) && <p className="text-xs text-muted">{citationMeta(c)}</p>}
              </div>
              {openable && <button
                type="button"
                onClick={() => openSource(c.document_id)}
                disabled={busy === c.document_id}
                className="inline-flex shrink-0 items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-semibold text-accent transition hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
              >
                {busy === c.document_id ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                Mở văn bản gốc
              </button>}
            </div>
            {c.snippet && <p className="mt-1.5 line-clamp-3 text-xs leading-5 text-muted">{c.snippet}</p>}
          </li>
        ))}
      </ol>
      {error && <div className="mt-2"><ErrorNote message={error} /></div>}
    </div>
  );
}
