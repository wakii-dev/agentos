import { jsPDF } from "jspdf";
import type { AnalyticsSummary, GateAuditRecord, WatchFinding } from "@/lib/session";
import type { BotBubble } from "@/lib/companyTypes";

export type PhaseBreakdownRow = {
  key: string;
  total: number;
  done: number;
  running: number;
  failed: number;
};

export type AnalyticsExportPayload = {
  summary: AnalyticsSummary | null;
  bots: BotBubble[];
  findings: WatchFinding[];
  phaseBreakdown: PhaseBreakdownRow[];
  gateAudit?: GateAuditRecord[];
  generatedAt?: Date;
  labels: {
    reportTitle: string;
    generatedAt: string;
    sourceLabel: string;
    totalBots: string;
    workingBots: string;
    waitingBots: string;
    completionRate: string;
    taskDistTitle: string;
    phaseChartTitle: string;
    statusTitle: string;
    pipelineTitle: string;
    botBreakdownTitle: string;
    taskActive: string;
    taskQueued: string;
    taskDone: string;
    taskFailed: string;
    blocked: string;
    idleDone: string;
    findings: string;
    ticketsRunning: string;
    ticketsEscalated: string;
    ticketsDone: string;
    webhooksActive: string;
    colBot: string;
    colRepo: string;
    colStatus: string;
    colActive: string;
    colQueue: string;
    colDone: string;
    colFailed: string;
    colGate: string;
    phaseDone: string;
    phaseRunning: string;
    phaseFailed: string;
    noPhases: string;
    noBots: string;
    auditTitle?: string;
    colTicket?: string;
    colPhase?: string;
    colAction?: string;
    colActor?: string;
    colNote?: string;
    colTime?: string;
    noAudit?: string;
  };
};

function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.setTimeout(() => {
    if (typeof URL.revokeObjectURL === "function") URL.revokeObjectURL(url);
  }, 1000);
}

function dateStamp(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}_${pad(d.getHours())}-${pad(d.getMinutes())}`;
}

function csvCell(value: string | number | null | undefined): string {
  const raw = value === null || value === undefined ? "" : String(value);
  if (/[",\r\n]/.test(raw)) {
    return `"${raw.replace(/"/g, "\"\"")}"`;
  }
  return raw;
}

function csvRow(cells: Array<string | number | null | undefined>): string {
  return cells.map(csvCell).join(",");
}

function pdfText(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .replace(/[“”]/g, "\"")
    .replace(/[‘’]/g, "'")
    .replace(/—/g, "-")
    .replace(/·/g, "|")
    .replace(/[^\x20-\x7E]/g, " ");
}

function extractMetrics(payload: AnalyticsExportPayload) {
  const { summary, bots, findings } = payload;
  const totalBots = summary?.fleet.totalBots ?? bots.length;
  const workingBots = summary?.fleet.working ?? bots.filter((b) => b.status === "working").length;
  const waitingBots = summary?.fleet.waiting ?? bots.filter((b) => b.status === "waiting").length;
  const blockedBots = summary?.fleet.blocked ?? bots.filter((b) => b.status === "blocked").length;
  const idleBots = summary?.fleet.idle ?? bots.filter((b) => b.status === "idle").length;
  const doneBots = summary?.fleet.done ?? bots.filter((b) => b.status === "done").length;

  const activeTasks = summary?.tasks.active ?? 0;
  const queuedTasks = summary?.tasks.queued ?? 0;
  const completedTasks = summary?.tasks.completed ?? 0;
  const failedTasks = summary?.tasks.failed ?? 0;
  const totalTasks = summary?.tasks.total ?? activeTasks + queuedTasks + completedTasks + failedTasks;
  const successRate =
    summary?.tasks.successRate !== null && summary?.tasks.successRate !== undefined
      ? `${summary.tasks.successRate}%`
      : "—";

  const pendingGates = summary?.gates.pending ?? waitingBots;
  const resolvedGates = summary?.gates.resolvedTotal ?? 0;
  const unassignedGates = summary?.gates.unassigned ?? 0;
  const findingsCount = summary?.findingsCount ?? findings.length;
  const reposCount = summary?.reposCount ?? 0;

  const ticketsRunning = summary?.tickets.running ?? 0;
  const ticketsTotal = summary?.tickets.total ?? 0;
  const ticketsEscalated = summary?.tickets.escalated ?? 0;
  const ticketsDone = summary?.tickets.done ?? 0;
  const webhooksActive = summary?.webhooksActive ?? 0;

  const botRows = summary?.botBreakdown?.length
    ? summary.botBreakdown
    : bots.map((b) => ({
        id: b.id,
        name: b.name,
        repo: b.repo,
        kind: b.kind,
        status: b.status ?? "idle",
        activeTasks: b.activeTask ? 1 : 0,
        queuedTasks: 0,
        completedTasks: 0,
        failedTasks: 0,
        pendingGates: b.status === "waiting" ? 1 : 0,
      }));

  return {
    totalBots,
    workingBots,
    waitingBots,
    blockedBots,
    idleDoneBots: doneBots + idleBots,
    activeTasks,
    queuedTasks,
    completedTasks,
    failedTasks,
    totalTasks,
    successRate,
    pendingGates,
    resolvedGates,
    unassignedGates,
    findingsCount,
    reposCount,
    ticketsRunning,
    ticketsTotal,
    ticketsEscalated,
    ticketsDone,
    webhooksActive,
    source: summary?.source === "orca" ? "ORCA LIVE" : "LOCAL DB",
    botRows,
  };
}

