"""#1960: the Cowork release scripts run on macOS under /bin/bash 3.2 with BSD tools (B 2026-11-20: the whole
Jenkins job runs on MacStudio-iOS-Agent). This test greps them for constructs that break there, so they
cannot come back unnoticed on a Linux box where bash 5 and GNU tools forgive them. Each banned pattern has
a red-when-introduced case below.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = [
    "scripts/ci/cowork-env.sh",
    "scripts/ci/cowork-tools.sh",
    "scripts/ci/cowork-macos-build.sh",
    "scripts/ci/cowork-ios-build.sh",
    "scripts/ci/cowork-publish.sh",
    "scripts/ci/cowork-appcenter.sh",
    "scripts/ci/cowork-tauri-checks.sh",
    "scripts/cowork/feed-upload.sh",
    "scripts/cowork-release.sh",
]

BANNED = {
    # bash >= 4 only (macOS /bin/bash is 3.2)
    "associative array": r"\b(declare|local|typeset)\s+-[a-zA-Z]*A\b",
    "mapfile/readarray": r"\b(mapfile|readarray)\b",
    "case-conversion expansion": r"\$\{[A-Za-z_][A-Za-z_0-9]*(,,|\^\^|,|\^)[^}]*\}",
    "[[ -v var ]]": r"\[\[\s+-v\s",
    "&>> redirect": r"&>>",
    "wait -n": r"\bwait\s+-n\b",
    "case fall-through ;;& / ;&": r";;&|;&\s*$",
    "negative array index": r"\[-[0-9]+\]",
    "|& pipe": r"\|&",
    # GNU-only tool behaviour (BSD userland on macOS)
    "sed -i (BSD needs a suffix argument)": r"\bsed\s+(-[a-zA-Z]*i|--in-place)",
    "date -d / --date": r"\bdate\s+(-[a-zA-Z]*d\b|--date)",
    "stat -c / --format": r"\bstat\s+(-c\b|--format|--printf)",
    "readlink -f": r"\breadlink\s+-[a-zA-Z]*f",
    "realpath": r"\brealpath\b",
    "xargs -r": r"\bxargs\s+(-[a-zA-Z]*r\b|--no-run-if-empty)",
    "tar --wildcards": r"\btar\b[^\n|]*--wildcards",
    "sha256sum / md5sum (use shasum -a 256)": r"\b(sha256sum|md5sum|sha1sum)\b",
    "grep -P": r"\bgrep\s+(-[a-zA-Z]*P|--perl-regexp)",
    "find -printf": r"\bfind\b[^\n|]*-printf",
    "mktemp without a template": r"\bmktemp(\s+-d)?\s*(\)|`|;|$)",
    "timeout (not on macOS)": r"(^|[\s;&|(])timeout\s+[0-9]",
    "tac / shuf / numfmt / truncate": r"(^|[\s;&|(])(tac|shuf|numfmt|truncate)\s",
    "base64 -w (GNU wrap flag)": r"\bbase64\s+(-w|--wrap)",
    "sort -V": r"\bsort\s+(-[a-zA-Z]*V|--version-sort)",
    "cp/ls/mv --long-GNU-option": r"\b(cp|mv|ls|rm|install)\s+[^\n|]*--(parents|backup|preserve|no-preserve|reflink|target-directory|time-style|color)\b",
    "head/tail negative count": r"\b(head|tail)\s+-n?\s*-[0-9]",
    "echo -e": r"\becho\s+-[a-zA-Z]*e",
}

# Arrays that are ALWAYS non-empty where they are expanded unguarded, so bash 3.2 + `set -u` is fine
# (it only chokes on EMPTY arrays). Adding to this list needs a reason in the comment.
NONEMPTY = {
    # args: filled from "$@" (>=1 artifact) / >=1 --artifact; names and feeds always get >=1 entry before use
    "scripts/ci/cowork-publish.sh": {"args", "names", "feeds"},
    "scripts/cowork/feed-upload.sh": {"ARTIFACTS"},         # `[ "${#ARTIFACTS[@]}" -gt 0 ] || die` before every use
    "scripts/ci/cowork-tauri-checks.sh": {"missing"},       # `${#missing[@]} -eq 0` returns first
}


def _code_lines(rel: str) -> list[tuple[int, str]]:
    out = []
    for n, line in enumerate((ROOT / rel).read_text(encoding="utf-8").splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        out.append((n, line))
    return out


def scan(rel: str, lines: list[tuple[int, str]] | None = None) -> list[str]:
    found = []
    lines = _code_lines(rel) if lines is None else lines
    for n, line in lines:
        for label, rx in BANNED.items():
            if re.search(rx, line):
                found.append("%s:%d [%s] %s" % (rel, n, label, line.strip()))
    return found


def unguarded_empty_arrays(rel: str, lines: list[tuple[int, str]] | None = None) -> list[str]:
    """`"${a[@]}"` of an array declared empty (`a=()`) without the `${a[@]+"${a[@]}"}` guard."""
    lines = _code_lines(rel) if lines is None else lines
    text = "\n".join(line for _, line in lines)
    declared = set(re.findall(r"\b([A-Za-z_][A-Za-z_0-9]*)=\(\)", text))
    found = []
    for n, line in lines:
        for name in declared - NONEMPTY.get(rel, set()):
            for m in re.finditer(r"(?<!\+)\"\$\{%s\[@\]\}\"" % re.escape(name), line):
                before = line[: m.start()]
                if before.endswith("+") or re.search(r"\$\{%s\[@\]\+$" % re.escape(name), before):
                    continue  # the guard itself: ${a[@]+"${a[@]}"}
                found.append("%s:%d empty-array expansion of '%s' without the +guard: %s" % (rel, n, name, line.strip()))
    return found


@pytest.mark.parametrize("rel", SCRIPTS)
def test_script_is_bash_3_2_and_bsd_safe(rel: str) -> None:
    assert (ROOT / rel).is_file(), rel
    assert scan(rel) == []
    assert unguarded_empty_arrays(rel) == []


@pytest.mark.parametrize("label,sample", [
    ("associative array", "  declare -A seen"),
    ("mapfile/readarray", "mapfile -t rows < f"),
    ("case-conversion expansion", 'x="${name,,}"'),
    ("[[ -v var ]]", "[[ -v FOO ]] && echo"),
    ("&>> redirect", "cmd &>> log"),
    ("wait -n", "wait -n"),
    ("case fall-through ;;& / ;&", "  a) x ;;&"),
    ("negative array index", 'echo "${arr[-1]}"'),
    ("sed -i (BSD needs a suffix argument)", "sed -i 's/a/b/' f"),
    ("date -d / --date", 'date -d "yesterday" +%s'),
    ("stat -c / --format", "stat -c %s f"),
    ("readlink -f", 'readlink -f "$0"'),
    ("xargs -r", "ls | xargs -r rm"),
    ("tar --wildcards", "tar -xzf a.tgz --wildcards '*.sig'"),
    ("sha256sum / md5sum (use shasum -a 256)", "sha256sum f"),
    ("grep -P", "grep -oP 'a\\K.' f"),
    ("find -printf", "find . -printf '%f\\n'"),
    ("mktemp without a template", 'TMP="$(mktemp -d)"'),
    ("timeout (not on macOS)", "timeout 10 curl x"),
    ("base64 -w (GNU wrap flag)", "base64 -w0 f"),
])
def test_each_banned_construct_is_caught(label: str, sample: str) -> None:
    assert scan("x", [(1, sample)]), "the grep for [%s] no longer catches %r" % (label, sample)


def test_an_empty_array_expansion_without_the_guard_is_caught() -> None:
    bad = [(1, "local -a extra=()"), (2, 'cmd "${extra[@]}"')]
    assert unguarded_empty_arrays("x", bad)
    good = [(1, "local -a extra=()"), (2, 'cmd ${extra[@]+"${extra[@]}"}')]
    assert unguarded_empty_arrays("x", good) == []


def test_comment_lines_do_not_count() -> None:
    rel = "scripts/ci/cowork-env.sh"   # its header comments mention tools; none of that is code
    assert all(not line.lstrip().startswith("#") for _, line in _code_lines(rel))
