import { Link } from "react-router-dom";
import { defineMessages, t, tNode, type MessageDescriptor } from "@/lib/i18n";
import { ArrowRight, Bot, CheckCircle2, ChevronDown, FileCheck2, History, KeyRound, PlayCircle, PlusCircle, ShieldCheck, Sparkles, type LucideIcon } from "lucide-react";

// Bảng hằng số giữ descriptor, dịch lúc render (spec ui-i18n-en T-3).
type Intent = { to: string; title: MessageDescriptor; action: MessageDescriptor; icon: LucideIcon; accent: string };
type Guide = Intent & { description: MessageDescriptor; steps: MessageDescriptor[] };

const MSG = defineMessages({
  i0t: { id: "overview.intent.teach.title", defaultMessage: "Tự động hóa một việc lặp lại", description: "Thẻ tình huống 1 — tiêu đề" },
  i0a: { id: "overview.intent.teach.action", defaultMessage: "Dạy việc", description: "Thẻ tình huống 1 — hành động (sang tab Dạy việc)" },
  i1t: { id: "overview.intent.run.title", defaultMessage: "Chạy một việc đã thiết lập", description: "Thẻ tình huống 2 — tiêu đề" },
  i1a: { id: "overview.intent.run.action", defaultMessage: "Chọn quy trình", description: "Thẻ tình huống 2 — hành động" },
  i2t: { id: "overview.intent.sessions.title", defaultMessage: "Kết nối với portal bên ngoài", description: "Thẻ tình huống 3 — tiêu đề" },
  i2a: { id: "overview.intent.sessions.action", defaultMessage: "Thiết lập đăng nhập", description: "Thẻ tình huống 3 — hành động" },
  i3t: { id: "overview.intent.runs.title", defaultMessage: "Kiểm tra kết quả hoặc lỗi", description: "Thẻ tình huống 4 — tiêu đề" },
  i3a: { id: "overview.intent.runs.action", defaultMessage: "Xem ca làm", description: "Thẻ tình huống 4 — hành động (sang danh sách ca làm)" },
  g0d: { id: "overview.guide.teach.desc", defaultMessage: "Dạy hệ thống một công việc nhiều bước bằng dữ liệu mẫu và cách bạn đang làm.", description: "Khu vực Dạy việc — mô tả" },
  g0s1: { id: "overview.guide.teach.step-1", defaultMessage: "Đưa dữ liệu và kết quả mẫu", description: "Khu vực Dạy việc — bước 1" },
  g0s2: { id: "overview.guide.teach.step-2", defaultMessage: "Xem hệ thống đọc và dựng báo cáo", description: "Khu vực Dạy việc — bước 2" },
  g0s3: { id: "overview.guide.teach.step-3", defaultMessage: "Chạy thử, kiểm tra rồi kích hoạt", description: "Khu vực Dạy việc — bước 3" },
  g1d: { id: "overview.guide.run.desc", defaultMessage: "Tìm mọi quy trình đã sẵn sàng và bắt đầu một ca làm mới.", description: "Khu vực chạy quy trình — mô tả" },
  g1s1: { id: "overview.guide.run.step-1", defaultMessage: "Chọn quy trình phù hợp", description: "Khu vực chạy quy trình — bước 1" },
  g1s2: { id: "overview.guide.run.step-2", defaultMessage: "Kiểm tra dữ liệu đầu vào", description: "Khu vực chạy quy trình — bước 2" },
  g1s3: { id: "overview.guide.run.step-3", defaultMessage: "Chạy và theo dõi kết quả", description: "Khu vực chạy quy trình — bước 3" },
  g2d: { id: "overview.guide.sessions.desc", defaultMessage: "Lưu phiên đăng nhập an toàn để quy trình có thể làm việc trên hệ thống khác.", description: "Khu vực phiên đăng nhập — mô tả" },
  g2s1: { id: "overview.guide.sessions.step-1", defaultMessage: "Chọn portal cần kết nối", description: "Khu vực phiên đăng nhập — bước 1" },
  g2s2: { id: "overview.guide.sessions.step-2", defaultMessage: "Đăng nhập một lần", description: "Khu vực phiên đăng nhập — bước 2" },
  g2s3: { id: "overview.guide.sessions.step-3", defaultMessage: "Kiểm tra và làm mới khi hết hạn", description: "Khu vực phiên đăng nhập — bước 3" },
  g3d: { id: "overview.guide.runs.desc", defaultMessage: "Theo dõi mọi ca làm, kết quả kiểm chứng và việc đang cần bạn xác nhận.", description: "Khu vực ca làm — mô tả" },
  g3s1: { id: "overview.guide.runs.step-1", defaultMessage: "Mở ca làm gần đây", description: "Khu vực ca làm — bước 1" },
  g3s2: { id: "overview.guide.runs.step-2", defaultMessage: "Xem báo cáo và độ tin cậy", description: "Khu vực ca làm — bước 2" },
  g3s3: { id: "overview.guide.runs.step-3", defaultMessage: "Xử lý cảnh báo nếu có", description: "Khu vực ca làm — bước 3" },
  f0l: { id: "overview.flow.sample.label", defaultMessage: "Đưa việc mẫu", description: "Sơ đồ 4 bước — bước 1" },
  f0n: { id: "overview.flow.sample.note", defaultMessage: "File, portal hoặc mô tả", description: "Sơ đồ 4 bước — ghi chú bước 1" },
  f1l: { id: "overview.flow.learn.label", defaultMessage: "AI học cách làm", description: "Sơ đồ 4 bước — bước 2" },
  f1n: { id: "overview.flow.learn.note", defaultMessage: "Tự dựng các bước xử lý", description: "Sơ đồ 4 bước — ghi chú bước 2" },
  f2l: { id: "overview.flow.review.label", defaultMessage: "Bạn kiểm tra", description: "Sơ đồ 4 bước — bước 3" },
  f2n: { id: "overview.flow.review.note", defaultMessage: "Chạy thử trên dữ liệu thật", description: "Sơ đồ 4 bước — ghi chú bước 3" },
  f3l: { id: "overview.flow.daily.label", defaultMessage: "Dùng hằng ngày", description: "Sơ đồ 4 bước — bước 4" },
  f3n: { id: "overview.flow.daily.note", defaultMessage: "Chạy tay hoặc theo lịch", description: "Sơ đồ 4 bước — ghi chú bước 4" },
  badge: { id: "overview.hero.badge", defaultMessage: "Bắt đầu trong vài phút", description: "Nhãn nhỏ trên tiêu đề hero" },
  heroTitle: { id: "overview.hero.title", defaultMessage: "Việc bạn làm mỗi ngày,<br></br><accent>để AI làm cùng.</accent>", description: "Tiêu đề hero; <br></br> = xuống dòng, <accent> = phần nhấn mạnh dòng 2" },
  heroDesc: { id: "overview.hero.desc", defaultMessage: "Cho hệ thống xem một việc mẫu. Bạn kiểm tra kết quả trước, rồi mới quyết định chạy tự động.", description: "Mô tả dưới tiêu đề hero" },
  heroTeach: { id: "overview.hero.teach", defaultMessage: "Dạy việc", description: "Nút chính sang tab Dạy việc" },
  heroRun: { id: "overview.hero.run", defaultMessage: "Chạy quy trình có sẵn", description: "Nút phụ sang danh sách quy trình" },
  flowTitle: { id: "overview.flow.title", defaultMessage: "Từ công việc thủ công đến tự động", description: "Tiêu đề khung sơ đồ 4 bước" },
  flowSub: { id: "overview.flow.subtitle", defaultMessage: "Bạn luôn kiểm tra trước khi kích hoạt", description: "Dòng phụ khung sơ đồ" },
  flowBadge: { id: "overview.flow.badge", defaultMessage: "Có kiểm soát", description: "Nhãn trạng thái của khung sơ đồ" },
  flowStep: { id: "overview.flow.step", defaultMessage: "{index}. {label}", description: "Bước trong sơ đồ; {index} = số thứ tự, {label} = tên bước" },
  intentTitle: { id: "overview.intent.heading", defaultMessage: "Bạn muốn làm gì hôm nay?", description: "Tiêu đề phần chọn tình huống" },
  intentDesc: { id: "overview.intent.desc", defaultMessage: "Chọn tình huống gần nhất để đi thẳng tới đúng nơi.", description: "Mô tả phần chọn tình huống" },
  guideTitle: { id: "overview.guide.heading", defaultMessage: "Bốn khu vực chính:", description: "Tiêu đề phần khu vực chính" },
  guideDesc: { id: "overview.guide.desc", defaultMessage: "Hiểu nhanh công dụng; mở hướng dẫn khi bạn cần.", description: "Mô tả phần khu vực chính" },
  how: { id: "overview.guide.how", defaultMessage: "Cách thực hiện", description: "Nút mở hướng dẫn từng bước" },
  goto: { id: "overview.guide.goto", defaultMessage: "Đi tới khu vực này", description: "Liên kết sang khu vực" },
  terms: { id: "overview.terms.region", defaultMessage: "Khái niệm nhanh", description: "aria-label khối khái niệm" },
  termsLead: { id: "overview.terms.lead", defaultMessage: "Hiểu nhanh:", description: "Nhãn đầu khối khái niệm" },
  tWf: { id: "overview.terms.workflow.name", defaultMessage: "Quy trình", description: "Thuật ngữ: quy trình" },
  tWfM: { id: "overview.terms.workflow.meaning", defaultMessage: "công việc đã được thiết lập", description: "Giải nghĩa quy trình" },
  tRun: { id: "overview.terms.run.name", defaultMessage: "Lượt chạy", description: "Thuật ngữ: một lần chạy (EN theo glossary: Shift)" },
  tRunM: { id: "overview.terms.run.meaning", defaultMessage: "một lần thực hiện", description: "Giải nghĩa lượt chạy" },
  tSess: { id: "overview.terms.session.name", defaultMessage: "Phiên đăng nhập", description: "Thuật ngữ: phiên đăng nhập" },
  tSessM: { id: "overview.terms.session.meaning", defaultMessage: "chìa khóa vào portal", description: "Giải nghĩa phiên đăng nhập" },
});

