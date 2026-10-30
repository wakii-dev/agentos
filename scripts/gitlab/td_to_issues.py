#!/usr/bin/env python3
"""Migrate docs/techdebt/TECHDEBT.md rows + docs/project/tracker.md open items to GitLab issues.

Spec: docs/specs/rules-global-gitlab-tracker.html (T-3, R-3). Labels: scripts/gitlab/labels.json.

Modes (exactly one):
  --dry-run (default)  parse + map + secret-scan every body; print counts + 10 samples; NO writes
  --apply              create the missing issues (Done rows: create, close, closing note),
                       then write docs/techdebt/td-issue-map.json
  --verify             ledger/tracker vs issues: missing / extra / state mismatch -> exit 1

Idempotent: an item is identified by its title prefix (``TD-NNNN · `` / ``TRK · <key> · ``);
existing issues with that prefix are skipped, so re-runs only add new rows.
Every body passes scripts/secret-scan.sh first; a BLOCK finding skips that item (listed).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ensure_labels import GitLab, GitLabError, load_spec  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LEDGER = ROOT / "docs/techdebt/TECHDEBT.md"
TRACKER = ROOT / "docs/project/tracker.md"
ISSUE_MAP = ROOT / "docs/techdebt/td-issue-map.json"
SECRET_SCAN = ROOT / "scripts/secret-scan.sh"
MILESTONE = "backlog"
TITLE_MAX = 90
SEP = " · "
TD_FIELDS = ("id", "date", "sev", "area", "source", "description", "fix", "status")
TD_TITLE_RE = re.compile(r"^(TD-\d{4})" + SEP)
TRK_TITLE_RE = re.compile(r"^TRK" + SEP + r"(\S+)" + SEP)


@dataclass
class Item:
    key: str                    # TD-0001 | TRK-S3-T-30
    title: str
    body: str
    labels: list[str]
    closed: bool = False
    close_note: str = ""
    line: int = 0
    notes: list[str] = field(default_factory=list)


# ── table parsing ────────────────────────────────────────────────────────────

def split_row(line: str) -> list[str]:
    """Split a markdown table row on '|' that is neither escaped (\\|) nor inside `code`."""
    s = line.strip()
    if len(s) < 2 or not s.startswith("|") or not s.endswith("|") or s.endswith("\\|"):
        raise ValueError("not a complete table row (must start and end with '|')")
    body, cells, buf, in_code, i = s[1:-1], [], [], False, 0
    while i < len(body):
        ch = body[i]
        if ch == "\\" and body[i + 1:i + 2] == "|":
            buf.append("|")
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
        if ch == "|" and not in_code:
            cells.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    cells.append("".join(buf).strip())
    return cells


def parse_ledger(text: str) -> tuple[list[dict], list[tuple[int, str]]]:
    rows, failures, seen = [], [], set()
    for n, line in enumerate(text.splitlines(), 1):
        if not line.startswith("| TD-"):
            continue
        try:
            cells = split_row(line)
        except ValueError as exc:
            failures.append((n, str(exc)))
            continue
        if len(cells) != len(TD_FIELDS):
            failures.append((n, f"{len(cells)} cells, expected {len(TD_FIELDS)}"))
            continue
        row = dict(zip(TD_FIELDS, cells))
        if not re.fullmatch(r"TD-\d{4}", row["id"]):
            failures.append((n, f"bad id {row['id']!r}"))
            continue
        if row["id"] in seen:
            failures.append((n, f"duplicate id {row['id']}"))
            continue
        seen.add(row["id"])
        row["line"] = n
        rows.append(row)
    return rows, failures


# ── mapping (pure) ───────────────────────────────────────────────────────────

def _plain(s: str) -> str:
    return re.sub(r"\*\*|__", "", s).strip()


def map_sev(raw: str) -> tuple[str, str | None]:
    sev = _plain(raw).upper()
    if sev == "P0":
        return "P1", "Sev gốc **P0** — G10: P0 không phải nợ, hạ về `P1` khi chuyển; cần xử ngay."
    if sev in ("P1", "P2", "P3"):
        return sev, None
    return "P3", f"Sev gốc không nhận ra ({raw!r}) — mặc định `P3`."


def map_status(raw: str) -> tuple[str | None, bool, str | None]:
    """Return (status label | None when closed, closed?, note)."""
    s = _plain(raw).lower().lstrip("(✅ ")
    if s.startswith(("done", "closed", "resolved", "fixed")):
        return None, True, None
    if s.startswith(("in-progress", "in progress", "partial", "phần", "partly")):
        return "status::doing", False, None
    if s.startswith("deferred"):
        return "status::blocked", False, (
            "Status gốc **Deferred** ⇒ `status::blocked` (chờ quyết định B / điều kiện nêu "
            "trong Status gốc).")
    if s.startswith(("open", "todo")):
        return "status::todo", False, None
    return "status::todo", False, f"Status gốc không nhận ra ⇒ `status::todo`: {raw[:80]!r}"


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[\s/+·,&]+", text.lower().replace("`", " ")) if t]


def map_area(raw: str, amap: dict) -> str:
    head = raw.split("(", 1)[0]
    tokens, yields = amap["tokens"], set(amap["yield"])
    hits = [t for t in _tokens(head) if t in tokens]
    for t in hits:
        if t not in yields:
            return tokens[t]
    if hits:
        return tokens[hits[-1]]  # all generic: the innermost (last) one is most specific
    return area_from_text(raw, amap)


def area_from_text(text: str, amap: dict) -> str:
    low = text.lower()
    for needle, area in amap["text_rules"]:
        if needle in low:
            return area
    for t in _tokens(low):
        if t in amap["tokens"]:
            return amap["tokens"][t]
    return amap["fallback"]


def short_title(text: str, limit: int = TITLE_MAX) -> str:
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    s = re.sub(r"\*\*|__|`", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) <= limit:
        return s
    cut = s[: limit - 1].rsplit(" ", 1)[0]
    return (cut if len(cut) > limit // 2 else s[: limit - 1]).rstrip(" ,;:—-") + "…"


def _footer(src: str, where: str, today: str) -> str:
    return f"\n---\n_Migrated from `{src}` ({where}) on {today}._\n"


def td_item(row: dict, amap: dict, today: str) -> Item:
    prio, sev_note = map_sev(row["sev"])
    status, closed, st_note = map_status(row["status"])
    area = map_area(row["area"], amap)
    labels = ["kind::tech-debt", prio, f"area::{area}"] + ([status] if status else [])
    notes = [n for n in (sev_note, st_note) if n]
    body = "\n".join([
        f"**{row['id']}** · Sev `{_plain(row['sev'])}` · Ngày {row['date']} · Area `{row['area']}`",
        "", *[f"> {n}" for n in notes], *([""] if notes else []),
        f"- **Nguồn:** {row['source']}",
        f"- **Status gốc:** {row['status']}", "",
        "### Mô tả", row["description"], "",
        "### Fix đề xuất", row["fix"],
        _footer("docs/techdebt/TECHDEBT.md", f"row {row['id']}, line {row['line']}", today),
    ])
    return Item(key=row["id"], title=f"{row['id']}{SEP}{short_title(row['description'])}",
                body=body, labels=labels, closed=closed, line=row["line"], notes=notes,
                close_note=(f"Đóng khi chuyển sổ: dòng {row['id']} trong TECHDEBT.md đã "
                            f"**Done**. Bằng chứng gốc: {row['status']}") if closed else "")


# ── tracker ──────────────────────────────────────────────────────────────────

_MOJIBAKE_RUN = re.compile(r"[À-ÿŒœŠšŸŽžƒ"
                           r"ˆ˜–-™\u0080-¿]{2,}")
_STATE = {"✅": None, "⬜": "status::todo", "🟡": "status::doing", "🔄": "status::doing",
          "⛔": "status::blocked"}
# section -> (kind, id regex, columns: title, state | None)
_SECTIONS = {
    "2": ("kind::feature", r".+", 1, 2),
    "3": ("kind::feature", r"T-\d+.*", 1, 2),
    "4": ("kind::bug", r".+", 2, None),
    "5": ("kind::chore", r".+", 1, None),
}


def fix_mojibake(text: str) -> tuple[str, int]:
    """Repair UTF-8 that was decoded as cp1252 (e.g. 'âœ…' -> '✅'); leave other runs."""
    fixed = 0

    def repl(m: re.Match) -> str:
        nonlocal fixed
        try:
            out = m.group(0).encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return m.group(0)
        fixed += 1
        return out
    return _MOJIBAKE_RUN.sub(repl, text), fixed


def _trk_area(title: str, cols: str, amap: dict) -> str:
    """Title decides; the whole row (notes, links) only when the title maps to nothing."""
    area = area_from_text(title, amap)
    return area if area != amap["fallback"] else area_from_text(cols, amap)


def parse_tracker(text: str, amap: dict, today: str) -> tuple[list[Item], dict]:
    text, fixed = fix_mojibake(text)
    items, keys, seen = [], Counter(), set()
    stats = Counter(mojibake_fixed=fixed)
    section = None
    for n, line in enumerate(text.splitlines(), 1):
        h = re.match(r"^## (\d)\.", line)
        if h:
            section = h.group(1) if h.group(1) in _SECTIONS else None
            continue
        if section is None or not line.startswith("|") or re.match(r"^\|[\s|:-]+\|$", line):
            continue
        try:
            cells = split_row(line)
        except ValueError:
            stats["unparsable_row"] += 1
            continue
        kind, id_re, t_col, s_col = _SECTIONS[section]
        rid = cells[0]
        if rid in ("ID", "Ưu tiên", "…") or len(cells) <= t_col:
            continue
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", rid):
            stats["log_row_outside_s6"] += 1
            continue
        if not re.fullmatch(id_re, rid):
            stats[f"s{section}_row_foreign_id"] += 1
            continue
        title = short_title(cells[t_col], TITLE_MAX)
        if (section == "4" and rid.startswith("TD-")) or re.match(r"TD-\d{4}", title):
            stats["covered_by_td_issue"] += 1
            continue
        state = "status::blocked" if section == "5" else "status::todo"
        if s_col is not None and len(cells) > s_col:
            mark = next((e for e in _STATE if e in cells[s_col]), None)
            if mark is None and cells[s_col]:
                stats["state_unrecognised"] += 1
            elif mark is not None:
                state = _STATE[mark]
        sig = (section, rid, title)
        if sig in seen:
            stats["duplicate_row"] += 1
            continue
        seen.add(sig)
        if state is None:
            stats["done_skipped"] += 1
            continue
        base = f"S{section}-" + re.sub(r"[^A-Za-z0-9.]+", "-", rid).strip("-")
        keys[base] += 1
        key = base if keys[base] == 1 else f"{base}-{keys[base]}"
        cols = " · ".join(c for c in cells if c)
        body = "\n".join([
            f"**Tracker §{section}** · ID `{rid}`", "",
            "| Cột | Giá trị |", "|---|---|",
            *[f"| {i} | {c.replace('|', chr(92) + '|')} |" for i, c in enumerate(cells)],
            "", ("> OQ chờ B quyết định ⇒ `status::blocked` (chờ B)." if section == "5" else ""),
            _footer("docs/project/tracker.md", f"§{section}, line {n}", today)])
        items.append(Item(key=f"TRK-{key}", title=f"TRK{SEP}{key}{SEP}{title}", body=body,
                          labels=[kind, "P2", f"area::{_trk_area(title, cols, amap)}", state],
                          line=n))
    return items, dict(stats)


# ── secret scan ──────────────────────────────────────────────────────────────

def secret_scan(items: list[Item]) -> set[str]:
    """Return keys whose body has a BLOCK finding (scripts/secret-scan.sh on temp files)."""
    with tempfile.TemporaryDirectory(prefix="td-body-scan-") as d:
        paths = {}
        for it in items:
            p = Path(d) / f"{it.key}.md"
            p.write_text(f"{it.title}\n\n{it.body}\n{it.close_note}\n", encoding="utf-8")
            paths[str(p)] = it.key
        blocked: set[str] = set()
        names = list(paths)
        for i in range(0, len(names), 200):
            chunk = names[i:i + 200]
            proc = subprocess.run(["bash", str(SECRET_SCAN), *chunk], capture_output=True,
                                  text=True, env={**os.environ, "NO_COLOR": "1"},
                                  cwd=ROOT, timeout=900)
            if proc.returncode not in (0, 1):
                raise RuntimeError(f"secret-scan.sh exit {proc.returncode}: {proc.stderr[:200]}")
            block = proc.stdout.split("── BLOCK", 1)[1].split("── WARN", 1)[0] \
                if "── BLOCK" in proc.stdout else ""
            blocked |= {paths[p] for p in chunk if p in block}
            if proc.returncode == 1 and not blocked & {paths[p] for p in chunk}:
                raise RuntimeError("secret-scan.sh BLOCKed but no body could be attributed")
        return blocked


# ── GitLab side ──────────────────────────────────────────────────────────────

def index_issues(issues: list[dict]) -> tuple[dict[str, dict], list[str]]:
    """Key -> first issue with that title prefix, plus keys seen more than once (duplicates)."""
    found: dict[str, dict] = {}
    dupes: list[str] = []
    for iss in issues:
        m = TD_TITLE_RE.match(iss["title"]) or TRK_TITLE_RE.match(iss["title"])
        if m:
            key = m.group(1) if m.re is TD_TITLE_RE else f"TRK-{m.group(1)}"
            if key in found:
                dupes.append(key)
            else:
                found[key] = iss
    return found, sorted(set(dupes))


def existing_issues(gl: GitLab) -> tuple[dict[str, dict], list[str]]:
    return index_issues(gl.list_all("issues", "state=all"))


def apply(gl: GitLab, items: list[Item], have: dict[str, dict]) -> dict:
    ms = {m["title"]: m["id"] for m in gl.list_all("milestones", "state=all")}
    if MILESTONE not in ms:
        raise GitLabError(f"milestone {MILESTONE!r} missing — run ensure_labels.py first")
    mapping = {k: {"iid": v["iid"], "url": v["web_url"]} for k, v in have.items()}
    # Spec OQ-3 (B 2026-10-30): issues are owned by the developer running the migration —
    # the authenticated glab user, never a bot or shared token. G10: every issue has an assignee.
    me = json.loads(subprocess.run(["glab", "api", "user"], capture_output=True, text=True,
                                   check=True).stdout)["id"]
    created = closed_late = 0
    for it in items:
        if it.key in have:
            # Re-run after a crash between "create" and "close": finish the close (idempotent).
            if it.closed and have[it.key]["state"] != "closed":
                gl.call("POST", f"issues/{have[it.key]['iid']}/notes", {"body": it.close_note})
                gl.call("PUT", f"issues/{have[it.key]['iid']}", {"state_event": "close"})
                closed_late += 1
            continue
        iss = gl.call("POST", "issues", {"title": it.title, "description": it.body,
                                         "labels": ",".join(it.labels),
                                         "milestone_id": ms[MILESTONE],
                                         "assignee_ids": [me]})
        if it.closed:
            gl.call("POST", f"issues/{iss['iid']}/notes", {"body": it.close_note})
            gl.call("PUT", f"issues/{iss['iid']}", {"state_event": "close"})
        mapping[it.key] = {"iid": iss["iid"], "url": iss["web_url"]}
        created += 1
        if created % 50 == 0:
            print(f"  … {created} created")
    ordered = dict(sorted(mapping.items()))
    ISSUE_MAP.write_text(json.dumps(ordered, ensure_ascii=False, indent=1) + "\n",
                         encoding="utf-8")
    print(f"created={created} closed_existing={closed_late} "
          f"skipped_existing={len(items) - created}; map -> {ISSUE_MAP}")
    return ordered


def verify(items: list[Item], have: dict[str, dict], dupes: list[str] = ()) -> int:
    want = {it.key: it for it in items}
    missing = sorted(k for k in want if k not in have)
    extra = sorted(k for k in have if k not in want)
    mismatch = sorted(k for k in want if k in have and
                      (have[k]["state"] == "closed") != want[k].closed)
    for name, keys in (("missing", missing), ("extra", extra), ("state_mismatch", mismatch),
                       ("duplicate", list(dupes))):
        print(f"{name}={len(keys)} {keys[:20]}")
    return 1 if (missing or extra or mismatch or dupes) else 0


# ── report ───────────────────────────────────────────────────────────────────

def summarize(items: list[Item]) -> dict:
    c = {k: Counter() for k in ("kind", "priority", "state", "area")}
    for it in items:
        for lab in it.labels:
            if lab.startswith("kind::"):
                c["kind"][lab] += 1
            elif lab.startswith("area::"):
                c["area"][lab] += 1
            elif lab.startswith("status::"):
                c["state"][lab] += 1
            elif re.fullmatch(r"P[123]", lab):
                c["priority"][lab] += 1
        if it.closed:
            c["state"]["closed"] += 1
    return {k: dict(v.most_common()) for k, v in c.items()}


def samples(items: list[Item], n: int = 10) -> list[Item]:
    kinds = {it.labels[0]: it for it in reversed(items)}    # first item of each kind
    picked, seen = list(kinds.values())[::-1], set()
    for it in items:            # then one per (kind, closed, status), then fill
        sig = (it.labels[0], it.closed, it.labels[-1])
        if sig not in seen:
            seen.add(sig)
            if it not in picked:
                picked.append(it)
    picked += [it for it in items if it not in picked][: max(0, n - len(picked))]
    return picked[:n]


def build(today: str) -> tuple[list[Item], dict]:
    amap = load_spec()["area_map"]
    rows, failures = parse_ledger(LEDGER.read_text(encoding="utf-8"))
    td = [td_item(r, amap, today) for r in rows]
    trk, trk_stats = parse_tracker(TRACKER.read_text(encoding="utf-8"), amap, today)
    report = {"ledger_rows": len(rows), "ledger_parse_failures": failures,
              "tracker_items": len(trk), "tracker_stats": trk_stats,
              "unrecognised": [(i.key, n) for i in td for n in i.notes if "không nhận ra" in n]}
    return td + trk, report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", help="default; no writes")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--verify", action="store_true")
    ap.add_argument("--offline", action="store_true", help="dry-run without reading GitLab")
    args = ap.parse_args(argv)
    today = dt.date.today().isoformat()
    items, report = build(today)
    try:
        if args.verify:
            return verify(items, *existing_issues(GitLab()))
        blocked = secret_scan(items)
        sendable = [it for it in items if it.key not in blocked]
        have, dupes = ({}, []) if args.offline else existing_issues(GitLab())
        if dupes and args.apply:
            print(f"refusing --apply: duplicate issues on GitLab {dupes[:20]}", file=sys.stderr)
            return 1
        print(json.dumps({**report, "secret_scan_blocked": sorted(blocked),
                          "already_on_gitlab": len([i for i in sendable if i.key in have]),
                          "to_create": len([i for i in sendable if i.key not in have]),
                          "counts": summarize(sendable)}, ensure_ascii=False, indent=1))
        if args.apply:
            if report["ledger_parse_failures"]:
                print("refusing --apply: ledger rows failed to parse", file=sys.stderr)
                return 1
            apply(GitLab(), sendable, have)
            return 0
        for it in samples(sendable):
            print(f"\n===== {it.title}\nlabels: {', '.join(it.labels)}"
                  f"{'  [created then CLOSED]' if it.closed else ''}\n{it.body[:900]}")
        return 0
    except GitLabError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
