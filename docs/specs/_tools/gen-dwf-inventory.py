#!/usr/bin/env python3
"""Generate the inventory tables of two specs from the use-case templates (read-only).

    .venv/bin/python docs/specs/_tools/gen-dwf-inventory.py \
        --ams tmp/ams/AMS-Top20-usecase-v02-template.xlsx \
        --hr  tmp/hr/HR-Workflow-AI-v02-template.xlsx

The xlsx sheets ``Digital worker`` + ``Worker-Workflow-Skill`` stay the SOURCE OF TRUTH
for the Worker -> Workflow -> Skill breakdown. This script never edits them; it renders
compact HTML tables and splices them between ``<!-- BEGIN:gen:<name> -->`` /
``<!-- END:gen:<name> -->`` markers in:

* docs/specs/digital-worker-factory.html  (inventory, workflows, external)
* docs/specs/mcp-enabler.html             (servers, tools, server-skills)

Re-running is idempotent (same xlsx -> byte-identical HTML). Catalog + bindings live in
``dwf_catalog.py``: SYSTEM_MAP is the one place a free-text "Hệ thống" cell becomes a
connector key, and ``dwf-tool-bindings.json`` (reviewed data) says which MCP tools each
skill row calls. An unmapped system, a missing binding or a changed skill text fails loud,
so the template cannot drift from the bindings silently.
"""
from __future__ import annotations

import argparse
import collections
import html
import re
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[3]
FACTORY = ROOT / "docs/specs/digital-worker-factory.html"
ENABLER = ROOT / "docs/specs/mcp-enabler.html"

from dwf_catalog import (  # noqa: E402  (catalog + bindings live in one module)
    EXT, EXTERNAL, MCP, PACK_TOOL_USE, PROVIDERS, SERVER_INDEX, SERVERS, SYSTEM_MAP, TOOL_EFFECT,
    W, bind,
    check_approvals, check_coverage,
)

_WS = re.compile(r"\s+")


def _txt(v) -> str:
    return _WS.sub(" ", str(v)).strip() if v is not None else ""


def _e(s: str) -> str:
    return html.escape(s, quote=True)


def read_book(path: Path, team: str) -> tuple[list[dict], list[dict]]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    workers = []
    rows = list(wb["Digital worker"].iter_rows(values_only=True))
    head = [_txt(c) for c in rows[0]]
    for r in rows[1:]:
        if not r[0]:
            continue
        d = dict(zip(head, (_txt(c) for c in r)))
        workers.append({"code": d["Mã"], "name": d["Digital worker"], "tenant": d["Tenant"],
                        "level": d["Mức uỷ quyền đề xuất"], "team": team})
    skills = []
    for r in list(wb["Worker-Workflow-Skill"].iter_rows(values_only=True))[1:]:
        if not r[0]:
            continue
        sysname = _txt(r[7])
        if sysname not in SYSTEM_MAP:
            sys.exit(f"UNMAPPED system {sysname!r} in {path.name} row {r[:4]} — add it to SYSTEM_MAP")
        skills.append({"worker": _txt(r[0]).split(" ", 1)[0], "wf": _txt(r[2]), "wf_name": _txt(r[3]),
                       "tt": _txt(r[4]), "skill": _txt(r[5]), "type": _txt(r[6]), "system": sysname,
                       "rw": _txt(r[8]), "who": _txt(r[9]), "team": team})
    return workers, skills


# ── Skill library: cluster skill rows (usages) into canonical DEFINITIONS ──────────────
#    A definition is implemented ONCE and reused by every workflow (B 2026-10-24).
#    Key rules (deterministic, documented in the factory spec §Skill library):
#      * MCP-bound row -> (family(server), tool, effects) for each bound tool. The four
#        rsa-* servers share one contract, so they collapse to family "rsa".
#      * approval -> one definition per approver kind ("người duyệt theo role").
#      * notify to FPT Chat (no MCP) -> "Gửi FPTChat".
#      * anything else -> (skill_type, normalised verb phrase before ':' / '→').
FAMILY = {"rsa-pharmacy": "rsa", "rsa-vaccine": "rsa", "rsa-ict": "rsa", "rsa-ecom": "rsa",
          "rsa-by-project": "rsa"}
FAMILY_LABEL = {"rsa": "RSA (Thuốc/Vaccine/ICT/Ecom)", "jira-confluence": "Jira/Confluence"}
_STOP = re.compile(r"[:→(].*$")


def uses_mcp(skill: dict) -> bool:
    """Does this row actually CALL an MCP system? Decided by the reviewed binding."""
    return bool(bind(skill))