export function buildAnalyticsCsv(payload: AnalyticsExportPayload): string {
  const now = payload.generatedAt ?? new Date();
  const m = extractMetrics(payload);
  const L = payload.labels;
  const lines: string[] = [];

  lines.push(csvRow([L.reportTitle]));
  lines.push(csvRow([L.generatedAt, now.toISOString()]));
  lines.push(csvRow([L.sourceLabel, m.source]));
  lines.push("");

  // KPI & Fleet summary
  lines.push(csvRow(["Section", "Metric", "Value"]));
  lines.push(csvRow(["KPI", L.totalBots, m.totalBots]));
  lines.push(csvRow(["KPI", "Repos", m.reposCount]));
  lines.push(csvRow(["KPI", L.workingBots, m.workingBots]));
  lines.push(csvRow(["KPI", L.waitingBots, m.pendingGates]));
  lines.push(csvRow(["KPI", "Resolved Gates", m.resolvedGates]));
  lines.push(csvRow(["KPI", "Unassigned Gates", m.unassignedGates]));
  lines.push(csvRow(["KPI", L.completionRate, m.successRate]));
  lines.push(csvRow([L.statusTitle, L.blocked, m.blockedBots]));
  lines.push(csvRow([L.statusTitle, L.idleDone, m.idleDoneBots]));
  lines.push(csvRow([L.statusTitle, L.findings, m.findingsCount]));
  lines.push(csvRow([L.pipelineTitle, L.ticketsRunning, `${m.ticketsRunning}/${m.ticketsTotal}`]));
  lines.push(csvRow([L.pipelineTitle, L.ticketsEscalated, m.ticketsEscalated]));
  lines.push(csvRow([L.pipelineTitle, L.ticketsDone, m.ticketsDone]));
  lines.push(csvRow([L.pipelineTitle, L.webhooksActive, m.webhooksActive]));
  lines.push("");

  // Task distribution
  const denom = Math.max(1, m.activeTasks + m.queuedTasks + m.completedTasks + m.failedTasks);
  const pct = (n: number) => `${Math.round((n / denom) * 100)}%`;
  lines.push(csvRow([L.taskDistTitle, "Count", "Share"]));
  lines.push(csvRow([L.taskDone, m.completedTasks, pct(m.completedTasks)]));
  lines.push(csvRow([L.taskActive, m.activeTasks, pct(m.activeTasks)]));
  lines.push(csvRow([L.taskQueued, m.queuedTasks, pct(m.queuedTasks)]));
  lines.push(csvRow([L.taskFailed, m.failedTasks, pct(m.failedTasks)]));
  lines.push("");

  // DAG Phase breakdown
  lines.push(csvRow([L.phaseChartTitle, "Total", L.phaseDone, L.phaseRunning, L.phaseFailed]));
  if (payload.phaseBreakdown.length === 0) {
    lines.push(csvRow([L.noPhases, 0, 0, 0, 0]));
  } else {
    for (const ph of payload.phaseBreakdown) {
      lines.push(csvRow([ph.key, ph.total, ph.done, ph.running, ph.failed]));
    }
  }
  lines.push("");

  // Per-bot table
  lines.push(
    csvRow([
      "Bot ID",
      L.colBot,
      L.colRepo,
      L.colStatus,
      L.colActive,
      L.colQueue,
      L.colDone,
      L.colFailed,
      L.colGate,
    ]),
  );
  for (const row of m.botRows) {
    lines.push(
      csvRow([
        row.id,
        row.name,
        row.repo || row.kind,
        row.status,
        row.activeTasks,
        row.queuedTasks,
        row.completedTasks,
        row.failedTasks,
        row.pendingGates,
      ]),
    );
  }

  const auditRows = payload.gateAudit ?? payload.summary?.gateAudit ?? [];
  lines.push("");
  lines.push(
    csvRow([
      L.auditTitle || "Gate Decision Audit Trail",
      L.colTicket || "Ticket / Gate",
      L.colPhase || "Phase",
      L.colAction || "Action",
      L.colActor || "Actor",
      L.colNote || "Note",
      L.colTime || "Timestamp",
    ]),
  );
  if (auditRows.length === 0) {
    lines.push(csvRow([L.noAudit || "No gate decisions recorded", "", "", "", "", "", ""]));
  } else {
    for (const dec of auditRows) {
      lines.push(
        csvRow([
          dec.ticketTitle || dec.ticketId,
          dec.gateId,
          dec.phase || "",
          dec.action,
          dec.decidedBy,
          dec.note || "",
          dec.tsMs ? new Date(dec.tsMs).toISOString() : "",
        ]),
      );
    }
  }

  return `\uFEFF${lines.join("\r\n")}\r\n`;
}

