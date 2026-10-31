/**
 * Một nửa ngôn ngữ của thẻ năng lực (chỉ trình bày): tên, mục đích, từ khoá, câu ví dụ,
 * "không phải việc này". Hai cột vi / en đặt cạnh nhau ở `CardReviewItem`.
 */
import { Badge } from "@/components/ui";
import { type CardLang } from "@/lib/capabilitiesApi";
import { t } from "@/lib/i18n";
import { CAP_MSG as M } from "./capabilities.messages";

function Missing() {
  return <span className="italic text-muted">{t(M.missing)}</span>;
}

export function CardLangView({ title, lang, part }: { title: string; lang: "vi" | "en"; part: CardLang }) {
  return (
    <section lang={lang} aria-label={title} className="flex min-w-0 flex-col gap-2 rounded-xl bg-card-2 p-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="text-xs font-semibold uppercase text-muted">{title}</h4>
        {lang === "en" && (
          part.reviewed_by
            ? <Badge className="bg-status-ok-bg text-status-ok">{t(M.enReviewed, { reviewer: part.reviewed_by })}</Badge>
            : <Badge className="bg-status-warn-bg text-status-warn">{t(M.enNotReviewed)}</Badge>
        )}
      </div>
      <p className="font-semibold text-ink" data-i18n="user-content">{part.name || <Missing />}</p>
      <p className="text-ink" data-i18n="user-content">{part.purpose || <Missing />}</p>
      {part.keys.length > 0 && (
        <p className="text-xs text-muted" data-i18n="user-content">{t(M.keysLine, { keys: part.keys.join(", ") })}</p>
      )}
      <div>
        <p className="text-xs font-medium text-muted">{t(M.examples)}</p>
        {part.examples.length === 0 ? <Missing /> : (
          <ul className="list-disc pl-5 text-ink" data-i18n="user-content">
            {part.examples.map((e) => <li key={e}>{e}</li>)}
          </ul>
        )}
      </div>
      {part.not_this.length > 0 && (
        <div>
          <p className="text-xs font-medium text-muted">{t(M.notThis)}</p>
          <ul className="list-disc pl-5 text-ink" data-i18n="user-content">
            {part.not_this.map((n) => (
              <li key={n.hint}>{n.hint}{n.see && <span className="text-muted"> → {n.see}</span>}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
