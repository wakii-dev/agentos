#!/usr/bin/env python3
"""JSON patches that make a pre-applied object's content EXACTLY the render (GitLab #2723).

deploy-prod.sh step 2 server-side-applies the ExternalSecrets (and the ConfigMap the migrate
hook reads) before helm does, and helm then co-owns the same fields. Server-side apply only
removes a field when NO manager owns it any more, so a key one deploy DROPS from a map
(``spec.target.template.data``, a ConfigMap's ``data``) stayed on the cluster while the atomic
list beside it (``spec.data``) was replaced: the ExternalSecret template then named a value
nothing read, ESO could not build the Secret, and eso-wait stopped the run before helm could
clean it up (prod 2026-12-03, ``anthropicApiKey: false``).

For every object of one rendered file this writes ``<out dir>/<stem>.<n>.patch.json``: one
JSON-patch ``add`` per top-level content field (everything but apiVersion / kind / metadata /
status). ``add`` on an existing member replaces it whole, whoever owns its keys. It prints one
line per object: ``<resource>\\t<name>\\t<patch file>`` (``<resource>`` = ``kind.group``).
Stdlib only (the prod runner has python3, maybe nothing else).

Usage: python3 -I scripts/deploy/lib/converge_patch.py <rendered.json> <out dir>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

NOT_CONTENT = frozenset({"apiVersion", "kind", "metadata", "status"})


def objects(doc: object) -> list[dict]:
    """The objects of a ``kubectl -o json`` document: one object, or the items of a List."""
    if isinstance(doc, dict) and doc.get("kind") == "List":
        doc = doc.get("items") or []
    items = doc if isinstance(doc, list) else [doc]
    if not all(isinstance(o, dict) for o in items):
        raise ValueError("a rendered document is not an object")
    return items


def resource(obj: dict) -> str:
    kind, api = obj.get("kind"), obj.get("apiVersion")
    if not kind or not api:
        raise ValueError("a rendered object has no kind/apiVersion")
    group = api.rpartition("/")[0]
    return f"{kind}.{group}" if group else kind


def patch_ops(obj: dict) -> list[dict]:
    return [{"op": "add", "path": "/" + key.replace("~", "~0").replace("/", "~1"), "value": obj[key]}
            for key in sorted(obj) if key not in NOT_CONTENT]


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    src, out = Path(argv[1]), Path(argv[2])
    try:
        items = objects(json.loads(src.read_text(encoding="utf-8")))
        rows = []
        for n, obj in enumerate(items):
            name = (obj.get("metadata") or {}).get("name")
            if not name:
                raise ValueError("a rendered object has no metadata.name")
            ops = patch_ops(obj)
            if not ops:
                raise ValueError(f"{resource(obj)}/{name} has no content field to converge")
            rows.append((resource(obj), name, out / f"{src.stem}.{n}.patch.json", ops))
    except (OSError, ValueError) as exc:
        print(f"converge_patch: {src}: {exc}", file=sys.stderr)
        return 1
    for res, name, path, ops in rows:
        path.write_text(json.dumps(ops), encoding="utf-8")
        print(f"{res}\t{name}\t{path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
