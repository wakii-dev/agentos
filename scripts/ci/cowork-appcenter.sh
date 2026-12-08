#!/usr/bin/env bash
# scripts/ci/cowork-appcenter.sh — stage '4 · App Center' of the Jenkins job cowork-release-ci (agent MacStudio-iOS-Agent),
# and the App Center stage of the iOS and Android jobs.
# B 2026-11-23: the ci channel is distributed through the company App Center, like the mobile job
# oneclickv4-mobile-build does for mRSA. macOS sends the .dmg of the signed app (cowork-macos-build.sh), Windows the
# signed setup.exe: each goes up as the file itself, so users download that file (#2748).
#
#   cowork-appcenter.sh --plan   validate the inputs and print the planned calls. NO network, no secret.
#   cowork-appcenter.sh          the real upload
#
# ENV (all by name only, nothing is echoed):
#   COWORK_APPCENTER_URL      base URL of the App Center (http:// or https://). Held outside the repo (P7).
#   COWORK_APPCENTER_APP_ID   AppId   COWORK_APPCENTER_OS_ID   OsId   (job parameters, no default)
#   BUILD_NUMBER              Jenkins build number = VersionCode (integer)
#   COWORK_RELEASE_NOTES      optional, default "RAI Cowork <version> (<7-char commit>)"
#   COWORK_APPCENTER_FORCE    0 (default) | 1  -> IsForce / isForce / isShowPopup / isShowHeader
#   COWORK_APPCENTER_EXTRA_APP_IDS  optional, comma-separated AppIds that get THE SAME uploaded file registered too
#                             (#2828: the ICT app next to the Long Chau one). Empty = only COWORK_APPCENTER_APP_ID.
#   COWORK_APPCENTER_ARTIFACT macos (default) = rai-cowork-<version>-aarch64.dmg (jobs cowork-release-{ci,prod})
#                             ios = rai-cowork-<version>-ios.ipa (jobs cowork-release-{ci,prod}-ios, #2710)
#                             android = rai-cowork-<version>-android.apk (jobs cowork-release-{ci,prod}-android,
#                             #2748); a real upload also needs cert_verified in out/android-build-evidence.json
#                             windows = rai-cowork-<version>-x64-setup.exe (jobs Windows-cowork-release-{ci,prod},
#                             #2462 T-9); a real upload needs its .manifest.json to say Authenticode Valid, the same
#                             sha256, COWORK_RELEASE_CHANNEL and HEAD (else appcenter_windows_unverified)
#   COWORK_OUT_DIR            default ./out (reads that artifact, writes appcenter-evidence.json)
#
# Calls (same two headers on each: accept: application/json, X-Requested-With: XMLHttpRequest).
# Link mode (ios, android):
#   1 GET  <base>/api/v1/distribute/link?AppId&OsId&VersionName&VersionCode  -> {link, path}   (retried)
#   2 PUT  <link> octet-stream (.apk: vnd.android.package-archive), success = HTTP 200 exactly (retried)
#   3 POST <base>/api/v2/version  multipart PathFileS3 ReleaseNotes VersionName VersionCode OsId AppId IsForce -> {id}
# File mode (macos, windows): distribute/link names every non-iOS file `.apk`; api/v1/version stores the upload under
# apps/<slug>/<VersionName>/<VersionCode><extension of the file sent>, so users download the .dmg / .exe (#2748):
#   3 POST <base>/api/v1/version  multipart File(.dmg|.exe) ReleaseNotes VersionName VersionCode OsId AppId IsForce -> {id}
# Both modes:
#   4 PUT  <base>/api/v1/version/status/<id>  {"isForce","isShowPopup","isShowHeader"}
# Each extra AppId (after the main 4 succeeded), with the path of the file already stored:
#   (file mode) 5 GET <base>/api/v1/link/dowload/<main id> -> {url}  pre-signed download URL (masked like `link`);
#               PathFileS3 = its object key (bucket segment of a path-style URL dropped); a `pathFileS3` in the
#               answer of 3 is used instead when present
#   3x POST <base>/api/v2/version  multipart PathFileS3=<that path> ... AppId=<extra> -> {id}
#   4x PUT  <base>/api/v1/version/status/<extra id>  (same booleans)
# Calls 3 and 4 (and 3x, 4x) are never retried (a retried POST would register a duplicate version).
# The log shows each call's request (method, URL, headers, body) and response (HTTP status, headers, body) (#2742).
# The pre-signed `link` is a secret: it is only ever handed to curl through a process-substitution config
# (-K <(...)), never in argv, never in a log (call 1's `link` field and call 2's URL are masked), never in the
# evidence. Never `set -x`.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT_DIR="${COWORK_OUT_DIR:-$REPO_ROOT/out}"
PLAN=0

