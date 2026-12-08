"""Stage-4 (vision) unit tests — V1 image extraction, V2 multimodal message build,
V3 vision routing in evaluate_rubric, V4 benchmark arm/delta bookkeeping.

Pure-logic / mocked network — NO real image fetch, NO LLM, NO real DB, NO customer
PII (all urls are SYNTHETIC ``https://s3-sgn10.fptcloud.com/...`` placeholders and
mocked httpx bytes). Standalone-runnable:

    PYTHONPATH=<repo> AGENTOPS_TEST_PG_URL=<dsn> \
        .venv/bin/python -m pytest services/tests/test_scoring_vision.py -n0 -q
"""
from __future__ import annotations

import base64

import pytest

from services.runtime.scoring import (
    aggregate,
    evaluate_rubric,
    extract_image_urls,
    pharma_chat_v1,
)

# A synthetic public-S3 url on the allowlisted host (NO real customer image).
_S3 = "https://s3-sgn10.fptcloud.com/fci-chatbot-frt-public/synthetic/photo.jpg"
_S3B = "https://s3-sgn10.fptcloud.com/fci-chatbot-frt-public/synthetic/rx.png"


# ── V1: extract_image_urls (parse / cap / skip) ──────────────────────────────


def test_extract_image_urls_parses_file_url_blob():
    conv = (
        f'[01:19:23] Customer: {{"type":"image","file_url":"{_S3}","file_name":"photo.jpg"}}\n'
        "[01:19:40] Worker: Dạ em xem ảnh ạ."
    )
    assert extract_image_urls(conv) == [_S3]


def test_extract_image_urls_accepts_url_key_and_orders_dedups():
    conv = (
        f'A: {{"type":"image","url":"{_S3}"}} '
        f'B: {{"type":"image","file_url":"{_S3B}"}} '
        f'C: {{"type":"image","file_url":"{_S3}"}}'  # duplicate of first
    )
    assert extract_image_urls(conv) == [_S3, _S3B]  # first-seen order, deduped


def test_extract_image_urls_skips_non_http_and_non_image():
    conv = (
        '{"type":"image","file_url":"data:image/png;base64,AAAA"} '  # not http → skip
        '{"type":"image","file_url":"/local/rel.jpg"} '             # relative → skip
        '{"type":"text","text":"hi"} '                              # not image → skip
        f'{{"type":"image","file_url":"{_S3}"}}'
    )
    assert extract_image_urls(conv) == [_S3]


def test_extract_image_urls_caps_max_images():
    blobs = " ".join(
        f'{{"type":"image","file_url":"https://s3-sgn10.fptcloud.com/fci-chatbot-frt-public/s/{i}.jpg"}}'
        for i in range(10)
    )
    assert len(extract_image_urls(blobs, max_images=3)) == 3


def test_extract_image_urls_empty_and_no_images():
    assert extract_image_urls("") == []
    assert extract_image_urls("[10:00] Worker: xin chào, no images here") == []


# ── V2: multimodal content builder (mocked httpx) ────────────────────────────


def _fake_httpx_get_factory(capture: dict, body: bytes = b"\xff\xd8\xffJPEGBYTES",
                            content_type: str = "image/jpeg"):
    """A stand-in ``httpx.Client`` whose ``.stream`` yields canned image bytes (no
    network). Records the fetched url so tests can assert the fetch happened. Mirrors
    the streaming contract of :func:`image_fetch.fetch_image_bytes`
    (``client.stream("GET", url)`` → ctx-mgr resp with ``.iter_bytes()``)."""
    class _StreamResp:
        def __init__(self):
            self.headers = {"content-type": content_type}  # no content-length → exercise the streamed cap

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def raise_for_status(self):
            return self

        def iter_bytes(self, *a, **k):
            yield body

    class _Client:
        def __init__(self, *a, **k):
            capture.setdefault("init", []).append(k)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def stream(self, method, url):
            capture.setdefault("urls", []).append(url)
            return _StreamResp()

    return _Client


