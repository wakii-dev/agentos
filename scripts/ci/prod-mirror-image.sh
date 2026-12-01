#!/usr/bin/env bash
# scripts/ci/prod-mirror-image.sh <chart values.yaml> — copy the chart's pinned upstream image into the
# prod ECR: image.repository@image.digest → $PROD_ECR_PREFIX/<last path segment>:image.tag (the name
# relay_import.py uses too). Called by prod-build.sh. Idempotent: the tag already at the digest ⇒ nothing
# to do. The repository must exist (DevOps creates ECR repositories); a missing one, a missing push right
# or another digest under the tag stops the job — never a silent skip. Needs: crane, docker login to ECR.
set -euo pipefail
die() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; exit 1; }
say() { printf '\033[1;34m ▸\033[0m %s\n' "$*"; }

VALUES="${1:-}"
[ -f "$VALUES" ] || die "usage: prod-mirror-image.sh <chart values.yaml>"
[ -n "${PROD_ECR_PREFIX:-}" ] || die "PROD_ECR_PREFIX is empty"
field() { awk -v key="$1:" '/^[^ #]/ { inside = ($1 == "image:") } inside && $1 == key { gsub(/"/, "", $2); print $2; exit }' "$VALUES"; }
repo="$(field repository)"; tag="$(field tag)"; digest="$(field digest)"
[ -n "$repo" ] && [ -n "$tag" ] && [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] \
  || die "$VALUES: image.repository / image.tag / image.digest (sha256 pin) are required"
name="${repo##*/}"
target="$PROD_ECR_PREFIX/$name:$tag"

have="$(crane digest "$target" 2>/dev/null || true)"
if [ "$have" = "$digest" ]; then say "[$name] $tag already in the prod ECR at $digest"; exit 0; fi
[ -z "$have" ] || die "[$name] $tag in the prod ECR is $have, the chart pins $digest (tags are immutable: change image.tag)"
say "[$name] mirror $repo@$digest → ${target#*/}"
crane copy "$repo@$digest" "$target" \
  || die "[$name] copy failed — does the ECR repository '${PROD_ECR_PREFIX#*/}/$name' exist and may the runner push to it (DevOps)?"
got="$(crane digest "$target")" || die "[$name] cannot read back $tag"
[ "$got" = "$digest" ] || die "[$name] digest after copy ($got) differs from the pin ($digest)"
say "[$name] mirrored $digest"
