import type { DeskLayoutMode } from "@/lib/devDesk";

export function LayoutModeIcon({ mode }: { mode: DeskLayoutMode }) {
  return (
    <svg width="15" height="11" viewBox="0 0 16 12" fill="none" aria-hidden="true" className="shrink-0">
      {mode === "1" && (
        <rect x="0.75" y="0.75" width="14.5" height="10.5" rx="1.5" stroke="currentColor" strokeWidth="1.25" />
      )}
      {mode === "2" && (
        <>
          <rect x="0.75" y="0.75" width="6.5" height="10.5" rx="1.25" stroke="currentColor" strokeWidth="1.25" />
          <rect x="8.75" y="0.75" width="6.5" height="10.5" rx="1.25" stroke="currentColor" strokeWidth="1.25" />
        </>
      )}
      {mode === "3" && (
        <>
          <rect x="0.75" y="0.75" width="7.5" height="10.5" rx="1.25" stroke="currentColor" strokeWidth="1.25" />
          <rect x="9.75" y="0.75" width="5.5" height="4.5" rx="1" stroke="currentColor" strokeWidth="1.25" />
          <rect x="9.75" y="6.75" width="5.5" height="4.5" rx="1" stroke="currentColor" strokeWidth="1.25" />
        </>
      )}
      {mode === "4" && (
        <>
          <rect x="0.75" y="0.75" width="6.5" height="4.5" rx="1" stroke="currentColor" strokeWidth="1.25" />
          <rect x="8.75" y="0.75" width="6.5" height="4.5" rx="1" stroke="currentColor" strokeWidth="1.25" />
          <rect x="0.75" y="6.75" width="6.5" height="4.5" rx="1" stroke="currentColor" strokeWidth="1.25" />
          <rect x="8.75" y="6.75" width="6.5" height="4.5" rx="1" stroke="currentColor" strokeWidth="1.25" />
        </>
      )}
    </svg>
  );
}

export function PanelIcon({
  name,
}: {
  name:
    | "pause"
    | "play"
    | "refresh"
    | "pin"
    | "max"
    | "restore"
    | "more"
    | "grip"
    | "close"
    | "send"
    | "sidebar"
    | "bookmark"
    | "layers"
    | "broadcast"
    | "plus"
    | "chevronDown"
    | "settings";
}) {
  return (
    <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true" className="shrink-0">
      {name === "pause" && (
        <>
          <rect x="4" y="3" width="3" height="10" rx="0.8" fill="currentColor" />
          <rect x="9" y="3" width="3" height="10" rx="0.8" fill="currentColor" />
        </>
      )}
      {name === "play" && <path d="M5 3.2L12.5 8L5 12.8V3.2Z" fill="currentColor" />}
      {name === "refresh" && (
        <path
          d="M13 8a5 5 0 1 1-1.35-3.42M13 3.2v2.9h-2.9"
          stroke="currentColor"
          strokeWidth="1.45"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
      {name === "pin" && (
        <path
          d="M9.6 2.6l3.8 3.8-1.4 1.4-2.1-.6-2.4 2.4.5 2.1-1.2 1.2-2.6-2.6L2.2 13.8l-.6-.6 3.5-2.6-2.6-2.6 1.2-1.2 2.1.5 2.4-2.4-.6-2.1 1.4-1.4z"
          fill="currentColor"
        />
      )}
      {name === "max" && (
        <path
          d="M3 6V3h3M10 3h3v3M13 10v3h-3M6 13H3v-3"
          stroke="currentColor"
          strokeWidth="1.45"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
      {name === "restore" && (
        <path
          d="M6 3v3H3M13 6h-3V3M10 13v-3h3M3 10h3v3"
          stroke="currentColor"
          strokeWidth="1.45"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      )}
      {name === "more" && (
        <>
          <circle cx="3.5" cy="8" r="1.25" fill="currentColor" />
          <circle cx="8" cy="8" r="1.25" fill="currentColor" />
          <circle cx="12.5" cy="8" r="1.25" fill="currentColor" />
        </>
      )}
      {name === "grip" && (
        <>
          <circle cx="5.5" cy="4" r="1" fill="currentColor" />
          <circle cx="10.5" cy="4" r="1" fill="currentColor" />
          <circle cx="5.5" cy="8" r="1" fill="currentColor" />
          <circle cx="10.5" cy="8" r="1" fill="currentColor" />
          <circle cx="5.5" cy="12" r="1" fill="currentColor" />
          <circle cx="10.5" cy="12" r="1" fill="currentColor" />
        </>
      )}
      {name === "close" && (
        <path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" strokeWidth="1.45" strokeLinecap="round" />
      )}
      {name === "send" && (
        <path
          d="M2.5 8L13.5 3l-2.6 10-3-3.5L2.5 8z"
          stroke="currentColor"
          strokeWidth="1.35"
          strokeLinejoin="round"
        />
      )}
      {name === "sidebar" && (
        <>
          <rect x="2" y="2.5" width="12" height="11" rx="1.75" stroke="currentColor" strokeWidth="1.3" />
          <path d="M6 2.5v11" stroke="currentColor" strokeWidth="1.3" />
        </>
      )}
      {name === "bookmark" && (
        <path
          d="M4 2.75h8v10.75L8 10.75l-4 2.75V2.75z"
          stroke="currentColor"
          strokeWidth="1.3"
          strokeLinejoin="round"
        />
      )}
      {name === "layers" && (
        <>
          <path d="M2.25 6L8 3l5.75 3L8 9 2.25 6z" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
          <path d="M2.25 9.2L8 12.2l5.75-3" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
        </>
      )}
      {name === "broadcast" && (
        <>
          <path d="M2.5 7.2v1.6a1 1 0 0 0 1 1h1.3l4.7 2.7V3.5L4.8 6.2H3.5a1 1 0 0 0-1 1z" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
          <path d="M12 6a2.8 2.8 0 0 1 0 4" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
        </>
      )}
      {name === "plus" && (
        <path d="M8 3.25v9.5M3.25 8h9.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
      )}
      {name === "chevronDown" && (
        <path d="M4.25 6.25L8 10l3.75-3.75" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
      )}
      {name === "settings" && (
        <>
          <circle cx="8" cy="8" r="2.2" stroke="currentColor" strokeWidth="1.3" />
          <path
            d="M8 1.9v1.5M8 12.6v1.5M1.9 8h1.5M12.6 8h1.5M3.7 3.7l1.1 1.1M11.2 11.2l1.1 1.1M12.3 3.7l-1.1 1.1M4.8 11.2l-1.1 1.1"
            stroke="currentColor"
            strokeWidth="1.3"
            strokeLinecap="round"
          />
        </>
      )}
    </svg>
  );
}