def test_openai_content_inline_base64_for_ollama(monkeypatch):
    from services.runtime.ai.llm_openai_compat import invoke_openai_compat

    post_cap: dict = {}
    fetch_cap: dict = {}
    # One fake httpx.Client serves BOTH the chat POST and the image GET (image_fetch
    # and llm_openai_compat share the same httpx module object).
    monkeypatch.setattr("services.runtime.ai.llm_openai_compat.httpx.Client",
                        _post_client_factory(post_cap, fetch_cap))

    text, usage, raw = invoke_openai_compat(
        base_url="http://localhost:11434/v1", model="qwen2.5vl:7b",
        system_prompt="sys", user_prompt="judge this",
        images=[_S3], image_mode="auto",
    )
    msgs = post_cap["json"]["messages"]
    user = next(m for m in msgs if m["role"] == "user")
    assert isinstance(user["content"], list)
    parts = user["content"]
    assert parts[0] == {"type": "text", "text": "judge this"}
    img = parts[1]
    assert img["type"] == "image_url"
    # ollama (local, auto) → inlined base64 data URI, NOT the raw url.
    assert img["image_url"]["url"].startswith("data:image/jpeg;base64,")
    decoded = base64.b64decode(img["image_url"]["url"].split(",", 1)[1])
    assert decoded == b"\xff\xd8\xffJPEGBYTES"
    assert fetch_cap["urls"] == [_S3]  # the image WAS fetched


def test_openai_content_url_passthrough_for_remote_vllm(monkeypatch):
    from services.runtime.ai.llm_openai_compat import invoke_openai_compat

    post_cap: dict = {}
    fetch_cap: dict = {}
    monkeypatch.setattr(
        "services.runtime.ai.llm_openai_compat.httpx.Client",
        _post_client_factory(post_cap, fetch_cap),
    )
    text, usage, raw = invoke_openai_compat(
        base_url="http://vllm-vl.svc.cluster.local:8000/v1", model="Qwen2.5-VL",
        system_prompt="sys", user_prompt="judge", images=[_S3], image_mode="auto",
    )
    user = next(m for m in post_cap["json"]["messages"] if m["role"] == "user")
    img = user["content"][1]
    # remote endpoint (auto) → url passthrough, NO fetch performed.
    assert img["image_url"]["url"] == _S3
    assert "urls" not in fetch_cap  # no image fetch happened


def test_openai_text_path_unchanged_without_images(monkeypatch):
    from services.runtime.ai.llm_openai_compat import invoke_openai_compat

    post_cap: dict = {}
    monkeypatch.setattr(
        "services.runtime.ai.llm_openai_compat.httpx.Client",
        _post_client_factory(post_cap, {}),
    )
    invoke_openai_compat(base_url="http://localhost:11434/v1", model="qwen",
                         system_prompt="sys", user_prompt="hi")  # images=None
    user = next(m for m in post_cap["json"]["messages"] if m["role"] == "user")
    assert user["content"] == "hi"  # plain string content, UNCHANGED


def test_anthropic_image_blocks_base64(monkeypatch):
    from services.runtime.ai import image_fetch

    # Mock the fetch so no network: url → canned bytes.
    monkeypatch.setattr(image_fetch, "fetch_image_bytes",
                        lambda url: (b"PNGBYTES", "image/png"))
    blocks = image_fetch.build_anthropic_image_blocks([_S3])
    assert len(blocks) == 1
    b = blocks[0]
    assert b["type"] == "image"
    assert b["source"]["type"] == "base64" and b["source"]["media_type"] == "image/png"
    assert base64.b64decode(b["source"]["data"]) == b"PNGBYTES"


# ── V2 security: SSRF host allowlist ─────────────────────────────────────────


