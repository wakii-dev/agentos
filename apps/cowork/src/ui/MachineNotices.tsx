/**
 * What this machine has to tell the signed-in person whichever tab is open: it is not
 * linked, a shift waits for a folder here, a shift waits for a sign-in. Mounted anew for
 * each person (`key`), so one person's notice is never shown to the next (#3301).
 * One dialog at a time: a folder is not asked for while the link itself is in question.
 */
import { useState } from "react";

import { FolderPrompt } from "./FolderPrompt";
import { LoginPrompt } from "./LoginPrompt";
import { MachineLinkNotice } from "./MachineLinkNotice";

export function MachineNotices({ onOpenMachine }: { onOpenMachine: () => void }) {
  const [linkAsks, setLinkAsks] = useState(false);
  return (
    <>
      <MachineLinkNotice onAsking={setLinkAsks} />
      <FolderPrompt hold={linkAsks} />
      <LoginPrompt onOpen={onOpenMachine} />
    </>
  );
}
