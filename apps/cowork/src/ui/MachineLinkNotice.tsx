/**
 * This machine is not linked (any more), or to somebody else (#3346), so the steps that run on a machine will not
 * run here (#3327, #3303). Said in a dialog once; "Để sau" leaves a band at the top of
 * the window, on every tab, until the machine is linked. Both go by themselves then.
 */
import { useEffect, useRef, useState } from "react";
import { Link2, Unplug } from "lucide-react";

import { Button, ErrorNote } from "@/components/ui";

import { type DeviceStatus, deviceLink, deviceStatus, deviceUnlink, onDeviceEvent } from "../ipc";
import { describePickError } from "../machine";
import { PromptDialog } from "./PromptDialog";

export const LINK_POLL_MS = 5_000;
/** A refusal can be a gateway that is restarting; one that lasts is the link. */
export const REFUSED_FOR_MS = 30_000;

export type LinkProblem = "unlinked" | "another" | "relink";

/** What is wrong with this machine's link; `refusedFor` = how long the server has refused it. */
export function linkProblem(device: DeviceStatus | null, refusedFor = 0): LinkProblem | null {
  if (!device?.local_runtime) return null;  // the web bundle and phones run no step
  if (!device.linked) return "unlinked";
  if (device.of_another) return "another";
  if (device.status === "revoked" || device.status === "expired") return "relink";
  return refused(device) && refusedFor >= REFUSED_FOR_MS ? "relink" : null;
}

const refused = (device: DeviceStatus): boolean =>
  device.linked && !device.online && (device.last_error ?? "").startsWith("edge_rejected");

const WORDS: Record<LinkProblem, { title: string; body: string; band: string; action: string }> = {
  unlinked: {
    title: "Máy này chưa được liên kết",
    body: "Các bước cần chạy trên máy, như chọn thư mục, gửi tệp hay thao tác trên trình duyệt, sẽ không chạy được ở đây.",
    band: "Máy này chưa được liên kết. Các bước chạy trên máy sẽ không chạy được ở đây.",
    action: "Liên kết máy này",
  },
  another: {
    title: "Máy này đang liên kết với tài khoản khác",
    body: "Các bước cần chạy trên máy sẽ không chạy được ở đây. Liên kết máy này thì máy chuyển sang tài khoản đang đăng nhập; tài khoản trước muốn dùng lại máy thì phải liên kết lại.",
    band: "Máy này đang liên kết với tài khoản khác. Các bước chạy trên máy sẽ không chạy được ở đây.",
    action: "Liên kết máy này",
  },
  relink: {
    title: "Cần liên kết lại máy này",
    body: "Liên kết của máy này không còn dùng được, nên các bước cần chạy trên máy sẽ không chạy được ở đây.",
    band: "Liên kết của máy này không còn dùng được. Các bước chạy trên máy sẽ không chạy được ở đây.",
    action: "Liên kết lại máy này",
  },
};

export function MachineLinkNotice({ onAsking }: { /** The dialog is open (not the band). */ onAsking?: (open: boolean) => void } = {}) {
  const [device, setDevice] = useState<DeviceStatus | null>(null);
  const [problem, setProblem] = useState<LinkProblem | null>(null);
  const [later, setLater] = useState<LinkProblem | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const refusedSince = useRef<number | null>(null);

  useEffect(() => {
    let live = true;
    const see = (now: DeviceStatus) => {
      if (!live) return;
      refusedSince.current = refused(now) ? (refusedSince.current ?? Date.now()) : null;
      setDevice(now);
      setProblem(linkProblem(now, refusedSince.current === null ? 0 : Date.now() - refusedSince.current));
    };
    const ask = () => void deviceStatus().then(see).catch(() => {});
    ask();
    const timer = window.setInterval(ask, LINK_POLL_MS);  // an unlink sends no event
    const events = onDeviceEvent(see);
    return () => {
      live = false;
      window.clearInterval(timer);
      void events.then((off) => off());
    };
  }, []);

  const asking = problem !== null && later !== problem;
  useEffect(() => onAsking?.(asking), [asking, onAsking]);

  if (!problem) return null;
  const words = WORDS[problem];
  const link = () => {
    setBusy(true);
    setError("");
    // A link that is refused is in the way of a new one; somebody else's is retired by ours.
    void (device?.linked && !device.of_another ? deviceUnlink() : Promise.resolve())
      .then(() => deviceLink())
      .then((now) => { setDevice(now); setProblem(linkProblem(now)); })
      .catch((e: unknown) => setError(describePickError(e)))
      .finally(() => setBusy(false));
  };
  const button = (
    <Button className={later === problem ? "px-3 py-1 text-xs" : undefined} data-testid="machine-link-now" disabled={busy} onClick={link}>
      <Link2 className="h-4 w-4" aria-hidden="true" />{busy ? "Đang liên kết…" : words.action}
    </Button>
  );
  if (later === problem) {
    return (
      <div role="alert" data-testid="machine-link-band" data-problem={problem}
        className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-status-warn-bg px-4 py-3">
        <p className="flex items-center gap-2 text-sm font-medium text-status-warn">
          <Unplug className="h-4 w-4 shrink-0" aria-hidden="true" />{words.band}
        </p>
        {button}
        {error && <div className="w-full"><ErrorNote message={error} /></div>}
      </div>
    );
  }
  return (
    <PromptDialog testid="machine-link-prompt" data={{ "data-problem": problem }} title={words.title}
      icon={<Unplug className="h-5 w-5 shrink-0" aria-hidden="true" />}
      onLater={busy ? undefined : () => setLater(problem)}>
      <p className="text-ink">{words.body}</p>
      {device?.name && <p className="text-muted">Tên máy: {device.name}</p>}
      {error && <ErrorNote message={error} />}
      <div className="flex justify-end gap-2 pt-2">
        {button}
        <Button variant="ghost" data-testid="machine-link-later" disabled={busy} onClick={() => setLater(problem)}>Để sau</Button>
      </div>
    </PromptDialog>
  );
}