def test_image_fetch_ssrf_guard_rejects_internal_host(monkeypatch):
    import httpx

    from services.runtime.ai import image_fetch

    # If the guard fails, this would be called and blow up (proves no fetch on reject).
    def _boom(*a, **k):
        raise AssertionError("must NOT fetch a non-allowlisted internal host")

    monkeypatch.setattr(httpx, "Client", _boom)
    assert image_fetch.fetch_image_bytes("http://169.254.169.254/latest/meta-data") is None
    assert image_fetch.fetch_image_bytes("http://agentos-api.ho-agentos.svc:8000/x.jpg") is None
    assert image_fetch.fetch_image_bytes("ftp://s3-sgn10.fptcloud.com/x.jpg") is None
    # https-only: cleartext http to an ALLOWLISTED host is still rejected (no downgrade).
    assert image_fetch.fetch_image_bytes("http://s3-sgn10.fptcloud.com/x.jpg") is None
    # label-boundary match: a look-alike host that only *ends with* the suffix text
    # (no dot boundary) must NOT be treated as allowlisted.
    assert image_fetch.fetch_image_bytes("https://evilfptcloud.com/x.jpg") is None
    # private RFC1918 + IP literals are rejected (never match the public suffix).
    assert image_fetch.fetch_image_bytes("https://10.0.0.5/x.jpg") is None
    assert image_fetch.fetch_image_bytes("https://192.168.1.1/x.jpg") is None


def test_image_fetch_size_cap(monkeypatch):
    import httpx

    from services.runtime.ai import image_fetch

    monkeypatch.setenv("AGENTOS_IMAGE_MAX_BYTES", "4")
    cap: dict = {}
    monkeypatch.setattr(httpx, "Client", _fake_httpx_get_factory(cap, body=b"toolongbytes"))
    assert image_fetch.fetch_image_bytes(_S3) is None  # 12 bytes > 4 cap → skipped


def test_data_uri_image_is_decoded_locally_never_fetched(monkeypatch):
    """#1120: an image the server already holds (OCR page render) travels as a data URI —
    decoded in-process, no network, so no backend→backend hop over a public S3 host."""
    import httpx

    from services.runtime.ai import image_fetch

    def _boom(*a, **k):
        raise AssertionError("a data: image must NOT trigger a network fetch")

    monkeypatch.setattr(httpx, "Client", _boom)
    raw = b"\xff\xd8\xff\xe0synthetic-jpeg"
    uri = "data:image/jpeg;base64," + base64.b64encode(raw).decode()
    assert image_fetch.fetch_image_bytes(uri) == (raw, "image/jpeg")
    assert image_fetch.can_deliver_image(uri) is True
    # Anthropic path inlines it; OpenAI path passes it through unchanged in every mode
    assert image_fetch.build_anthropic_image_blocks([uri])[0]["source"]["data"] == \
        base64.b64encode(raw).decode()
    for mode in ("auto", "inline", "url"):
        parts = image_fetch.build_openai_image_parts(
            [uri], image_mode=mode, base_url="http://10.206.137.95:8090/v1")
        assert parts == [{"type": "image_url", "image_url": {"url": uri}}]


@pytest.mark.parametrize("uri", [
    "data:text/html;base64,PGgxPmhpPC9oMT4=",          # not an image type
    "data:image/svg+xml;base64,PHN2Zy8+",               # svg not accepted
    "data:image/jpeg,not-base64",                       # not base64-encoded
    "data:image/jpeg;base64,***",                       # invalid base64
    "data:image/jpeg;base64,",                          # empty payload
])
def test_data_uri_rejects_non_image_or_malformed(uri):
    from services.runtime.ai import image_fetch

    assert image_fetch.decode_image_data_uri(uri) is None
    assert image_fetch.can_deliver_image(uri) is False


def test_data_uri_respects_the_size_cap(monkeypatch):
    from services.runtime.ai import image_fetch

    monkeypatch.setenv("AGENTOS_IMAGE_MAX_BYTES", "8")
    uri = "data:image/png;base64," + base64.b64encode(b"x" * 64).decode()
    assert image_fetch.decode_image_data_uri(uri) is None
    assert image_fetch.can_deliver_image(uri) is False


# ── V3: evaluate_rubric routes to the vision tier when images present ─────────


class _RecordingSvc:
    """Stand-in LLMService that records the tier + images of the complete() call and
    returns a canned full-marks judgement."""
    def __init__(self):
        self.last = None

    def complete(self, **kwargs):
        self.last = kwargs

        class _R:
            text = (
                '{"intent":"tu_van_mua","per_step":{"buoc1":{"score":1},"buoc2":{"score":2},'
                '"buoc3":{"score":2},"buoc4":{"score":2},"xu_ly_tinh_huong":{"score":3}},'
                '"communication_deduction":0,"critical_pct":0,"critical_reason":""}'
            )
        return _R()