die() { printf ' ✗ %s\n' "$*" >&2; exit 1; }
say() { printf ' · %s\n' "$*"; }

for arg in "$@"; do
  case "$arg" in
    --plan) PLAN=1 ;;
    *) die "unknown argument: $arg" ;;
  esac
done

# ── inputs ───────────────────────────────────────────────────────────────────
BASE="${COWORK_APPCENTER_URL:-}"
APP_ID="${COWORK_APPCENTER_APP_ID:-}"
OS_ID="${COWORK_APPCENTER_OS_ID:-}"
FORCE="${COWORK_APPCENTER_FORCE:-0}"
CODE="${BUILD_NUMBER:-}"

[ -n "$BASE" ] || die "appcenter_url_unset: COWORK_APPCENTER_URL is empty (job parameter)"
case "$BASE" in
  http://*|https://*) ;;
  *) die "appcenter_url_invalid: COWORK_APPCENTER_URL must start with http:// or https://" ;;
esac
case "$BASE" in
  *[[:space:]\"\\]*) die "appcenter_url_invalid: COWORK_APPCENTER_URL has a space, quote or backslash" ;;
esac
BASE="${BASE%/}"
[ -n "$APP_ID" ] || die "appcenter_app_id_unset: COWORK_APPCENTER_APP_ID is empty (job parameter)"
[ -n "$OS_ID" ] || die "appcenter_os_id_unset: COWORK_APPCENTER_OS_ID is empty (job parameter)"
case "$APP_ID" in *[!A-Za-z0-9_-]*) die "appcenter_app_id_unset: COWORK_APPCENTER_APP_ID must match [A-Za-z0-9_-]+" ;; esac
case "$OS_ID" in *[!A-Za-z0-9_-]*) die "appcenter_os_id_unset: COWORK_APPCENTER_OS_ID must match [A-Za-z0-9_-]+" ;; esac
case "$CODE" in
  ''|*[!0-9]*) die "appcenter_version_invalid: BUILD_NUMBER (VersionCode) must be an integer" ;;
esac
EXTRA_IDS=()
IFS=',' read -r -a _extra <<<"${COWORK_APPCENTER_EXTRA_APP_IDS:-}"
for x in ${_extra[@]+"${_extra[@]}"}; do
  x="${x//[[:space:]]/}"
  [ -n "$x" ] || continue
  case "$x" in *[!A-Za-z0-9_-]*) die "appcenter_extra_app_id_invalid: COWORK_APPCENTER_EXTRA_APP_IDS entries must match [A-Za-z0-9_-]+" ;; esac
  [ "$x" != "$APP_ID" ] || die "appcenter_extra_app_id_invalid: $x is COWORK_APPCENTER_APP_ID itself"
  for y in ${EXTRA_IDS[@]+"${EXTRA_IDS[@]}"}; do
    [ "$x" != "$y" ] || die "appcenter_extra_app_id_invalid: $x is listed twice"
  done
  EXTRA_IDS+=("$x")
done
case "$FORCE" in
  0) FORCE_JSON=false ;;
  1) FORCE_JSON=true ;;
  *) die "appcenter_version_invalid: COWORK_APPCENTER_FORCE must be 0 or 1" ;;
esac

# The one file this run uploads: the macOS .dmg of the signed app, the iOS .ipa (signed In-House), the Android
# .apk (signed release) or the Windows NSIS installer (Authenticode, USB token).
ARTIFACT="${COWORK_APPCENTER_ARTIFACT:-macos}"
case "$ARTIFACT" in
  macos) ART_SUFFIX="-aarch64.dmg" ;;
  ios) ART_SUFFIX="-ios.ipa" ;;
  android) ART_SUFFIX="-android.apk" ;;
  windows) ART_SUFFIX="-x64-setup.exe" ;;
  *) die "appcenter_artifact_invalid: COWORK_APPCENTER_ARTIFACT must be macos, ios, android or windows" ;;