const INTENTS: Intent[] = [
  { to: "/workflows/new", title: MSG.i0t, action: MSG.i0a, icon: PlusCircle, accent: "bg-tab-teams-bg text-tab-teams" },
  { to: "/workflows", title: MSG.i1t, action: MSG.i1a, icon: PlayCircle, accent: "bg-tab-workflows-bg text-tab-workflows" },
  { to: "/sessions", title: MSG.i2t, action: MSG.i2a, icon: KeyRound, accent: "bg-tab-sessions-bg text-tab-sessions" },
  { to: "/runs", title: MSG.i3t, action: MSG.i3a, icon: History, accent: "bg-tab-runs-bg text-tab-runs" },
];

const GUIDES: Guide[] = [
  { ...INTENTS[0], description: MSG.g0d, steps: [MSG.g0s1, MSG.g0s2, MSG.g0s3] },
  { ...INTENTS[1], description: MSG.g1d, steps: [MSG.g1s1, MSG.g1s2, MSG.g1s3] },
  { ...INTENTS[2], description: MSG.g2d, steps: [MSG.g2s1, MSG.g2s2, MSG.g2s3] },
  { ...INTENTS[3], description: MSG.g3d, steps: [MSG.g3s1, MSG.g3s2, MSG.g3s3] },
];

