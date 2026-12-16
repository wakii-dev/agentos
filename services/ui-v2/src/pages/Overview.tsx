import { Link } from "react-router-dom";
import { ArrowRight, Bot, Sparkles, type LucideIcon } from "lucide-react";
import { PageHeader } from "@/components/ui";
import { defineMessages, t, tNode, type MessageDescriptor } from "@/lib/i18n";
import { capabilityAllowed, NAV_ITEMS, OVERVIEW_PATH, TEACH_PATH, type NavItem } from "@/lib/nav";
import { useCapabilitySet } from "@/lib/useCapability";

const MSG = defineMessages({
  badge: { id: "overview.hero.badge", defaultMessage: "Bắt đầu trong vài phút", description: "Nhãn nhỏ trên tiêu đề hero" },
  heroTitle: { id: "overview.hero.title", defaultMessage: "Việc bạn làm mỗi ngày,<br></br>để Nhân viên số làm cùng.", description: "Tiêu đề hero; <br></br> = xuống dòng" },
  heroDesc: { id: "overview.hero.desc", defaultMessage: "Dạy một việc mẫu, kiểm tra kết quả, rồi mới cho chạy hằng ngày. Việc quan trọng luôn chờ người duyệt.", description: "Mô tả dưới tiêu đề hero" },
  heroTeach: { id: "overview.hero.teach", defaultMessage: "Dạy việc", description: "Nút chính sang tab Dạy việc" },
  heroRun: { id: "overview.hero.run", defaultMessage: "Chạy quy trình có sẵn", description: "Nút phụ sang danh sách quy trình" },
  flowTitle: { id: "overview.flow.title", defaultMessage: "Một việc đi qua hệ thống", description: "Tiêu đề khung 4 chặng" },
  flowSub: { id: "overview.flow.subtitle", defaultMessage: "Chặng nào cũng có chỗ để bạn kiểm tra", description: "Dòng phụ khung 4 chặng" },
  flowStep: { id: "overview.flow.step", defaultMessage: "{index}. {label}", description: "Chặng trong sơ đồ; {index} = số thứ tự, {label} = tên chặng" },
  flowTeachNote: { id: "overview.flow.teach.note", defaultMessage: "Đưa việc mẫu, chạy thử", description: "Ghi chú chặng 1 (Dạy việc)" },
  flowWorker: { id: "overview.flow.worker.label", defaultMessage: "Nhân viên số làm", description: "Tên chặng 2" },
  flowWorkerNote: { id: "overview.flow.worker.note", defaultMessage: "Theo lịch hoặc khi có ticket", description: "Ghi chú chặng 2" },
  flowApprovalNote: { id: "overview.flow.approval.note", defaultMessage: "Chờ người đồng ý", description: "Ghi chú chặng 3 (Phiếu duyệt)" },
  flowRunNote: { id: "overview.flow.run.note", defaultMessage: "Xem kết quả, chạy lại", description: "Ghi chú chặng 4 (Ca làm)" },
  intentTitle: { id: "overview.intent.heading", defaultMessage: "Bạn muốn làm gì hôm nay?", description: "Tiêu đề phần lối tắt" },
  subTeach: { id: "overview.shortcut.teach.sub", defaultMessage: "Tự động hoá một việc lặp lại", description: "Dòng phụ thẻ Dạy việc" },
  subApprovals: { id: "overview.shortcut.approvals.sub", defaultMessage: "Việc đang chờ bạn đồng ý", description: "Dòng phụ thẻ Phiếu duyệt" },
  subRuns: { id: "overview.shortcut.runs.sub", defaultMessage: "Kết quả và lỗi của từng lần chạy", description: "Dòng phụ thẻ Ca làm" },
  subKbChat: { id: "overview.shortcut.kb-chat.sub", defaultMessage: "Hỏi Tím về quy định, chính sách", description: "Dòng phụ thẻ Hỏi đáp quy định" },
  terms: { id: "overview.terms.region", defaultMessage: "Khái niệm nhanh", description: "aria-label khối khái niệm" },
  termsLead: { id: "overview.terms.lead", defaultMessage: "Hiểu nhanh:", description: "Nhãn đầu khối khái niệm" },
  tWorkerM: { id: "overview.terms.worker.meaning", defaultMessage: "đội máy làm một nhóm việc cho phòng", description: "Giải nghĩa Nhân viên số" },
  tWf: { id: "overview.terms.workflow.name", defaultMessage: "Quy trình", description: "Thuật ngữ: quy trình" },
  tWfM: { id: "overview.terms.workflow.meaning", defaultMessage: "các bước nối thành một việc trọn vẹn", description: "Giải nghĩa quy trình" },
  tRunM: { id: "overview.terms.run.meaning", defaultMessage: "một lần quy trình chạy", description: "Giải nghĩa Ca làm" },
  tApprovalM: { id: "overview.terms.approval.meaning", defaultMessage: "chỗ dừng chờ người đồng ý", description: "Giải nghĩa Phiếu duyệt" },
});

