/**
 * Đếm câu chưa trả lời theo NHÓM NGUYÊN NHÂN × ngày (spec kb-learning-loop R-2) — đầu tab
 * "Câu chưa trả lời được". Số do server đếm (`GET /kb/unanswered/groups`, cùng phạm vi phòng
 * ban với danh sách); FE chỉ vẽ. Cột ngày là thanh CSS bằng semantic token (repo không có thư
 * viện biểu đồ — khuôn `QualityReasonBars`); bảng có tiêu đề + nhãn đầy đủ cho trình đọc màn hình.
 * Bấm tên nhóm ⇒ lọc danh sách theo nhóm đó (`group`), bấm lại ⇒ bỏ lọc.
 */
import type { KbUnansweredGroups } from "@/lib/kbLearningTypes";
import { groupLabel, UNDIAGNOSED } from "@/lib/kbLearningLabels";
import { cn, fmtNumber } from "@/lib/format";
import { Card } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "kb.unanswered-group-summary.title", defaultMessage: "Nhóm nguyên nhân · {days} ngày qua", description: "Tiêu đề" },
  range: { id: "kb.unanswered-group-summary.range", defaultMessage: "{since} → {until} · bộ luật {version} · tính cả câu đã xử lý. Bấm tên nhóm để lọc danh sách.", description: "Mô tả khoảng" },
  empty: { id: "kb.unanswered-group-summary.empty", defaultMessage: "Chưa có câu nào trong khoảng này.", description: "Rỗng" },
  caption: { id: "kb.unanswered-group-summary.caption", defaultMessage: "Số câu chưa trả lời theo nhóm nguyên nhân và theo ngày", description: "Caption" },
  colGroup: { id: "kb.unanswered-group-summary.col-group", defaultMessage: "Nhóm", description: "Tiêu đề cột" },
  colTotal: { id: "kb.unanswered-group-summary.col-total", defaultMessage: "Tổng", description: "Tiêu đề cột" },
  colByDay: { id: "kb.unanswered-group-summary.col-by-day", defaultMessage: "Theo ngày", description: "Tiêu đề cột" },
  dayAria: { id: "kb.unanswered-group-summary.day-aria", defaultMessage: "{d}: {n} câu", description: "aria-label cột ngày" },
});

/** Các ngày `since..until` (YYYY-MM-DD, lịch làm việc do server chốt). */
export function dayRange(since: string, until: string): string[] {
  const out: string[] = [];
  const end = new Date(`${until}T00:00:00Z`).getTime();
  for (let t = new Date(`${since}T00:00:00Z`).getTime(); t <= end && out.length < 120; t += 86_400_000) {
    out.push(new Date(t).toISOString().slice(0, 10));
  }
  return out;
}

export function UnansweredGroupSummary({ data, selected, onSelect }: {
  data: KbUnansweredGroups;
  selected?: string;
  onSelect: (code: string | undefined) => void;
}) {
  const days = dayRange(data.since, data.until);
  const perDay = new Map<string, number>();
  for (const c of data.counts) perDay.set(`${c.group ?? UNDIAGNOSED}|${c.day}`, c.count);
  const max = Math.max(1, ...data.counts.map((c) => c.count));
  // Thứ tự = thứ tự hiển thị của bộ luật; nhóm 0 câu bỏ khỏi bảng; "chưa chẩn đoán" cuối.
  const codes = [...data.groups.map((g) => g.code), UNDIAGNOSED].filter((c) => (data.totals[c] ?? 0) > 0);

  return (
    <Card>
      <section aria-labelledby="kb-unanswered-groups" className="flex flex-col gap-3">
        <div>
          <h3 id="kb-unanswered-groups" className="text-sm font-semibold text-ink">
            {t(MSG.title, { days: data.days })}
          </h3>
          <p className="text-xs text-muted">
            {t(MSG.range, { since: data.since, until: data.until, version: data.version })}
          </p>
        </div>
        {codes.length === 0 ? (
          <p className="text-sm text-muted">{t(MSG.empty)}</p>
        ) : (
          <div className="scrollbar-ui overflow-x-auto">
            <table className="w-full text-left text-xs">
              <caption className="sr-only">{t(MSG.caption)}</caption>
              <thead className="text-muted">
                <tr>
                  <th scope="col" className="py-1 pr-3 font-medium">{t(MSG.colGroup)}</th>
                  <th scope="col" className="py-1 pr-3 text-right font-medium">{t(MSG.colTotal)}</th>
                  <th scope="col" className="py-1 font-medium">{t(MSG.colByDay)}</th>
                </tr>
              </thead>
              <tbody>
                {codes.map((code) => {
                  const active = selected === code;
                  const filterable = code !== UNDIAGNOSED;
                  return (
                    <tr key={code} className="border-t border-line-soft">
                      <th scope="row" className="py-1.5 pr-3 font-normal">
                        {filterable ? (
                          <button
                            type="button" aria-pressed={active}
                            onClick={() => onSelect(active ? undefined : code)}
                            className={cn(
                              "rounded-lg px-2 py-0.5 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                              active ? "bg-gradient-ai text-on-ai" : "text-ink hover:bg-card-2",
                            )}
                          >
                            {groupLabel(code, data.groups)}
                          </button>
                        ) : (
                          <span className="px-2 text-muted">{groupLabel(code, data.groups)}</span>
                        )}
                      </th>
                      <td className="py-1.5 pr-3 text-right font-semibold text-ink">
                        {fmtNumber(data.totals[code] ?? 0)}
                      </td>
                      <td className="py-1.5">
                        <div className="flex h-6 items-end gap-0.5">
                          {days.map((d) => {
                            const n = perDay.get(`${code}|${d}`) ?? 0;
                            return (
                              <span
                                key={d} title={`${d}: ${n}`} aria-label={t(MSG.dayAria, { d, n })} role="img"
                                className={cn("w-2 rounded-sm", n > 0 ? "bg-accent" : "bg-card-2")}
                                style={{ height: `${Math.max(8, Math.round((n / max) * 100))}%` }}
                              />
                            );
                          })}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </Card>
  );
}