esac
# The App Center signs the upload link for the file's type: an .apk must go up as an Android package (what the
# mobile jobs send), anything else as a byte stream. The wrong type is a 403 AccessDenied from S3 (#2748 build #7).
# Re-decided from the path the link answer names (below).
UPLOAD_TYPE=application/octet-stream
[ "$ARTIFACT" != android ] || UPLOAD_TYPE=application/vnd.android.package-archive
# How the file reaches the App Center. `link` (iOS, Android): pre-signed S3 link + POST api/v2/version with the path.
# `file` (macOS, Windows): POST api/v1/version with the file itself (multipart `File`), so the App Center stores it
# with its own extension (.dmg, .exe) instead of the `.apk` path distribute/link hands to every non-iOS OS (#2748).
UPLOAD_MODE=link
FILE_TYPE=""
case "$ARTIFACT" in
  macos) UPLOAD_MODE=file; FILE_TYPE=application/x-apple-diskimage ;;
  windows) UPLOAD_MODE=file; FILE_TYPE=application/vnd.microsoft.portable-executable ;;
esac
UPFILE=""
for f in "$OUT_DIR"/rai-cowork-*"$ART_SUFFIX"; do
  if [ -f "$f" ]; then
    [ -z "$UPFILE" ] || die "appcenter_zip_missing: more than one rai-cowork-*$ART_SUFFIX in $OUT_DIR"
    UPFILE="$f"
  fi
done
[ -n "$UPFILE" ] || die "appcenter_zip_missing: no $OUT_DIR/rai-cowork-<version>$ART_SUFFIX (the build stage makes it)"
UPFILE_NAME="$(basename "$UPFILE")"
VERSION="${UPFILE_NAME#rai-cowork-}"
VERSION="${VERSION%"$ART_SUFFIX"}"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] \
  || die "appcenter_version_invalid: version '$VERSION' taken from $UPFILE_NAME is not x.y.z"
