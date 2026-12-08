/**
 * Chữ câu trả lời trong bóng chat: đoạn chữ qua `Linkify` (R-14), bảng `| … |` nguyên văn (#2789,
 * `lib/kbAnswerTable.ts`) thành `<table>` đơn giản, dãy `- ` / `1. ` (#2820) thành `<ul>`/`<ol>` — ô và mục
 * chỉ là chữ nguyên văn, không HTML thô.
 */
import { Fragment } from "react";
import { Linkify } from "@/components/kb/Linkify";
import { answerSegments } from "@/lib/kbAnswerTable";

export function AnswerText({ text }: { text: string }) {
  return (
    <>
      {answerSegments(text).map((seg, i) => (
        <Fragment key={i}>
          {seg.kind === "text" ? (
            <span data-i18n="user-content"><Linkify text={seg.text} /></span>
          ) : seg.kind === "list" ? (
            <AnswerList ordered={seg.ordered} items={seg.items} />
          ) : (
            <div className="my-2 overflow-x-auto scrollbar-ui" data-i18n="user-content">
              <table className="w-full whitespace-normal border-collapse text-left text-sm">
                {seg.header && (
                  <thead>
                    <tr>
                      {seg.header.map((cell, j) => (
                        <th key={j} scope="col" className="border-b border-line px-2 py-1 font-semibold">
                          <Linkify text={cell} />
                        </th>
                      ))}
                    </tr>
                  </thead>
                )}
                <tbody>
                  {seg.rows.map((row, r) => (
                    <tr key={r}>
                      {row.map((cell, j) => (
                        <td key={j} className="border-b border-line-soft px-2 py-1 align-top">
                          <Linkify text={cell} />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Fragment>
      ))}
    </>
  );
}

function AnswerList({ ordered, items }: { ordered: boolean; items: string[] }) {
  const Tag = ordered ? "ol" : "ul";
  return (
    <Tag
      className={`my-1 whitespace-normal pl-5 ${ordered ? "list-decimal" : "list-disc"}`}
      data-i18n="user-content"
    >
      {items.map((item, j) => (
        <li key={j}><Linkify text={item} /></li>
      ))}
    </Tag>
  );
}