const FLOW = [
  { label: MSG.f0l, note: MSG.f0n, icon: FileCheck2, accent: "bg-domain-commerce/10 text-domain-commerce" },
  { label: MSG.f1l, note: MSG.f1n, icon: Bot, accent: "bg-gradient-ai text-on-ai" },
  { label: MSG.f2l, note: MSG.f2n, icon: ShieldCheck, accent: "bg-tab-workflows-bg text-tab-workflows" },
  { label: MSG.f3l, note: MSG.f3n, icon: CheckCircle2, accent: "bg-tab-runs-bg text-tab-runs" },
];

export function OverviewPage() {
  return (
    <div className="ao-rise space-y-9">
      <section className="grid items-center gap-7 overflow-hidden rounded-3xl border border-on-ai/15 bg-gradient-ai p-6 text-on-ai shadow-[var(--shadow-float)] sm:p-8 lg:grid-cols-[0.9fr_1.1fr]">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full border border-on-ai/20 bg-on-ai/10 px-3 py-1.5 text-xs font-semibold text-on-ai"><Sparkles className="h-3.5 w-3.5" aria-hidden="true" />{t(MSG.badge)}</div>
          <h1 className="mt-4 max-w-xl text-3xl font-semibold leading-tight tracking-[-0.035em] text-on-ai sm:text-4xl">{tNode(MSG.heroTitle, { br: () => <br />, accent: (chunks) => <span className="text-on-ai">{chunks}</span> })}</h1>
          <p className="mt-3 max-w-lg text-base leading-7 text-on-ai/75">{t(MSG.heroDesc)}</p>
          <div className="mt-5 flex flex-wrap gap-3">
            <PrimaryLink to="/workflows/new">{t(MSG.heroTeach)}</PrimaryLink>
            <Link to="/workflows" className="rounded-xl border border-on-ai/25 bg-on-ai/10 px-4 py-2.5 text-sm font-semibold text-on-ai backdrop-blur transition hover:-translate-y-0.5 hover:bg-on-ai/15 focus:outline-none focus-visible:ring-2 focus-visible:ring-on-ai">{t(MSG.heroRun)}</Link>
          </div>
        </div>

        <div className="rounded-2xl border border-line bg-card-2 p-4 sm:p-5">
          <div className="mb-4 flex items-center justify-between"><div><p className="text-sm font-semibold text-ink">{t(MSG.flowTitle)}</p><p className="text-xs text-muted">{t(MSG.flowSub)}</p></div><span className="rounded-full bg-status-ok-bg px-2.5 py-1 text-xs font-semibold text-status-ok">{t(MSG.flowBadge)}</span></div>
          <ol className="grid gap-2 sm:grid-cols-2">
            {FLOW.map(({ label, note, icon: Icon, accent }, index) => (
              <li key={label.id} className="neon-hover flex items-center gap-3 rounded-xl border border-line bg-card p-3 transition hover:-translate-y-0.5 hover:border-accent/30">
                <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${accent}`}><Icon className="h-5 w-5" aria-hidden="true" /></span>
                <span className="min-w-0"><span className="block text-sm font-semibold text-ink">{t(MSG.flowStep, { index: index + 1, label: t(label) })}</span><span className="block truncate text-xs text-muted">{t(note)}</span></span>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section aria-labelledby="intent-heading">
        <SectionHeading id="intent-heading" title={t(MSG.intentTitle)} desc={t(MSG.intentDesc)} />
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {INTENTS.map(({ to, title, action, icon: Icon, accent }) => (
            <Link key={to} to={to} className="neon-hover group rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)] transition hover:-translate-y-1 hover:border-accent/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
              <span className={`grid h-11 w-11 place-items-center rounded-xl ${accent}`}><Icon className="h-5 w-5" aria-hidden="true" /></span>
              <span className="mt-4 block text-base font-semibold leading-6 text-ink">{t(title)}</span>
              <span className="mt-3 inline-flex items-center gap-1.5 text-sm font-semibold text-accent">{t(action)}<ArrowRight className="h-4 w-4 transition group-hover:translate-x-1" aria-hidden="true" /></span>
            </Link>
          ))}
        </div>
      </section>

      <section aria-labelledby="guide-heading">
        <SectionHeading id="guide-heading" title={t(MSG.guideTitle)} desc={t(MSG.guideDesc)} />
        <div className="grid gap-4 md:grid-cols-2">
          {GUIDES.map(({ to, action, description, steps, icon: Icon, accent }) => (
            <article key={to} className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]">
              <div className="flex items-start gap-3">
                <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${accent}`}><Icon className="h-5 w-5" aria-hidden="true" /></span>
                <div><h3 className="font-semibold text-ink">{t(action)}</h3><p className="mt-1 text-sm leading-6 text-muted">{t(description)}</p></div>
              </div>
              <details className="group mt-4 border-t border-line-soft pt-3">
                <summary className="flex cursor-pointer list-none items-center justify-between text-sm font-semibold text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">{t(MSG.how)}<ChevronDown className="h-4 w-4 transition group-open:rotate-180" aria-hidden="true" /></summary>
                <ol className="mt-3 space-y-2">
                  {steps.map((step, index) => <li key={step.id} className="flex gap-2.5 text-sm text-ink"><span className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-line-soft text-xs font-semibold text-muted">{index + 1}</span><span>{t(step)}</span></li>)}
                </ol>
                <Link to={to} className="mt-4 inline-flex items-center gap-1 text-sm font-semibold text-accent hover:underline">{t(MSG.goto)} <ArrowRight className="h-4 w-4" /></Link>
              </details>
            </article>
          ))}
        </div>
      </section>

      <section className="rounded-2xl border border-line bg-card-2 px-5 py-4" aria-label={t(MSG.terms)}>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm"><span className="font-semibold text-ink">{t(MSG.termsLead)}</span><Term name={t(MSG.tWf)} meaning={t(MSG.tWfM)} /><Term name={t(MSG.tRun)} meaning={t(MSG.tRunM)} /><Term name={t(MSG.tSess)} meaning={t(MSG.tSessM)} /></div>
      </section>
    </div>
  );
}

function SectionHeading({ id, title, desc }: { id: string; title: string; desc: string }) {
  return <div className="mb-5"><div className="mb-3 h-1 w-10 rounded-full bg-gradient-ai" aria-hidden="true" /><h2 id={id} className="text-2xl font-semibold tracking-tight text-ink">{title}</h2><p className="mt-1 text-base text-muted">{desc}</p></div>;
}

function PrimaryLink({ to, children }: { to: string; children: string }) {
  return <Link to={to} className="inline-flex items-center gap-2 rounded-xl bg-on-ai px-4 py-2.5 text-sm font-semibold text-on-ai-action shadow-lg transition hover:-translate-y-0.5 hover:shadow-xl focus:outline-none focus-visible:ring-2 focus-visible:ring-on-ai">{children}<ArrowRight className="h-4 w-4" aria-hidden="true" /></Link>;
}

function Term({ name, meaning }: { name: string; meaning: string }) {
  return <span className="text-muted"><strong className="font-semibold text-ink">{name}</strong> — {meaning}</span>;
}
