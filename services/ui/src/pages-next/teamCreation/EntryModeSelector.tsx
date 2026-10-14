import { FormattedMessage } from 'react-intl';
import { FileText, MessageSquareText, Database } from 'lucide-react';

// teams-unified-flow R-01 + OQ-1 — the quick-start intro at the top of the single,
// unified step-1 screen (no more binary "chat vs wizard" entry door — INV-1: one
// workflow, no entry-mode fork). It is a concise, read-only orientation card that
// tells the user what to prepare BEFORE they describe the work or upload a source:
//   • a requirement document / BRD (optional)
//   • a short description of what needs doing
//   • the data source(s) the work reads
// Presentation-only — it carries no state and gates nothing; the step-1 form (name +
// description + optional upload) renders directly below it. Vietnamese copy lives in
// i18n (no bare literals); English identifiers only.

interface QuickStartItem {
  icon: typeof FileText;
  titleId: string;
  descId: string;
}

const QUICK_START_ITEMS: QuickStartItem[] = [
  {
    icon: FileText,
    titleId: 'team_creation.quickstart.doc.title',
    descId: 'team_creation.quickstart.doc.desc',
  },
  {
    icon: MessageSquareText,
    titleId: 'team_creation.quickstart.describe.title',
    descId: 'team_creation.quickstart.describe.desc',
  },
  {
    icon: Database,
    titleId: 'team_creation.quickstart.source.title',
    descId: 'team_creation.quickstart.source.desc',
  },
];

export function QuickStartIntro() {
  return (
    <section
      data-testid="quick-start-intro"
      aria-labelledby="quick-start-heading"
      className="rounded-xl border border-line-soft bg-paper p-4 sm:p-5"
    >
      <h2 id="quick-start-heading" className="text-base font-semibold text-ink">
        <FormattedMessage
          id="team_creation.quickstart.heading"
          defaultMessage="Bắt đầu tạo đội"
        />
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        <FormattedMessage
          id="team_creation.quickstart.subheading"
          defaultMessage="Mô tả việc cần làm và (nếu có) tải lên tài liệu/nguồn dữ liệu — trợ lý sẽ phân tích rồi đề xuất đội cho bạn. Bạn nên chuẩn bị:"
        />
      </p>
      <ul className="mt-3 grid gap-3 sm:grid-cols-3">
        {QUICK_START_ITEMS.map(({ icon: Icon, titleId, descId }) => (
          <li
            key={titleId}
            data-testid={`quick-start-item-${titleId.split('.').slice(-2, -1)[0]}`}
            className="flex flex-col gap-1.5 rounded-lg border border-line-soft bg-bg p-3"
          >
            <span className="flex items-center gap-2">
              <Icon className="h-4 w-4 text-accent shrink-0" strokeWidth={1.75} aria-hidden />
              <span className="text-sm font-medium text-ink">
                <FormattedMessage id={titleId} />
              </span>
            </span>
            <span className="text-[13px] leading-snug text-muted-foreground">
              <FormattedMessage id={descId} />
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