def definition_keys(skill: dict) -> list[tuple[str, str]]:
    """[(key, label)] — one row may use several definitions (e.g. Jira + Outlook)."""
    keys = []
    for k, tls in bind(skill).items():
        fam = FAMILY.get(k, k)
        for tl in tls:
            eff = TOOL_EFFECT[(k, tl)]
            sysname = FAMILY_LABEL.get(fam) or SERVER_INDEX[k][1].split(" (")[0].split(" /")[0]
            keys.append((f"mcp:{fam}.{tl}", f"{sysname} · {tl} ({'ghi' if eff == W else 'đọc'})"))
    if keys:
        return list(dict.fromkeys(keys))
    t = skill["type"]
    if t == "approval":
        return [("approval:role", "Duyệt bởi người (theo role)")]
    if t == "notify":
        return [("notify:fpt-chat", "Gửi FPTChat (notify)")]
    if t == "form_upload":
        return [("form_upload:file", "Nhận file từ người dùng")]
    phrase = _STOP.sub("", skill["skill"]).strip().lower()
    phrase = " ".join(phrase.split()[:4]) or t
    return [(f"{t}:{phrase}", f"{t} · {phrase}")]


def human(skill: dict) -> bool:
    return skill["type"] == "approval" or skill["who"].startswith(("Người", "HR làm", "HR xác nhận", "AMS"))


