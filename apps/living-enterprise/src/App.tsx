/**
 * Living Enterprise — composition root.
 *
 * Layout (meta-prompt §14): the 3D office fills the viewport (always mounted, never remounted —
 * WebGL context is expensive) and the UI floats over it: icon rail, slim header, headline KPIs,
 * a collapsible contextual panel per view and the live execution timeline. Overlays: Mission HUD,
 * the stage command bar (Executive God Mode), worker profile drawer, cinematic intro, presentation.
 * Which optional layers show (KPI strip, team strip, timeline, mission card) is the visitor's display
 * choice (engine/display.ts, shell/useLayer.tsx); the office itself and the command pill always do.
 * The URL `/:view` is the nav source of truth; the store mirrors it. The stage is the point of the
 * Living Office, so its panel starts closed; every other view exists for its panel, so it opens.
 * Owner 2026-11-08 (fewer features on the main screen): the Round 3 overlays stay mounted, but each shows only
 * once it is opened from the header's "Thêm" menu (ui/shell/moreFeatures.ts).
 */
import { useEffect, type ReactNode } from "react";
import { Navigate, Route, Routes, useParams } from "react-router-dom";
import { useStore, VIEWS, type View } from "@/engine/store";
import { useClock } from "@/engine/clock";
import { useAutoPilot } from "@/engine/autopilot";
import { useLiveAdapter } from "@/adapters/liveAdapter";
import { Office3D } from "@/scene/Office3D";
import { AppShell } from "@/ui/AppShell";
import { KpiBar } from "@/ui/KpiBar";
import { TimelineBar } from "@/ui/TimelineBar";
import { WorkerProfilePanel } from "@/ui/WorkerProfilePanel";
import { ColleaguesPanel } from "@/ui/ColleaguesPanel";
import { IntroOverlay } from "@/ui/IntroOverlay";
import { MissionControlPanel } from "@/ui/MissionControlPanel";
import { CollaborationPanel } from "@/ui/CollaborationPanel";
import { PerformancePanel } from "@/ui/PerformancePanel";
import { EconomyPanel } from "@/ui/EconomyPanel";
import { TokenIntelligencePanel } from "@/ui/TokenIntelligencePanel";
import { TimeTravelPanel } from "@/ui/TimeTravelPanel";
import { SettingsPanel } from "@/ui/SettingsPanel";
import { PresentationMode } from "@/ui/PresentationMode";
import { MissionHud } from "@/ui/MissionHud";
import { PodStrip } from "@/ui/shell/PodStrip";
import { CommandBar } from "@/ui/mission/CommandBar";
import { ShellLayerGate, useLayer } from "@/ui/shell/useLayer";
import { FigureMenu } from "@/ui/shell/FigureMenu";
import { XrayOverlay } from "@/ui/xray";
import { PulseHud } from "@/ui/pulse";
import { DayOverlay } from "@/ui/day";
import { WatchCard } from "@/ui/watch";
import { ForecastOverlay } from "@/ui/forecast";

function isView(v: string | undefined): v is View {
  return !!v && (VIEWS as readonly string[]).includes(v);
}

function RightPanel({ view }: { view: View }): ReactNode {
  switch (view) {
    case "office": return <ColleaguesPanel compact />;
    case "colleagues": return <ColleaguesPanel />;
    case "mission": return <MissionControlPanel />;
    case "collaboration": return <CollaborationPanel />;
    case "performance": return <PerformancePanel />;
    case "economy": return <EconomyPanel />;
    case "tokens": return <TokenIntelligencePanel />;
    case "time-travel": return <TimeTravelPanel />;
    case "settings": return <SettingsPanel />;
    default: {
      const never: never = view;
      throw new Error(`RightPanel: unknown view ${String(never)}`);
    }
  }
}

function Workspace() {
  const { view: param } = useParams<{ view?: string }>();
  const view = isView(param) ? param : "office";
  const setView = useStore((s) => s.setView);
  const setPanelOpen = useStore((s) => s.setPanelOpen);
  useEffect(() => {
    setView(view);
    setPanelOpen(view !== "office");
  }, [view, setView, setPanelOpen]);
  // What is on screen follows the display choice (engine/display.ts): calm "watch" by default.
  const missionCard = useLayer("missionHud");
  if (param !== undefined && !isView(param)) return <Navigate to="/office" replace />;
  return (
    <AppShell
      stage={<Office3D />}
      top={<ShellLayerGate layer="kpis"><KpiBar /></ShellLayerGate>}
      pods={<ShellLayerGate layer="teamStrip"><PodStrip /></ShellLayerGate>}
      right={<RightPanel view={view} />}
      bottom={<ShellLayerGate layer="timeline"><TimelineBar /></ShellLayerGate>}
    >
      <MissionHud card={missionCard} />
      {/* Round 3 (spec T-8 mount points; each feature folder fills its own): heartbeat HUD, X-Ray strip and
          drawer, the coordinator's proposal, the split view's HUD, the 60-second day. */}
      <PulseHud />
      <XrayOverlay />
      <WatchCard />
      <ForecastOverlay />
      <DayOverlay />
      {/* Right-click / long-press on a figure: profile, follow, give work, walk to (shell/FigureMenu). */}
      <FigureMenu />
      {/* Executive God Mode: the command bar, the coordinator's mobilisation and the running strip, over the office. */}
      <CommandBar />
      <WorkerProfilePanel />
      <IntroOverlay />
      <PresentationMode />
    </AppShell>
  );
}

export default function App() {
  useClock();
  useAutoPilot();
  useLiveAdapter();
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/office" replace />} />
      <Route path="/:view" element={<Workspace />} />
      <Route path="*" element={<Navigate to="/office" replace />} />
    </Routes>
  );
}