# curl --form reads `;` and `,` in `File=@<path>` as separators: such a path would send another file or none.
case "$UPLOAD_MODE:$UPFILE" in
  file:*[\;,\"]*) die "appcenter_zip_missing: $UPFILE has a ';', ',' or quote that curl --form cannot send" ;;
esac
# iOS / Android: VersionCode must be the CFBundleVersion / versionCode inside the file (the build wrote it in its
# evidence). A stage restart runs with a new BUILD_NUMBER over the old file; that pair must not reach App Center.
CERT_VERIFIED=""
if [ "$ARTIFACT" = ios ] || [ "$ARTIFACT" = android ]; then
  EVIDENCE="$OUT_DIR/$ARTIFACT-build-evidence.json"
  BUILT="$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))["build_number"])' \
    "$EVIDENCE" 2>/dev/null)" \
    || die "appcenter_build_mismatch: no readable $EVIDENCE next to the $ART_SUFFIX"
  [ "$BUILT" = "$CODE" ] \
    || die "appcenter_build_mismatch: the $ART_SUFFIX was built as $BUILT, this run's BUILD_NUMBER is $CODE (rebuild, do not restart stage 3 alone)"
  if [ "$ARTIFACT" = android ]; then
    CERT_VERIFIED="$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1])).get("cert_verified") is True)' \
      "$EVIDENCE" 2>/dev/null || echo False)"
  fi
fi

# Windows: the installer does not carry the build number, so its manifest (cowork-windows-build.sh) does. Same
# rule as iOS for the build number; the signature, bytes, channel and commit must match for a real upload.
WIN_UNVERIFIED=""
if [ "$ARTIFACT" = windows ]; then
  MANIFEST="$UPFILE.manifest.json"
  [ -f "$MANIFEST" ] || die "appcenter_build_mismatch: no $(basename "$MANIFEST") next to the installer"
  WIN_CHECK="$(python3 -I -c '
import hashlib, json, sys
manifest, exe, channel, head = sys.argv[1:5]
try:
    m = json.load(open(manifest, encoding="utf-8"))
except Exception:
    print("build="); print("why=manifest unreadable"); sys.exit(0)
h = hashlib.sha256()
with open(exe, "rb") as f:
    for chunk in iter(lambda: f.read(1 << 20), b""):
        h.update(chunk)
why = []
if (m.get("authenticode") or {}).get("status") != "Valid":
    why.append("not Authenticode-signed (a COWORK_WINDOWS_SIGN=0 build check?)")
if m.get("sha256") != h.hexdigest():
    why.append("sha256 differs from the installer")
if not channel or m.get("channel") != channel:
    why.append("channel %s is not the job channel %s" % (m.get("channel"), channel or "<unset>"))
if not head or m.get("commit") != head:
    why.append("built from another commit")
b = m.get("build_number")
print("build=%s" % ("" if b is None else b))
print("why=%s" % "; ".join(why))' "$MANIFEST" "$UPFILE" "${COWORK_RELEASE_CHANNEL:-}" \
      "$(git -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null || true)" 2>/dev/null)" \
    || die "appcenter_build_mismatch: could not read $(basename "$MANIFEST")"
  BUILT="$(printf '%s\n' "$WIN_CHECK" | sed -n 's/^build=//p')"
  WIN_UNVERIFIED="$(printf '%s\n' "$WIN_CHECK" | sed -n 's/^why=//p')"
  [ "$BUILT" = "$CODE" ] \
    || die "appcenter_build_mismatch: the installer was built as ${BUILT:-<no build number>}, this run's BUILD_NUMBER is $CODE (rebuild, do not restart the App Center stage alone)"
fi

COMMIT="$(git -C "$REPO_ROOT" rev-parse --short=7 HEAD 2>/dev/null || true)"
NOTES="${COWORK_RELEASE_NOTES:-RAI Cowork $VERSION (${COMMIT:-unknown})}"
UPFILE_SHA="$(shasum -a 256 "$UPFILE" | cut -d' ' -f1)"

# ── --plan: nothing leaves this machine ──────────────────────────────────────
if [ "$PLAN" = 1 ]; then
  say "plan (no network): App Center upload of $UPFILE_NAME"
  say "version $VERSION, version code $CODE, app id $APP_ID, os id $OS_ID, force $FORCE_JSON"
  say "file sha256 $UPFILE_SHA"
  [ "$CERT_VERIFIED" != False ] \
    || say "android_cert_sha256_unset: the .apk's certificate was not checked against COWORK_ANDROID_CERT_SHA256; a real upload refuses it"
  [ -z "$WIN_UNVERIFIED" ] || say "appcenter_windows_unverified: $WIN_UNVERIFIED; a real upload refuses it"
  if [ "$UPLOAD_MODE" = link ]; then
    say "1 GET  <COWORK_APPCENTER_URL>/api/v1/distribute/link?AppId=$APP_ID&OsId=$OS_ID&VersionName=$VERSION&VersionCode=$CODE"
    say "2 PUT  <pre-signed link> $UPFILE_NAME ($UPLOAD_TYPE, expect HTTP 200)"
    say "3 POST <COWORK_APPCENTER_URL>/api/v2/version (PathFileS3, ReleaseNotes, VersionName, VersionCode, OsId, AppId, IsForce=$FORCE_JSON)"
  else
    say "3 POST <COWORK_APPCENTER_URL>/api/v1/version (File=$UPFILE_NAME as $FILE_TYPE, ReleaseNotes, VersionName, VersionCode, OsId, AppId, IsForce=$FORCE_JSON)"
  fi
  say "4 PUT  <COWORK_APPCENTER_URL>/api/v1/version/status/<id> (isForce, isShowPopup, isShowHeader = $FORCE_JSON)"
  for x in ${EXTRA_IDS[@]+"${EXTRA_IDS[@]}"}; do
    say "extra app id $x: the same stored file, registered again"
    if [ "$UPLOAD_MODE" = file ]; then
      say "  5 GET  <COWORK_APPCENTER_URL>/api/v1/link/dowload/<id> -> PathFileS3 = object key of its url (url not printed)"
    fi
    say "  3 POST <COWORK_APPCENTER_URL>/api/v2/version (PathFileS3 of the main version, ReleaseNotes, VersionName, VersionCode, OsId, AppId=$x, IsForce=$FORCE_JSON)"
    say "  4 PUT  <COWORK_APPCENTER_URL>/api/v1/version/status/<id> (isForce, isShowPopup, isShowHeader = $FORCE_JSON)"
  done
  exit 0
fi

# Android: only an .apk whose signing certificate matched the expected SHA-256 is published (R-21d).
[ "$CERT_VERIFIED" != False ] \
  || die "android_cert_sha256_unset: android-build-evidence.json has no verified certificate (COWORK_ANDROID_CERT_SHA256 unset at build time); not published"
# Windows: only an installer the build signed and verified, for this channel and commit, is published.
[ -z "$WIN_UNVERIFIED" ] || die "appcenter_windows_unverified: $WIN_UNVERIFIED; not published"
command -v curl >/dev/null || die "appcenter_link_failed: curl is not on PATH"
command -v python3 >/dev/null || die "appcenter_link_failed: python3 is not on PATH"

H1='accept: application/json'
H2='X-Requested-With: XMLHttpRequest'
WORK="$(mktemp -d "${TMPDIR:-/tmp}/cowork-appcenter.XXXXXX")"
trap 'rm -rf "${WORK:-}"' EXIT

json_field() {  # json_field <key> (body on stdin) -> value or empty; never fails
  python3 -I -c 'import json,sys
try:
    d = json.load(sys.stdin)
    v = d.get(sys.argv[1]) if isinstance(d, dict) else None
except Exception:
    v = None
print("" if v is None else v)' "$1" 2>/dev/null || true
}

write_evidence() {  # write_evidence <s3 path> <version id> <status_set true|false>; extras from $WORK/extra.tsv
  mkdir -p "$OUT_DIR"
  python3 -I -c 'import json,os,sys,datetime
a = sys.argv
extra = []
if os.path.exists(a[12]):
    for ln in open(a[12]).read().splitlines():
        app, vid, st = ln.split("\t")
        extra.append({"app_id": app, "version_id": vid, "status_set": st == "true"})
json.dump({"version": a[2], "version_code": int(a[3]), "app_id": a[4], "os_id": a[5], "s3_path": a[6],
           "zip": a[7], "zip_sha256": a[8], "version_id": a[9], "status_set": a[10] == "true",
           "force": a[11] == "true", "at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
           "extra_registrations": extra},
          open(a[1], "w"), indent=2)' "$OUT_DIR/appcenter-evidence.json" "$VERSION" "$CODE" "$APP_ID" "$OS_ID" \
    "$1" "$UPFILE_NAME" "$UPFILE_SHA" "$2" "$3" "$FORCE_JSON" "$WORK/extra.tsv"
}

# ── request / response log (#2742) ───────────────────────────────────────────
# Every call prints its request (method, URL, headers, body) and its response (HTTP status, headers, body).
# The one exception is the pre-signed link: its URL, the `link` field of call 1's answer and curl's error text
# for call 2 (which can name the host) are never printed. Cookies in response headers are masked.
req() {  # req <method> <url> <header>... -- <body line>...
  local m="$1" u="$2" l; shift 2
  printf '   → %s %s\n' "$m" "$u"
  while [ $# -gt 0 ] && [ "$1" != -- ]; do printf '      %s\n' "$1"; shift; done
  [ $# -gt 0 ] && shift
  if [ $# -gt 0 ]; then
    printf '      body:\n'
    for l in "$@"; do printf '        %s\n' "$l"; done
  else
    printf '      body: (none)\n'
  fi
}

# call <secret 0|1> <url> <curl args...>: sets HTTP (000 when curl itself failed); body in $WORK/body.
call() {
  local secret="$1" url="$2" rc=0; shift 2
  : >"$WORK/head"; : >"$WORK/body"; : >"$WORK/err"
  HTTP="$(curl -sS -D "$WORK/head" -o "$WORK/body" -w '%{http_code}' "$@" \
    -K <(printf 'url = "%s"\n' "$url") 2>"$WORK/err")" || rc=$?
  [ -n "$HTTP" ] || HTTP=000
  printf '   ← HTTP %s\n' "$HTTP"
  tr -d '\r' <"$WORK/head" | sed -e '/^$/d' -e '/^HTTP\//d' -e 's/^\([Ss]et-[Cc]ookie:\).*/\1 <masked>/' \
    | sed 's/^/      /'
  if [ "$rc" != 0 ]; then
    if [ "$secret" = 1 ]; then
      printf '      curl exit %s (error text not printed: it can name the pre-signed host)\n' "$rc"
    else
      printf '      curl exit %s: %s\n' "$rc" "$(tr '\n' ' ' <"$WORK/err")"
    fi
  fi
}

show_body() {  # show_body [mask-link]: the response body, the pre-signed link replaced when asked
  if [ ! -s "$WORK/body" ]; then printf '      body: (empty)\n'; return; fi
  printf '      body:\n'
  if [ "${1:-}" = mask-link ]; then
    python3 -I -c 'import json,re,sys
raw = open(sys.argv[1], encoding="utf-8", errors="replace").read()
try:
    d = json.loads(raw)
    for k in ("link", "url"):
        if isinstance(d, dict) and k in d:
            d[k] = "<pre-signed link, not printed>"
    print(json.dumps(d, ensure_ascii=False))
except Exception:
    print(re.sub(r"https?://\S+", "<url not printed>", raw))' "$WORK/body"
  else
    head -c 65536 "$WORK/body"; printf '\n'
  fi | sed 's/^/        /'
}

ok2xx() { case "$HTTP" in 2??) return 0 ;; *) return 1 ;; esac; }

if [ "$UPLOAD_MODE" = link ]; then
# ── 1 GET link (retried) ─────────────────────────────────────────────────────
say "1/4 requesting an upload link for $VERSION ($CODE)"
URL1="$BASE/api/v1/distribute/link?AppId=$APP_ID&OsId=$OS_ID&VersionName=$VERSION&VersionCode=$CODE"
req GET "$URL1" "$H1" "$H2"
call 0 "$URL1" --retry 3 --retry-delay 2 --connect-timeout 15 --max-time 60 -H "$H1" -H "$H2"
show_body mask-link
ok2xx || die "appcenter_link_failed: GET distribute/link answered HTTP $HTTP"
LINK="$(json_field link <"$WORK/body")"
S3PATH="$(json_field path <"$WORK/body")"
[ -n "$LINK" ] && [ -n "$S3PATH" ] || die "appcenter_link_bad_response: the response has no link and path"
case "$LINK" in
  http://*|https://*) ;;
  *) die "appcenter_link_bad_response: link is not an http(s) URL" ;;
esac
case "$LINK" in
  *[[:space:]\"\\]*) die "appcenter_link_bad_response: link has a space, quote or backslash" ;;
esac
say "link received, s3 path: $S3PATH"
# The link is signed for the type of the path the App Center chose, not for our file: it names every non-iOS OS's
# file `.apk` (macOS too, #2748 macOS #25), so an `.apk` path is uploaded as an Android package whatever we send.
case "$S3PATH" in
  *.apk)
    UPLOAD_TYPE=application/vnd.android.package-archive
    [ "$ARTIFACT" = android ] || say "WARNING: the App Center named this $ARTIFACT file '${S3PATH##*/}' (.apk); it is stored and downloaded under that name until the App Center gives this OS its own extension"
    ;;
esac

# ── 2 PUT the file to the pre-signed link (retried) ──────────────────────────
say "2/4 uploading $UPFILE_NAME"
req PUT "<pre-signed link, not printed>" "Content-Type: $UPLOAD_TYPE" -- \
  "<binary> $UPFILE_NAME, $(wc -c <"$UPFILE" | tr -d ' ') bytes, sha256 $UPFILE_SHA"
call 1 "$LINK" --retry 3 --retry-delay 2 --connect-timeout 15 --max-time 1800 \
  --request PUT -H "Content-Type: $UPLOAD_TYPE" --data-binary "@$UPFILE"
show_body mask-link
unset LINK
[ "$HTTP" = 200 ] || die "appcenter_upload_failed: the upload answered HTTP $HTTP (expected 200)"
say "upload done (HTTP 200)"
fi

# ── 3 POST the version (never retried) ───────────────────────────────────────
say "3/4 registering the version"
if [ "$UPLOAD_MODE" = link ]; then
  V_API=api/v2/version; FILE_FORM=(--form-string "PathFileS3=$S3PATH"); FILE_LINE="PathFileS3=$S3PATH"
  V_TIME=120
else
  V_API=api/v1/version; FILE_FORM=(--form "File=@$UPFILE;filename=$UPFILE_NAME;type=$FILE_TYPE"); V_TIME=1800
  FILE_LINE="File=<binary> $UPFILE_NAME, $(wc -c <"$UPFILE" | tr -d ' ') bytes, sha256 $UPFILE_SHA"
fi
req POST "$BASE/$V_API" "$H1" "$H2" 'Content-Type: multipart/form-data' -- \
  "$FILE_LINE" "ReleaseNotes=$NOTES" "VersionName=$VERSION" "VersionCode=$CODE" \
  "OsId=$OS_ID" "AppId=$APP_ID" "IsForce=$FORCE_JSON"
call 0 "$BASE/$V_API" --connect-timeout 15 --max-time "$V_TIME" --request POST -H "$H1" -H "$H2" \
  "${FILE_FORM[@]}" --form-string "ReleaseNotes=$NOTES" \
  --form-string "VersionName=$VERSION" --form-string "VersionCode=$CODE" \
  --form-string "OsId=$OS_ID" --form-string "AppId=$APP_ID" --form-string "IsForce=$FORCE_JSON"
show_body mask-link
ok2xx || die "appcenter_version_failed: POST $V_API answered HTTP $HTTP (not retried: check the App Center before running again)"
[ "$UPLOAD_MODE" = link ] || S3PATH="$(json_field pathFileS3 <"$WORK/body")"
STORED_PATH="${S3PATH:-}"
[ -n "${S3PATH:-}" ] || S3PATH="(stored by the App Center: $UPFILE_NAME)"
VID="$(json_field id <"$WORK/body")"
[ -n "$VID" ] || die "appcenter_version_bad_response: the response has no id (not retried: check the App Center)"
case "$VID" in *[!A-Za-z0-9_-]*) die "appcenter_version_bad_response: the version id has unexpected characters" ;; esac
write_evidence "$S3PATH" "$VID" false

