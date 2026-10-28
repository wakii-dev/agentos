/**
 * A fake `chrome` global, so `sw.ts` is driven through `handleHostMessage` with
 * the real `chrome.debugger` adapter in `cdp.ts` running: which tab was
 * attached / detached and which CDP commands went out are observed at the API
 * call, not inferred. Shared by the recording and the replay-pause suites.
 */
import type { FakeField } from "./fake-cdp";

type Listener<T extends unknown[]> = (...args: T) => void;

export type FakeChrome = {
  /** Frames the extension posted to the host. */
  posted: Array<Record<string, unknown>>;
  /** `tabs.create` calls. */
  created: Array<{ url?: string; active?: boolean }>;
  /** `windows.update(..., {focused: true})` window ids. */
  focused: number[];
  /** `debugger.attach` tab ids, in order. */
  attachedTabs: number[];
  /** `debugger.detach` tab ids, in order. */
  detachedTabs: number[];
  /** Answers any command first when set; `undefined` falls through to the defaults below. */
  command?: (method: string, params?: Record<string, unknown>) => Record<string, unknown> | undefined;
  /** Answers `Runtime.evaluate` when set; otherwise the recorder's "installed". */
  evaluate?: (expression: string, field: FakeField) => unknown;
  /** The field `Input.insertText` writes to (TD-2211), as in `fakeCdp`. */
  field: FakeField;
  /** `debugger.sendCommand` calls. */
  commands: Array<{ tabId?: number; method: string; params?: object }>;
  /** Tabs that `tabs.get` finds. */
  tabs: Set<number>;
  /** `connectNative` calls. */
  connects: number;
  /** Next attach fails with this message. */
  attachError?: string;
  /** Further attaches fail with these messages, one each, in order. */
  attachErrors: string[];
  /** `tabs.get(id).status` — "complete" unless set. */
  tabStatus: Map<number, string>;
  /** The URL `Page.getFrameTree` reports for the main frame. */
  pageUrl?: string;
  /** Delivers a protocol event to the debugger listeners. */
  emit(tabId: number, method: string, params: object): void;
  /** Ends the current native port, as the host exiting does. */
  disconnect(): void;
  /** Sends a frame from the host on the current port. */
  fromHost(frame: unknown): void;
  /** The tab `tabs.query({active})` would answer — must never be recorded. */
  readonly activeTab: number;
  /** `tabs.remove` tab ids, in order. */
  removed: number[];
  /** What `Page.captureScreenshot` answers as `data` (absent ⇒ `{}`). */
  screenshot?: string;
  /** `windows.create` calls, with the window and tab ids they answered. */
  windowsCreated: Array<{ props: Record<string, unknown>; windowId: number; tabId: number }>;
  /** `windows.remove` window ids, in order. */
  windowsRemoved: number[];
  /** `windows.update` calls, in order. */
  windowsUpdated: Array<{ id: number; props: Record<string, unknown> }>;
  /** `windows.create` rejects props carrying `state` (an older Chrome), when set. */
  rejectWindowState?: boolean;
};

let nextTab = 100;

