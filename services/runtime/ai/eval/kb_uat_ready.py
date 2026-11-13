"""Verdicts for the "ready for HR UAT" gate (spec kb-faq-admin-restore R-12 / T-15).

``scripts/kb-uat-ready.sh`` gathers facts from the target (kubectl, git, a release
evidence dir, the two databases) and asks this module for one verdict per check.
Every check ends in exactly one of three words, and only one of them is a pass:

* ``PASS``          — the condition was measured and holds;
* ``FAIL``          — it was measured and does not hold;
* ``NOT_CHECKABLE`` — it could not be measured (no commit on the image, no evidence,
  no DSN, DB unreachable). Never a pass: "not measured" is how a gate quietly stops
  gating (same rule as ``kb_release_check.NOT_CHECKABLE``).

Exit codes, per sub-command and for the script as a whole: ``0`` PASS · ``1`` FAIL ·
``3`` NOT_CHECKABLE · ``2`` bad arguments.

Read-only toward the target by construction: the image check only runs local
``git``; the release check only reads ``summary.json`` an operator produced
earlier; the status check opens both databases ``read_only`` and reuses the ETL's
own reconcile (:func:`services.runtime.etl_v2.reconcile.status_distribution`) —
nothing here re-implements a comparison. DSNs come from the ETL's config home
(``AGENTOS_DB_URL`` = v3, ``AGENTOS_ETL_SOURCE_DB_URL`` = v2), which the operator
exports; this module never reads credential files and never prints a DSN.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

PASS, FAIL, NOT_CHECKABLE = "PASS", "FAIL", "NOT_CHECKABLE"
EXIT = {PASS: 0, FAIL: 1, NOT_CHECKABLE: 3}
#: Worst-first: one FAIL makes the gate FAIL; otherwise one gap makes it NOT_CHECKABLE.
_RANK = {PASS: 0, NOT_CHECKABLE: 1, FAIL: 2}

#: The release-check step this gate insists on (``kb_release_check_faq.STEP_NAME``).
FAQ_STEP = "faq-golden"
#: OCI label a build may stamp with its commit.
REVISION_LABEL = "org.opencontainers.image.revision"
_HEX = re.compile(r"(?<![0-9a-f])[0-9a-f]{7,40}(?![0-9a-f])")


@dataclass(frozen=True)
class Verdict:
    check: str
    status: str
    detail: str

    def line(self) -> str:
        return f"{self.status:<13} {self.check:<22} {self.detail}"


def worst(statuses: Iterable[str]) -> str:
    """The gate's status over several sub-results (empty ⇒ NOT_CHECKABLE)."""
    seen = list(statuses)
    return max(seen, key=_RANK.__getitem__) if seen else NOT_CHECKABLE


# ── 1. image ≥ merge commit ─────────────────────────────────────────────────

def commit_tokens(image_ref: str, revision: str = "") -> list[str]:
    """Commit candidates an image carries: the revision label, then hex runs in the tag.

    Only the TAG is searched (never the registry/repo path or an ``@sha256`` digest,
    which is a content hash, not a commit).
    """
    tokens = [revision.strip().lower()] if _HEX.fullmatch(revision.strip().lower()) else []
    name = image_ref.split("@", 1)[0]
    last = name.rsplit("/", 1)[-1]
    tag = last.split(":", 1)[1] if ":" in last else ""
    tokens += [t for t in _HEX.findall(tag.lower()) if t not in tokens]
    return tokens


GitRunner = Callable[[Sequence[str]], int]


def _git(repo: str) -> GitRunner:
    def run(args: Sequence[str]) -> int:
        return subprocess.run(["git", "-C", repo, *args], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, check=False).returncode
    return run