# ── 4 PUT the status (never retried) ─────────────────────────────────────────
say "4/4 setting the version status (force=$FORCE_JSON)"
STATUS_BODY="{\"isForce\":$FORCE_JSON,\"isShowPopup\":$FORCE_JSON,\"isShowHeader\":$FORCE_JSON}"
req PUT "$BASE/api/v1/version/status/$VID" "$H1" "$H2" 'Content-Type: application/json' -- "$STATUS_BODY"
call 0 "$BASE/api/v1/version/status/$VID" --connect-timeout 15 --max-time 60 --request PUT -H "$H1" -H "$H2" \
  -H 'Content-Type: application/json' --data "$STATUS_BODY"
show_body
ok2xx || die "appcenter_status_failed: PUT version/status/$VID answered HTTP $HTTP (the version $VID is registered)"
write_evidence "$S3PATH" "$VID" true
say "App Center: version $VERSION ($CODE) registered as version id $VID (app id $APP_ID, os id $OS_ID)"
[ ${#EXTRA_IDS[@]} -gt 0 ] || exit 0

# ── extra AppIds (#2828): the same stored file, registered again (3x, 4x never retried) ──
if [ -z "$STORED_PATH" ]; then
  # File mode: api/v1/version names no path; the download link of the main version does (its object key).
  say "5 reading where the App Center stored $UPFILE_NAME (for ${#EXTRA_IDS[@]} extra app id(s))"
  req GET "$BASE/api/v1/link/dowload/$VID" "$H1" "$H2"
  call 0 "$BASE/api/v1/link/dowload/$VID" --retry 3 --retry-delay 2 --connect-timeout 15 --max-time 60 \
    -H "$H1" -H "$H2"
  show_body mask-link
  ok2xx || die "appcenter_extra_path_unknown: GET link/dowload/$VID answered HTTP $HTTP (version $VID of app id $APP_ID is registered; the extra app ids are not)"
  # The url never leaves python: only the derived key (not secret) is printed.
  STORED_PATH="$(python3 -I -c 'import json,sys,urllib.parse as u
try:
    url = json.load(open(sys.argv[1])).get("url") or ""
    p = u.urlsplit(url)
except Exception:
    sys.exit(0)
if p.scheme not in ("http", "https") or not p.hostname:
    sys.exit(0)
seg = [s for s in u.unquote(p.path).split("/") if s]
host = p.hostname.lower()
# Path-style URL (host s3-*/s3.*, or the bucket repeated as first segment): drop the bucket segment.
if len(seg) > 1 and (seg[0].lower() == host or host.split(".")[0].startswith("s3")):
    seg = seg[1:]
print("/".join(seg))' "$WORK/body" 2>/dev/null || true)"
fi
case "$STORED_PATH" in
  *[!A-Za-z0-9._/-]*|*..*|/*|'') STORED_PATH="" ;;
  */*."${UPFILE_NAME##*.}") ;;
  *) [ "$UPLOAD_MODE" = link ] || STORED_PATH="" ;;
