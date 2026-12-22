import { AppShell } from "@/components/AppShell";
import { defineMessages, t } from "@/lib/i18n";

const msgs = defineMessages({
  title: { id: "shell.landing.title", defaultMessage: "Bộ khung AgentOS", description: "Tiêu đề landing" },
  body: {
    id: "shell.landing.body",
    defaultMessage: "Hạt nhân harness (LLM, guard, redactor) sống ở services/runtime/ai. Chưa có màn sản phẩm nào.",
    description: "Mô tả landing",
  },
});

/** Landing trống của bộ khung — mọi trang sản phẩm đã bị gỡ trong dead-code cleanup. */
export default function App() {
  return (
    <AppShell>
      <section className="max-w-2xl">
        <h1 className="text-xl font-semibold">{t(msgs.title)}</h1>
        <p className="mt-2 text-muted">{t(msgs.body)}</p>
      </section>
    </AppShell>
  );
}