def image_verdict(service: str, image_ref: str, revision: str, commit: str,
                  git: GitRunner, *, rollout_ok: bool = True) -> Verdict:
    """Does the image running ``service`` contain ``commit`` (ancestor-or-equal)?"""
    name = f"image:{service}"
    if not image_ref:
        return Verdict(name, NOT_CHECKABLE, "no deployment/image found on the target")
    if not rollout_ok:
        return Verdict(name, FAIL, f"{image_ref}: rollout incomplete (ready/updated "
                                   f"replicas != desired) — pods may run an older image")
    tokens = commit_tokens(image_ref, revision)
    if not tokens:
        return Verdict(name, NOT_CHECKABLE,
                       f"{image_ref}: tag carries no commit and no {REVISION_LABEL} label "
                       f"— cannot prove which commit it was built from")
    unknown = []
    for token in tokens:
        if git(["rev-parse", "--verify", "--quiet", f"{token}^{{commit}}"]) != 0:
            unknown.append(token)
            continue
        code = git(["merge-base", "--is-ancestor", commit, token])
        if code == 0:
            return Verdict(name, PASS, f"{image_ref} built from {token[:12]} ⊇ {commit[:12]}")
        if code == 1:
            return Verdict(name, FAIL, f"{image_ref} built from {token[:12]}, which does "
                                       f"NOT contain {commit[:12]} — redeploy")
        unknown.append(token)
    return Verdict(name, NOT_CHECKABLE,
                   f"{image_ref}: commit candidate(s) {', '.join(t[:12] for t in unknown)} "
                   f"unknown to the local git (git fetch origin, then re-run)")


def parse_image_lines(text: str) -> list[tuple[str, str, str, bool]]:
    """``service<TAB>image<TAB>revision<TAB>rollout(1|0)`` lines from the script."""
    rows = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        parts = (raw.split("\t") + ["", "", "", "1"])[:4]
        rows.append((parts[0].strip(), parts[1].strip(), parts[2].strip(),
                     parts[3].strip() != "0"))
    return rows


# ── 3. kb_release_check READY incl. faq-golden ──────────────────────────────

def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def release_verdict(summary_path: Path, expect_host: str,
                    faq_golden_run: str | None = None) -> Verdict:
    """Read a ``kb_release_check`` ``summary.json`` (measure mode) and grade it."""
    name = "release-check"
    if not summary_path.is_file():
        return Verdict(name, NOT_CHECKABLE,
                       f"no {summary_path} — run kb_release_check --base-url <target>/api "
                       f"--faq-golden-run DIR --out <evidence> first")
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return Verdict(name, NOT_CHECKABLE, f"cannot read {summary_path}: {type(exc).__name__}")
    if not isinstance(summary, dict):
        return Verdict(name, NOT_CHECKABLE, f"{summary_path} is not a summary object")
    host = _host(str(summary.get("base_url") or ""))
    if expect_host and host != expect_host.lower():
        return Verdict(name, FAIL, f"evidence was measured against {host or '?'}, "
                                   f"not the target {expect_host}")
    steps = {s.get("name"): s for s in summary.get("steps") or [] if isinstance(s, dict)}
    faq = steps.get(FAQ_STEP)
    if faq is None or faq.get("status") != PASS:
        status = "absent" if faq is None else faq.get("status")
        return Verdict(name, FAIL, f"step {FAQ_STEP} is {status} (must be PASS, a skip "
                                   f"does not count): {str((faq or {}).get('reason', ''))[:200]}")
    if faq_golden_run:
        ran = str((faq.get("details") or {}).get("run") or "")
        if not ran or Path(ran).resolve() != Path(faq_golden_run).resolve():
            return Verdict(name, FAIL, f"{FAQ_STEP} graded {ran or '?'}, not "
                                       f"--faq-golden-run {faq_golden_run}")
    if summary.get("verdict") != "READY" or summary.get("failed_steps"):
        return Verdict(name, FAIL, f"verdict {summary.get('verdict')} — failed steps "
                                   f"{summary.get('failed_steps')}")
    return Verdict(name, PASS, f"READY on {host}; {FAQ_STEP} {faq.get('reason', '')}")


