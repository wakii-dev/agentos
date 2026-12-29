export type AccentPreset = "cyan" | "emerald" | "violet" | "amber" | "rose";

export type ThemePrefs = {
  accent: AccentPreset;
  oledBlack: boolean;
};

export const ACCENT_SWATCHES: Record<
  AccentPreset,
  { hex: string; soft: string; border: string }
> = {
  cyan: {
    hex: "#22d3ee",
    soft: "rgba(34, 211, 238, 0.16)",
    border: "rgba(34, 211, 238, 0.55)",
  },
  emerald: {
    hex: "#34d399",
    soft: "rgba(52, 211, 153, 0.16)",
    border: "rgba(52, 211, 153, 0.55)",
  },
  violet: {
    hex: "#a78bfa",
    soft: "rgba(167, 139, 250, 0.18)",
    border: "rgba(167, 139, 250, 0.55)",
  },
  amber: {
    hex: "#fbbf24",
    soft: "rgba(251, 191, 36, 0.16)",
    border: "rgba(251, 191, 36, 0.55)",
  },
  rose: {
    hex: "#fb7185",
    soft: "rgba(251, 113, 133, 0.16)",
    border: "rgba(251, 113, 133, 0.55)",
  },
};

const STORAGE_KEY = "agentos.theme_prefs.v1";

const DEFAULT_PREFS: ThemePrefs = {
  accent: "cyan",
  oledBlack: false,
};

export function loadThemePrefs(): ThemePrefs {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_PREFS;
    const parsed = JSON.parse(raw) as Partial<ThemePrefs>;
    const accent =
      parsed.accent && parsed.accent in ACCENT_SWATCHES ? parsed.accent : "cyan";
    return {
      accent,
      oledBlack: Boolean(parsed.oledBlack),
    };
  } catch {
    return DEFAULT_PREFS;
  }
}

export function applyThemePrefs(prefs: ThemePrefs): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  const swatch = ACCENT_SWATCHES[prefs.accent] ?? ACCENT_SWATCHES.cyan;
  root.dataset.accent = prefs.accent;
  root.dataset.oled = prefs.oledBlack ? "1" : "0";
  root.style.setProperty("--agentos-accent", swatch.hex);
  root.style.setProperty("--agentos-accent-soft", swatch.soft);
  root.style.setProperty("--agentos-accent-border", swatch.border);
  root.style.setProperty("--color-accent", swatch.hex);
}

export function saveThemePrefs(prefs: ThemePrefs): ThemePrefs {
  const normalized: ThemePrefs = {
    accent: prefs.accent in ACCENT_SWATCHES ? prefs.accent : "cyan",
    oledBlack: Boolean(prefs.oledBlack),
  };
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(normalized));
  } catch {
    /* ignore storage quota */
  }
  applyThemePrefs(normalized);
  return normalized;
}

export function initThemePrefs(): ThemePrefs {
  const prefs = loadThemePrefs();
  applyThemePrefs(prefs);
  return prefs;
}
