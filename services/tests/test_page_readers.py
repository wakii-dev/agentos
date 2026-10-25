"""Page reader engine + profiles (spec cowork-sheet-row-enrich H3).

Pure functions over SYNTHETIC fixture HTML (``fixtures/page_readers``) — no network,
no PG. Covers the number grammar, the path language, id-binding behind decoys, the
share ``paths[]`` fallback (the S0 gap), unverifiable fields, page-level failures,
profile validation (fail-loud at load), ``match_profile`` and the no-site-name rule.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime import page_readers
from services.runtime.page_readers import (
    FieldRead, PageReadError, captured_url, list_profiles, load_profile, match_profile,
    read_page,
)
from services.runtime.page_readers.engine import (
    PAGE_REASONS, has_path, parse_abbreviated, parse_exact, resolve, resolve_all,
)

_FIX = Path(__file__).resolve().parent / "fixtures" / "page_readers"
_PKG = Path(page_readers.__file__).resolve().parent


def _html(name: str) -> str:
    return (_FIX / name).read_text(encoding="utf-8")


def _fb() -> dict:
    return load_profile("facebook-public-post")


def _values(read) -> dict:
    return {k: (v.value, v.approx, v.reason) for k, v in read.fields.items()}


# ── number grammar ───────────────────────────────────────────────────────────
@pytest.mark.parametrize("text,value", [("1,3K", 1300), ("1.3K", 1300), ("1,3k", 1300),
                                        ("2,4 triệu", 2_400_000), ("2,4 triệu", 2_400_000),
                                        ("45,5K", 45_500), ("3 tr", 3_000_000)])
def test_abbreviated_with_unit_is_approx(text, value):
    read = parse_abbreviated(text)
    assert (read.value, read.approx, read.raw, read.reason) == (value, True, text, "")


def test_abbreviated_bare_digits_and_int_are_exact():
    assert parse_abbreviated("19") == FieldRead(19, False, "19", "")
    assert parse_abbreviated(164) == FieldRead(164, False, "164", "")


@pytest.mark.parametrize("text", ["1.234", "1,234", "abc", "1 234", "-5"])
def test_abbreviated_ambiguous_or_garbage_is_unparsed(text):
    read = parse_abbreviated(text)
    assert read.value is None and read.reason == "unparsed" and read.raw == text


def test_abbreviated_blank_and_none_are_missing():
    assert parse_abbreviated("").reason == "missing"
    assert parse_abbreviated(None).reason == "missing"


def test_exact_accepts_only_nonnegative_int():
    assert parse_exact(2346).value == 2346
    assert parse_exact(None).reason == "missing"
    assert parse_exact("19").reason == "unparsed"
    assert parse_exact(True).reason == "unparsed"
    assert parse_exact(-1).reason == "unparsed"


# ── path language ────────────────────────────────────────────────────────────
def test_resolve_dotted_and_descendant_in_document_order():
    obj = {"a": {"b": {"c": 5}},
           "list": [{"t": {"n": 1}}, {"t": {"n": 2}}]}
    assert resolve(obj, "a.b.c") == 5
    assert resolve(obj, "**.t.n") == 1  # first in document order, not the last pushed
    assert resolve(obj, "a.nope.c") is None


def test_has_path_counts_present_null():
    obj = {"feedback": {"total_comment_count": None}}
    assert has_path(obj, "feedback.total_comment_count") is True
    assert has_path(obj, "feedback.nope") is False
    assert has_path({"x": [{"y": None}]}, "**.y") is True


# ── reading pages ────────────────────────────────────────────────────────────
def test_reel_exact_bound_to_target_not_decoy():
    read = read_page("https://www.facebook.com/reel/111", _html("reel.html"), _fb())
    assert (read.target_id, read.anchor) == ("111", "reel")
    assert _values(read) == {"reactions": (2346, False, ""), "comments": (4, False, ""),
                             "shares": (19, False, "")}
    assert read.fields["shares"].raw == "19"


def test_post_target_behind_three_decoys():
    # RED-when-removed: binding by the target id. Without it the reader returns the
    # first post renderer on the page (decoy 901: 11 / 1 / 1).
    read = read_page("https://www.facebook.com/pagename/posts/444",
                     _html("post_feed.html"), _fb())
    assert (read.target_id, read.anchor) == ("444", "post")
    assert _values(read) == {"reactions": (37485, False, ""), "comments": (391, False, ""),
                             "shares": (1300, True, "")}


def test_post_restricted_comments_and_exact_share_first():
    read = read_page("https://www.facebook.com/pagename/posts/555",
                     _html("post_restricted.html"), _fb())
    assert read.fields["reactions"].value == 4718
    assert read.fields["comments"] == FieldRead(reason="comments_restricted")
    # share_count.count (171) is read BEFORE the rounded share_count_reduced ("160").
    assert read.fields["shares"] == FieldRead(171, False, "171", "")


def test_post_share_from_share_count_only():
    # RED-when-removed: the post anchor's share ``paths[]`` fallback (S0 gap). With only
    # ``share_count_reduced`` in the profile this page yields ``missing``.
    read = read_page("https://www.facebook.com/share/p/abc", _html("post_share_count_only.html"),
                     _fb())
    assert read.target_id == "666"  # bound via og:url (the share link carries no id)
    assert read.fields["shares"] == FieldRead(164, False, "164", "")
    assert read.fields["reactions"].value == 4385


def test_share_paths_fallback_is_load_bearing_in_the_profile():
    prof = _fb()
    post = next(a for a in prof["anchors"] if a["name"] == "post")
    assert post["values"]["shares"]["paths"][0].endswith("share_count.count")
    stripped = copy.deepcopy(prof)
    sp = next(a for a in stripped["anchors"] if a["name"] == "post")["values"]["shares"]
    sp["paths"] = sp["paths"][1:]  # drop the share_count.count path
    read = read_page("https://www.facebook.com/share/p/abc",
                     _html("post_share_count_only.html"), stripped)
    assert read.fields["shares"].reason == "missing"


def test_generic_sample_profile_abbreviated_millions():
    read = read_page("https://posts.example.test/p/42", _html("sample_item.html"),
                     load_profile("sample-post"))
    assert (read.target_id, read.anchor) == ("42", "item")
    assert _values(read) == {"likes": (19, False, ""), "replies": (2_400_000, True, "")}


def test_ambiguous_number_on_page_is_unparsed():
    html = _html("sample_item.html").replace('"2,4 triệu"', '"1.234"')
    read = read_page("https://posts.example.test/p/42", html, load_profile("sample-post"))
    assert read.fields["replies"] == FieldRead(None, False, "1.234", "unparsed")


def test_field_absent_from_anchor_values_is_missing():
    html = _html("sample_item.html").replace('"likes": 19, ', "")
    read = read_page("https://posts.example.test/p/42", html, load_profile("sample-post"))
    assert read.fields["likes"].reason == "missing"


# ── page-level failures ──────────────────────────────────────────────────────
def test_id_mismatch():
    with pytest.raises(PageReadError) as exc:
        read_page("https://www.facebook.com/pagename/posts/444", _html("id_mismatch.html"), _fb())
    assert exc.value.code == "id_mismatch"


def test_post_id_not_found():
    with pytest.raises(PageReadError) as exc:
        read_page("https://www.facebook.com/", "<html><body>no id</body></html>", _fb())
    assert exc.value.code == "post_id_not_found"


@pytest.mark.parametrize("url", ["https://www.facebook.com/login/?next=%2Freel%2F111",
                                 "https://www.facebook.com/checkpoint/?next=1"])
def test_login_wall_by_final_path(url):
    with pytest.raises(PageReadError) as exc:
        read_page(url, _html("reel.html"), _fb())
    assert exc.value.code == "login_wall"


def test_page_no_data_vs_post_not_in_page():
    meta = '<meta property="og:url" content="https://www.facebook.com/posts/888"/>'
    with pytest.raises(PageReadError) as exc:
        read_page("https://www.facebook.com/posts/888", meta + "<p>hi</p>", _fb())
    assert exc.value.code == "page_no_data"
    with pytest.raises(PageReadError) as exc:
        read_page("https://www.facebook.com/posts/888",
                  meta + '<script type="application/json">{"other": 1}</script>', _fb())
    assert exc.value.code == "post_not_in_page"


@pytest.mark.parametrize("junk", [
    '<script type="application/json">{"a":1}',  # never closed, repeated
    "<meta property=x ",                         # tag never closed, repeated
    "<script ",                                  # opening tag never closed, repeated
])
def test_hostile_page_is_read_in_linear_time(junk):
    """RED-when-removed (review pass 1): the former ``[^>]*`` / ``(.*?)</script>``
    patterns rescanned to the end per unclosed tag — 256 KB took ~6 s, 12 MiB hours."""
    import time

    html = junk * (512 * 1024 // len(junk))
    began = time.perf_counter()
    with pytest.raises(PageReadError):
        read_page("https://www.facebook.com/posts/888", html, _fb())
    assert time.perf_counter() - began < 1.5


def test_a_hostile_deeply_nested_block_is_skipped_not_raised():
    meta = '<meta property="og:url" content="https://www.facebook.com/posts/888"/>'
    deep = "[" * 200_000 + "]" * 200_000
    with pytest.raises(PageReadError) as exc:
        read_page("https://www.facebook.com/posts/888",
                  meta + f'<script type="application/json">{deep}</script>', _fb())
    assert exc.value.code == "page_no_data"


# ── captured final URL (first-line marker) ───────────────────────────────────
_REEL_SHARE = "https://www.facebook.com/share/v/AbC123/"
_POST_SHARE = "https://www.facebook.com/share/p/XyZ789/"
_POST_FINAL = "https://www.facebook.com/pagename/posts/pfbid0AbCdEf?rdid=q1"


def _marked(url: str, html: str) -> str:
    return f"<!--cowork:captured-url {url} -->\n{html}"


def test_captured_url_read_from_the_first_line():
    url = "https://www.facebook.com/reel/5550001"
    assert captured_url(_marked(url, "<html></html>")) == url
    assert captured_url("<html></html>") is None


@pytest.mark.parametrize("page", [
    " " + _marked("https://x.test/a", ""),                       # not at byte 0
    "<!doctype html>\n" + _marked("https://x.test/a", ""),       # second line
    "﻿" + _marked("https://x.test/a", ""),                  # BOM before it
    "<!--cowork:captured-url https://x.test/a -->",              # no newline
    "<!--cowork:captured-url https://x.test/a -->\r\n<html>",    # CRLF
    "<!--cowork:captured-url https://x.test/a b -->\n",          # whitespace in URL
    "<!--cowork:captured-url https://x.test/a--b -->\n",         # raw "--"
    "<!--cowork:captured-url javascript:alert(1) -->\n",         # not http(s)
    "<!--cowork:captured-url ftp://x.test/a -->\n",
    "<!--cowork:captured-url https:// -->\n",                    # no host
    "<!--cowork:captured-url  -->\n",                            # empty
    "<!--cowork:captured-url https://x.test/a->\n",              # bad terminator
    "<!--cowork:captured-url https://x.test/" + "a" * 9000 + " -->\n",  # too long
])
def test_captured_url_is_strict(page):
    assert captured_url(page) is None


def test_captured_url_decodes_the_hosts_hyphen_encoding():
    # The host writes "-" followed by "-" as %2D (regex -(?=-)), so "p---y" -> "p%2D%2D-y".
    assert captured_url(_marked("https://x.test/p%2D%2D-y?q=a%2d%2D-b", "")) == (
        "https://x.test/p---y?q=a---b")


def test_share_link_plus_final_url_reads_the_right_reel():
    page = _marked("https://www.facebook.com/reel/5550001", _html("reel_loggedin.html"))
    read = read_page(_REEL_SHARE, page, _fb())
    assert (read.target_id, read.anchor) == ("5550001", "reel")
    assert _values(read) == {"reactions": (8765, False, ""), "comments": (43, False, ""),
                             "shares": (1600, True, "")}


def test_share_link_without_final_url_has_no_id():
    with pytest.raises(PageReadError) as exc:
        read_page(_REEL_SHARE, _html("reel_loggedin.html"), _fb())
    assert exc.value.code == "post_id_not_found"


def test_a_marker_inside_the_page_is_never_trusted():
    # RED-when-removed: the byte-0 rule. Page content naming the decoy reel must not
    # become the final URL (it would read 500 / 7 / 88 for a link asking for another reel).
    fake = '<!--cowork:captured-url https://www.facebook.com/reel/5550009 -->\n'
    html = _html("reel_loggedin.html").replace("<body>", "<body>\n" + fake)
    with pytest.raises(PageReadError) as exc:
        read_page(_REEL_SHARE, html, _fb())
    assert exc.value.code == "post_id_not_found"
    read = read_page(_REEL_SHARE, _marked("https://www.facebook.com/reel/5550001", html), _fb())
    assert read.target_id == "5550001" and read.fields["reactions"].value == 8765


def test_final_url_sign_in_path_is_login_wall():
    page = _marked("https://www.facebook.com/login/?next=%2Freel%2F5550001",
                   _html("reel_loggedin.html"))
    with pytest.raises(PageReadError) as exc:
        read_page(_REEL_SHARE, page, _fb())
    assert exc.value.code == "login_wall"


def test_requested_and_final_ids_disagree_is_id_mismatch():
    page = _marked("https://www.facebook.com/reel/5550001", _html("reel_loggedin.html"))
    with pytest.raises(PageReadError) as exc:
        read_page("https://www.facebook.com/reel/5550009", page, _fb())
    assert exc.value.code == "id_mismatch"


# ── signed-in post dialog: id from the page's own storyID ────────────────────
_DIALOG = {"reactions": (4321, False, ""), "comments": (58, False, ""),
           "shares": (77, False, "")}


@pytest.mark.parametrize("final", [None, _POST_FINAL])
def test_signed_in_post_bound_via_story_id_not_a_decoy(final):
    html = _html("post_dialog_loggedin.html")
    read = read_page(_POST_SHARE, _marked(final, html) if final else html, _fb())
    assert (read.target_id, read.anchor) == ("7001", "post")
    assert _values(read) == _DIALOG  # not 7101's 3/2/0 nor 7201's 23/5/9


def test_page_values_are_load_bearing_in_the_profile():
    # RED-when-removed: without ``page_values`` a signed-in post has no id at all.
    prof = _fb()
    prof["target_id"].pop("page_values")
    with pytest.raises(PageReadError) as exc:
        read_page(_POST_SHARE, _html("post_dialog_loggedin.html"), prof)
    assert exc.value.code == "post_id_not_found"


def test_signed_in_count_paths_are_load_bearing_in_the_profile():
    prof = _fb()
    post = next(a for a in prof["anchors"] if a["name"] == "post")
    for spec in post["values"].values():
        spec["paths"] = [p for p in spec["paths"] if "adaptive_ufi_action_renderers" not in p]
    read = read_page(_POST_SHARE, _html("post_dialog_loggedin.html"), prof)
    assert {k: v.reason for k, v in read.fields.items()} == {
        "reactions": "missing", "comments": "missing", "shares": "missing"}


def test_two_different_story_ids_are_ambiguous():
    # RED-when-removed: the uniqueness rule — never pick one of two page objects.
    other = '<script type="application/json">{"x": {"storyID": "UzpfSTkwMDo3MTAxOjcxMDE="}}' \
            "</script>"
    html = _html("post_dialog_loggedin.html").replace("</body>", other + "</body>")
    with pytest.raises(PageReadError) as exc:
        read_page(_POST_SHARE, html, _fb())
    assert exc.value.code == "id_ambiguous"


@pytest.mark.parametrize("story", ["!!not base64!!", "UzpfSTkwMA==", "bm90IGEgc3Rvcnk="])
def test_undecodable_or_unmatched_story_id_is_ignored(story):
    html = _html("post_dialog_loggedin.html")
    for good in ("UzpfSTkwMDo3MDAxOjcwMDE=", "UzpfSTkwMDo3MDAxOjcwMDE"):
        html = html.replace(f'"{good}"', f'"{story}"')
    with pytest.raises(PageReadError) as exc:
        read_page(_POST_SHARE, html, _fb())
    assert exc.value.code == "post_id_not_found"


def test_url_id_comes_before_page_values():
    # Resolution order: requested URL → final URL → meta → page_values.
    read = read_page("https://www.facebook.com/pagename/posts/7201",
                     _html("post_dialog_loggedin.html"), _fb())
    assert read.target_id == "7201" and read.fields["reactions"].value == 23


def test_page_values_without_decode_or_pattern(profile_dir):
    prof = _good()
    prof["target_id"] = {"url_patterns": [], "meta_property": None,
                         "page_values": [{"path": "**.item_ref"}]}
    _write(profile_dir, "sample-post", prof)
    page = ('<script type="application/json">{"meta": {"item_ref": 42}, '
            '"item": {"id": "42"}, "stats": {"likes": 3}}</script>')
    read = read_page("https://posts.example.test/share/zz", page, load_profile("sample-post"))
    assert read.target_id == "42" and read.fields["likes"].value == 3


def test_id_ambiguous_has_its_own_reason_text():
    from services.runtime.report_delivery.template_update import reason_text

    assert "id_ambiguous" in PAGE_REASONS
    assert "id_ambiguous" not in reason_text("id_ambiguous")


def test_resolve_with_repeated_descendant_steps():
    obj = {"r": {"list": [{"other": 1}, {"f": {"n": 2}}, {"f": {"n": 3}}]},
           "s": {"list": [{"f": {"n": 9}}]}}
    assert resolve(obj, "**.list.**.f.n") == 2
    assert list(resolve_all(obj, "**.list.**.f.n")) == [2, 3, 9]
    assert has_path({"a": [{"b": [{"c": None}]}]}, "**.b.**.c") is True
    assert has_path({"a": [{"b": [{"d": 1}]}]}, "**.b.**.c") is False


# ── shipped profiles ─────────────────────────────────────────────────────────
def test_shipped_profiles_listed_and_valid():
    assert {"facebook-public-post", "sample-post"} <= set(list_profiles())
    for pid in list_profiles():
        assert load_profile(pid)["id"] == pid


def test_facebook_profile_fields_labels_and_aliases():
    fields = {f["name"]: (f["label"], f["aliases"]) for f in _fb()["fields"]}
    assert fields == {
        "reactions": ("Lượt reaction", ["lượt reaction", "reaction", "lượt cảm xúc", "reactions"]),
        "comments": ("Lượt comment", ["lượt comment", "comment", "lượt bình luận", "bình luận",
                                      "comments"]),
        "shares": ("Lượt chia sẻ", ["lượt chia sẻ", "lượt share", "share", "chia sẻ", "shares"]),
    }


def test_load_profile_returns_private_copy():
    a = _fb()
    a["hosts"].append("evil.test")
    assert "evil.test" not in _fb()["hosts"]


def test_match_profile_by_lowercased_host():
    assert match_profile("https://WWW.FaceBook.com/reel/1") == "facebook-public-post"
    assert match_profile("https://m.facebook.com/story.php?story_fbid=1") == "facebook-public-post"
    assert match_profile("https://posts.example.test/p/1") == "sample-post"
    assert match_profile("https://unknown.example.test/x") is None
    assert match_profile("not a url") is None
    assert match_profile("") is None


def test_engine_carries_no_site_name():
    # rules §3.2: site knowledge lives only in profile JSON.
    for name in ("engine.py", "frame.py", "__init__.py"):
        text = (_PKG / name).read_text(encoding="utf-8").lower()
        assert "facebook" not in text and "fb_" not in text, name


# ── profile validation (fail-loud at load) ───────────────────────────────────
@pytest.fixture
def profile_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(page_readers, "_PROFILES_DIR", tmp_path)
    page_readers._load.cache_clear()
    yield tmp_path
    page_readers._load.cache_clear()


def _good() -> dict:
    return json.loads((_PKG / "profiles" / "sample-post.json").read_text(encoding="utf-8"))


def _write(directory: Path, pid: str, profile: dict) -> None:
    (directory / f"{pid}.json").write_text(json.dumps(profile, ensure_ascii=False), "utf-8")


def test_valid_copy_loads(profile_dir):
    _write(profile_dir, "sample-post", _good())
    assert load_profile("sample-post")["id"] == "sample-post"


def test_bad_id_and_unknown_profile():
    with pytest.raises(ValueError):
        load_profile("Bad Id!")
    with pytest.raises(ValueError):
        load_profile("x")  # too short
    with pytest.raises(KeyError):
        load_profile("no-such-profile")


def _mutations():
    def drop(key):
        return lambda p: p.pop(key)

    def set_(path, value):
        def apply(p):
            node = p
            for k in path[:-1]:
                node = node[k]
            node[path[-1]] = value
        return apply

    return {
        "id_not_stem": set_(["id"], "other-id"),
        "missing_fields": drop("fields"),
        "missing_deny": drop("deny_final_paths"),
        "missing_target_id": drop("target_id"),
        "extra_key": set_(["robots"], "respect"),
        "empty_hosts": set_(["hosts"], []),
        "uppercase_host": set_(["hosts"], ["Posts.Example.test"]),
        "deny_not_absolute": set_(["deny_final_paths"], ["signin"]),
        "bad_regex": set_(["target_id", "url_patterns"], ["/p/(\\d+"]),
        "regex_without_group": set_(["target_id", "url_patterns"], ["/p/\\d+"]),
        "bad_number_mode": set_(["anchors", 0, "values", "likes", "number"], "fuzzy"),
        "path_and_paths": set_(["anchors", 0, "values", "likes", "paths"], ["stats.x"]),
        "neither_path": set_(["anchors", 0, "values", "likes"], {"number": "exact"}),
        "empty_paths": set_(["anchors", 0, "values", "replies", "paths"], []),
        "undeclared_field": set_(["anchors", 0, "values", "views"],
                                 {"path": "stats.views", "number": "exact"}),
        "anchor_missing_require": lambda p: p["anchors"][0].pop("require"),
        "reason_is_page_code": set_(["anchors", 0, "unverifiable", "replies", "reason"],
                                    "login_wall"),
        "field_double_underscore": set_(["fields", 0, "name"], "li__kes"),
        "duplicate_field": lambda p: p["fields"].append(dict(p["fields"][0])),
        "field_without_aliases": lambda p: p["fields"][0].pop("aliases"),
        "empty_anchors": set_(["anchors"], []),
        "target_id_extra_key": set_(["target_id", "selectors"], ["#id"]),
        "page_values_empty": set_(["target_id", "page_values"], []),
        "page_values_not_list": set_(["target_id", "page_values"], {"path": "**.x"}),
        "page_value_without_path": set_(["target_id", "page_values"], [{"decode": "base64"}]),
        "page_value_empty_path": set_(["target_id", "page_values"], [{"path": ""}]),
        "page_value_extra_key": set_(["target_id", "page_values"],
                                     [{"path": "**.x", "pick": "last"}]),
        "page_value_bad_decode": set_(["target_id", "page_values"],
                                      [{"path": "**.x", "decode": "rot13"}]),
        "page_value_bad_regex": set_(["target_id", "page_values"],
                                     [{"path": "**.x", "pattern": "^(\\d+"}]),
        "page_value_regex_without_group": set_(["target_id", "page_values"],
                                               [{"path": "**.x", "pattern": "^\\d+"}]),
    }


@pytest.mark.parametrize("case", sorted(_mutations()))
def test_malformed_profile_fails_loud(profile_dir, case):
    prof = _good()
    _mutations()[case](prof)
    _write(profile_dir, "sample-post", prof)
    with pytest.raises(ValueError, match="sample-post"):
        load_profile("sample-post")


def test_broken_json_fails_loud(profile_dir):
    (profile_dir / "sample-post.json").write_text("{not json", "utf-8")
    with pytest.raises(ValueError, match="JSON"):
        load_profile("sample-post")


def test_two_profiles_claiming_one_host_fail_loud(profile_dir):
    _write(profile_dir, "sample-post", _good())
    twin = _good()
    twin["id"] = "sample-twin"
    _write(profile_dir, "sample-twin", twin)
    with pytest.raises(ValueError, match="posts.example.test"):
        match_profile("https://posts.example.test/p/1")