export function exportAnalyticsCsv(payload: AnalyticsExportPayload): string {
  const now = payload.generatedAt ?? new Date();
  const csv = buildAnalyticsCsv({ ...payload, generatedAt: now });
  const filename = `agentos-analytics-${dateStamp(now)}.csv`;
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  triggerBlobDownload(blob, filename);
  return filename;
}

export function exportAnalyticsPdf(payload: AnalyticsExportPayload): string {
  const now = payload.generatedAt ?? new Date();
  const m = extractMetrics(payload);
  const L = payload.labels;
  const doc = new jsPDF({ orientation: "portrait", unit: "mm", format: "a4" });
  const pageW = doc.internal.pageSize.getWidth();
  const pageH = doc.internal.pageSize.getHeight();
  const margin = 14;
  const contentW = pageW - margin * 2;
  let y = 16;

  const ensureSpace = (neededMm: number) => {
    if (y + neededMm > pageH - 14) {
      doc.addPage();
      y = 16;
    }
  };

  // Header banner
  doc.setFillColor(13, 20, 36);
  doc.rect(0, 0, pageW, 28, "F");
  doc.setTextColor(34, 211, 238);
  doc.setFont("helvetica", "bold");
  doc.setFontSize(9);
  doc.text(`AGENTOS  |  ${m.source}`, margin, 10);

  doc.setTextColor(255, 255, 255);
  doc.setFontSize(14);
  doc.text(pdfText(L.reportTitle), margin, 18);

  doc.setTextColor(148, 163, 184);
  doc.setFont("helvetica", "normal");
  doc.setFontSize(8.5);
  doc.text(pdfText(`${L.generatedAt}: ${now.toLocaleString()}`), margin, 24);

  y = 35;

  // 4 KPI Cards
  const cardGap = 3.5;
  const cardW = (contentW - cardGap * 3) / 4;
  const cardH = 21;
  const kpis = [
    {
      label: L.totalBots,
      value: String(m.totalBots),
      sub: `${m.reposCount} repos`,
      rgb: [34, 211, 238] as const,
    },
    {
      label: L.workingBots,
      value: String(m.workingBots),
      sub: `${m.activeTasks} active | ${m.queuedTasks} queue`,
      rgb: [52, 211, 153] as const,
    },
    {
      label: L.waitingBots,
      value: String(m.pendingGates),
      sub: `${m.resolvedGates} resolved | ${m.unassignedGates} open`,
      rgb: [251, 191, 36] as const,
    },
    {
      label: L.completionRate,
      value: m.successRate,
      sub: `${m.completedTasks} done / ${m.failedTasks} fail`,
      rgb: [14, 165, 233] as const,
    },
  ];

  kpis.forEach((kpi, idx) => {
    const cx = margin + idx * (cardW + cardGap);
    doc.setFillColor(248, 250, 252);
    doc.setDrawColor(203, 213, 225);
    doc.roundedRect(cx, y, cardW, cardH, 2, 2, "FD");

    doc.setFont("helvetica", "bold");
    doc.setFontSize(7.5);
    doc.setTextColor(100, 116, 139);
    doc.text(pdfText(kpi.label.toUpperCase()), cx + 3, y + 5.5, { maxWidth: cardW - 6 });

    doc.setFontSize(14);
    doc.setTextColor(kpi.rgb[0], kpi.rgb[1], kpi.rgb[2]);
    doc.text(pdfText(kpi.value), cx + 3, y + 13);

    doc.setFont("helvetica", "normal");
    doc.setFontSize(7);
    doc.setTextColor(71, 85, 105);
    doc.text(pdfText(kpi.sub), cx + 3, y + 18, { maxWidth: cardW - 6 });
  });

  y += cardH + 7;

  // Task Activity Distribution Chart
  ensureSpace(32);
  doc.setFont("helvetica", "bold");
  doc.setFontSize(10.5);
  doc.setTextColor(15, 23, 42);
  doc.text(pdfText(`${L.taskDistTitle} (${m.totalTasks})`), margin, y);
  y += 4;

  const taskDenom = Math.max(1, m.activeTasks + m.queuedTasks + m.completedTasks + m.failedTasks);
  const taskSegs = [
    { label: L.taskDone, count: m.completedTasks, rgb: [34, 211, 238] as const },
    { label: L.taskActive, count: m.activeTasks, rgb: [52, 211, 153] as const },
    { label: L.taskQueued, count: m.queuedTasks, rgb: [251, 191, 36] as const },
    { label: L.taskFailed, count: m.failedTasks, rgb: [251, 113, 133] as const },
  ];

  doc.setFillColor(226, 232, 240);
  doc.roundedRect(margin, y, contentW, 6, 1.5, 1.5, "F");
  let barX = margin;
  for (const seg of taskSegs) {
    if (seg.count <= 0) continue;
    const segW = (seg.count / taskDenom) * contentW;
    doc.setFillColor(seg.rgb[0], seg.rgb[1], seg.rgb[2]);
    doc.rect(barX, y, segW, 6, "F");
    barX += segW;
  }
  y += 10;

  const legW = contentW / 4;
  taskSegs.forEach((seg, idx) => {
    const lx = margin + idx * legW;
    doc.setFillColor(seg.rgb[0], seg.rgb[1], seg.rgb[2]);
    doc.circle(lx + 2, y - 1, 1.4, "F");
    doc.setFont("helvetica", "normal");
    doc.setFontSize(8.5);
    doc.setTextColor(51, 65, 85);
    const pct = Math.round((seg.count / taskDenom) * 100);
    doc.text(pdfText(`${seg.label}: ${seg.count} (${pct}%)`), lx + 5, y);
  });
  y += 9;

  // Live DAG Phase Breakdown Chart
  ensureSpace(22 + payload.phaseBreakdown.length * 10);
  doc.setFont("helvetica", "bold");
  doc.setFontSize(10.5);
  doc.setTextColor(15, 23, 42);
  doc.text(pdfText(`${L.phaseChartTitle} (${payload.phaseBreakdown.length})`), margin, y);
  y += 5;

  if (payload.phaseBreakdown.length === 0) {
    doc.setFont("helvetica", "italic");
    doc.setFontSize(8.5);
    doc.setTextColor(100, 116, 139);
    doc.text(pdfText(L.noPhases), margin, y + 2);
    y += 9;
  } else {
    for (const ph of payload.phaseBreakdown) {
      ensureSpace(12);
      const denom = Math.max(1, ph.total);
      doc.setFont("helvetica", "bold");
      doc.setFontSize(8.5);
      doc.setTextColor(30, 41, 59);
      doc.text(pdfText(ph.key), margin, y);

      doc.setFont("helvetica", "normal");
      doc.setFontSize(8);
      doc.setTextColor(100, 116, 139);
      const statStr = pdfText(`${ph.done} ${L.phaseDone} | ${ph.running} ${L.phaseRunning} | ${ph.failed} ${L.phaseFailed} / ${ph.total}`);
      doc.text(statStr, pageW - margin, y, { align: "right" });
      y += 2;

      doc.setFillColor(226, 232, 240);
      doc.rect(margin, y, contentW, 3.2, "F");
      let px = margin;
      const doneW = (ph.done / denom) * contentW;
      const runW = (ph.running / denom) * contentW;
      const failW = (ph.failed / denom) * contentW;
      if (doneW > 0) {
        doc.setFillColor(34, 211, 238);
        doc.rect(px, y, doneW, 3.2, "F");
        px += doneW;
      }
      if (runW > 0) {
        doc.setFillColor(52, 211, 153);
        doc.rect(px, y, runW, 3.2, "F");
        px += runW;
      }
      if (failW > 0) {
        doc.setFillColor(251, 113, 133);
        doc.rect(px, y, failW, 3.2, "F");
      }
      y += 7;
    }
    y += 2;
  }

  // Fleet & Pipeline 2-Column Summary + Fleet Status Visual Bar
  ensureSpace(46);
  const colW = (contentW - 6) / 2;
  const boxH = 42;
  doc.setFillColor(248, 250, 252);
  doc.setDrawColor(203, 213, 225);
  doc.roundedRect(margin, y, colW, boxH, 2, 2, "FD");
  doc.roundedRect(margin + colW + 6, y, colW, boxH, 2, 2, "FD");

  doc.setFont("helvetica", "bold");
  doc.setFontSize(9.5);
  doc.setTextColor(15, 23, 42);
  doc.text(pdfText(L.statusTitle), margin + 4, y + 6);
  doc.text(pdfText(L.pipelineTitle), margin + colW + 10, y + 6);

  // Fleet stacked mini-bar inside left box
  const fleetDenom = Math.max(1, m.workingBots + m.waitingBots + m.blockedBots + m.idleDoneBots);
  const fleetBarW = colW - 8;
  doc.setFillColor(226, 232, 240);
  doc.rect(margin + 4, y + 8.5, fleetBarW, 2.5, "F");
  let fx = margin + 4;
  for (const fSeg of [
    { count: m.workingBots, rgb: [52, 211, 153] as const },
    { count: m.waitingBots, rgb: [251, 191, 36] as const },
    { count: m.blockedBots, rgb: [251, 113, 133] as const },
    { count: m.idleDoneBots, rgb: [148, 163, 184] as const },
  ]) {
    if (fSeg.count <= 0) continue;
    const sw = (fSeg.count / fleetDenom) * fleetBarW;
    doc.setFillColor(fSeg.rgb[0], fSeg.rgb[1], fSeg.rgb[2]);
    doc.rect(fx, y + 8.5, sw, 2.5, "F");
    fx += sw;
  }

  const leftRows = [
    [L.workingBots, String(m.workingBots)],
    [L.waitingBots, String(m.waitingBots)],
    [L.blocked, String(m.blockedBots)],
    [L.idleDone, String(m.idleDoneBots)],
    [L.findings, String(m.findingsCount)],
  ];
  const rightRows = [
    [L.ticketsRunning, `${m.ticketsRunning} / ${m.ticketsTotal}`],
    [L.ticketsEscalated, String(m.ticketsEscalated)],
    [L.ticketsDone, String(m.ticketsDone)],
    [L.webhooksActive, String(m.webhooksActive)],
  ];

  doc.setFontSize(8);
  leftRows.forEach(([k, v], i) => {
    const ry = y + 16 + i * 4.8;
    doc.setFont("helvetica", "normal");
    doc.setTextColor(71, 85, 105);
    doc.text(pdfText(k), margin + 4, ry);
    doc.setFont("helvetica", "bold");
    doc.setTextColor(15, 23, 42);
    doc.text(pdfText(v), margin + colW - 4, ry, { align: "right" });
  });
  rightRows.forEach(([k, v], i) => {
    const rx = margin + colW + 6;
    const ry = y + 14 + i * 5.4;
    doc.setFont("helvetica", "normal");
    doc.setTextColor(71, 85, 105);
    doc.text(pdfText(k), rx + 4, ry);
    doc.setFont("helvetica", "bold");
    doc.setTextColor(15, 23, 42);
    doc.text(pdfText(v), rx + colW - 4, ry, { align: "right" });
  });

  y += boxH + 8;

  // Per-Bot Breakdown Table
  ensureSpace(22);
  doc.setFont("helvetica", "bold");
  doc.setFontSize(10.5);
  doc.setTextColor(15, 23, 42);
  doc.text(pdfText(`${L.botBreakdownTitle} (${m.botRows.length})`), margin, y);
  y += 4;

  if (m.botRows.length === 0) {
    doc.setFont("helvetica", "italic");
    doc.setFontSize(8.5);
    doc.setTextColor(100, 116, 139);
    doc.text(pdfText(L.noBots), margin, y + 3);
  } else {
    const cols = [
      { label: L.colBot, w: 58, align: "left" as const },
      { label: L.colStatus, w: 24, align: "left" as const },
      { label: L.colActive, w: 20, align: "right" as const },
      { label: L.colQueue, w: 20, align: "right" as const },
      { label: L.colDone, w: 20, align: "right" as const },
      { label: L.colFailed, w: 20, align: "right" as const },
      { label: L.colGate, w: 20, align: "right" as const },
    ];

    const drawTableHeader = () => {
      doc.setFillColor(15, 23, 42);
      doc.rect(margin, y, contentW, 7, "F");
      doc.setFont("helvetica", "bold");
      doc.setFontSize(7.5);
      doc.setTextColor(255, 255, 255);
      let cx = margin;
      for (const col of cols) {
        const tx = col.align === "right" ? cx + col.w - 2 : cx + 2;
        doc.text(pdfText(col.label), tx, y + 4.8, { align: col.align });
        cx += col.w;
      }
      y += 7;
    };

    drawTableHeader();

    m.botRows.forEach((row, idx) => {
      if (y + 7.5 > pageH - 16) {
        doc.addPage();
        y = 16;
        drawTableHeader();
      }
      if (idx % 2 === 1) {
        doc.setFillColor(248, 250, 252);
        doc.rect(margin, y, contentW, 7, "F");
      }
      doc.setDrawColor(226, 232, 240);
      doc.line(margin, y + 7, margin + contentW, y + 7);

      const botTitle = row.repo ? `${row.name} (${row.repo})` : row.name;
      const cells = [
        botTitle.slice(0, 34),
        row.status,
        String(row.activeTasks),
        String(row.queuedTasks),
        String(row.completedTasks),
        String(row.failedTasks),
        String(row.pendingGates),
      ];

      doc.setFont("helvetica", "normal");
      doc.setFontSize(8);
      doc.setTextColor(30, 41, 59);
      let cx = margin;
      cols.forEach((col, ci) => {
        const tx = col.align === "right" ? cx + col.w - 2 : cx + 2;
        doc.text(pdfText(cells[ci]), tx, y + 4.7, { align: col.align, maxWidth: col.w - 4 });
        cx += col.w;
      });
      y += 7;
    });
  }

  // Gate Decision Audit Trail Section
  const auditRows = payload.gateAudit ?? payload.summary?.gateAudit ?? [];
  y += 8;
  ensureSpace(24);
  doc.setFont("helvetica", "bold");
  doc.setFontSize(10.5);
  doc.setTextColor(15, 23, 42);
  doc.text(pdfText(`${L.auditTitle || "Gate Decision Audit Trail"} (${auditRows.length})`), margin, y);
  y += 4;

  if (auditRows.length === 0) {
    doc.setFont("helvetica", "italic");
    doc.setFontSize(8.5);
    doc.setTextColor(100, 116, 139);
    doc.text(pdfText(L.noAudit || "No gate decisions recorded"), margin, y + 3);
  } else {
    const aCols = [
      { label: L.colTicket || "Ticket / Gate", w: 46, align: "left" as const },
      { label: L.colPhase || "Phase", w: 22, align: "left" as const },
      { label: L.colAction || "Action", w: 26, align: "left" as const },
      { label: L.colActor || "Actor", w: 32, align: "left" as const },
      { label: L.colNote || "Note", w: 34, align: "left" as const },
      { label: L.colTime || "Time", w: 22, align: "right" as const },
    ];
    const drawAuditHeader = () => {
      doc.setFillColor(15, 23, 42);
      doc.rect(margin, y, contentW, 7, "F");
      doc.setFont("helvetica", "bold");
      doc.setFontSize(7);
      doc.setTextColor(255, 255, 255);
      let cx = margin;
      for (const col of aCols) {
        const tx = col.align === "right" ? cx + col.w - 2 : cx + 2;
        doc.text(pdfText(col.label), tx, y + 4.7, { align: col.align });
        cx += col.w;
      }
      y += 7;
    };
    drawAuditHeader();
    auditRows.slice(0, 60).forEach((dec, idx) => {
      if (y + 8 > pageH - 16) {
        doc.addPage();
        y = 16;
        drawAuditHeader();
      }
      if (idx % 2 === 1) {
        doc.setFillColor(248, 250, 252);
        doc.rect(margin, y, contentW, 7, "F");
      }
      doc.setDrawColor(226, 232, 240);
      doc.line(margin, y + 7, margin + contentW, y + 7);
      const timeStr = dec.tsMs
        ? new Date(dec.tsMs).toLocaleDateString("en-CA") + " " + new Date(dec.tsMs).toTimeString().slice(0, 5)
        : "-";
      const cells = [
        String(dec.ticketTitle || dec.gateId || dec.ticketId).slice(0, 28),
        String(dec.phase || "-").slice(0, 14),
        String(dec.action || "-").slice(0, 18),
        String(dec.decidedBy || "-").slice(0, 20),
        String(dec.note || "-").slice(0, 22),
        timeStr,
      ];
      doc.setFont("helvetica", "normal");
      doc.setFontSize(7.2);
      doc.setTextColor(30, 41, 59);
      let cx = margin;
      aCols.forEach((col, ci) => {
        const tx = col.align === "right" ? cx + col.w - 2 : cx + 2;
        doc.text(pdfText(cells[ci]), tx, y + 4.6, { align: col.align, maxWidth: col.w - 3 });
        cx += col.w;
      });
      y += 7;
    });
  }

  // Page footer across all pages
  const totalPages = doc.getNumberOfPages();
  for (let p = 1; p <= totalPages; p++) {
    doc.setPage(p);
    doc.setDrawColor(226, 232, 240);
    doc.line(margin, pageH - 11, pageW - margin, pageH - 11);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(7.5);
    doc.setTextColor(148, 163, 184);
    doc.text(pdfText(`AgentOS Analytics Report | ${m.source}`), margin, pageH - 6.5);
    doc.text(`Page ${p} / ${totalPages}`, pageW - margin, pageH - 6.5, { align: "right" });
  }

  const filename = `agentos-analytics-${dateStamp(now)}.pdf`;
  const pdfBlob = doc.output("blob");
  triggerBlobDownload(pdfBlob, filename);
  return filename;
}

