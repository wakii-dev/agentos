#!/usr/bin/env bash
# scripts/cowork-product-name.sh <channel> — the RAI Cowork app name for one release channel (#2748).
# The channel file apps/cowork/release-channels/<channel>.json may set `product_name` (ci: "RAI Cowork CI");
# absent = `productName` of apps/cowork/src-tauri/tauri.conf.json (prod: "RAI Cowork"). The macOS, iOS and
# Android build scripts pass it to tauri as productName; build.rs only allows the key, this script checks it.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ $# -eq 1 ] && [ -n "$1" ] || { echo "usage: cowork-product-name.sh <channel>" >&2; exit 2; }
python3 -I - "$ROOT/apps/cowork/release-channels/$1.json" "$ROOT/apps/cowork/src-tauri/tauri.conf.json" <<'PY'
import json, os, sys
channel_file, conf_file = sys.argv[1], sys.argv[2]
name = None
if os.path.isfile(channel_file):
    name = json.load(open(channel_file, encoding="utf-8")).get("product_name")
name = name or json.load(open(conf_file, encoding="utf-8"))["productName"]
if not isinstance(name, str) or not name.strip() or name.strip() != name:
    sys.exit("product_name_invalid: the app name must be a non-empty string without outer spaces")
print(name)
PY
