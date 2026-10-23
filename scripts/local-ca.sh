#!/usr/bin/env bash
# local-ca.sh — local CA + ingress certificate for the AgentOS v3 kind sandbox.
#
# WHY (spec cowork-windows R-8, Reviewer Pass 2 #3)
#   The kind ingress used ingress-nginx's built-in self-signed "fake" certificate, which
#   has no SAN for agentos.test. Testing from a Windows machine against the cluster on
#   the Mac needs a certificate the Windows browser (Chrome/Edge, PKCE login) and
#   Invoke-WebRequest trust WITHOUT turning verification off. So this script:
#     1. creates a local CA once (key outside the repo, 0600) and REUSES it afterwards;
#     2. issues a server leaf for agentos.test, s3.agentos.test, agentos.localhost;
#     3. (apply) loads leaf+key as the TLS secret ingress-nginx serves by default
#        (--default-ssl-certificate, wired by infra/helm/bootstrap/install-all.sh);
#     4. exports the PUBLIC CA certificate as local-ca.cer (DER) for the test machine,
#        where a HUMAN imports it into Cert:\CurrentUser\Root.
#   No app ingress declares a `tls:` block, so every host on the controller is served
#   with this default certificate.
#
# USAGE
#   scripts/local-ca.sh generate   # files only: CA (reused) + leaf + local-ca.cer
#   scripts/local-ca.sh apply      # generate + TLS secret in agentos-infra on kind-agentos
#
#   LOCAL_CA_DIR   where the CA lives (default ~/.agentos/local-ca; must be OUTSIDE the
#                  repo). Point it at a temp dir to test `generate` in isolation.
#   LOCAL_CA_SKIP_CONTROLLER_CHECK=1
#                  apply: skip the check that the running ingress-nginx controller was
#                  started with --default-ssl-certificate (install-all.sh sets this
#                  because it runs `helm upgrade` with the flag right after).
#
# SAFETY: every kubectl call pins --context kind-agentos (cluster kind-agentos); any
# target containing "agentops" (AgentOps v2, live on this machine) is refused. Private
# keys are never printed. bash 3.2-safe (macOS /bin/bash).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CA_DIR="${LOCAL_CA_DIR:-$HOME/.agentos/local-ca}"
KCTX="kind-agentos"
SECRET_NS="agentos-infra"
# Must equal the controller.extraArgs.default-ssl-certificate value in
# infra/helm/bootstrap/install-all.sh (step 4).
SECRET_NAME="agentos-local-tls"
INGRESS_NS="ingress-nginx"
INGRESS_DEPLOY="ingress-nginx-controller"
SAN_DNS="agentos.test s3.agentos.test agentos.localhost"
CA_DAYS=3650
# macOS/iOS reject TLS server certificates valid for more than 825 days, even from a
# private CA; stay under the 398-day browser limit as well.
LEAF_DAYS=397
RENEW_BEFORE_S=2592000   # re-issue the leaf when it expires within 30 days

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m ✗\033[0m %s\n' "$*" >&2; exit 1; }

command -v openssl >/dev/null 2>&1 || die "openssl not found"

ca_key="$CA_DIR/ca.key"
ca_crt="$CA_DIR/ca.crt"
ca_cer="$CA_DIR/local-ca.cer"
leaf_key="$CA_DIR/agentos-local.key"
leaf_crt="$CA_DIR/agentos-local.crt"
leaf_chain="$CA_DIR/agentos-local.fullchain.crt"

guard_ca_dir() {
  mkdir -p "$CA_DIR"
  chmod 700 "$CA_DIR"
  local abs
  abs="$(cd "$CA_DIR" && pwd -P)"
  case "$abs/" in
    "$(cd "$REPO_ROOT" && pwd -P)/"*) die "refusing: LOCAL_CA_DIR $abs is inside the repo — the CA key must live outside it" ;;
  esac
}

ensure_ca() {
  if [ -f "$ca_key" ] && [ -f "$ca_crt" ]; then
    openssl x509 -in "$ca_crt" -noout -checkend "$RENEW_BEFORE_S" >/dev/null \
      || die "CA $ca_crt expires within 30 days — move $CA_DIR away and re-run (every test machine must re-import local-ca.cer)"
    say "reusing local CA $ca_crt"
    return
  fi
  [ ! -f "$ca_key" ] && [ ! -f "$ca_crt" ] \
    || die "half a CA in $CA_DIR (ca.key/ca.crt) — refusing to overwrite; remove both to start over"
  say "creating local CA in $CA_DIR"
  local cnf="$CA_DIR/ca.cnf"
  cat > "$cnf" <<'EOF'
[req]
distinguished_name = dn
prompt = no
x509_extensions = v3_ca
[dn]
CN = AgentOS local sandbox CA
O = AgentOS local (NOT FOR PRODUCTION)
[v3_ca]
basicConstraints = critical, CA:TRUE, pathlen:0
keyUsage = critical, keyCertSign, cRLSign
subjectKeyIdentifier = hash
# A root in a test machine's CurrentUser\Root must not be able to vouch for any
# real site: names under the RFC 6761 suffixes only (covers SAN_DNS).
nameConstraints = critical, permitted;DNS:test, permitted;DNS:localhost
EOF
  (umask 077; openssl genrsa -out "$ca_key" 3072 2>/dev/null)
  chmod 600 "$ca_key"
  openssl req -x509 -new -key "$ca_key" -sha256 -days "$CA_DAYS" -config "$cnf" -out "$ca_crt"
}