# ── 2. kb_document status distribution = v2 ─────────────────────────────────

ENTITY = "kb_document"


def distribution_verdict(src_conn, dst_conn) -> Verdict:
    """Reuse the ETL reconcile's per-status comparison over the migrated rows."""
    from services.runtime.etl_v2.plan import spec_by_entity
    from services.runtime.etl_v2.reconcile import status_distribution
    from services.runtime.etl_v2.value_map_check import reconciled_columns

    name = "status-distribution"
    spec = spec_by_entity(ENTITY)
    if not reconciled_columns(spec):
        return Verdict(name, NOT_CHECKABLE, f"{ENTITY} has no registered vocabulary column "
                                            f"(value_map_check.VOCABULARIES)")
    migrated = dst_conn.execute("SELECT count(*) FROM etl_id_map WHERE entity = %s",
                                (ENTITY,)).fetchone()[0]
    if not migrated:
        return Verdict(name, FAIL, f"0 migrated {ENTITY} rows in etl_id_map — the v2 KB "
                                   f"was never moved to this target (an empty KB is not "
                                   f"'equal to v2')")
    problems = status_distribution(src_conn, dst_conn, spec)
    if problems:
        return Verdict(name, FAIL, " | ".join(problems))
    return Verdict(name, PASS, f"{migrated} migrated {ENTITY} rows; status distribution "
                               f"equals v2")


def _distribution_from_env() -> Verdict:
    import psycopg

    from services.runtime.etl_v2 import config

    name = "status-distribution"
    try:
        config.assert_distinct_endpoints()
        src_url, dst_url = config.get_source_db_url(), config.get_dest_db_url()
    except config.EtlConfigError as exc:
        return Verdict(name, NOT_CHECKABLE, f"config: {exc}")
    try:
        with psycopg.connect(src_url) as src, psycopg.connect(dst_url) as dst:
            src.read_only = True
            dst.read_only = True
            return distribution_verdict(src, dst)
    except psycopg.OperationalError as exc:
        # The message names host/port, never the password (psycopg redacts it).
        first = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
        return Verdict(name, NOT_CHECKABLE, f"database unreachable: {first[:200]}")


# ── CLI ─────────────────────────────────────────────────────────────────────

def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kb_uat_ready", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    img = sub.add_parser("images", help="grade image lines from stdin against --commit")
    img.add_argument("--commit", required=True)
    img.add_argument("--repo", default=".")
    rel = sub.add_parser("release", help="grade a kb_release_check summary.json")
    rel.add_argument("--summary", required=True)
    rel.add_argument("--expect-host", required=True)
    rel.add_argument("--faq-golden-run", default=None)
    sub.add_parser("distribution", help="kb_document status distribution v2 vs v3 "
                                        "(AGENTOS_ETL_SOURCE_DB_URL, AGENTOS_DB_URL)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.cmd == "images":
        git = _git(args.repo)
        if git(["rev-parse", "--verify", "--quiet", f"{args.commit}^{{commit}}"]) != 0:
            print(f"ERROR: --commit {args.commit} is not a commit in {args.repo}",
                  file=sys.stderr)
            return 2
        rows = parse_image_lines(sys.stdin.read())
        verdicts = [image_verdict(s, i, r, args.commit, git, rollout_ok=ok)
                    for s, i, r, ok in rows]
        for v in verdicts:
            print(v.line())
        return EXIT[worst(v.status for v in verdicts)]
    if args.cmd == "release":
        verdict = release_verdict(Path(args.summary), args.expect_host, args.faq_golden_run)
    else:
        verdict = _distribution_from_env()
    print(verdict.line())
    return EXIT[verdict.status]


__all__ = ["FAIL", "NOT_CHECKABLE", "PASS", "Verdict", "commit_tokens",
           "distribution_verdict", "image_verdict", "main", "parse_image_lines",
           "release_verdict", "worst"]


if __name__ == "__main__":
    sys.exit(main())