/** Mục nav theo đường dẫn — nguồn của nhãn, icon và quyền (không khai lại ở trang này). Thiếu ⇒ lỗi lập trình, ném. */
function navItemOf(to: string): NavItem {
  const item = NAV_ITEMS.find((i) => i.to === to);
  if (!item) throw new Error(`Overview: route ${to} is not in NAV_ITEMS`);
  return item;
}
const WORKFLOWS_PATH = "/workflows";
const APPROVALS_PATH = "/approvals";
const RUNS_PATH = "/runs";
const KB_CHAT_PATH = "/kb-chat";

/** MỘT chỗ khai 4 lối tắt: đường dẫn + dòng phụ; nhãn/icon/quyền lấy từ NAV_ITEMS. */
const SHORTCUTS: ReadonlyArray<{ to: string; sub: MessageDescriptor; accent: string }> = [
  { to: TEACH_PATH, sub: MSG.subTeach, accent: "bg-tab-teams-bg text-tab-teams" },
  { to: APPROVALS_PATH, sub: MSG.subApprovals, accent: "bg-tab-workflows-bg text-tab-workflows" },
  { to: RUNS_PATH, sub: MSG.subRuns, accent: "bg-tab-runs-bg text-tab-runs" },
  { to: KB_CHAT_PATH, sub: MSG.subKbChat, accent: "bg-tab-sessions-bg text-tab-sessions" },
];

type FlowStep = { label: string; note: string; icon: LucideIcon; accent: string };
function flowSteps(): FlowStep[] {
  const teach = navItemOf(TEACH_PATH);
  const approvals = navItemOf(APPROVALS_PATH);
  const runs = navItemOf(RUNS_PATH);
  return [
    { label: teach.label, note: t(MSG.flowTeachNote), icon: teach.icon, accent: "bg-domain-commerce/10 text-domain-commerce" },
    { label: t(MSG.flowWorker), note: t(MSG.flowWorkerNote), icon: Bot, accent: "bg-gradient-ai text-on-ai" },
    { label: approvals.label, note: t(MSG.flowApprovalNote), icon: approvals.icon, accent: "bg-tab-workflows-bg text-tab-workflows" },
    { label: runs.label, note: t(MSG.flowRunNote), icon: runs.icon, accent: "bg-tab-runs-bg text-tab-runs" },
  ];
}

