"""TikTok video profile (spec cowork-sheet-row-enrich R-14, T-23) — DATA only.

The engine is unchanged (rules §3.2): these tests prove the shipped ``tiktok-video.json``
profile reads SYNTHETIC fixtures (``fixtures/page_readers/tiktok-*.html``) shaped like a real
public video page — ``<meta property="og:url">`` + the rehydration JSON block
(``__DEFAULT_SCOPE__["webapp.video-detail"].itemInfo.itemStruct``) behind a decoy related
video — and that each rule of the profile is load-bearing (red when removed).
"""
from __future__ import annotations

import copy
from pathlib import Path

import pandas as pd
import pytest

from services.runtime import page_readers
from services.runtime.ai.page_read_plan_sheet import match_targets
from services.runtime.page_readers import (
    PageReadError, job_options, list_profiles, load_profile, match_profile, read_page,
)
from services.runtime.specs import artifact_data
from services.runtime.text_utils import alnum_key_vi

_FIX = Path(__file__).resolve().parent / "fixtures" / "page_readers"
_PKG = Path(page_readers.__file__).resolve().parent
_PID = "tiktok-video"
_TARGET = "7100000000000000002"
_URL = f"https://www.tiktok.com/@synthetic.shop/video/{_TARGET}"
_NUMBERS = ("views", "likes", "comments", "shares")


def _html(name: str) -> str:
    return (_FIX / name).read_text(encoding="utf-8")


def _tt() -> dict:
    return load_profile(_PID)


def _values(read) -> dict:
    return {k: (v.value, v.approx, v.reason) for k, v in read.fields.items()}


# ── the profile itself ───────────────────────────────────────────────────────
def test_profile_ships_valid_and_is_matched_by_host():
    assert _PID in list_profiles()
    prof = _tt()
    assert prof["id"] == _PID and prof["label"] == "TikTok — video công khai"
    assert prof["hosts"] == ["www.tiktok.com", "tiktok.com", "m.tiktok.com"]
    assert prof["deny_final_paths"] == ["/login"]
    for url in ("https://www.tiktok.com/@x/video/1", "https://TikTok.com/@x/video/1",
                "https://m.tiktok.com/v/1"):
        assert match_profile(url) == _PID, url
    assert match_profile("https://www.facebook.com/reel/1") == "facebook-public-post"


def test_fetch_block_opens_its_own_window_and_paces_reads():
    assert job_options(_tt()) == {"tab": "dedicated",
                                  "pace": {"min_interval_ms": 2000, "jitter_ms": 2000}}


def test_fields_kinds_labels_and_threshold():
    prof = _tt()
    fields = {f["name"]: (f["label"], f.get("kind", "number")) for f in prof["fields"]}
    assert fields == {"views": ("Lượt xem", "number"), "likes": ("Lượt thích", "number"),
                      "comments": ("Lượt comment", "number"),
                      "shares": ("Lượt chia sẻ", "number"), "title": ("Tiêu đề", "text")}
    values = prof["anchors"][0]["values"]
    for name in _NUMBERS:  # T-20: the site rounds counts ≥ 10 000 in its own data
        assert values[name]["number"] == "abbreviated" and values[name]["rounded_from"] == 10000
    assert values["title"] == {"path": "desc", "max_chars": 500}  # OQ-16


def test_no_alias_names_two_fields_or_the_link_column():
    """An alias folded equal to another field's would let the first field steal the header."""
    seen: dict[str, str] = {}
    for f in _tt()["fields"]:
        for name in {alnum_key_vi(a) for a in [f["label"], *f["aliases"]]}:
            assert name not in seen or seen[name] == f["name"], (name, seen.get(name), f["name"])
            seen[name] = f["name"]
    assert not {"link", "url", "duongdan"} & set(seen)


@pytest.mark.parametrize("headers,want", [
    (["Link", "Tiêu đề", "Lượt xem", "Lượt thích", "Bình luận", "Chia sẻ"],
     {"title": "Tiêu đề", "views": "Lượt xem", "likes": "Lượt thích", "comments": "Bình luận",
      "shares": "Chia sẻ"}),
    (["Link", "Caption", "Views", "Likes", "Comments", "Shares"],
     {"title": "Caption", "views": "Views", "likes": "Likes", "comments": "Comments",
      "shares": "Shares"}),
    (["Link", "Mô tả video", "View", "Tim", "Lượt comment", "Lượt share"],
     {"title": "Mô tả video", "views": "View", "likes": "Tim", "comments": "Lượt comment",
      "shares": "Lượt share"}),
])
def test_vi_and_en_headers_map_each_to_one_field(headers, want):
    got = {t["field"]: t["header"] for t in match_targets(_tt()["fields"], headers,
                                                          exclude=["Link"])}
    assert got == want


