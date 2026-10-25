"""Page reader profiles as data (spec ``cowork-sheet-row-enrich`` H3).

A profile is a JSON file ``profiles/<id>.json`` (id ``^[a-z0-9-]{2,64}$``, equal to
the file stem). Reading a new kind of page = adding a profile, not Python
(rules §3.2: the engine in :mod:`.engine` carries no site name).

Profiles are validated when loaded — a malformed one fails loud with ``ValueError``
naming the profile and the bad key, so a typo can never become a silent "missing".

Field kinds (contract H11): ``fields[]`` = ``{name, label, aliases, kind?}`` with
``kind`` ∈ ``number`` (default) · ``text``. An anchor's value spec is ``path`` | ``paths``
plus, for a number field, ``number`` (``exact``/``abbreviated``) and optional
``rounded_from`` (int ≥ 1); for a text field, optional ``max_chars`` (int 1…2000,
default 500) and NO ``number``/``rounded_from``. A number field never takes
``max_chars``. Semantics: :mod:`.engine` (text language, ``rounded_from``).

How a page is FETCHED is data too (spec R-6, B 2026-10-25 "chạy trong cửa sổ riêng"):
the optional ``fetch`` block ``{dedicated_window: bool, min_interval_ms: int,
jitter_ms: int}`` becomes the replay job's ``tab`` / ``pace`` (:func:`job_options`) —
the person's machine opens its own window and spaces consecutive reads of one site.

Public API: :func:`load_profile`, :func:`list_profiles`, :func:`match_profile`,
:func:`job_options`, :func:`read_page` (+ :class:`PageRead`, :class:`FieldRead`,
:class:`PageReadError`).
"""
from __future__ import annotations

import copy
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import NoReturn
from urllib.parse import urlsplit

from .engine import (
    DECODE_MODES, DEFAULT_FIELD_KIND, FIELD_KINDS, MAX_MAX_CHARS, PAGE_REASONS, FieldRead,
    PageRead, PageReadError, captured_url, read_page,
)

_PROFILES_DIR = Path(__file__).resolve().parent / "profiles"
_ID_RE = re.compile(r"^[a-z0-9-]{2,64}$")
#: Field names become frame columns (``<field>``, ``<field>__approx``, ``<field>__reason``).
_FIELD_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_REASON_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_NUMBER_MODES = ("exact", "abbreviated")
_FIELD_KEYS = {"name", "label", "aliases"}
#: Value-spec keys besides ``path``/``paths``, per field kind (H11).
_NUMBER_VALUE_KEYS = {"number", "rounded_from"}
_TEXT_VALUE_KEYS = {"max_chars"}

_TOP_KEYS = {"id", "label", "hosts", "deny_final_paths", "target_id", "anchors", "fields"}
_OPTIONAL_TOP_KEYS = {"fetch"}
_FETCH_KEYS = {"dedicated_window", "min_interval_ms", "jitter_ms"}
#: Upper bound of a pause between two reads of one site (a typo like 200000 would
#: otherwise stall a 200-row run for hours).
MAX_PACE_MS = 60_000
#: ``payload.tab`` of a replay job that must open its own browser window (H1 host).
TAB_DEDICATED = "dedicated"
_ANCHOR_REQUIRED = {"name", "id_path", "require", "values"}
_ANCHOR_KEYS = _ANCHOR_REQUIRED | {"unverifiable"}
_TARGET_ID_REQUIRED = {"url_patterns", "meta_property"}
_PAGE_VALUE_KEYS = {"path", "decode", "pattern"}


def _fail(profile_id: str, msg: str) -> NoReturn:
    raise ValueError(f"hồ sơ đọc trang {profile_id!r}: {msg}")


def _str_list(pid: str, value: object, key: str, *, allow_empty: bool) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        _fail(pid, f"'{key}' phải là danh sách chuỗi không rỗng")
    if not allow_empty and not value:
        _fail(pid, f"'{key}' không được rỗng")
    return value  # type: ignore[return-value]


