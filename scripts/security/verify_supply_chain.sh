#!/usr/bin/env bash
# Re-verifies every artifact pinned by infra/docker/spark42.Dockerfile (RD2-SEC-01 final qualification).
#   1. downloads the artifact, its .sha1 and .asc from the pinned Maven Central URL into a fresh directory
#   2. SHA-256 must equal the Dockerfile pin; SHA-1 must equal Maven Central's published .sha1
#   3. gpg --verify against an ANCHORED keyring built only from publisher-controlled KEYS files
#      (anchored=yes), otherwise against keys fetched from keys.openpgp.org (anchored=no: valid signature,
#      identity NOT independently anchored to the publisher).
# Usage: verify_supply_chain.sh <repo> <out_dir> <anchored_keys_dir>
set -euo pipefail
repo=$1; out=$2; anchors=$3
mkdir -p "$out/dl"
export GNUPGHOME="$out/gnupg-anchored"; mkdir -p "$GNUPGHOME"
for k in "$anchors"/*.KEYS; do gpg --batch --quiet --import "$k" 2>/dev/null || true; done
UNANCHORED="$out/gnupg-unanchored"; mkdir -p "$UNANCHORED"
grep -oE 'ADD [^ ]* --checksum=sha256:[0-9a-f]{64} [^ ]+' "$repo/infra/docker/spark42.Dockerfile" \
  | sed -E 's/.*sha256:([0-9a-f]{64}) (.*)/\1 \2/' > "$out/pins.txt"
printf 'file\tsha256_pin\tsha256_ok\tsha1_central_ok\tsig_status\tsigner_fpr\tsig_created\tanchored\n' > "$out/verification.tsv"
while read -r pin url; do
  f=$(basename "$url")
  curl -sSf --retry 5 --retry-all-errors -o "$out/dl/$f" "$url"; curl -sSf --retry 5 --retry-all-errors -o "$out/dl/$f.sha1" "$url.sha1"; curl -sSf --retry 5 --retry-all-errors -o "$out/dl/$f.asc" "$url.asc"
  got=$(sha256sum "$out/dl/$f" | cut -d' ' -f1); s256=$([ "$got" = "$pin" ] && echo PASS || echo FAIL)
  s1=$(sha1sum "$out/dl/$f" | cut -d' ' -f1); c1=$(tr -dc '0-9a-f' < "$out/dl/$f.sha1" | cut -c1-40)
  s1ok=$([ "$s1" = "$c1" ] && echo PASS || echo FAIL)
  st=$(GNUPGHOME="$GNUPGHOME" gpg --batch --status-fd 1 --verify "$out/dl/$f.asc" "$out/dl/$f" 2>/dev/null || true)
  anchored=yes
  if ! grep -q '^\[GNUPG:\] VALIDSIG' <<<"$st"; then
    anchored=no
    kid=$(grep -oE '^\[GNUPG:\] (NO_PUBKEY|ERRSIG) [0-9A-F]+' <<<"$st" | awk '{print $3}' | head -1)
    if [ -n "$kid" ]; then
      GNUPGHOME="$UNANCHORED" gpg --batch --quiet --keyserver hkps://keys.openpgp.org --recv-keys "$kid" >/dev/null 2>&1 || \
      GNUPGHOME="$UNANCHORED" gpg --batch --quiet --keyserver hkps://keyserver.ubuntu.com --recv-keys "$kid" >/dev/null 2>&1 || true
    fi
    st=$(GNUPGHOME="$UNANCHORED" gpg --batch --status-fd 1 --verify "$out/dl/$f.asc" "$out/dl/$f" 2>/dev/null || true)
  fi
  if grep -q '^\[GNUPG:\] VALIDSIG' <<<"$st"; then
    v=$(grep '^\[GNUPG:\] VALIDSIG' <<<"$st" | head -1); fpr=$(awk '{print $12}' <<<"$v"); ts=$(awk '{print $5}' <<<"$v")
    sig=GOOD; grep -q 'EXPKEYSIG' <<<"$st" && sig=GOOD_EXPIRED_KEY_NOW
    created=$(date -u -d "@$ts" +%Y-%m-%dT%H:%M:%SZ)
  else sig=NOT_VERIFIED; fpr=-; created=-; fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$f" "$pin" "$s256" "$s1ok" "$sig" "$fpr" "$created" "$anchored" >> "$out/verification.tsv"
done < "$out/pins.txt"
echo "artifacts=$(($(wc -l < "$out/verification.tsv")-1))"
cut -f3,4,5,8 "$out/verification.tsv" | tail -n +2 | sort | uniq -c