leaf_is_current() {
  [ -f "$leaf_key" ] && [ -f "$leaf_crt" ] || return 1
  openssl verify -CAfile "$ca_crt" "$leaf_crt" >/dev/null 2>&1 || return 1
  openssl x509 -in "$leaf_crt" -noout -checkend "$RENEW_BEFORE_S" >/dev/null || return 1
  local sans name
  # `-text`, not `-ext subjectAltName`: macOS /usr/bin/openssl (LibreSSL 3.3) lacks -ext.
  sans="$(openssl x509 -in "$leaf_crt" -noout -text)" || return 1
  for name in $SAN_DNS; do
    case "$sans" in *"DNS:$name"*) ;; *) return 1 ;; esac
  done
  return 0
}

ensure_leaf() {
  if leaf_is_current; then
    say "reusing leaf $leaf_crt"
  else
    say "issuing leaf for: $SAN_DNS"
    local cnf="$CA_DIR/leaf.cnf" csr="$CA_DIR/agentos-local.csr" alt="" i=1 name
    for name in $SAN_DNS; do
      alt="${alt}DNS.$i = $name
"
      i=$((i + 1))
    done
    cat > "$cnf" <<EOF
[req]
distinguished_name = dn
prompt = no
[dn]
CN = agentos.test
[v3_leaf]
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = @alt
authorityKeyIdentifier = keyid
subjectKeyIdentifier = hash
[alt]
$alt
EOF
    (umask 077; openssl genrsa -out "$leaf_key" 2048 2>/dev/null)
    chmod 600 "$leaf_key"
    openssl req -new -key "$leaf_key" -config "$cnf" -out "$csr"
    openssl x509 -req -in "$csr" -CA "$ca_crt" -CAkey "$ca_key" -CAcreateserial \
      -days "$LEAF_DAYS" -sha256 -extfile "$cnf" -extensions v3_leaf -out "$leaf_crt" 2>/dev/null
    rm -f "$csr"
  fi
  cat "$leaf_crt" "$ca_crt" > "$leaf_chain"
  # Windows `Import-Certificate` reads DER .cer files; this is the PUBLIC CA cert only.
  openssl x509 -in "$ca_crt" -outform DER -out "$ca_cer"
  chmod 644 "$ca_crt" "$ca_cer" "$leaf_crt" "$leaf_chain"
  openssl verify -CAfile "$ca_crt" "$leaf_crt" >/dev/null || die "leaf does not verify against the CA"
}

kc() { kubectl --context "$KCTX" "$@"; }

assert_target_cluster() {
  case "$KCTX$SECRET_NS$INGRESS_NS" in
    *agentops*) die "refusing: a target name contains 'agentops' (v2)" ;;
  esac
  kubectl config get-contexts -o name | grep >/dev/null -x "$KCTX" || die "kube context $KCTX not found"
  local cluster
  cluster="$(kubectl config view -o jsonpath="{.contexts[?(@.name==\"$KCTX\")].context.cluster}")"
  [ "$cluster" = "kind-agentos" ] || die "context $KCTX points at cluster '$cluster', expected kind-agentos"
}

apply_secret() {
  assert_target_cluster
  kc get namespace "$SECRET_NS" >/dev/null || die "namespace $SECRET_NS missing — run infra/helm/bootstrap/install-all.sh"
  say "TLS secret $SECRET_NS/$SECRET_NAME (context $KCTX)"
  kc create secret tls "$SECRET_NAME" -n "$SECRET_NS" \
    --cert="$leaf_chain" --key="$leaf_key" --dry-run=client -o yaml | kc apply -f - >/dev/null
  if [ "${LOCAL_CA_SKIP_CONTROLLER_CHECK:-0}" = "1" ]; then
    return
  fi
  local args
  args="$(kc get deploy "$INGRESS_DEPLOY" -n "$INGRESS_NS" -o jsonpath='{.spec.template.spec.containers[0].args}' 2>/dev/null)" \
    || die "ingress-nginx controller not found in $INGRESS_NS — run infra/helm/bootstrap/install-all.sh"
  case "$args" in
    *"--default-ssl-certificate=$SECRET_NS/$SECRET_NAME"*) say "controller serves $SECRET_NS/$SECRET_NAME by default" ;;
    *) die "ingress-nginx was not started with --default-ssl-certificate=$SECRET_NS/$SECRET_NAME — run infra/helm/bootstrap/install-all.sh (step 4 sets it)" ;;
  esac
}

report() {
  local fp
  fp="$(openssl x509 -in "$ca_crt" -noout -fingerprint -sha256 | sed 's/^.*=//')"
  say "public CA for test machines: $ca_cer"
  echo "    SHA-256 fingerprint: $fp"
  echo "    Windows (HUMAN, shows a confirmation dialog):"
  echo "      Import-Certificate -FilePath .\\local-ca.cer -CertStoreLocation Cert:\\CurrentUser\\Root"
}

cmd="${1:-}"
case "$cmd" in
  generate)
    guard_ca_dir; ensure_ca; ensure_leaf; report ;;
  apply)
    guard_ca_dir; ensure_ca; ensure_leaf; apply_secret; report ;;
  *)
    die "usage: $0 generate|apply   (LOCAL_CA_DIR=<dir> to relocate the CA)" ;;
esac
