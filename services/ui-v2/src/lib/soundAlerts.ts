export function playAlertChime(type: "success" | "warning" | "error" = "success") {
  try {
    const windowAudio = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!windowAudio) return;
    const ctx = new windowAudio();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();

    osc.type = type === "error" ? "sawtooth" : type === "warning" ? "triangle" : "sine";
    osc.frequency.setValueAtTime(type === "error" ? 220 : type === "warning" ? 440 : 587.33, ctx.currentTime);
    if (type === "success") {
      osc.frequency.setValueAtTime(880, ctx.currentTime + 0.1);
    }

    gain.gain.setValueAtTime(0.12, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.35);

    osc.connect(gain);
    gain.connect(ctx.destination);

    osc.start();
    osc.stop(ctx.currentTime + 0.35);
  } catch {
    /* audio context blocked or unsupported */
  }
}
