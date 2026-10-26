# cowork-sheet-row-enrich — logged-in fix · extension: captured-url first line (TD-1912)

> Spec `docs/specs/cowork-sheet-row-enrich.html` · reads `…-stage-1A-done.md` (capture design: in-page Blob + `<a download>`).
> Date 2026-10-25 · no commit / push / stash. Harness component: **Tool** (replay action `capture_page`) feeding **Validation** (server identifies the post from the saved page).

## 1. Files changed

| File | Change |
|---|---|
| `apps/cowork-extension/src/capture.ts` | New export `CAPTURED_URL_PREFIX = "<!--cowork:captured-url "`. `saveExpression` now, in the SAME `Runtime.evaluate` that builds the Blob, reads `location.href` and writes `new Blob([line, outerHTML])`. Size check is on the whole Blob. 84 → 102 LOC. |
| `apps/cowork-extension/tests/replay-capture.test.ts` | Fake page gets a `location` (a real `URL`); saved bytes are read back from the clicked blob URL via `node:buffer.resolveObjectURL`. Inclusive-bound test now sizes the page to `MAX − line`. +7 tests (9 → 15 in file, incl. 3 `it.each` rows). |
| `scripts/e2e/teach_recorded_host.py` | Mirror: `CAPTURED_URL_PREFIX`, `captured_url_line(url)`; `_capture` waits for load, builds the line from `page.url` (final URL) and passes `[filename, line]` to `_CAPTURE_JS`, which puts it first in the Blob (cap counts both). Docstring updated. 525 LOC (e2e budget 800). |
| `apps/cowork-extension/README.md` | One row (`src/capture.ts`) updated. |

## 2. Contract (exact — for the server agent)

File = `LINE + document.documentElement.outerHTML`, where
- page `location.protocol` is `http:`/`https:` ⇒ `LINE = "<!--cowork:captured-url " + ENC(location.href) + " -->\n"`;
- otherwise (`about:blank`, `file:`, `data:`, …) ⇒ `LINE = ""` (no line at all).
- `ENC` = replace every `-` that is immediately followed by another `-` with `%2D` (JS `href.replace(/-(?=-)/g, "%2D")`, Python `re.sub(r'-(?=-)', '%2D', url)`). Result never contains `--`, so the comment closes only at the final ` -->`. Example: `…/p--x---y?q=--%3E#a--b` ⇒ `…/p%2D-x%2D%2D-y?q=%2D-%3E#a%2D-b`. Single `-` are untouched. `%2D` is an equivalent encoding of an unreserved char (RFC 3986 §2.3) — the server may percent-decode `%2D`→`-` or compare after normalisation.
- `location.href` is already serialised by the browser (spaces/newlines/`>` in path/query are percent-encoded), so the line is always one line.
- `MAX_CAPTURE_BYTES` (12 MiB) bounds the WHOLE file (line + HTML), inclusive; over ⇒ `step_<seq>_capture_too_large` (unchanged code).
- Server parse suggestion: `^<!--cowork:captured-url (\S+) -->\n` on the first bytes; absent ⇒ no final URL known.

## 3. Evidence

Exit gate (real output):
```
$ export PATH=$HOME/.nvm/versions/node/v20.20.2/bin:$PATH; cd apps/cowork-extension && npm test && npm run typecheck && npm run lint && npm run build
 Test Files  16 passed (16)
      Tests  291 passed (291)
> tsc --noEmit                 (clean)
> eslint . --max-warnings=0    (clean)
  dist/sw.js 73.1kb … built dist/ (build-id 7093f7d0500b)
$ python3 -m py_compile scripts/e2e/teach_recorded_host.py   → ok
```
Python `captured_url_line` run on the same vectors as the TS test ⇒ identical output (`…p%2D-x%2D%2D-y/-z-?q=%2D-%3E%20%2D-%3E#a%2D-b -->\n`; `about:blank`/`file:` ⇒ `''`).

Red-when-removed (`capture.ts` mutated temporarily, restored, `cmp` ok):
| Removed | Red |
|---|---|
| the line (`line = ""` always) | 4 (inclusive bound, line counts in cap, marker present, `--` encoding) |
| `--` encoding | 1 |
| http(s) check (line always written) | 3 (`about:blank`, `file:`, `data:`) |
| cap measured on page only | 1 ("counts the first line against MAX_CAPTURE_BYTES") |

## 4. Notes / not done
- Real-Chromium lane (`tests/e2e/browser-e2e.mjs` scenario C / `scripts/e2e/device_browser_e2e.sh`) NOT re-run here; its marker check reads page content and should still pass, but it does not yet assert the first line. Same for the `teach_recorded` lane using the host mirror (not run).
- No host/server change from this side: the outcome shape (`CompletedDownload`) is unchanged.