def test_evaluate_routes_to_vision_tier_with_images(monkeypatch):
    monkeypatch.setenv("AGENTOS_SCORING_VISION_ENABLED", "true")
    r = pharma_chat_v1()
    svc = _RecordingSvc()
    conv = f'[10:00] Customer: {{"type":"image","file_url":"{_S3}"}} cần mua thuốc'
    evaluate_rubric(conv, r, tier="standard", vision_tier="vision", service=svc)
    # routed to the vision tier WITH the image url attached
    assert svc.last["model_tier"] == "vision"
    assert svc.last["images"] == [_S3]


def test_evaluate_sends_the_vision_budget_from_the_settings(monkeypatch):
    """ocr-core-quality R-2: an image judgement carries ``image_tokens`` chosen by
    ``image_budget`` (pixels unknown ⇒ the regular budget); a text one carries none."""
    from services.runtime.ai import image_budget

    monkeypatch.setenv("AGENTOS_SCORING_VISION_ENABLED", "true")
    sizes: list = []
    monkeypatch.setattr(image_budget, "image_tokens_for",
                        lambda size, store=None: sizes.append(size) or 560)
    svc = _RecordingSvc()
    conv = f'[10:00] Customer: {{"type":"image","file_url":"{_S3}"}} cần mua thuốc'
    evaluate_rubric(conv, pharma_chat_v1(), tier="standard", service=svc)
    assert (svc.last["image_tokens"], sizes) == (560, [None])
    evaluate_rubric("[10:00] Customer: không có ảnh", pharma_chat_v1(), service=svc)
    assert svc.last["image_tokens"] is None


def test_evaluate_text_path_when_no_images(monkeypatch):
    monkeypatch.setenv("AGENTOS_SCORING_VISION_ENABLED", "true")
    r = pharma_chat_v1()
    svc = _RecordingSvc()
    evaluate_rubric("[10:00] Customer: cần mua thuốc, không có ảnh", r,
                    tier="standard", service=svc)
    assert svc.last["model_tier"] == "standard"  # text tier
    assert svc.last["images"] is None            # no images → text path UNCHANGED


def test_evaluate_vision_disabled_uses_text_tier(monkeypatch):
    monkeypatch.setenv("AGENTOS_SCORING_VISION_ENABLED", "false")
    r = pharma_chat_v1()
    svc = _RecordingSvc()
    conv = f'{{"type":"image","file_url":"{_S3}"}}'
    evaluate_rubric(conv, r, tier="standard", service=svc)
    assert svc.last["model_tier"] == "standard"  # gate off → text tier despite image
    assert svc.last["images"] is None


def test_evaluate_use_vision_false_forces_text(monkeypatch):
    monkeypatch.setenv("AGENTOS_SCORING_VISION_ENABLED", "true")
    r = pharma_chat_v1()
    svc = _RecordingSvc()
    conv = f'{{"type":"image","file_url":"{_S3}"}}'
    evaluate_rubric(conv, r, tier="standard", service=svc, use_vision=False)
    assert svc.last["model_tier"] == "standard"  # benchmark text arm: images ignored
    assert svc.last["images"] is None


# ── V3: vision tier resolves to the VL model by config ───────────────────────


def test_vision_tier_config_default_is_anthropic_optin_ollama_vl(monkeypatch):
    for k in ("LLM_PROVIDER_VISION", "LLM_MODEL_VISION", "LLM_BASE_URL_VISION"):
        monkeypatch.delenv(k, raising=False)
    from services.api.config import get_llm_tier_config

    # PROD-SAFE default: vision resolves to a Claude model that accepts image blocks.
    cfg = get_llm_tier_config("vision")
    assert cfg["provider"] == "anthropic"
    assert cfg["model"] == "claude-sonnet-4-6"
    assert cfg["base_url"] == ""
    assert cfg["image_mode"] == "auto"

    # OPT-IN: a self-hosted VL model (ollama qwen2.5vl / in-cluster vLLM-VL) via config.
    monkeypatch.setenv("LLM_PROVIDER_VISION", "openai_compat")
    vl = get_llm_tier_config("vision")
    assert vl["provider"] == "openai_compat"
    assert vl["model"] == "qwen2.5vl:7b"
    assert vl["base_url"] == "http://localhost:11434/v1"


