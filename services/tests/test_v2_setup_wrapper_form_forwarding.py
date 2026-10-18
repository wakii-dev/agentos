"""Hợp đồng: route bọc PHẢI chuyển tiếp mọi field ``Form``/``File`` của hàm nó gọi.

Vì sao cần một test ở tầng này (rules §0 thành phần Validation, §13.3.4 "sửa một
lần cho cả NHÓM"): ``services/api/routes_v2_setup_build.py`` có nhiều route *bọc*
một endpoint khác bằng cách **gọi nó như một hàm Python thường**::

    return await sample_columns(session_id, file=file, input_name=input_name, p=p)

FastAPI chỉ giải mặc định ``Form(...)`` / ``File(...)`` cho **route của chính nó**.
Khi gọi trực tiếp, tham số nào không được truyền sẽ giữ nguyên mặc định là
**chính đối tượng ``Form(...)``** — không phải chuỗi. Hậu quả đã gặp thật trên cụm
kind (2026-10-17, qua ingress ``https://agentos.test:8443``):

* ``POST /v2/setup/teach/{sid}/intake/sample-columns`` → ``AttributeError: 'Form'
  object has no attribute 'strip'`` ⇒ **500 cho MỌI lần nạp file mẫu từ Portal**
  (Dạy việc `lib/teachApi.ts::uploadSample` và wizard `WizardEntry.tsx`).
* ``POST /v2/setup/teach/{sid}/intake/infer-join`` → ``Form("")`` là **truthy** nên
  nhánh ``if left_source or right_source`` luôn chạy ⇒ 422 ``MIXED_SAMPLE_MODES``
  cho cả request chỉ gửi file. Sai mà KHÔNG có traceback (silent-wrong).

Test này soi AST toàn bộ ``services/api/*.py`` nên nó chặn **cả lớp lỗi**, kể cả
route bọc viết sau này — chứ không chỉ hai ca đã biết. Nó tất định, không cần DB,
không cần model.
"""
from __future__ import annotations

import ast
import pathlib

API_DIR = pathlib.Path(__file__).resolve().parents[1] / "api"

#: Hàm đánh dấu tham số lấy từ multipart/form — mặc định của chúng chỉ được
#: FastAPI giải khi hàm chạy như một route.
FORM_MARKERS = {"Form", "File"}


def _form_params(node: ast.AsyncFunctionDef | ast.FunctionDef) -> set[str]:
    """Tên các tham số có mặc định là ``Form(...)``/``File(...)``."""
    args = node.args
    positional = args.args
    defaults: list[ast.expr | None] = [None] * (len(positional) - len(args.defaults))
    defaults += list(args.defaults)
    pairs = list(zip(positional, defaults))
    pairs += list(zip(args.kwonlyargs, args.kw_defaults))
    names: set[str] = set()
    for arg, default in pairs:
        if (
            isinstance(default, ast.Call)
            and isinstance(default.func, ast.Name)
            and default.func.id in FORM_MARKERS
        ):
            names.add(arg.arg)
    return names


def _index_form_endpoints() -> dict[str, list[tuple[str, set[str]]]]:
    """``{tên hàm: [(file, {field form})]}`` cho mọi hàm có field Form/File."""
    index: dict[str, list[tuple[str, set[str]]]] = {}
    for path in sorted(API_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
                params = _form_params(node)
                if params:
                    index.setdefault(node.name, []).append((path.name, params))
    return index


def _dropped_form_fields() -> list[str]:
    """Mọi chỗ gọi-trực-tiếp làm RƠI một field Form/File của hàm được gọi."""
    index = _index_form_endpoints()
    findings: list[str] = []
    for path in sorted(API_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
                continue
            for owner, params in index.get(node.func.id, []):
                # Cùng file ⇒ là chính định nghĩa / đệ quy, không phải route bọc.
                if owner == path.name:
                    continue
                passed = {kw.arg for kw in node.keywords if kw.arg}
                missing = sorted(params - passed)
                if missing:
                    findings.append(
                        f"{path.name}:{node.lineno} gọi {owner}::{node.func.id} "
                        f"nhưng không truyền {missing} — mặc định sẽ là đối tượng "
                        f"Form/File, không phải giá trị"
                    )
    return findings


def test_wrapper_routes_forward_every_form_field() -> None:
    findings = _dropped_form_fields()
    assert findings == [], (
        "route bọc làm rơi field Form/File (xem docstring của file này):\n  "
        + "\n  ".join(findings)
    )


def test_detector_itself_catches_a_dropped_field() -> None:
    """Chốt rằng bộ dò ở trên THẬT SỰ phát hiện được lỗi — nếu không, test trên
    sẽ xanh vĩnh viễn và vô dụng (một "test luôn xanh" còn tệ hơn không có test).
    """
    source = """
from fastapi import File, Form, UploadFile

async def inner(a: str, file: UploadFile = File(...), sheet: str = Form("")) -> None:
    ...
"""
    wrapper = """
async def outer(a, file):
    return await inner(a, file=file)
"""
    inner_tree = ast.parse(source)
    inner_def = next(
        n for n in ast.walk(inner_tree)
        if isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef)) and n.name == "inner"
    )
    assert _form_params(inner_def) == {"file", "sheet"}

    call = next(n for n in ast.walk(ast.parse(wrapper)) if isinstance(n, ast.Call))
    passed = {kw.arg for kw in call.keywords if kw.arg}
    assert sorted(_form_params(inner_def) - passed) == ["sheet"]
