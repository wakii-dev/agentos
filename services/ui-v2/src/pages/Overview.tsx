import { Link } from "react-router-dom";
import { ArrowRight, Bot, CheckCircle2, ChevronDown, FileCheck2, History, KeyRound, PlayCircle, PlusCircle, ShieldCheck, Sparkles, type LucideIcon } from "lucide-react";

type Intent = { to: string; title: string; action: string; icon: LucideIcon; accent: string };
type Guide = Intent & { description: string; steps: string[] };

const INTENTS: Intent[] = [
  { to: "/teams", title: "Tự động hóa một việc lặp lại", action: "Tạo quy trình", icon: PlusCircle, accent: "bg-tab-teams-bg text-tab-teams" },
  { to: "/workflows", title: "Chạy một việc đã thiết lập", action: "Chọn quy trình", icon: PlayCircle, accent: "bg-tab-workflows-bg text-tab-workflows" },
  { to: "/sessions", title: "Kết nối với portal bên ngoài", action: "Thiết lập đăng nhập", icon: KeyRound, accent: "bg-tab-sessions-bg text-tab-sessions" },
  { to: "/runs", title: "Kiểm tra kết quả hoặc lỗi", action: "Xem lịch sử", icon: History, accent: "bg-tab-runs-bg text-tab-runs" },
];

const GUIDES: Guide[] = [
  { ...INTENTS[0], description: "Dạy hệ thống một công việc nhiều bước bằng dữ liệu mẫu và cách bạn đang làm.", steps: ["Đưa dữ liệu và kết quả mẫu", "Xem hệ thống đọc và dựng báo cáo", "Chạy thử, kiểm tra rồi kích hoạt"] },
  { ...INTENTS[1], description: "Tìm mọi quy trình đã sẵn sàng và bắt đầu một lượt chạy mới.", steps: ["Chọn quy trình phù hợp", "Kiểm tra dữ liệu đầu vào", "Chạy và theo dõi kết quả"] },
  { ...INTENTS[2], description: "Lưu phiên đăng nhập an toàn để quy trình có thể làm việc trên hệ thống khác.", steps: ["Chọn portal cần kết nối", "Đăng nhập một lần", "Kiểm tra và làm mới khi hết hạn"] },
  { ...INTENTS[3], description: "Theo dõi mọi lượt chạy, kết quả kiểm chứng và việc đang cần bạn xác nhận.", steps: ["Mở lượt chạy gần đây", "Xem báo cáo và độ tin cậy", "Xử lý cảnh báo nếu có"] },
];

const FLOW = [
  { label: "Đưa việc mẫu", note: "File, portal hoặc mô tả", icon: FileCheck2, accent: "bg-domain-commerce/10 text-domain-commerce" },
  { label: "AI học cách làm", note: "Tự dựng các bước xử lý", icon: Bot, accent: "bg-gradient-ai text-on-ai" },
  { label: "Bạn kiểm tra", note: "Chạy thử trên dữ liệu thật", icon: ShieldCheck, accent: "bg-tab-workflows-bg text-tab-workflows" },
  { label: "Dùng hằng ngày", note: "Chạy tay hoặc theo lịch", icon: CheckCircle2, accent: "bg-tab-runs-bg text-tab-runs" },
];