def _check_fields(pid: str, fields: object) -> dict[str, str]:
    """``{field name: kind}`` of a valid ``fields`` list."""
    if not isinstance(fields, list) or not fields:
        _fail(pid, "'fields' phải là danh sách không rỗng")
    names: dict[str, str] = {}
    for f in fields:
        if not isinstance(f, dict) or not _FIELD_KEYS <= set(f) <= _FIELD_KEYS | {"kind"}:
            _fail(pid, "mỗi phần tử 'fields' cần đúng các khoá name/label/aliases "
                       f"(+ kind): {f!r}")
        name = f["name"]
        if not isinstance(name, str) or not _FIELD_RE.match(name) or "__" in name:
            _fail(pid, f"tên field không hợp lệ: {name!r}")
        if name in names:
            _fail(pid, f"field {name!r} khai báo hai lần")
        if not isinstance(f["label"], str) or not f["label"].strip():
            _fail(pid, f"field {name!r} thiếu 'label'")
        _str_list(pid, f["aliases"], f"fields.{name}.aliases", allow_empty=False)
        kind = f.get("kind", DEFAULT_FIELD_KIND)
        if kind not in FIELD_KINDS:
            _fail(pid, f"field {name!r}: 'kind' phải là một trong {FIELD_KINDS}, gặp {kind!r}")
        names[name] = kind
    return names


def _check_id_regex(pid: str, where: str, pattern: str) -> None:
    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        _fail(pid, f"{where} {pattern!r} không biên dịch được: {exc}")
    if compiled.groups < 1:
        _fail(pid, f"{where} {pattern!r} cần một nhóm bắt id")


def _check_page_values(pid: str, specs: object) -> None:
    if not isinstance(specs, list) or not specs:
        _fail(pid, "'target_id.page_values' phải là danh sách không rỗng")
    for spec in specs:
        if not isinstance(spec, dict) or "path" not in spec \
                or not set(spec) <= _PAGE_VALUE_KEYS:
            _fail(pid, f"mỗi 'page_values' cần 'path' (+ decode/pattern): {spec!r}")
        if not isinstance(spec["path"], str) or not spec["path"]:
            _fail(pid, "'page_values[].path' phải là chuỗi không rỗng")
        if "decode" in spec and spec["decode"] not in DECODE_MODES:
            _fail(pid, f"'page_values[].decode' phải là một trong {DECODE_MODES}")
        if "pattern" in spec:
            if not isinstance(spec["pattern"], str) or not spec["pattern"]:
                _fail(pid, "'page_values[].pattern' phải là chuỗi không rỗng")
            _check_id_regex(pid, "page_values pattern", spec["pattern"])


def _check_target_id(pid: str, spec: object) -> None:
    if not isinstance(spec, dict) or not _TARGET_ID_REQUIRED <= set(spec) \
            or not set(spec) <= _TARGET_ID_REQUIRED | {"page_values"}:
        _fail(pid, "'target_id' cần đúng các khoá url_patterns/meta_property (+ page_values)")
    for pattern in _str_list(pid, spec["url_patterns"], "target_id.url_patterns",
                             allow_empty=True):
        _check_id_regex(pid, "url_pattern", pattern)
    meta = spec["meta_property"]
    if meta is not None and (not isinstance(meta, str) or not meta):
        _fail(pid, "'target_id.meta_property' phải là chuỗi hoặc null")
    if "page_values" in spec:
        _check_page_values(pid, spec["page_values"])
    if not spec["url_patterns"] and not meta and "page_values" not in spec:
        _fail(pid, "'target_id' cần ít nhất một url_pattern, meta_property hoặc page_values")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_value_spec(pid: str, where: str, spec: object, kind: str) -> None:
    if not isinstance(spec, dict):
        _fail(pid, f"{where} phải là object")
    keys = set(spec)
    if len(keys & {"path", "paths"}) != 1:
        _fail(pid, f"{where} cần đúng một trong 'path'/'paths', gặp {sorted(keys)}")
    rest = keys - {"path", "paths"}
    if kind == "text":
        if not rest <= _TEXT_VALUE_KEYS:
            _fail(pid, f"{where} (field chữ) chỉ nhận path/paths (+ max_chars), "
                       f"thừa {sorted(rest - _TEXT_VALUE_KEYS)}")
    elif "number" not in rest or not rest <= _NUMBER_VALUE_KEYS:
        _fail(pid, f"{where} (field số) cần 'number' (+ rounded_from), gặp {sorted(keys)}")
    if "path" in spec and (not isinstance(spec["path"], str) or not spec["path"]):
        _fail(pid, f"{where}.path phải là chuỗi không rỗng")
    if "paths" in spec:
        _str_list(pid, spec["paths"], f"{where}.paths", allow_empty=False)
    if "number" in spec and spec["number"] not in _NUMBER_MODES:
        _fail(pid, f"{where}.number phải là một trong {_NUMBER_MODES}")
    if "rounded_from" in spec and (not _is_int(spec["rounded_from"])
                                   or spec["rounded_from"] < 1):
        _fail(pid, f"{where}.rounded_from phải là số nguyên ≥ 1")
    if "max_chars" in spec and (not _is_int(spec["max_chars"])
                                or not 1 <= spec["max_chars"] <= MAX_MAX_CHARS):
        _fail(pid, f"{where}.max_chars phải là số nguyên 1…{MAX_MAX_CHARS}")