def splice(path: Path, name: str, body: str) -> None:
    text = path.read_text(encoding="utf-8")
    pat = re.compile(rf"(<!-- BEGIN:gen:{name} -->)(.*?)(<!-- END:gen:{name} -->)", re.S)
    if not pat.search(text):
        sys.exit(f"marker gen:{name} missing in {path}")
    path.write_text(pat.sub(lambda m: m.group(1) + "\n" + body + "\n" + m.group(3), text), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ams", type=Path, required=True)
    ap.add_argument("--hr", type=Path, required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    w1, s1 = read_book(a.ams, "AMS")
    w2, s2 = read_book(a.hr, "HR")
    workers, skills = w1 + w2, s1 + s2
    check_coverage(skills)
    check_approvals(skills)

    by_worker = collections.defaultdict(list)
    by_wf: dict[tuple, list] = collections.OrderedDict()
    for s in skills:
        by_worker[s["worker"]].append(s)
        by_wf.setdefault((s["worker"], s["wf"], s["wf_name"]), []).append(s)

    def channels(rows, kind):
        out = []
        for s in rows:
            for k, ch in SYSTEM_MAP[s["system"]]:
                if ch == kind:
                    out.append(k)
        return list(dict.fromkeys(out))

    # inventory (factory)
    t = ['<table><tr><th>Mã</th><th>Digital worker</th><th>Tenant (template)</th><th>Uỷ quyền đề xuất</th>'
         '<th>WF</th><th>Skill</th><th>Bước người</th><th>MCP (mcp-enabler)</th><th>Cowork extension</th></tr>']
    tot = collections.Counter()
    for w in workers:
        rows = by_worker[w["code"]]
        wfs = {r["wf"] for r in rows}
        hum = sum(human(r) for r in rows)
        tot.update({w["team"] + "_wf": len(wfs), w["team"] + "_sk": len(rows), w["team"] + "_w": 1})
        t.append(f"<tr><td>{_e(w['code'])}</td><td>{_e(w['name'])}</td><td>{_e(w['tenant'])}</td>"
                 f"<td>{_e(w['level'])}</td><td>{len(wfs)}</td><td>{len(rows)}</td><td>{hum}</td>"
                 f"<td>{_e(', '.join(channels(rows, MCP)) or '—')}</td><td>{_e(', '.join(channels(rows, EXT)) or '—')}</td></tr>")
    t.append(f"<tr><th colspan=\"4\">Tổng — AMS {tot['AMS_w']} worker · HR {tot['HR_w']} worker</th>"
             f"<th>{tot['AMS_wf']}+{tot['HR_wf']}</th><th>{tot['AMS_sk']}+{tot['HR_sk']}</th><th colspan=\"3\"></th></tr></table>")
    inventory = "\n".join(t)

    # workflows appendix (factory)
    t = ['<table class="compact"><tr><th>Worker</th><th>Workflow ID</th><th>Workflow</th><th>Skill</th>'
         '<th>Chuỗi skill type</th><th>MCP</th><th>Ext</th><th>Người</th></tr>']
    for (wk, wf, name), rows in by_wf.items():
        seq = " → ".join(r["type"] for r in rows)
        t.append(f"<tr><td>{_e(wk)}</td><td><code>{_e(wf)}</code></td><td>{_e(name[:90])}</td><td>{len(rows)}</td>"
                 f"<td class=\"muted\">{_e(seq)}</td><td>{_e(', '.join(channels(rows, MCP)) or '—')}</td>"
                 f"<td>{_e(', '.join(channels(rows, EXT)) or '—')}</td><td>{sum(human(r) for r in rows)}</td></tr>")
    t.append("</table>")
    workflows = "\n".join(t)

    # skill-type totals (factory)
    types = collections.Counter(s["type"] for s in skills)
    workflows = ("<p class=\"muted\">Skill type (cả 2 template): " +
                 " · ".join(f"<code>{_e(k)}</code> {v}" for k, v in types.most_common()) + "</p>\n" + workflows)

    # external (factory)
    ext_users = collections.defaultdict(set)
    for s in skills:
        for k, ch in SYSTEM_MAP[s["system"]]:
            if ch == EXT:
                ext_users[k].add(s["wf"])
    ext_users["tcqg-portal"].update({"SR-11.1", "SR-19.1"})
    ext_users["google-form"].add("WF-HR-10")
    t = ['<table><tr><th>Key</th><th>Hệ thống ngoài</th><th>Đọc/Ghi</th><th>Dùng cho</th><th>Workflow (từ xlsx)</th></tr>']
    for k, (name, rw, use) in EXTERNAL.items():
        t.append(f"<tr><td><code>{k}</code></td><td>{_e(name)}</td><td>{_e(rw)}</td><td>{_e(use)}</td>"
                 f"<td>{_e(', '.join(sorted(ext_users.get(k, ()))) or '—')}</td></tr>")
    t.append("</table>")
    external = "\n".join(t)

    # servers + tools + skills (enabler)
    srv_rows = collections.defaultdict(list)
    tool_use = collections.defaultdict(set)
    for s in skills:
        for k, tls in bind(s).items():
            srv_rows[k].append(s)
            for tl in tls:
                tool_use[(k, tl)].add(s["wf"])
    for key, wf in PACK_TOOL_USE.items():
        tool_use[key].add(wf)

    t = ['<table><tr><th>#</th><th>server_key</th><th>Hệ thống</th><th>Owner team</th><th>Tenant</th>'
         '<th>Skill đọc</th><th>Skill ghi</th><th>Tool</th><th>Workflow cần</th><th>Token</th><th>Mock</th></tr>']
    for i, (k, disp, tenant, token, tools) in enumerate(SERVERS, 1):
        rows = srv_rows.get(k, [])
        rd = sum(any(TOOL_EFFECT[(k, tl)] != W for tl in bind(r)[k]) for r in rows)
        wr = sum(any(TOOL_EFFECT[(k, tl)] == W for tl in bind(r)[k]) for r in rows)
        wfs = sorted({w for (kk, _), ws in tool_use.items() if kk == k for w in ws})
        mock = ("có (tools/mcp_mock)" if k in ("inside", "ssc") else "port từ AI Context Engine (mock = fixture từ catalog.json của server port)" if k == "jira-confluence" else "alias" if k == "rsa-by-project" else "mới (generic)")
        t.append(f"<tr><td>{i}</td><td><code>{k}</code></td><td>{_e(disp)}</td><td>{_e(PROVIDERS.get(k, "B (pilot)"))}</td><td>{_e(tenant)}</td>"
                 f"<td>{rd}</td><td>{wr}</td><td>{len(tools)}</td><td class=\"muted\">{_e(', '.join(wfs) or '—')}</td>"
                 f"<td>{_e(token)}</td><td>{mock}</td></tr>")
    t.append("</table>")
    servers = "\n".join(t)

    t = []
    for k, disp, tenant, token, tools in SERVERS:
        t.append(f"<h4><code>{k}</code> — {_e(disp)}</h4>")
        t.append('<table class="compact"><tr><th>Tool</th><th>effects</th><th>Level</th><th>Input</th><th>Output</th><th>Workflow</th></tr>')
        for name, eff, lvl, ins, outs in tools:
            wfs = ", ".join(sorted(tool_use.get((k, name), ()))) or "—"
            t.append(f"<tr><td><code>{name}</code></td><td>{eff}</td><td>{_e(lvl)}</td><td>{_e(ins)}</td>"
                     f"<td>{_e(outs)}</td><td class=\"muted\">{_e(wfs)}</td></tr>")
        t.append("</table>")
    tools_html = "\n".join(t)

    t = ['<table class="compact"><tr><th>server_key</th><th>Workflow</th><th>TT</th><th>R/W</th><th>Skill type</th><th>Skill</th><th>→ tool</th></tr>']
    for k, *_ in SERVERS:
        for s in srv_rows.get(k, []):
            t.append(f"<tr><td><code>{k}</code></td><td>{_e(s['wf'])}</td><td>{_e(s['tt'])}</td><td>{_e(s['rw'])}</td>"
                     f"<td>{_e(s['type'])}</td><td>{_e(s['skill'][:110])}</td><td><code>{_e(', '.join(bind(s)[k]))}</code></td></tr>")
    t.append("</table>")
    server_skills = "\n".join(t)


    # skill library (factory)
    defs: dict[str, dict] = collections.OrderedDict()
    for s_ in skills:
        for key, label in definition_keys(s_):
            d = defs.setdefault(key, {"label": label, "usages": 0, "wfs": set(), "workers": set(), "teams": set()})
            d["usages"] += 1
            d["wfs"].add(s_["wf"])
            d["workers"].add(s_["worker"])
            d["teams"].add(s_["team"])
    n_use = sum(d["usages"] for d in defs.values())
    mcp_defs = {k: d for k, d in defs.items() if k.startswith("mcp:")}
    by_sys = collections.defaultdict(lambda: [0, 0])
    for k, d in mcp_defs.items():
        fam = k[4:].split(".", 1)[0]
        by_sys[fam][0] += 1
        by_sys[fam][1] += d["usages"]
    t = [f"<p><b>{len(skills)} dòng skill</b> (usage) → <b>{n_use} lượt dùng định nghĩa</b> (1 dòng có thể dùng 2 hệ thống) → "
         f"<b>{len(defs)} định nghĩa canonical</b>, trong đó <b>{len(mcp_defs)}</b> gọi MCP. "
         f"Tỉ lệ tái dùng = {n_use / max(len(defs), 1):.1f} lượt/định nghĩa (MCP: "
         f"{sum(d['usages'] for d in mcp_defs.values()) / max(len(mcp_defs), 1):.1f}).</p>"]
    t.append('<h4>Theo hệ thống (định nghĩa MCP)</h4><table><tr><th>Họ server</th><th>Định nghĩa</th><th>Lượt dùng</th><th>Tỉ lệ</th></tr>')
    for fam, (nd, nu) in sorted(by_sys.items(), key=lambda x: -x[1][1]):
        t.append(f"<tr><td><code>{_e(fam)}</code></td><td>{nd}</td><td>{nu}</td><td>{nu / nd:.1f}</td></tr>")
    t.append("</table>")
    t.append('<h4>Top 25 định nghĩa dùng nhiều nhất — xây trước (Stage 0)</h4><table class="compact"><tr><th>#</th><th>Key</th><th>Định nghĩa</th><th>Lượt</th><th>Workflow</th><th>Worker</th></tr>')
    ranked = sorted(defs.items(), key=lambda x: (-x[1]["usages"], x[0]))
    for i, (k, d) in enumerate(ranked[:25], 1):
        t.append(f"<tr><td>{i}</td><td><code>{_e(k)}</code></td><td>{_e(d['label'])}</td><td>{d['usages']}</td>"
                 f"<td>{len(d['wfs'])}</td><td>{_e(', '.join(sorted(d['workers'])))}</td></tr>")
    t.append("</table>")
    library = "\n".join(t)
    t = ['<table class="compact"><tr><th>Key</th><th>Định nghĩa</th><th>Lượt</th><th>Workflow dùng</th></tr>']
    for k, d in ranked:
        t.append(f"<tr><td><code>{_e(k)}</code></td><td>{_e(d['label'])}</td><td>{d['usages']}</td>"
                 f"<td class=\"muted\">{_e(', '.join(sorted(d['wfs'])))}</td></tr>")
    t.append("</table>")
    library_full = "\n".join(t)

    stats = {"workers": len(workers), "workflows": len(by_wf), "skills": len(skills),
             "mcp_servers": len(SERVERS), "mcp_tools": sum(len(s[4]) for s in SERVERS),
             "external": len(EXTERNAL), "definitions": len(defs), "mcp_definitions": len(mcp_defs), "definition_usages": n_use, **dict(tot)}
    print(stats)
    if a.dry_run:
        return 0
    splice(FACTORY, "inventory", inventory)
    splice(FACTORY, "workflows", workflows)
    splice(FACTORY, "external", external)
    splice(FACTORY, "library", library)
    splice(FACTORY, "library-full", library_full)
    splice(ENABLER, "servers", servers)
    splice(ENABLER, "tools", tools_html)
    splice(ENABLER, "server-skills", server_skills)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
