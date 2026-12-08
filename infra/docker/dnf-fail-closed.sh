#!/bin/sh
# Fail-closed RPM package update for UBI image builds (SEC-01 Cycle 04), the microdnf counterpart of
# apt-fail-closed.sh. Usage: dnf-fail-closed.sh [package ...]
# Fails the build when a repository disables signature or TLS verification, is allowed to be skipped, is not
# HTTPS, when no CA bundle exists, when any repository metadata cannot be fetched, when an available update is
# left unapplied, or when the installed package set has broken dependencies.
set -eu
REPOS=/etc/yum.repos.d
if grep -RqiE '^[[:space:]]*(gpgcheck|sslverify)[[:space:]]*=[[:space:]]*(0|false|no|off)[[:space:]]*$' \
    /etc/dnf/dnf.conf "$REPOS" 2>/dev/null; then
  echo "dnf-fail-closed: insecure repository configuration" >&2; exit 90
fi
if grep -RqiE '^[[:space:]]*skip_if_unavailable[[:space:]]*=[[:space:]]*(1|true|yes|on)[[:space:]]*$' \
    /etc/dnf/dnf.conf "$REPOS" 2>/dev/null; then
  echo "dnf-fail-closed: repositories may be skipped when unavailable" >&2; exit 90
fi
# Every enabled repository must declare gpgcheck=1 and fetch over HTTPS only.
bad=$(awk '
  function flush() { if (sec != "" && enabled == 1 && (gpg != 1 || plain == 1 || urls == 0)) print sec }
  /^[[:space:]]*\[/ { flush(); sec=$0; enabled=1; gpg=0; plain=0; urls=0; next }
  { line=$0; gsub(/[[:space:]]/, "", line) }
  line ~ /^enabled=/ { enabled = (line ~ /^enabled=(1|true|yes)$/) ? 1 : 0 }
  line ~ /^gpgcheck=/ { gpg = (line ~ /^gpgcheck=(1|true|yes)$/) ? 1 : 0 }
  line ~ /^(baseurl|mirrorlist|metalink)=/ { urls++; if (line !~ /^(baseurl|mirrorlist|metalink)=https:\/\//) plain=1 }
  END { flush() }' "$REPOS"/*.repo)
if [ -n "$bad" ]; then echo "$bad" >&2; echo "dnf-fail-closed: enabled repository without gpgcheck=1 or HTTPS" >&2; exit 91; fi
test -s /etc/pki/tls/certs/ca-bundle.crt || { echo "dnf-fail-closed: no CA bundle" >&2; exit 91; }
microdnf -y --refresh --setopt=install_weak_deps=0 upgrade
if [ "$#" -gt 0 ]; then microdnf -y --setopt=install_weak_deps=0 install "$@"; fi
again=$(microdnf -y --setopt=install_weak_deps=0 upgrade 2>&1)
case "$again" in
  *"Nothing to do"*) ;;
  *) echo "$again" >&2; echo "dnf-fail-closed: updates left unapplied" >&2; exit 92 ;;
esac
deps=$(rpm -Va --nofiles --nodigest --nosignature --noscripts 2>&1 || true)
if [ -n "$deps" ]; then echo "$deps" >&2; echo "dnf-fail-closed: broken package dependencies" >&2; exit 93; fi
microdnf clean all
echo "dnf-fail-closed: OK"