def test_vision_model_swap_is_config_only(monkeypatch):
    # V-exit-gate 5: LLM_MODEL_VISION override changes the model with NO code change.
    monkeypatch.setenv("LLM_MODEL_VISION", "gemma4-vl:latest")
    from services.api.config import get_llm_tier_config

    assert get_llm_tier_config("vision")["model"] == "gemma4-vl:latest"


# ── V4: benchmark arm/delta bookkeeping (mocked judge) ───────────────────────


def test_vision_bench_delta_and_skips_no_image_cases():
    from services.runtime.ai.eval.qa_scoring_bakeoff import BakeoffCase
    from services.runtime.ai.eval.qa_vision_bench import run_vision_bench

    def _mock_eval(text, rubric, *, tier="standard", vision_tier="vision",
                   use_vision=None, service=None, **kw):
        # vision arm reads the image → full marks; text arm misses buoc3 (photo-only).
        if use_vision:
            per = {s.id: {"score": s.max} for s in rubric.steps}
        else:
            per = {s.id: {"score": (0.0 if s.id == "buoc3" else s.max)} for s in rubric.steps}
        return {"intent": "tu_van_mua", "per_step": per,
                "communication_deduction": 0.0, "critical_pct": 0.0, "critical_reason": ""}

    cases = [
        BakeoffCase(case_id="img1", text=f'{{"type":"image","file_url":"{_S3}"}} mua thuốc'),
        BakeoffCase(case_id="noimg", text="chỉ có chữ, không ảnh"),
    ]
    rows = run_vision_bench(pharma_chat_v1(), cases, text_tier="standard",
                            vision_tier="vision", evaluate_fn=_mock_eval)
    assert len(rows) == 1  # the no-image case is skipped
    row = rows[0]
    assert row.case_id == "img1" and row.n_images == 1
    # applicable tu_van_mua steps: buoc1(1)+buoc2(2)+buoc3(2)+buoc4(2)+xu_ly(3)=10
    assert row.vision_total == 10.0
    assert row.text_total == 8.0  # missed buoc3 (2 pts) the text model couldn't read
    assert row.delta == 2.0


def test_score_arm_captures_error():
    from services.runtime.ai.eval.qa_vision_bench import run_vision_bench
    from services.runtime.ai.eval.qa_scoring_bakeoff import BakeoffCase

    def _boom(*a, **k):
        raise RuntimeError("llm down")

    cases = [BakeoffCase(case_id="img1", text=f'{{"type":"image","file_url":"{_S3}"}}')]
    rows = run_vision_bench(pharma_chat_v1(), cases, evaluate_fn=_boom)
    assert rows[0].text_error and rows[0].vision_error
    assert rows[0].text_total == 0.0 and rows[0].vision_total == 0.0


# ── helper: a POST-capturing httpx.Client that ALSO serves image fetches ─────


def _post_client_factory(post_cap: dict, fetch_cap: dict):
    """A single fake ``httpx.Client`` used for BOTH the chat POST and the image GET
    inside invoke_openai_compat (the image fetch happens via image_fetch's own
    httpx.Client, which this patch also replaces). ``.post`` records the payload and
    returns a canned completion; ``.get`` records the url and returns canned bytes."""
    class _PostResp:
        def raise_for_status(self):
            return self

        def json(self):
            return {"choices": [{"message": {"content": "{}"}}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1}}

    class _GetResp:
        headers = {"content-type": "image/jpeg"}  # no content-length → streamed cap path

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def raise_for_status(self):
            return self

        def iter_bytes(self, *a, **k):
            yield b"\xff\xd8\xffJPEGBYTES"

    class _Client:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, json=None, headers=None):
            post_cap["url"] = url
            post_cap["json"] = json
            post_cap["headers"] = headers
            return _PostResp()

        def stream(self, method, url):
            fetch_cap.setdefault("urls", []).append(url)
            return _GetResp()

    return _Client