export function exportGateAuditPdf(
  decisions: GateAuditRecord[],
  opts?: { title?: string; generatedAt?: Date; pendingCount?: number },
): string {
  const now = opts?.generatedAt ?? new Date();
  const doc = new jsPDF({ orientation: "portrait", unit: "mm", format: "a4" });
  const pageW = doc.internal.pageSize.getWidth();
  const pageH = doc.internal.pageSize.getHeight();
  const margin = 14;
  const contentW = pageW - margin * 2;
  let y = 16;

  doc.setFillColor(13, 20, 36);
  doc.rect(0, 0, pageW, 28, "F");
  doc.setTextColor(34, 211, 238);
  doc.setFont("helvetica", "bold");
  doc.setFontSize(9);
  doc.text("AGENTOS  |  GATE DECISION AUDIT TRAIL", margin, 10);

  doc.setTextColor(255, 255, 255);
  doc.setFontSize(14);
  doc.text(pdfText(opts?.title || "Gate Decision Audit Summary"), margin, 18);

  doc.setTextColor(148, 163, 184);
  doc.setFont("helvetica", "normal");
  doc.setFontSize(8.5);
  doc.text(
    pdfText(`Exported: ${now.toLocaleString()} | Decisions: ${decisions.length} | Pending: ${opts?.pendingCount ?? 0}`),
    margin,
    24,
  );

  y = 36;
  if (decisions.length === 0) {
    doc.setFont("helvetica", "italic");
    doc.setFontSize(9);
    doc.setTextColor(100, 116, 139);
    doc.text("No gate decisions recorded.", margin, y);
  } else {
    const aCols = [
      { label: "Ticket / Gate", w: 46, align: "left" as const },
      { label: "Phase", w: 22, align: "left" as const },
      { label: "Action", w: 26, align: "left" as const },
      { label: "Actor", w: 32, align: "left" as const },
      { label: "Note", w: 34, align: "left" as const },
      { label: "Timestamp", w: 22, align: "right" as const },
    ];
    const drawHeader = () => {
      doc.setFillColor(15, 23, 42);
      doc.rect(margin, y, contentW, 7, "F");
      doc.setFont("helvetica", "bold");
      doc.setFontSize(7.2);
      doc.setTextColor(255, 255, 255);
      let cx = margin;
      for (const col of aCols) {
        const tx = col.align === "right" ? cx + col.w - 2 : cx + 2;
        doc.text(col.label, tx, y + 4.8, { align: col.align });
        cx += col.w;
      }
      y += 7;
    };
    drawHeader();
    decisions.slice(0, 100).forEach((dec, idx) => {
      if (y + 8 > pageH - 16) {
        doc.addPage();
        y = 16;
        drawHeader();
      }
      if (idx % 2 === 1) {
        doc.setFillColor(248, 250, 252);
        doc.rect(margin, y, contentW, 7, "F");
      }
      doc.setDrawColor(226, 232, 240);
      doc.line(margin, y + 7, margin + contentW, y + 7);
      const timeStr = dec.tsMs
        ? new Date(dec.tsMs).toLocaleDateString("en-CA") + " " + new Date(dec.tsMs).toTimeString().slice(0, 5)
        : "-";
      const cells = [
        String(dec.ticketTitle || dec.gateId || dec.ticketId).slice(0, 28),
        String(dec.phase || "-").slice(0, 14),
        String(dec.action || "-").slice(0, 18),
        String(dec.decidedBy || "-").slice(0, 20),
        String(dec.note || "-").slice(0, 22),
        timeStr,
      ];
      doc.setFont("helvetica", "normal");
      doc.setFontSize(7.2);
      doc.setTextColor(30, 41, 59);
      let cx = margin;
      aCols.forEach((col, ci) => {
        const tx = col.align === "right" ? cx + col.w - 2 : cx + 2;
        doc.text(pdfText(cells[ci]), tx, y + 4.6, { align: col.align, maxWidth: col.w - 3 });
        cx += col.w;
      });
      y += 7;
    });
  }

  const totalPages = doc.getNumberOfPages();
  for (let p = 1; p <= totalPages; p++) {
    doc.setPage(p);
    doc.setDrawColor(226, 232, 240);
    doc.line(margin, pageH - 11, pageW - margin, pageH - 11);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(7.5);
    doc.setTextColor(148, 163, 184);
    doc.text("AgentOS Gate Audit Report", margin, pageH - 6.5);
    doc.text(`Page ${p} / ${totalPages}`, pageW - margin, pageH - 6.5, { align: "right" });
  }

  const filename = `agentos-gate-audit-${dateStamp(now)}.pdf`;
  const pdfBlob = doc.output("blob");
  triggerBlobDownload(pdfBlob, filename);
  return filename;
}