export function OverviewPage() {
  const { can } = useCapabilitySet();
  // Cùng hàm và cùng cổng quyền với menu (`capabilityAllowed` ở AppShell) — mục không có quyền thì ẩn.
  const shortcuts = SHORTCUTS.filter(({ to }) => capabilityAllowed(navItemOf(to).capability, can));
  return (
    <div className="ao-rise space-y-9">
      {/* Tiêu đề trang lên thanh trên (desktop); dưới lg PageHeader vẽ `<h1>` ngay đây. */}
      <PageHeader title={navItemOf(OVERVIEW_PATH).label} />
      <section className="grid items-center gap-7 overflow-hidden rounded-3xl border border-on-ai/15 bg-gradient-ai p-6 text-on-ai shadow-[var(--shadow-float)] sm:p-8 lg:grid-cols-[0.9fr_1.1fr]">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full border border-on-ai/20 bg-on-ai/10 px-3 py-1.5 text-xs font-semibold text-on-ai"><Sparkles className="h-3.5 w-3.5" aria-hidden="true" />{t(MSG.badge)}</div>
          <h2 className="mt-4 max-w-xl text-3xl font-semibold leading-tight tracking-[-0.035em] text-on-ai sm:text-4xl">{tNode(MSG.heroTitle, { br: () => <br /> })}</h2>
          <p className="mt-3 max-w-lg text-base leading-7 text-on-ai/75">{t(MSG.heroDesc)}</p>
          <div className="mt-5 flex flex-wrap gap-3">
            <PrimaryLink to={TEACH_PATH}>{t(MSG.heroTeach)}</PrimaryLink>
            <Link to={WORKFLOWS_PATH} className="rounded-xl border border-on-ai/25 bg-on-ai/10 px-4 py-2.5 text-sm font-semibold text-on-ai backdrop-blur transition hover:-translate-y-0.5 hover:bg-on-ai/15 focus:outline-none focus-visible:ring-2 focus-visible:ring-on-ai">{t(MSG.heroRun)}</Link>
          </div>
        </div>
        <div className="rounded-2xl border border-line bg-card p-4 sm:p-5">
          <div className="mb-4"><p className="text-sm font-semibold text-ink">{t(MSG.flowTitle)}</p><p className="text-xs text-muted">{t(MSG.flowSub)}</p></div>
          <ol className="grid gap-2 sm:grid-cols-2">
            {flowSteps().map(({ label, note, icon: Icon, accent }, index) => (
              <li key={index} className="flex items-center gap-3 rounded-xl border border-line bg-card-2 p-3">
                <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${accent}`}><Icon className="h-5 w-5" aria-hidden="true" /></span>
                <span className="min-w-0"><span className="block text-sm font-semibold text-ink">{t(MSG.flowStep, { index: index + 1, label })}</span><span className="block truncate text-xs text-muted">{note}</span></span>
              </li>
            ))}
          </ol>
        </div>
      </section>
      <section aria-labelledby="intent-heading">
        <div className="mb-5"><div className="mb-3 h-1 w-10 rounded-full bg-gradient-ai" aria-hidden="true" /><h2 id="intent-heading" className="text-2xl font-semibold tracking-tight text-ink">{t(MSG.intentTitle)}</h2></div>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {shortcuts.map(({ to, sub, accent }) => {
            const { label, icon: Icon } = navItemOf(to);
            return (
              <Link key={to} to={to} className="neon-hover group rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)] transition hover:-translate-y-1 hover:border-accent/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
                <span className={`grid h-11 w-11 place-items-center rounded-xl ${accent}`}><Icon className="h-5 w-5" aria-hidden="true" /></span>
                <span className="mt-4 flex items-center justify-between gap-2 text-base font-semibold leading-6 text-ink">{label}<ArrowRight className="h-4 w-4 shrink-0 text-accent transition group-hover:translate-x-1" aria-hidden="true" /></span>
                <span className="mt-1 block text-sm text-muted">{t(sub)}</span>
              </Link>
            );
          })}
        </div>
      </section>
      <section className="rounded-2xl border border-line bg-card-2 px-5 py-4" aria-label={t(MSG.terms)}>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
          <span className="font-semibold text-ink">{t(MSG.termsLead)}</span>
          <Term name={navItemOf("/workforce").label} meaning={t(MSG.tWorkerM)} />
          <Term name={t(MSG.tWf)} meaning={t(MSG.tWfM)} />
          <Term name={navItemOf(RUNS_PATH).label} meaning={t(MSG.tRunM)} />
          <Term name={navItemOf(APPROVALS_PATH).label} meaning={t(MSG.tApprovalM)} />
        </div>
      </section>
    </div>
  );
}

function PrimaryLink({ to, children }: { to: string; children: string }) {
  return <Link to={to} className="inline-flex items-center gap-2 rounded-xl bg-on-ai px-4 py-2.5 text-sm font-semibold text-on-ai-action shadow-lg transition hover:-translate-y-0.5 hover:shadow-xl focus:outline-none focus-visible:ring-2 focus-visible:ring-on-ai">{children}<ArrowRight className="h-4 w-4" aria-hidden="true" /></Link>;
}

function Term({ name, meaning }: { name: string; meaning: string }) {
  return <span className="text-muted"><strong className="font-semibold text-ink">{name}</strong> — {meaning}</span>;
}
