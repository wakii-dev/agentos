/**
 * Một nửa ngôn ngữ của thẻ năng lực (chỉ trình bày): tên, mục đích, từ khoá, câu ví dụ,
 * "không phải việc này". Hai cột vi / en đặt cạnh nhau ở `CardReviewItem`.
 */
import { Badge } from "@/components/ui";
import { type CardLang } from "@/lib/capabilitiesApi";

function Missing() {
  return <span className="italic text-muted">— chưa có —</span>;
}

export function CardLangView({ title, lang, part }: { title: string; lang: "vi" | "en"; part: CardLang }) {
  return (
    <section lang={lang} aria-label={title} className="flex min-w-0 flex-col gap-2 rounded-xl bg-card-2 p-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="text-xs font-semibold uppercase text-muted">{title}</h4>
        {lang === "en" && (
          part.reviewed_by
            ? <Badge className="bg-status-ok-bg text-status-ok">Đã duyệt bản EN · {part.reviewed_by}</Badge>
            : <Badge className="bg-status-warn-bg text-status-warn">Bản EN chưa duyệt</Badge>
        )}
      </div>
      <p className="font-semibold text-ink">{part.name || <Missing />}</p>
      <p className="text-ink">{part.purpose || <Missing />}</p>
      {part.keys.length > 0 && (
        <p className="text-xs text-muted">Từ khoá: {part.keys.join(", ")}</p>
      )}
      <div>
        <p className="text-xs font-medium text-muted">Câu ví dụ</p>
        {part.examples.length === 0 ? <Missing /> : (
          <ul className="list-disc pl-5 text-ink">
            {part.examples.map((e) => <li key={e}>{e}</li>)}
          </ul>
        )}
      </div>
      {part.not_this.length > 0 && (
        <div>
          <p className="text-xs font-medium text-muted">Không phải việc này</p>
          <ul className="list-disc pl-5 text-ink">
            {part.not_this.map((n) => (
              <li key={n.hint}>{n.hint}{n.see && <span className="text-muted"> → {n.see}</span>}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