# ── reading synthetic pages ──────────────────────────────────────────────────
def test_small_counts_exact_and_bound_to_the_target_not_the_decoy():
    read = read_page(_URL, _html("tiktok-video.html"), _tt())
    assert (read.target_id, read.anchor) == (_TARGET, "video")
    assert _values(read) == {"views": (479, False, ""), "likes": (13, False, ""),
                             "comments": (2, False, ""), "shares": (0, False, ""),
                             "title": ("Video mẫu khai trương #fyp", False, "")}


def test_large_counts_at_or_above_threshold_are_approx():
    read = read_page(_URL, _html("tiktok-video-large.html"), _tt())
    assert _values(read)["views"] == (418600, True, "")
    assert _values(read)["likes"] == (17000, True, "")
    assert _values(read)["comments"] == (571, False, "")
    assert _values(read)["shares"] == (1119, False, "")


def test_rounded_from_is_load_bearing_in_the_profile():
    stripped = copy.deepcopy(_tt())
    del stripped["anchors"][0]["values"]["likes"]["rounded_from"]
    read = read_page(_URL, _html("tiktok-video-large.html"), stripped)
    assert read.fields["likes"].approx is False  # without it 17000 would pass as exact


def test_caption_newlines_emoji_hashtags_are_one_line():
    read = read_page(_URL, _html("tiktok-video-caption.html"), _tt())
    assert read.fields["title"].value == "Săn deal cuối tuần 🔥 Giảm tới 50% 🎉 #fyp #xuhuong #deal"
    assert read.fields["title"].approx is False


def test_caption_starting_with_equals_is_kept_verbatim_for_the_writer_to_escape():
    read = read_page(_URL, _html("tiktok-video-formula.html"), _tt())
    assert read.fields["title"].value.startswith('=HYPERLINK("http://example.test")')


def test_meta_og_url_names_the_target_when_the_link_has_no_video_id():
    read = read_page("https://www.tiktok.com/t/abcdef/", _html("tiktok-video.html"), _tt())
    assert read.target_id == _TARGET and read.fields["views"].value == 479


def test_link_to_another_video_than_the_page_is_id_mismatch():
    with pytest.raises(PageReadError) as err:
        read_page("https://www.tiktok.com/@synthetic.shop/video/7100000000000000999",
                  _html("tiktok-video.html"), _tt())
    assert err.value.code == "id_mismatch"


def test_unavailable_video_is_a_page_level_failure_not_the_decoy():
    with pytest.raises(PageReadError) as err:
        read_page(_URL, _html("tiktok-video-unavailable.html"), _tt())
    assert err.value.code == "post_not_in_page"


def test_capture_on_the_sign_in_page_is_login_wall():
    with pytest.raises(PageReadError) as err:
        read_page(_URL, _html("tiktok-video-login.html"), _tt())
    assert err.value.code == "login_wall"


def test_engine_carries_no_tiktok_name():
    for name in ("engine.py", "frame.py", "__init__.py"):
        assert "tiktok" not in (_PKG / name).read_text(encoding="utf-8").lower(), name


# ── the 1-row frame (H4) through the canonical reader ────────────────────────
def _frame(monkeypatch, fixture: str) -> dict:
    body = (_FIX / fixture).read_bytes()
    monkeypatch.setattr(artifact_data, "resolve_artifact_bytes",
                        lambda store, key, **kw: (body, "text/html"))
    frame = artifact_data.load_download_frame(
        None, minio_key="runs/r1/dl/page.html", page_reader=_PID,
        map_row={"row_key": "r3", "values": {"url": _URL}})
    assert len(frame) == 1
    for name in _NUMBERS:
        assert str(frame[name].dtype) == "Int64"
    assert frame["title"].dtype == object
    return {c: (None if pd.isna(v := frame[c].iloc[0]) else (v.item() if hasattr(v, "item")
                                                              else v)) for c in frame.columns}


def test_frame_row_carries_text_title_and_approx_likes(monkeypatch):
    row = _frame(monkeypatch, "tiktok-video-large.html")
    assert (row["__row_key"], row["__read_status"]) == ("r3", "ok")
    assert (row["likes"], row["likes__approx"]) == (17000, True)
    assert (row["comments"], row["comments__approx"]) == (571, False)
    assert row["title"] == "Video mẫu nhiều lượt xem" and row["title__approx"] is False


def test_frame_row_failed_for_unavailable_video(monkeypatch):
    row = _frame(monkeypatch, "tiktok-video-unavailable.html")
    assert (row["__read_status"], row["__read_reason"]) == ("failed", "post_not_in_page")
    assert row["title"] is None and row["title__reason"] == "post_not_in_page"
