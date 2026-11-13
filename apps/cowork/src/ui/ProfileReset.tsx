/**
 * "Xoá hồ sơ" on a row's sign-in box (spec teach-recorded-workflow-e2e R-8,
 * S1-G D-8): the row signs in inside an isolated Chrome profile the host made;
 * when that profile holds the wrong account or a broken session, the person
 * deletes it here and the next attempt opens a clean one. Only ever offered for
 * an isolated profile — the person's own Chrome is never this app's to delete,
 * and the host refuses it as well.
 */
import { useState } from "react";

import { Button } from "@/components/ui";

import { profileDelete } from "../ipc";

const REFUSALS: Record<string, string> = {
  profile_in_use: "Hãy đóng cửa sổ Chrome của hồ sơ này trước, rồi bấm lại.",
  profile_default_not_deletable: "Không xoá được Chrome anh chị vẫn dùng.",
};

function refusal(error: unknown): string {
  const text = String(error);
  const code = Object.keys(REFUSALS).find((key) => text.includes(key));
  return code ? REFUSALS[code] : `Không xoá được hồ sơ (${text}).`;
}

export function ProfileReset({ profileKey }: { profileKey: string }) {
  const [state, setState] = useState<"idle" | "busy" | "done">("idle");
  const [note, setNote] = useState("");
  const remove = () => {
    setState("busy");
    setNote("");
    void profileDelete(profileKey)
      .then(() => setState("done"))
      .catch((e: unknown) => {
        setState("idle");
        setNote(refusal(e));
      });
  };
  if (state === "done") {
    return (
      <span role="status" className="text-xs text-muted" data-testid="run-login-profile-deleted">
        Đã xoá hồ sơ riêng của dòng này — lần đăng nhập sau sẽ mở hồ sơ mới.
      </span>
    );
  }
  return (
    <>
      <Button variant="ghost" className="px-3 py-1 text-xs" data-testid="run-login-profile-delete"
        disabled={state === "busy"} onClick={remove}>
        Xoá hồ sơ
      </Button>
      {note && <span role="alert" className="text-xs text-status-err">{note}</span>}
    </>
  );
}
