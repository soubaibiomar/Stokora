#!/bin/sh
# Fail-closed Debian package update for image builds (SEC-01 Cycle 03).
# Usage: apt-fail-closed.sh [package ...]
# Fails the build when apt is configured insecurely, when an HTTPS source has no CA bundle, when any
# package index cannot be fetched or verified, or when an available update is left unapplied.
set -eu
export DEBIAN_FRONTEND=noninteractive
if grep -RqiE 'Verify-(Peer|Host)[^;]*(false|"0")|Allow(Downgrade)?(To)?InsecureRepositories|allow-insecure|trusted=yes|Check-Valid-Until[^;]*false' \
    /etc/apt/apt.conf /etc/apt/apt.conf.d /etc/apt/sources.list /etc/apt/sources.list.d 2>/dev/null; then
  echo "apt-fail-closed: insecure apt configuration" >&2; exit 90
fi
if grep -RqsE '(^|[[:space:]])https://' /etc/apt/sources.list /etc/apt/sources.list.d; then
  test -s /etc/ssl/certs/ca-certificates.crt || { echo "apt-fail-closed: HTTPS source without CA bundle" >&2; exit 91; }
fi
apt-get update --error-on=any
apt-get -y --with-new-pkgs upgrade
if [ "$#" -gt 0 ]; then apt-get install -y --no-install-recommends "$@"; fi
pending=$(apt-get -s --with-new-pkgs upgrade | grep '^Inst ' || true)
if [ -n "$pending" ]; then echo "$pending" >&2; echo "apt-fail-closed: updates left unapplied" >&2; exit 92; fi
audit=$(dpkg --audit || true)
if [ -n "$audit" ]; then echo "$audit" >&2; echo "apt-fail-closed: dpkg audit failed" >&2; exit 93; fi
echo "apt-fail-closed: OK"