def _check_anchor(pid: str, anchor: object, field_names: dict[str, str]) -> None:
    if not isinstance(anchor, dict) or not _ANCHOR_REQUIRED <= set(anchor) <= _ANCHOR_KEYS:
        _fail(pid, f"anchor cần các khoá {sorted(_ANCHOR_REQUIRED)} (+ unverifiable): {anchor!r}")
    name = anchor["name"]
    for key in ("name", "id_path", "require"):
        if not isinstance(anchor[key], str) or not anchor[key]:
            _fail(pid, f"anchor {name!r}: '{key}' phải là chuỗi không rỗng")
    values = anchor["values"]
    if not isinstance(values, dict) or not values:
        _fail(pid, f"anchor {name!r}: 'values' phải là object không rỗng")
    for fname, spec in values.items():
        if fname not in field_names:
            _fail(pid, f"anchor {name!r}: field {fname!r} không có trong 'fields'")
        _check_value_spec(pid, f"anchor {name!r} values.{fname}", spec, field_names[fname])
    unverifiable = anchor.get("unverifiable", {})
    if not isinstance(unverifiable, dict):
        _fail(pid, f"anchor {name!r}: 'unverifiable' phải là object")
    for fname, marker in unverifiable.items():
        if fname not in field_names:
            _fail(pid, f"anchor {name!r}: unverifiable field {fname!r} không có trong 'fields'")
        if not isinstance(marker, dict) or set(marker) != {"present", "reason"} \
                or not isinstance(marker["present"], str) or not marker["present"]:
            _fail(pid, f"anchor {name!r}: unverifiable.{fname} cần đúng present/reason")
        reason = marker["reason"]
        if not isinstance(reason, str) or not _REASON_RE.match(reason) \
                or reason in PAGE_REASONS or reason in ("missing", "unparsed"):
            _fail(pid, f"anchor {name!r}: mã lý do {reason!r} không hợp lệ")


def _check_fetch(pid: str, spec: object) -> None:
    if not isinstance(spec, dict) or set(spec) != _FETCH_KEYS:
        _fail(pid, f"'fetch' cần đúng các khoá {sorted(_FETCH_KEYS)}")
    if not isinstance(spec["dedicated_window"], bool):
        _fail(pid, "'fetch.dedicated_window' phải là true/false")
    for key in ("min_interval_ms", "jitter_ms"):
        value = spec[key]
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 0 <= value <= MAX_PACE_MS:
            _fail(pid, f"'fetch.{key}' phải là số nguyên 0…{MAX_PACE_MS}")


