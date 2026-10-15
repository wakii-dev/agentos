#!/usr/bin/env python3
"""Codemod đổi tên v2 → v3 theo ``contracts/naming-map.json`` (SoT duy nhất).

Dùng chung cho MỌI sub-agent chặng 0b (T-33 và các chặng codemod khác). Script
KHÔNG chứa luật tên nào của riêng nó: mọi token/thứ tự/ngoại lệ đọc từ bản đồ.

    python scripts/codemod/apply_naming_map.py \
        --paths 'services/runtime/**' \
        --map contracts/naming-map.json --dry-run

Cơ chế — MỘT LƯỢT QUÉT, ưu tiên theo ``apply_order``
----------------------------------------------------
Mọi nhóm được nối thành MỘT regex alternation theo thứ tự ``apply_order``:

    keep | brand_tokens | env_prefix | metric_prefix | identifiers(theo thứ tự mảng)
         | otel_attributes | api_paths | permissions | jwt_claims

``re`` chọn match **trái nhất**, và tại cùng một vị trí chọn **alternative đầu
tiên** khớp. Hai hệ quả (cả hai đều là thứ ta muốn):

* Cùng vị trí ⇒ nhóm sớm thắng: ``AgentOps`` dính ``brand_tokens`` trước rule
  ``Agent`` ⇒ ``AgentOS``, KHÔNG thành ``WorkerOps`` (đúng ý ``apply_order`` §3).
  ``keep`` đứng đầu nên luôn thắng (DÀI NHẤT tại vị trí đó, đúng match-mode của
  chính token đó, phân biệt hoa/thường) — ``user_agent``/``agent_card`` an toàn.
* Bắt đầu sớm hơn ⇒ thắng: ``/admin/archetypes`` khớp ``api_paths`` từ ký tự
  ``/`` (vị trí 0) nên ra ``/admin/skill-types`` (kebab, đúng URL), chứ không bị
  rule ``archetypes`` ở vị trí 7 kéo thành ``/admin/skill_types``. Đây là cách
  xung đột "identifiers (§4) chạy trước api_paths (§5)" được giải mà không phải
  sửa bản đồ.

Một lượt quét cũng có nghĩa **đầu ra không bị quét lại** ⇒ không có thay-dây-chuyền.
``exclude_paths`` (cộng ``--exclude``) loại file trước khi quét.
``python_modules`` + ``file_renames`` là ``git mv`` (cần ``--git-mv``).

Nhóm KHÔNG BAO GIỜ áp tự động (chỉ in ra khi ``--show-data-groups``):
``tables`` · ``columns`` · ``columns_dropped`` · ``columns_add_in_t33`` ·
``enum_values``. Đó là hợp đồng DDL/ETL của T-33/T-41, không phải phép thay chữ
trong mã nguồn — thay mù ``enum_values`` sẽ đổi ``workflows.status`` "active" →
"published" ở mọi nơi. Tên bảng/cột trong câu SQL của mã nguồn đã được
``identifiers`` phủ (``agents`` → ``workers``, ``agent_id`` → ``worker_id``).

Giải xung đột node ↔ hàng sổ: rule có ``paths`` chỉ áp trong ngữ cảnh node.
File nằm trong ``paths`` nhưng thực chất là hàng sổ (vd
``services/runtime/specs/worker_invocation_writes.py`` ghi FK → ``workers``)
dùng ``--exclude-node-scope <glob>`` để bỏ qua các rule node và rơi về rule
hàng sổ. Mọi lần dùng cờ này PHẢI ghi lý do + bằng chứng vào handoff.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

# Nhóm dữ liệu (DDL/ETL) — không bao giờ áp như phép thay chữ.
DATA_ONLY_GROUPS = (
    "tables", "columns", "columns_dropped", "columns_add_in_t33", "enum_values",
)
# Nhóm là phép thay chữ, theo thứ tự mặc định của apply_order.
TEXT_GROUPS = (
    "brand_tokens", "env_prefix", "metric_prefix", "identifiers",
    "otel_attributes", "api_paths", "permissions", "jwt_claims",
)
RENAME_GROUPS = ("python_modules", "file_renames")

PY_EXT = {".py", ".pyi"}
TS_EXT = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}
SKIP_EXT = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".ttf", ".otf",
    ".woff", ".woff2", ".zip", ".gz", ".xlsx", ".xls", ".so", ".dylib", ".pyc",
}
# Mặc định cho nhóm dict không khai match mode.
DICT_GROUP_MODE = {
    "brand_tokens": "literal", "env_prefix": "literal", "metric_prefix": "literal",
    "otel_attributes": "literal", "api_paths": "literal", "permissions": "literal",
    # snake, KHÔNG literal: literal 'agent_id' sẽ cắn vào 'agent_identity'.
    "jwt_claims": "snake",
}


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    """``a/**`` khớp mọi thứ dưới ``a/``; ``*`` không vượt qua ``/``."""
    out, i, n = [], 0, len(pattern)
    while i < n:
        ch = pattern[i]
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif ch == "*":
            out.append("[^/]*")
            i += 1
        elif ch == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(ch))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def path_matches(rel: str, patterns: list[re.Pattern[str]]) -> bool:
    return any(p.match(rel) for p in patterns)


def token_regex(token: str, mode: str) -> str:
    """Biểu thức cho một token theo ``match_modes`` của bản đồ."""
    esc = re.escape(token)
    if mode == "snake":
        # Biên = không phải [A-Za-z0-9]. '_' '-' '.' '/' nháy và đầu/cuối chuỗi
        # đều là biên hợp lệ ⇒ 'validate_agent_spec' khớp 'agent_spec',
        # 'agentic'/'agentops' KHÔNG khớp 'agent'.
        return f"(?<![A-Za-z0-9]){esc}(?![A-Za-z0-9])"
    # camel + literal: thay literal, không lookaround (keep lo phần chừa).
    return esc


@dataclass
class Rule:
    group: str
    old: str
    new: str
    mode: str
    scope: str = "all"
    paths: list[re.Pattern[str]] = field(default_factory=list)

    @property
    def node_scoped(self) -> bool:
        return bool(self.paths)

    def applies_to(self, rel: str, ext: str, skip_node: bool) -> bool:
        if self.scope == "py" and ext not in PY_EXT:
            return False
        if self.scope == "ts" and ext not in TS_EXT:
            return False
        if self.node_scoped:
            return not skip_node and path_matches(rel, self.paths)
        return True


def dict_rules(group: str, data: dict[str, str]) -> list[Rule]:
    """Nhóm dict: khớp DÀI NHẤT trước (prefix dài thắng — api_path_rules)."""
    mode = DICT_GROUP_MODE[group]
    items = sorted(data.items(), key=lambda kv: len(kv[0]), reverse=True)
    return [Rule(group, k, v, mode) for k, v in items]


def build_rules(nmap: dict, groups: list[str]) -> list[Rule]:
    rules: list[Rule] = []
    for group in groups:
        if group == "identifiers":
            for raw in nmap["identifiers"]:
                rules.append(Rule(
                    group="identifiers", old=raw["old"], new=raw["new"],
                    mode=raw.get("match", "snake"), scope=raw.get("scope", "all"),
                    paths=[glob_to_regex(p) for p in raw.get("paths", [])],
                ))
        elif group in DICT_GROUP_MODE:
            rules.extend(dict_rules(group, nmap.get(group, {})))
        else:
            raise SystemExit(f"[codemod] nhóm không áp được như phép thay chữ: {group}")
    return rules


def build_keep(nmap: dict) -> list[tuple[str, str]]:
    """keep + carve-out env/metric, sắp DÀI NHẤT trước (so khớp longest-match)."""
    keeps = [(k["token"], k.get("match", "snake")) for k in nmap.get("keep", [])]
    for tok in nmap.get("env_carve_out", []) + nmap.get("metric_carve_out", []):
        if not any(tok == t for t, _ in keeps):
            keeps.append((tok, "literal"))
    return sorted(keeps, key=lambda tm: len(tm[0]), reverse=True)


def compile_scanner(rules: list[Rule], keeps: list[tuple[str, str]]) -> re.Pattern[str]:
    """Một regex alternation: keep TRƯỚC, rồi rule theo đúng thứ tự.

    ``re`` chọn match trái nhất, và tại một vị trí chọn alternative ĐẦU TIÊN
    khớp ⇒ đúng ngữ nghĩa "quét trái→phải, keep thắng, rule sớm thắng".
    """
    parts = ["(?P<k%d>%s)" % (i, token_regex(t, m)) for i, (t, m) in enumerate(keeps)]
    parts += ["(?P<r%d>%s)" % (i, token_regex(r.old, r.mode)) for i, r in enumerate(rules)]
    return re.compile("|".join(parts))


def apply_text(text: str, rules: list[Rule], scanner: re.Pattern[str],
               hits: Counter) -> str:
    def sub(m: re.Match[str]) -> str:
        name = m.lastgroup
        if name is None or name.startswith("k"):
            return m.group(0)  # keep → giữ nguyên
        rule = rules[int(name[1:])]
        hits[f"{rule.group}:{rule.old}->{rule.new}"] += 1
        return rule.new

    return scanner.sub(sub, text)


def iter_files(paths: list[str], root: Path) -> list[Path]:
    seen: list[Path] = []
    for pattern in paths:
        p = root / pattern
        if p.is_dir():
            matches = sorted(q for q in p.rglob("*") if q.is_file())
        else:
            matches = sorted(
                Path(q) for q in __import__("glob").glob(str(p), recursive=True)
            )
            matches = [q for q in matches if q.is_file()]
        seen.extend(matches)
    uniq, out = set(), []
    for f in seen:
        if f not in uniq:
            uniq.add(f)
            out.append(f)
    return out


def read_text(path: Path) -> str | None:
    if path.suffix.lower() in SKIP_EXT:
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def git_mv(root: Path, pairs: list[tuple[str, str]], dry_run: bool) -> list[str]:
    """``git mv`` theo thứ tự thư mục-trước-file.

    Sau khi ``services/runtime/agents`` đã thành ``.../workers``, cặp con
    ``services/runtime/agents/agent_seed.py`` không còn tồn tại ⇒ phải ánh xạ
    lại tiền tố qua các rename thư mục đã áp, nếu không file con bị bỏ sót.
    """
    done: list[str] = []
    dir_moves: list[tuple[str, str]] = []
    for old, new in pairs:
        eff = old
        for d_old, d_new in dir_moves:
            if eff == d_old or eff.startswith(d_old + "/"):
                eff = d_new + eff[len(d_old):]
        src, dst = root / eff, root / new
        probe = src if src.exists() else root / old  # dry-run: thư mục chưa di chuyển
        if not probe.exists() or (dst.exists() and probe != dst):
            continue
        if probe.is_dir():
            dir_moves.append((old, new))
        done.append(f"{eff} -> {new}")
        if dry_run:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run(["git", "mv", eff, new], cwd=root, check=True,
                           capture_output=True, text=True)
        except subprocess.CalledProcessError as exc:  # git không theo dõi file
            raise SystemExit(f"[codemod] git mv thất bại {eff}: {exc.stderr}") from exc
    return done


def rename_pairs(nmap: dict, scope: list[re.Pattern[str]],
                 groups: list[str]) -> list[tuple[str, str]]:
    """Cặp rename trong phạm vi, THƯ MỤC TRƯỚC file (mv dir xong mới mv file con)."""
    pairs = []
    for group in groups:
        for old, new in nmap.get(group, {}).items():
            if scope and not path_matches(old, scope):
                continue
            pairs.append((old, new))
    return sorted(pairs, key=lambda p: (p[0].count("/"), len(p[0])))


SELFTEST: list[tuple] = [
    # (rel_path, input, expected[, bỏ-rule-node-scope])
    ("services/runtime/x.py", "AGENTOPS_AGENT_REUSE_ENABLED", "AGENTOS_WORKER_REUSE_ENABLED"),
    ("services/runtime/x.py", "AGENTOPS_TEST_PG_URL", "AGENTOPS_TEST_PG_URL"),
    ("services/runtime/x.py", "AGENTOPS_VAULT_KEY", "AGENTOPS_VAULT_KEY"),
    ("services/runtime/x.py", "agentops_llm_decision_total", "agentops_llm_decision_total"),
    ("services/runtime/x.py", "agentops_agent_runs_total", "agentos_worker_runs_total"),
    ("services/runtime/x.py", "AgentOps audit", "AgentOS audit"),
    ("services/runtime/x.py", "user_agent", "user_agent"),
    ("services/runtime/x.py", "USER_AGENT", "USER_AGENT"),
    ("services/ui-v2/src/a.ts", "navigator.userAgent", "navigator.userAgent"),
    ("services/runtime/x.py", "agent_card", "agent_card"),
    ("services/runtime/ai/x.py", "agent_cards", "skill_cards"),
    ("services/runtime/x.py", "agentic_enrich", "agentic_enrich"),
    ("services/runtime/x.py", "AgentKind removed", "AgentKind removed"),
    ("services/runtime/x.py", "agentgateway", "agentgateway"),
    ("services/runtime/x.py", "from services.runtime.agents.registry import AgentSpec",
     "from services.runtime.workers.registry import Worker"),
    ("services/runtime/x.py", "from services.runtime.agent_types import ARCHETYPES",
     "from services.runtime.skill_types import SKILL_TYPES"),
    ("services/runtime/x.py", "spec.archetype", "spec.skill_type"),
    ("services/runtime/x.py", "AgentFamily", "SkillFamily"),
    ("services/runtime/ai/x.py", "validate_agent_spec", "validate_skill_spec"),
    ("services/runtime/specs/x.py", "spec['agent_id']", "spec['skill_id']"),
    ("services/runtime/workers/x.py", "spec.agent_id", "spec.worker_id"),
    ("services/runtime/x.py", "SELECT 1 FROM agents WHERE agent_id=?",
     "SELECT 1 FROM workers WHERE worker_id=?"),
    ("services/runtime/x.py", "INSERT INTO agent_invocations", "INSERT INTO worker_invocations"),
    ("services/runtime/x.py", '_set(span, "agent.risk_level", v)',
     '_set(span, "worker.risk_level", v)'),
    ("services/runtime/ai/chat_agent.py", "from .chat_agent_guard import x",
     "from .chat_worker_guard import x"),
    ("services/runtime/x.py", 'logging.getLogger("agentops.specs")',
     'logging.getLogger("agentos.specs")'),
    ("services/api/auth.py", '"agent_type.propose"', '"skill_type.propose"'),
    ("services/runtime/x.py", "agent_type_proposals", "skill_type_proposals"),
    ("services/runtime/x.py", "known_agent_types", "known_skill_types"),
    ("services/ui-v2/src/a.ts", "AgentSpecForm", "SkillSpecForm"),
    ("services/ui-v2/src/a.ts", "bindSessionAgent", "bindSessionWorker"),
    ("services/ui-v2/src/a.ts", "agentId", "skillId"),
    # api_paths khớp từ ký tự '/' (vị trí sớm hơn) ⇒ thắng rule identifiers ⇒
    # URL ra kebab-case, không phải snake. Ghim lại để không hồi quy.
    ("services/api/routes_x.py", '@router.get("/admin/archetypes")',
     '@router.get("/admin/skill-types")'),
    ("services/api/routes_x.py", '"/archetypes/{type_id}/config-schema"',
     '"/skill-types/{type_id}/config-schema"'),
    ("services/api/routes_x.py", '"/agent-type-proposals"', '"/skill-type-proposals"'),
    ("services/api/routes_x.py", '"/org-chart"', '"/workforce/org-chart"'),
    ("services/runtime/x.py", "GET /agents surfaces", "GET /workers surfaces"),
    ("services/runtime/x.py", "/v1/teams", "/teams"),
    ("services/runtime/x.py", "/v1/tools", "/tools"),
    ("services/runtime/x.py", "/runs/{run_id}/agent-work", "/runs/{run_id}/skill-work"),
    # Host v2 giữ nguyên (keep literal) dù brand_tokens có 'agentops'.
    ("services/runtime/x.py", "https://agentops.test/api", "https://agentops.test/api"),
    # --exclude-node-scope: file hàng sổ nằm trong node_scope_paths.
    ("services/runtime/specs/worker_invocation_writes.py", "agent_id", "worker_id", True),
]


def run_selftest(nmap: dict) -> int:
    rules = build_rules(nmap, list(TEXT_GROUPS))
    keeps = build_keep(nmap)
    bad = 0
    for case in SELFTEST:
        rel, src, want = case[0], case[1], case[2]
        no_node = bool(case[3]) if len(case) > 3 else False
        ext = Path(rel).suffix
        active = [r for r in rules if r.applies_to(rel, ext, no_node)]
        got = apply_text(src, active, compile_scanner(active, keeps), Counter())
        if got != want:
            bad += 1
            print(f"[codemod] FAIL {rel}\n  in={src!r}\n  got={got!r}\n  want={want!r}")
    total = len(SELFTEST)
    if bad:
        print(f"[codemod] SELFTEST FAILED — {total - bad}/{total} ca đạt")
        return 1
    print(f"[codemod] SELFTEST OK — {total}/{total} ca đạt")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--map", default="contracts/naming-map.json")
    ap.add_argument("--paths", action="append", default=[],
                    help="glob/thư mục tương đối repo root; lặp được")
    ap.add_argument("--exclude", action="append", default=[],
                    help="glob loại trừ thêm (cộng với exclude_paths của bản đồ)")
    ap.add_argument("--exclude-node-scope", action="append", default=[],
                    help="glob: bỏ qua rule node-scope cho file này (xung đột node↔hàng sổ)")
    ap.add_argument("--groups", default=",".join(TEXT_GROUPS),
                    help="nhóm phép-thay-chữ cần áp (mặc định: tất cả, đúng apply_order)")
    ap.add_argument("--root", default=".", help="repo root")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--git-mv", action="store_true",
                    help="chạy python_modules + file_renames (git mv) trong phạm vi --paths")
    ap.add_argument("--stats", action="store_true", help="in số hit theo rule")
    ap.add_argument("--report", help="ghi báo cáo JSON")
    ap.add_argument("--show-data-groups", action="store_true",
                    help="in tables/columns/enum_values (hợp đồng DDL/ETL, KHÔNG áp)")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    nmap = json.loads((root / args.map).read_text(encoding="utf-8"))

    if args.selftest:
        return run_selftest(nmap)

    if args.show_data_groups:
        for group in DATA_ONLY_GROUPS:
            print(f"\n== {group} (hợp đồng DDL/ETL — T-33/T-41, KHÔNG codemod) ==")
            print(json.dumps(nmap.get(group), ensure_ascii=False, indent=2))
        if not args.paths:
            return 0

    if not args.paths:
        ap.error("cần --paths (hoặc --selftest / --show-data-groups)")

    groups = [g.strip() for g in args.groups.split(",") if g.strip()]
    for g in groups:
        if g in DATA_ONLY_GROUPS:
            ap.error(f"'{g}' là hợp đồng DDL/ETL, không áp như phép thay chữ "
                     f"(dùng --show-data-groups)")

    excludes = [glob_to_regex(e["glob"]) for e in nmap.get("exclude_paths", [])]
    excludes += [glob_to_regex(e) for e in args.exclude]
    skip_node = [glob_to_regex(e) for e in args.exclude_node_scope]
    rules = build_rules(nmap, groups)
    keeps = build_keep(nmap)

    renamed: list[str] = []
    if args.git_mv:
        scope = [glob_to_regex(p) for p in args.paths]
        pairs = [(o, n) for o, n in rename_pairs(nmap, scope, list(RENAME_GROUPS))
                 if not path_matches(o, excludes)]
        renamed = git_mv(root, pairs, args.dry_run)
        for line in renamed:
            print(f"[codemod] {'DRY ' if args.dry_run else ''}git mv {line}")

    hits: Counter = Counter()
    changed: list[str] = []
    scanned = 0
    cache: dict[tuple[bool, str], tuple[list[Rule], re.Pattern[str]]] = {}
    for path in iter_files(args.paths, root):
        rel = os.path.relpath(path, root)
        if path_matches(rel, excludes):
            continue
        text = read_text(path)
        if text is None:
            continue
        scanned += 1
        ext = path.suffix.lower()
        no_node = path_matches(rel, skip_node)
        # cache theo (bỏ-node?, ext) KHÔNG đủ khi rule có paths ⇒ thêm rel vào key
        # chỉ cho file thuộc một paths nào đó.
        key_rel = rel if any(r.node_scoped for r in rules) else ""
        key = (no_node, f"{ext}|{key_rel}")
        if key not in cache:
            active = [r for r in rules if r.applies_to(rel, ext, no_node)]
            cache[key] = (active, compile_scanner(active, keeps))
        active, scanner = cache[key]
        before = hits.copy()
        new_text = apply_text(text, active, scanner, hits)
        if new_text != text:
            changed.append(rel)
            if not args.dry_run:
                path.write_text(new_text, encoding="utf-8")
        elif hits != before:  # pragma: no cover - không thể: hit ⇒ text đổi
            raise SystemExit(f"[codemod] bất thường: có hit nhưng text không đổi: {rel}")

    verb = "sẽ đổi" if args.dry_run else "đã đổi"
    print(f"[codemod] quét {scanned} file · {verb} {len(changed)} file · "
          f"{sum(hits.values())} phép thay · {len(renamed)} rename")
    if args.stats:
        for name, n in hits.most_common():
            print(f"  {n:6d}  {name}")
    if args.report:
        Path(args.report).write_text(json.dumps({
            "dry_run": args.dry_run, "paths": args.paths, "groups": groups,
            "exclude": args.exclude, "exclude_node_scope": args.exclude_node_scope,
            "scanned": scanned, "changed": changed, "renamed": renamed,
            "replacements": sum(hits.values()), "hits": dict(hits.most_common()),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[codemod] báo cáo → {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