export function installFakeChrome(): FakeChrome {
  const onEvent = new Set<Listener<[{ tabId?: number }, string, object?]>>();
  let portMessage: Listener<[unknown]>[] = [];
  let portDisconnect: Listener<[]>[] = [];
  const runtime: { lastError?: { message: string }; connectNative: unknown } = {
    connectNative: () => {
      fake.connects += 1;
      portMessage = [];
      portDisconnect = [];
      return {
        postMessage: (frame: Record<string, unknown>) => fake.posted.push(frame),
        onMessage: { addListener: (l: Listener<[unknown]>) => portMessage.push(l) },
        onDisconnect: { addListener: (l: Listener<[]>) => portDisconnect.push(l) },
      };
    },
  };
  const fake: FakeChrome = {
    posted: [],
    field: { value: "" },
    created: [],
    focused: [],
    attachedTabs: [],
    detachedTabs: [],
    attachErrors: [],
    tabStatus: new Map<number, string>(),
    commands: [],
    tabs: new Set<number>(),
    connects: 0,
    activeTab: 99,
    removed: [],
    windowsCreated: [],
    windowsRemoved: [],
    windowsUpdated: [],
    emit(tabId, method, params) {
      for (const listener of [...onEvent]) {
        listener({ tabId }, method, params);
      }
    },
    disconnect() {
      for (const listener of [...portDisconnect]) {
        listener();
      }
    },
    fromHost(frame) {
      for (const listener of [...portMessage]) {
        listener(frame);
      }
    },
  };
  fake.tabs.add(fake.activeTab);
  const api = {
    runtime,
    tabs: {
      async create(props: { url?: string; active?: boolean }) {
        fake.created.push(props);
        const id = nextTab++;
        fake.tabs.add(id);
        return { id, windowId: 3, url: props.url };
      },
      async get(id: number) {
        if (!fake.tabs.has(id)) {
          throw new Error(`No tab with id: ${id}.`);
        }
        return { id, status: fake.tabStatus.get(id) ?? "complete" };
      },
      async query() {
        return [{ id: fake.activeTab }];
      },
      async remove(id: number) {
        fake.removed.push(id);
        fake.tabs.delete(id);
      },
    },
    windows: {
      async create(props: Record<string, unknown>) {
        if (fake.rejectWindowState && "state" in props) {
          throw new Error("Invalid value for state");
        }
        const windowId = nextTab++;
        const tabId = nextTab++;
        fake.tabs.add(tabId);
        fake.windowsCreated.push({ props, windowId, tabId });
        return { id: windowId, tabs: [{ id: tabId, windowId }] };
      },
      async remove(id: number) {
        fake.windowsRemoved.push(id);
        for (const created of fake.windowsCreated) {
          if (created.windowId === id) {
            fake.tabs.delete(created.tabId);
          }
        }
      },
      async update(id: number, props: { focused?: boolean; state?: string }) {
        fake.windowsUpdated.push({ id, props });
        if (props.focused) {
          fake.focused.push(id);
        }
        return { id };
      },
    },
    debugger: {
      attach(target: { tabId: number }, _version: string, callback: () => void) {
        fake.attachedTabs.push(target.tabId);
        const refusal = fake.attachError ?? fake.attachErrors.shift();
        if (refusal) {
          runtime.lastError = { message: refusal };
          fake.attachError = undefined;
          callback();
          runtime.lastError = undefined;
          return;
        }
        callback();
      },
      async sendCommand(target: { tabId?: number }, method: string, params?: object) {
        fake.commands.push({ tabId: target.tabId, method, params });
        const answered = fake.command?.(method, params as Record<string, unknown> | undefined);
        if (answered !== undefined) {
          return answered;
        }
        if (method === "Runtime.evaluate") {
          const expression = String((params as { expression?: string } | undefined)?.expression ?? "");
          return { result: { value: fake.evaluate ? fake.evaluate(expression, fake.field) : "installed" } };
        }
        if (method === "Input.insertText") {
          fake.field.value += String((params as { text?: string } | undefined)?.text ?? "");
        }
        if (method === "Page.captureScreenshot" && fake.screenshot !== undefined) {
          return { data: fake.screenshot };
        }
        if (method === "Page.getFrameTree" && fake.pageUrl) {
          return { frameTree: { frame: { url: fake.pageUrl } } };
        }
        return {};
      },
      async detach(target: { tabId: number }) {
        fake.detachedTabs.push(target.tabId);
      },
      onEvent: {
        addListener: (l: Listener<[{ tabId?: number }, string, object?]>) => onEvent.add(l),
        removeListener: (l: Listener<[{ tabId?: number }, string, object?]>) => onEvent.delete(l),
      },
    },
  };
  // A replay creates a download watcher; no download ever completes here.
  const silent = { addListener: () => {}, removeListener: () => {} };
  const downloads = { onCreated: silent, onChanged: silent, search: () => {} };
  (globalThis as unknown as { chrome: unknown }).chrome = { ...api, downloads };
  return fake;
}

export function removeFakeChrome(): void {
  delete (globalThis as unknown as { chrome?: unknown }).chrome;
}
