/**
 * Settings: Demo/Live mode (with the read-only endpoints + permissions Live Mode needs),
 * quality, what is on screen (the display form shared with the header), effects, the DEMO-label
 * switch (off by default, R6-6), locale, replay intro, camera presets, About / provenance with the
 * one disclosure line that the operating figures are simulated.
 */
import { Camera, Home, Lock, RefreshCw, Wifi, WifiOff } from "lucide-react";
import { defineMessages, setLocale, t, useLocale, type Locale } from "@/i18n";
import { useStore, type Mode, type Quality } from "@/engine/store";
import { CAMERA_PRESETS, PRESET_LABEL } from "@/engine/presets";
import { COMPANY } from "@/demo/company";
import { Button, Chip, Panel, Provenance, Switch, Tabs, useDemoLabels } from "@/ui/common";
import { DisplayOptionsForm } from "@/ui/shell/DisplayOptionsForm";
import { Disclosure } from "@/ui/charts";
import { LIVE_ENDPOINTS } from "@/adapters/liveAdapter";
import { AssumptionsSection } from "@/ui/settings/AssumptionsSection";
import { LiveSourceList } from "@/ui/shell/LiveSourceNotice";

const SET = defineMessages({
  title: { vi: "Cài đặt", en: "Settings" },
  mode: { vi: "Chế độ dữ liệu", en: "Data mode" },
  demo: { vi: "Mô phỏng", en: "Simulated" },
  live: { vi: "Trực tiếp (chỉ đọc)", en: "Live (read-only)" },
  liveState: { vi: "Kết nối", en: "Connection" },
  endpoints: { vi: "Điểm cuối chỉ đọc được dùng", en: "Read-only endpoints used" },
  permissions: { vi: "Quyền để xem đầy đủ (thiếu quyền nào, phần đó hiện N/A)", en: "Permissions for the full view (a missing one shows N/A for that part)" },
  liveNote: { vi: "Chế độ Trực tiếp chỉ đọc trạng thái và chỉ số thật qua BFF; không bao giờ khởi chạy quy trình hay ghi dữ liệu.", en: "Live Mode only reads real status and metrics through the BFF; it never starts a workflow or writes data." },
  quality: { vi: "Chất lượng hiển thị 3D", en: "3D render quality" },
  qAuto: { vi: "Tự động", en: "Auto" },
  qSmooth: { vi: "Mượt", en: "Smooth" },
  qHigh: { vi: "Cao", en: "High" },
  qBalanced: { vi: "Cân bằng", en: "Balanced" },
  qLow: { vi: "Thấp", en: "Low" },
  display: { vi: "Hiển thị", en: "Display" },
  effects: { vi: "Hiệu ứng", en: "Effects" },
  demoLabels: { vi: "Hiện nhãn DEMO", en: "Show DEMO labels" },
  demoLabelsHint: { vi: "Gắn nhãn lên mọi số liệu mô phỏng", en: "Tag every simulated figure" },
  disclosure: { vi: "Số liệu vận hành là mô phỏng", en: "Operating figures are simulated" },
  bloom: { vi: "Hiệu ứng phát sáng", en: "Bloom glow" },
  autoPilot: { vi: "Tự chạy các nhiệm vụ mẫu nối tiếp", en: "Run the sample missions back to back" },
  reducedMotion: { vi: "Giảm chuyển động", en: "Reduce motion" },
  language: { vi: "Ngôn ngữ", en: "Language" },
  vi: { vi: "Tiếng Việt", en: "Vietnamese" },
  en: { vi: "Tiếng Anh", en: "English" },
  intro: { vi: "Phát lại đoạn mở đầu", en: "Replay the intro" },
  camera: { vi: "Góc nhìn", en: "Camera" },
  overview: { vi: "Về tổng quan", en: "Back to overview" },
  about: { vi: "Giới thiệu", en: "About" },
  provenanceLegend: { vi: "Nguồn gốc số liệu", en: "Data provenance" },
  measuredHint: { vi: "đọc từ nền tảng", en: "read from the platform" },
  estimatedHint: { vi: "tính theo công thức có giả định", en: "computed by a formula with assumptions" },
  simulatedHint: { vi: "kịch bản mô phỏng", en: "scripted simulation" },
  version: { vi: "Phiên bản 0.1", en: "Version 0.1" },
  publishedSource: { vi: "Nguồn số liệu công bố của FPT Retail (báo chí):", en: "Source of FPT Retail's published figures (press):" },
  connDisconnected: { vi: "Chưa kết nối", en: "Disconnected" },
  connConnecting: { vi: "Đang kết nối", en: "Connecting" },
  connConnected: { vi: "Đã kết nối", en: "Connected" },
  connError: { vi: "Lỗi kết nối", en: "Connection error" },
});

