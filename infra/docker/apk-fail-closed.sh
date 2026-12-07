#!/bin/sh
# Fail-closed Alpine package update for image builds (SEC-01 Cycle 03).
# Usage: apk-fail-closed.sh [package ...]
# Fails the build on untrusted or plain-HTTP repositories, any index fetch or signature error,
# or an available upgrade left unapplied.
set -eu
if grep -RqsE 'allow-untrusted' /etc/apk; then echo "apk-fail-closed: untrusted apk configuration" >&2; exit 90; fi
if grep -vE '^[[:space:]]*(#|$)' /etc/apk/repositories | grep -qvE '^https://'; then
  echo "apk-fail-closed: non-HTTPS apk repository" >&2; exit 91
fi
test -s /etc/ssl/certs/ca-certificates.crt || test -s /etc/ssl/cert.pem || { echo "apk-fail-closed: no CA bundle" >&2; exit 91; }
apk update
apk upgrade
if [ "$#" -gt 0 ]; then apk add "$@"; fi
pending=$(apk version -l '<' | grep -v '^Installed:' || true)
if [ -n "$pending" ]; then echo "$pending" >&2; echo "apk-fail-closed: updates left unapplied" >&2; exit 92; fi
rm -rf /var/cache/apk/*
echo "apk-fail-closed: OK"
