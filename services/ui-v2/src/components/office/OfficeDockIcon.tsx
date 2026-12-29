export type OfficeDockIconName =
  | "desk"
  | "map"
  | "tickets"
  | "analytics"
  | "bots"
  | "selfHeal"
  | "settings"
  | "inbox"
  | "cmdk";

export function OfficeDockIcon({
  name,
  className = "h-[17px] w-[17px]",
}: {
  name: OfficeDockIconName;
  className?: string;
}) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden
    >
      {name === "desk" && (
        <>
          <rect x="3" y="4" width="18" height="14" rx="2" />
          <path d="M12 4v14" />
          <path d="M12 11h9" />
          <path d="M8 20h8" />
        </>
      )}
      {name === "map" && (
        <>
          <polygon points="3 6 9 3 15 6 21 3 21 18 15 21 9 18 3 21" />
          <path d="M9 3v15" />
          <path d="M15 6v15" />
        </>
      )}
      {name === "tickets" && (
        <>
          <rect x="3" y="4" width="5" height="16" rx="1.2" />
          <rect x="9.5" y="4" width="5" height="10" rx="1.2" />
          <rect x="16" y="4" width="5" height="13" rx="1.2" />
        </>
      )}
      {name === "analytics" && (
        <>
          <path d="M4 20V10" />
          <path d="M10 20V4" />
          <path d="M16 20v-7" />
          <path d="M20 20v-4" />
          <path d="M2 20h20" />
        </>
      )}
      {name === "bots" && (
        <>
          <path d="M12 8V4H9" />
          <rect x="4" y="8" width="16" height="12" rx="3" />
          <path d="M2 14h2" />
          <path d="M20 14h2" />
          <circle cx="9" cy="14" r="1" fill="currentColor" stroke="none" />
          <circle cx="15" cy="14" r="1" fill="currentColor" stroke="none" />
        </>
      )}
      {name === "selfHeal" && (
        <>
          <path d="M12 3l7 3v5c0 4.5-3 8.4-7 10-4-1.6-7-5.5-7-10V6l7-3z" />
          <path d="M8.5 12h1.8l1.2-2.5 1.5 5 1.2-2.5h1.3" />
        </>
      )}
      {name === "settings" && (
        <>
          <circle cx="12" cy="12" r="3" />
          <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.09a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.09a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.09a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
        </>
      )}
      {name === "inbox" && (
        <>
          <path d="M18 8a6 6 0 1 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9" />
          <path d="M10.3 20a2 2 0 0 0 3.4 0" />
        </>
      )}
      {name === "cmdk" && (
        <>
          <circle cx="11" cy="11" r="7" />
          <path d="M20 20l-3.5-3.5" />
        </>
      )}
    </svg>
  );
}