const ENDPOINTS = LIVE_ENDPOINTS;
const PERMISSIONS = ["workers.read", "metrics.read", "sse.run"];
const QUALITIES: { id: Quality; label: keyof typeof SET }[] = [{ id: "auto", label: "qAuto" }, { id: "smooth", label: "qSmooth" }, { id: "high", label: "qHigh" }, { id: "balanced", label: "qBalanced" }, { id: "low", label: "qLow" }];
const CONN_LABEL = { disconnected: SET.connDisconnected, connecting: SET.connConnecting, connected: SET.connConnected, error: SET.connError } as const;
const CONN_TONE = { disconnected: "idle", connecting: "warn", connected: "ok", error: "err" } as const;

function H({ children }: { children: string }) { return <h3 className="mb-1.5 text-[11px] uppercase tracking-wide text-muted">{children}</h3>; }

export function SettingsPanel() {
  const locale = useLocale();
  const mode = useStore((s) => s.mode);
  const setMode = useStore((s) => s.setMode);
  const live = useStore((s) => s.live);
  const quality = useStore((s) => s.quality);
  const setQuality = useStore((s) => s.setQuality);
  const demoLabels = useDemoLabels((s) => s.show);
  const setDemoLabels = useDemoLabels((s) => s.setShow);
  const bloom = useStore((s) => s.bloom);
  const toggle = useStore((s) => s.toggle);
  const reducedMotion = useStore((s) => s.reducedMotion);
  const setReducedMotion = useStore((s) => s.setReducedMotion);
  const autoPilot = useStore((s) => s.autoPilot);
  const setAutoPilot = useStore((s) => s.setAutoPilot);
  const setIntro = useStore((s) => s.setIntro);
  const setCameraPreset = useStore((s) => s.setCameraPreset);
  const focusDepartment = useStore((s) => s.focusDepartment);
  const cameraPreset = useStore((s) => s.camera.preset);

  return (
    <Panel title={t(SET.title)} testId="settings-panel">
      <div className="space-y-4">
      <section>
      <H>{t(SET.mode)}</H>
      <Tabs<Mode> value={mode} onChange={setMode} label={t(SET.mode)} items={[{ id: "demo", label: SET.demo }, { id: "live", label: SET.live }]} />
      {mode === "live" && (
        <div className="mt-2 space-y-2 rounded-xl border border-line-soft bg-card-2/40 p-2.5 text-[11px]" data-testid="live-status">
          <div className="flex items-center justify-between gap-2">
            <span className="flex items-center gap-1.5 text-muted">{live.state === "connected" ? <Wifi size={13} aria-hidden /> : <WifiOff size={13} aria-hidden />}{t(SET.liveState)}</span>
            <Chip tone={CONN_TONE[live.state]} pulse={live.state === "connecting"}>{t(CONN_LABEL[live.state])}</Chip>
          </div>
          {live.message && <p className="text-ink-2">{live.message}</p>}
          <LiveSourceList />
          <p className="text-muted">{t(SET.liveNote)}</p>
          <div><span className="text-muted">{t(SET.endpoints)}</span><ul className="mt-0.5 space-y-0.5 font-mono text-ink-2">{ENDPOINTS.map((e) => <li key={e}>{e}</li>)}</ul></div>
          <div><span className="text-muted">{t(SET.permissions)}</span><ul className="mt-0.5 flex flex-wrap gap-1">{PERMISSIONS.map((p) => <li key={p}><Chip tone="neutral"><Lock size={10} aria-hidden />{p}</Chip></li>)}</ul></div>
        </div>
      )}
      </section>
      <AssumptionsSection />
      <section>
      <H>{t(SET.quality)}</H>
      <Tabs<Quality> value={quality} onChange={setQuality} label={t(SET.quality)} items={QUALITIES.map((q) => ({ id: q.id, label: SET[q.label] }))} />
      </section>
      <section>
      <H>{t(SET.display)}</H>
      {/* The same form as the header's "Hiển thị" popover: one place decides what is on screen. */}
      <DisplayOptionsForm idPrefix="settings-display" />
      </section>
      <section>
      <H>{t(SET.effects)}</H>
      <div className="rounded-xl border border-line-soft">
        <Switch label={t(SET.bloom)} checked={bloom} onChange={() => toggle("bloom")} />
        {mode === "demo" && <Switch label={t(SET.autoPilot)} checked={autoPilot} onChange={() => setAutoPilot(!autoPilot)} />}
        <Switch label={t(SET.reducedMotion)} checked={reducedMotion} onChange={() => setReducedMotion(!reducedMotion)} />
        <Switch label={t(SET.demoLabels)} hint={t(SET.demoLabelsHint)} checked={demoLabels} onChange={() => setDemoLabels(!demoLabels)} testId="settings-demo-labels" />
      </div>
      </section>
      <section>
      <H>{t(SET.language)}</H>
      <Tabs<Locale> value={locale} onChange={setLocale} label={t(SET.language)} items={[{ id: "vi", label: SET.vi }, { id: "en", label: SET.en }]} />
      </section>
      <section>
      <H>{t(SET.camera)}</H>
      <div className="grid grid-cols-2 gap-1.5">
        {CAMERA_PRESETS.map((p) => (
          <Button key={p} size="sm" className="justify-start whitespace-nowrap" variant={cameraPreset === p ? "primary" : "outline"} aria-pressed={cameraPreset === p} onClick={() => setCameraPreset(p)}><Camera size={13} aria-hidden />{t(PRESET_LABEL[p])}</Button>
        ))}
        <Button size="sm" className="justify-start whitespace-nowrap" onClick={() => focusDepartment(null)}><Home size={13} aria-hidden />{t(SET.overview)}</Button>
      </div>
      <div className="mt-1.5">
        <Button size="sm" className="w-full whitespace-nowrap" onClick={() => setIntro("pending")} data-testid="settings-replay-intro"><RefreshCw size={13} aria-hidden />{t(SET.intro)}</Button>
      </div>
      </section>
      <Disclosure title={t(SET.about)} meta={t(SET.version)}>
      <div className="space-y-1.5 text-[11px] text-muted">
        <div className="text-ink-2">{t(SET.provenanceLegend)}</div>
        <ul className="space-y-1">
          <li className="flex items-center gap-2"><Provenance kind="measured" /><span>{t(SET.measuredHint)}</span></li>
          <li className="flex items-center gap-2"><Provenance kind="estimated" /><span>{t(SET.estimatedHint)}</span></li>
          <li className="flex items-center gap-2"><Provenance kind="simulated" /><span>{t(SET.simulatedHint)}</span></li>
        </ul>
        {/* The honest line (R6-6): with the DEMO badges hidden, this is where it is said. Live Mode simulates nothing. */}
        {mode === "demo" && <p data-testid="simulated-disclosure" className="m-0 pt-1 text-ink-2">{t(SET.disclosure)}</p>}
        <p data-testid="published-source" className="pt-1">{t(SET.publishedSource)} <a href={COMPANY.sourceUrl} target="_blank" rel="noreferrer" className="text-ink-2 underline hover:text-ink">{new URL(COMPANY.sourceUrl).hostname}</a></p>
      </div>
      </Disclosure>
      </div>
    </Panel>
  );
}