def _validate(profile_id: str, profile: object) -> None:
    if not isinstance(profile, dict):
        _fail(profile_id, "không phải object JSON")
    keys = set(profile)
    if not _TOP_KEYS <= keys <= _TOP_KEYS | _OPTIONAL_TOP_KEYS:
        allowed = _TOP_KEYS | _OPTIONAL_TOP_KEYS
        missing, extra = sorted(_TOP_KEYS - keys), sorted(keys - allowed)
        _fail(profile_id, f"khoá sai — thiếu {missing}, thừa {extra}")
    if "fetch" in profile:
        _check_fetch(profile_id, profile["fetch"])
    if profile["id"] != profile_id:
        _fail(profile_id, f"'id' ({profile['id']!r}) khác tên file")
    if not isinstance(profile["label"], str) or not profile["label"].strip():
        _fail(profile_id, "thiếu 'label'")
    hosts = _str_list(profile_id, profile["hosts"], "hosts", allow_empty=False)
    if any(h != h.lower() or "/" in h or ":" in h for h in hosts):
        _fail(profile_id, "'hosts' phải là tên máy chữ thường, không scheme/cổng/đường dẫn")
    deny = _str_list(profile_id, profile["deny_final_paths"], "deny_final_paths",
                     allow_empty=True)
    if any(not p.startswith("/") for p in deny):
        _fail(profile_id, "'deny_final_paths' phải bắt đầu bằng '/'")
    _check_target_id(profile_id, profile["target_id"])
    field_names = _check_fields(profile_id, profile["fields"])
    anchors = profile["anchors"]
    if not isinstance(anchors, list) or not anchors:
        _fail(profile_id, "'anchors' phải là danh sách không rỗng")
    for anchor in anchors:
        _check_anchor(profile_id, anchor, field_names)


def list_profiles() -> list[str]:
    """Sorted ids of every profile file."""
    return sorted(p.stem for p in _PROFILES_DIR.glob("*.json"))


@lru_cache(maxsize=None)
def _load(profile_id: str) -> dict:
    path = _PROFILES_DIR / f"{profile_id}.json"
    if not path.is_file():
        raise KeyError(f"không có hồ sơ đọc trang {profile_id!r}")
    try:
        profile = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"hồ sơ đọc trang {profile_id!r}: JSON hỏng: {exc}") from exc
    _validate(profile_id, profile)
    return profile


def load_profile(profile_id: str) -> dict:
    """Load + validate a profile. ``ValueError`` for a bad id or malformed profile,
    ``KeyError`` when no such profile exists. Returns a private copy."""
    if not isinstance(profile_id, str) or not _ID_RE.match(profile_id):
        raise ValueError(f"id hồ sơ đọc trang không hợp lệ: {profile_id!r}")
    return copy.deepcopy(_load(profile_id))


def job_options(profile: dict) -> dict:
    """The replay-job options a profile's ``fetch`` block asks for, as the job payload
    names them (contract with the host): ``{"tab": "dedicated"}`` when the read opens
    its own window, ``{"pace": {"min_interval_ms", "jitter_ms"}}`` when consecutive
    reads of one site must be spaced. No ``fetch`` block (or all off) ⇒ ``{}`` — the
    job behaves as before."""
    spec = profile.get("fetch") if isinstance(profile, dict) else None
    if not isinstance(spec, dict):
        return {}
    out: dict = {}
    if spec.get("dedicated_window"):
        out["tab"] = TAB_DEDICATED
    pace = {k: int(spec.get(k) or 0) for k in ("min_interval_ms", "jitter_ms")}
    if any(pace.values()):
        out["pace"] = pace
    return out


def match_profile(url: str) -> str | None:
    """The id of the profile whose ``hosts`` lists ``url``'s host (lowercased), or
    ``None``. Two profiles claiming the same host is a data error ⇒ ``ValueError``."""
    try:
        host = (urlsplit(url or "").hostname or "").lower()
    except ValueError:
        return None
    if not host:
        return None
    hits = [pid for pid in list_profiles() if host in load_profile(pid)["hosts"]]
    if len(hits) > 1:
        raise ValueError(f"nhiều hồ sơ đọc trang cùng nhận máy {host!r}: {hits}")
    return hits[0] if hits else None


__all__ = [
    "MAX_PACE_MS", "TAB_DEDICATED", "FieldRead", "PageRead", "PageReadError",
    "captured_url", "job_options", "list_profiles", "load_profile", "match_profile",
    "read_page",
]
