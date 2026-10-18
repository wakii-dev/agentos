/**
 * The download watcher (AD-1).
 *
 * Two properties are worth a test each, because both are the kind that stay
 * invisible until a real browser is involved:
 *
 * * a report the host cannot verify (no path, unknown size) must be refused
 *   here rather than turned into a "success" with no artifact;
 * * only a download **this replay started** may be reported — otherwise a file
 *   the person downloaded themselves a minute earlier could be uploaded as the
 *   job's result.
 *
 * `chrome.downloads` is faked at the narrowest possible surface: the three
 * members the module actually uses.
 */
import { afterEach, describe, expect, it } from "vitest";

import { chromeDownloadWatcher, describeDownload } from "../src/downloads";

type Item = {
  id: number;
  filename: string;
  fileSize: number;
  bytesReceived: number;
};

type Listener<T> = (value: T) => void;

/** A fake `chrome.downloads` with hand-driven events. */
function fakeDownloads(items: Item[]) {
  const created: Array<Listener<Item>> = [];
  const changed: Array<Listener<{ id: number; state?: { current: string } }>> = [];
  const api = {
    onCreated: {
      addListener: (fn: Listener<Item>) => created.push(fn),
      removeListener: (fn: Listener<Item>) => {
        const at = created.indexOf(fn);
        if (at >= 0) created.splice(at, 1);
      },
    },
    onChanged: {
      addListener: (fn: Listener<{ id: number }>) => changed.push(fn),
      removeListener: (fn: Listener<{ id: number }>) => {
        const at = changed.indexOf(fn);
        if (at >= 0) changed.splice(at, 1);
      },
    },
    search: ({ id }: { id: number }, done: (found: Item[]) => void) => {
      done(items.filter((item) => item.id === id));
    },
  };
  (globalThis as unknown as { chrome: unknown }).chrome = { downloads: api };
  return {
    start: (id: number) => created.forEach((fn) => fn(items.find((i) => i.id === id)!)),
    complete: (id: number) => changed.forEach((fn) => fn({ id, state: { current: "complete" } })),
    listeners: () => created.length + changed.length,
  };
}

afterEach(() => {
  delete (globalThis as unknown as { chrome?: unknown }).chrome;
});

describe("reading a finished download", () => {
  it("carries the id, the absolute path and the size on disk", () => {
    expect(
      describeDownload({
        id: 7,
        filename: "/Users/an/Downloads/bang-ke.csv",
        fileSize: 40,
        bytesReceived: 40,
      }),
    ).toEqual({ id: 7, path: "/Users/an/Downloads/bang-ke.csv", bytes: 40 });
  });

  it("falls back to the bytes received when Chrome reports an unknown size", () => {
    // `fileSize` is -1 for "unknown"; reporting -1 would make the host's size
    // check unsatisfiable, so the next best measure of what was written is used.
    expect(
      describeDownload({
        id: 7,
        filename: "/Users/an/Downloads/bang-ke.csv",
        fileSize: -1,
        bytesReceived: 40,
      }),
    ).toMatchObject({ bytes: 40 });
  });

  it("refuses a report the host could not verify", () => {
    // No path, or no measurable size at all. RED when either is tolerated: the
    // replay would report success and the host would have nothing to check.
    expect(describeDownload(undefined)).toBeNull();
    expect(
      describeDownload({ id: 7, filename: "", fileSize: 40, bytesReceived: 40 }),
    ).toBeNull();
    expect(
      describeDownload({
        id: 7,
        filename: "/Users/an/Downloads/x.csv",
        fileSize: -1,
        bytesReceived: -1,
      }),
    ).toBeNull();
  });
});

describe("the watcher over the real events", () => {
  it("reports the download it saw start", async () => {
    const chrome = fakeDownloads([
      { id: 11, filename: "/Users/an/Downloads/bang-ke.csv", fileSize: 40, bytesReceived: 40 },
    ]);
    const watcher = chromeDownloadWatcher();
    chrome.start(11);
    chrome.complete(11);
    await expect(watcher.waitForCompleted(50)).resolves.toEqual({
      id: 11,
      path: "/Users/an/Downloads/bang-ke.csv",
      bytes: 40,
    });
  });

  it("ignores a download this replay did not start", async () => {
    // RED when the `onCreated` scoping goes away: a file the person downloaded
    // themselves would be picked up and uploaded as the job's result.
    const chrome = fakeDownloads([
      { id: 99, filename: "/Users/an/Downloads/ca-nhan.pdf", fileSize: 10, bytesReceived: 10 },
    ]);
    const watcher = chromeDownloadWatcher();
    chrome.complete(99); // completed, but never `start`ed while we watched
    await expect(watcher.waitForCompleted(20)).resolves.toBeNull();
  });

  it("gives up with null instead of waiting forever, and unsubscribes", async () => {
    const chrome = fakeDownloads([]);
    const watcher = chromeDownloadWatcher();
    expect(chrome.listeners()).toBe(2);
    await expect(watcher.waitForCompleted(10)).resolves.toBeNull();
    expect(chrome.listeners()).toBe(0);
  });
});
