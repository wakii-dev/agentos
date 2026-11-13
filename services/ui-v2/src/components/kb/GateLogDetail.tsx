/**
 * Ô "Lý do" của Nhật ký cổng: nhãn mã lý do + câu / cặp đọc được từ `detail` + JSON gốc sau
 * "Chi tiết kỹ thuật" (#1733). `detail` là chữ tự do ⇒ in nguyên văn.
 */
import { describeGateDetail, gateDetailTechnicalLabel } from "@/lib/kbGateLogLabels";

export function GateLogDetail({ detail }: { detail: string | null | undefined }) {
  const view = describeGateDetail(detail);
  if (view.freeText) return <p className="text-muted" data-i18n="user-content">{view.rawText}</p>;
  if (!view.rawText) return null;
  return (
    <>
      {view.sentence && <p className="text-muted" data-i18n="user-content">{view.sentence}</p>}
      {view.facts.length > 0 && (
        <p className="break-words text-muted" data-i18n="user-content">
          {view.facts.map((f, i) => (
            <span key={f.key} title={`${f.key}=${f.raw}`}>
              {i > 0 && " · "}
              {f.label}: {f.value}
            </span>
          ))}
        </p>
      )}
      <details className="mt-1 text-muted">
        <summary className="w-fit cursor-pointer rounded text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          {gateDetailTechnicalLabel()}
        </summary>
        <pre className="mt-1 break-all whitespace-pre-wrap font-mono text-ink" data-i18n="user-content">{view.rawText}</pre>
      </details>
    </>
  );
}