esac
[ -n "$STORED_PATH" ] || die "appcenter_extra_path_unknown: could not derive the stored path of the .${UPFILE_NAME##*.} (version $VID of app id $APP_ID is registered; the extra app ids are not)"
say "stored path for the extra app ids: $STORED_PATH"
XDONE=""  # finished rows of $WORK/extra.tsv: app id, version id, status set
for XID in ${EXTRA_IDS[@]+"${EXTRA_IDS[@]}"}; do
  say "3/4 registering the same file for app id $XID"
  req POST "$BASE/api/v2/version" "$H1" "$H2" 'Content-Type: multipart/form-data' -- \
    "PathFileS3=$STORED_PATH" "ReleaseNotes=$NOTES" "VersionName=$VERSION" "VersionCode=$CODE" \
    "OsId=$OS_ID" "AppId=$XID" "IsForce=$FORCE_JSON"
  call 0 "$BASE/api/v2/version" --connect-timeout 15 --max-time 120 --request POST -H "$H1" -H "$H2" \
    --form-string "PathFileS3=$STORED_PATH" --form-string "ReleaseNotes=$NOTES" \
    --form-string "VersionName=$VERSION" --form-string "VersionCode=$CODE" \
    --form-string "OsId=$OS_ID" --form-string "AppId=$XID" --form-string "IsForce=$FORCE_JSON"
  show_body mask-link
  ok2xx || die "appcenter_extra_version_failed: POST api/v2/version for app id $XID answered HTTP $HTTP (not retried; version $VID of app id $APP_ID is registered)"
  XVID="$(json_field id <"$WORK/body")"
  case "$XVID" in ''|*[!A-Za-z0-9_-]*) die "appcenter_extra_version_failed: the answer for app id $XID has no usable id (not retried)" ;; esac
  printf '%s%s\t%s\tfalse\n' "$XDONE" "$XID" "$XVID" >"$WORK/extra.tsv"
  write_evidence "$S3PATH" "$VID" true
  say "4/4 setting the version status for app id $XID (force=$FORCE_JSON)"
  req PUT "$BASE/api/v1/version/status/$XVID" "$H1" "$H2" 'Content-Type: application/json' -- "$STATUS_BODY"
  call 0 "$BASE/api/v1/version/status/$XVID" --connect-timeout 15 --max-time 60 --request PUT -H "$H1" -H "$H2" \
    -H 'Content-Type: application/json' --data "$STATUS_BODY"
  show_body
  ok2xx || die "appcenter_extra_status_failed: PUT version/status/$XVID for app id $XID answered HTTP $HTTP (the version $XVID is registered)"
  XDONE="$XDONE$(printf '%s\t%s\ttrue' "$XID" "$XVID")"$'\n'
  printf '%s' "$XDONE" >"$WORK/extra.tsv"
  write_evidence "$S3PATH" "$VID" true
  say "App Center: the same file registered for app id $XID as version id $XVID"
done
