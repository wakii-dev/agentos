/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useState } from "react";
import type { BotBubble } from "@/lib/companyTypes";

export function SimulationOrchestrator({
  bots = [],
  onClose,
}: {
  bots?: BotBubble[];
  onClose: () => void;
}) {
  const [simulating, setSimulating] = useState(false);
  const [stepIndex, setStepIndex] = useState(0);
  const [logMessages, setLogMessages] = useState<string[]>([]);

  const steps = [
    "Khởi tạo DAG harness & phân rã đặc tả task đa agent...",
    "Điều phối Agent Alpha (Discovery) quét mã nguồn và lập kế hoạch...",
    "Kích hoạt Gate đánh giá tự động (RAI MCP check) — Đạt yêu cầu...",
    "Agent Beta (Builder) tự động áp dụng patch và chạy unit test...",
    "Hoàn thành mô phỏng đường ống DAG thành công (0 lỗi, 1 PR sẵn sàng).",
  ];

  function runSimulation() {
    setSimulating(true);
    setStepIndex(0);
    setLogMessages(["[SIM] Bắt đầu mô phỏng quy trình đa agent..."]);
    let current = 0;
    const iv = setInterval(() => {
      current++;
      if (current < steps.length) {
        setStepIndex(current);
        setLogMessages((prev) => [...prev, `[SIM] ${steps[current]}`]);
      } else {
        clearInterval(iv);
        setSimulating(false);
      }
    }, 1200);
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onClick={onClose}
      data-testid="simulation-orchestrator-modal"
    >
      <div
        className="w-[min(94vw,580px)] overflow-hidden rounded-2xl border border-white/15 bg-[#0d1424]/98 p-5 text-slate-100 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-white/10 pb-3">
          <div>
            <h2 className="text-sm font-semibold uppercase tracking-wide text-white">
              Mô phỏng & Điều phối Đa Agent (Simulation)
            </h2>
            <p className="mt-0.5 text-xs text-slate-400">
              Kiểm tra chạy thử quy trình DAG tự động trên {bots.length} digital worker.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="cursor-pointer rounded-md border border-white/15 bg-white/8 px-2.5 py-1 text-xs text-slate-200 hover:bg-white/15"
          >
            ×
          </button>
        </div>

        <div className="mt-4 flex flex-col gap-3">
          <div className="rounded-xl border border-white/10 bg-black/30 p-3 font-mono text-xs text-slate-300 min-h-[140px] max-h-[220px] overflow-y-auto">
            {logMessages.length === 0 ? (
              <span className="text-slate-500 italic">
                Nhấn bắt đầu mô phỏng để chạy chuỗi phối hợp tự động giữa các agent.
              </span>
            ) : (
              logMessages.map((msg, i) => (
                <div key={i} className="py-0.5 text-cyan-300">
                  {msg}
                </div>
              ))
            )}
          </div>

          <div className="flex items-center justify-between pt-2">
            <span className="text-xs text-slate-400 font-mono">
              Bước: {stepIndex} / {steps.length - 1}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={simulating}
                onClick={runSimulation}
                className="rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
                data-testid="start-simulation-btn"
              >
                {simulating ? "Đang chạy mô phỏng…" : "Bắt đầu mô phỏng"}
              </button>
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg border border-white/15 bg-white/10 px-4 py-2 text-xs font-semibold text-white hover:bg-white/20"
              >
                Đóng
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