export function OverviewPage() {
  return (
    <div className="ao-rise space-y-9">
      <section className="grid items-center gap-7 overflow-hidden rounded-3xl border border-on-ai/15 bg-gradient-ai p-6 text-on-ai shadow-[var(--shadow-float)] sm:p-8 lg:grid-cols-[0.9fr_1.1fr]">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full border border-on-ai/20 bg-on-ai/10 px-3 py-1.5 text-xs font-semibold text-on-ai"><Sparkles className="h-3.5 w-3.5" aria-hidden="true" />Bắt đầu trong vài phút</div>
          <h1 className="mt-4 max-w-xl text-3xl font-semibold leading-tight tracking-[-0.035em] text-on-ai sm:text-4xl">Việc bạn làm mỗi ngày,<br /><span className="text-on-ai">để AI làm cùng.</span></h1>
          <p className="mt-3 max-w-lg text-base leading-7 text-on-ai/75">Cho hệ thống xem một việc mẫu. Bạn kiểm tra kết quả trước, rồi mới quyết định chạy tự động.</p>
          <div className="mt-5 flex flex-wrap gap-3">
            <PrimaryLink to="/teams">Tạo quy trình</PrimaryLink>
            <Link to="/workflows" className="rounded-xl border border-on-ai/25 bg-on-ai/10 px-4 py-2.5 text-sm font-semibold text-on-ai backdrop-blur transition hover:-translate-y-0.5 hover:bg-on-ai/15 focus:outline-none focus-visible:ring-2 focus-visible:ring-on-ai">Chạy quy trình có sẵn</Link>
          </div>
        </div>

        <div className="rounded-2xl border border-line bg-card-2 p-4 sm:p-5">
          <div className="mb-4 flex items-center justify-between"><div><p className="text-sm font-semibold text-ink">Từ công việc thủ công đến tự động</p><p className="text-xs text-muted">Bạn luôn kiểm tra trước khi kích hoạt</p></div><span className="rounded-full bg-status-ok-bg px-2.5 py-1 text-xs font-semibold text-status-ok">Có kiểm soát</span></div>
          <ol className="grid gap-2 sm:grid-cols-2">
            {FLOW.map(({ label, note, icon: Icon, accent }, index) => (
              <li key={label} className="neon-hover flex items-center gap-3 rounded-xl border border-line bg-card p-3 transition hover:-translate-y-0.5 hover:border-accent/30">
                <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${accent}`}><Icon className="h-5 w-5" aria-hidden="true" /></span>
                <span className="min-w-0"><span className="block text-sm font-semibold text-ink">{index + 1}. {label}</span><span className="block truncate text-xs text-muted">{note}</span></span>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section aria-labelledby="intent-heading">
        <SectionHeading id="intent-heading" title="Bạn muốn làm gì hôm nay?" desc="Chọn tình huống gần nhất để đi thẳng tới đúng nơi." />
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {INTENTS.map(({ to, title, action, icon: Icon, accent }) => (
            <Link key={to} to={to} className="neon-hover group rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)] transition hover:-translate-y-1 hover:border-accent/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
              <span className={`grid h-11 w-11 place-items-center rounded-xl ${accent}`}><Icon className="h-5 w-5" aria-hidden="true" /></span>
              <span className="mt-4 block text-base font-semibold leading-6 text-ink">{title}</span>
              <span className="mt-3 inline-flex items-center gap-1.5 text-sm font-semibold text-accent">{action}<ArrowRight className="h-4 w-4 transition group-hover:translate-x-1" aria-hidden="true" /></span>
            </Link>
          ))}
        </div>
      </section>

      <section aria-labelledby="guide-heading">
        <SectionHeading id="guide-heading" title="Bốn khu vực chính" desc="Hiểu nhanh công dụng; mở hướng dẫn khi bạn cần." />
        <div className="grid gap-4 md:grid-cols-2">
          {GUIDES.map(({ to, action, description, steps, icon: Icon, accent }) => (
            <article key={to} className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]">
              <div className="flex items-start gap-3">
                <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ${accent}`}><Icon className="h-5 w-5" aria-hidden="true" /></span>
                <div><h3 className="font-semibold text-ink">{action}</h3><p className="mt-1 text-sm leading-6 text-muted">{description}</p></div>
              </div>
              <details className="group mt-4 border-t border-line-soft pt-3">
                <summary className="flex cursor-pointer list-none items-center justify-between text-sm font-semibold text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">Cách thực hiện<ChevronDown className="h-4 w-4 transition group-open:rotate-180" aria-hidden="true" /></summary>
                <ol className="mt-3 space-y-2">
                  {steps.map((step, index) => <li key={step} className="flex gap-2.5 text-sm text-ink"><span className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-line-soft text-xs font-semibold text-muted">{index + 1}</span><span>{step}</span></li>)}
                </ol>
                <Link to={to} className="mt-4 inline-flex items-center gap-1 text-sm font-semibold text-accent hover:underline">Đi tới khu vực này <ArrowRight className="h-4 w-4" /></Link>
              </details>
            </article>
          ))}
        </div>
      </section>

      <section className="rounded-2xl border border-line bg-card-2 px-5 py-4" aria-label="Khái niệm nhanh">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm"><span className="font-semibold text-ink">Hiểu nhanh:</span><Term name="Quy trình" meaning="công việc đã được thiết lập" /><Term name="Lượt chạy" meaning="một lần thực hiện" /><Term name="Phiên đăng nhập" meaning="chìa khóa vào portal" /></div>
      </section>
    </div>
  );
}

function SectionHeading({ id, title, desc }: { id: string; title: string; desc: string }) {
  return <div className="mb-5"><div className="mb-3 h-1 w-10 rounded-full bg-gradient-ai" aria-hidden="true" /><h2 id={id} className="text-2xl font-semibold tracking-tight text-ink">{title}</h2><p className="mt-1 text-base text-muted">{desc}</p></div>;
}

function PrimaryLink({ to, children }: { to: string; children: string }) {
  return <Link to={to} className="inline-flex items-center gap-2 rounded-xl bg-on-ai px-4 py-2.5 text-sm font-semibold text-accent shadow-lg transition hover:-translate-y-0.5 hover:shadow-xl focus:outline-none focus-visible:ring-2 focus-visible:ring-on-ai">{children}<ArrowRight className="h-4 w-4" aria-hidden="true" /></Link>;
}

function Term({ name, meaning }: { name: string; meaning: string }) {
  return <span className="text-muted"><strong className="font-semibold text-ink">{name}</strong> — {meaning}</span>;
}
