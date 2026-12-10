#!/usr/bin/env bash
# Second pass over artifacts downloaded by verify_supply_chain.sh: verify every PGP signature and classify the signer.
#   key material: publisher KEYS files that contain keys (Apache) + keys fetched over HTTPS from keyserver.ubuntu.com
#   anchored=yes only if the signer's PRIMARY fingerprint appears in a publisher-controlled anchor file
#   (Apache KEYS files, Jetty KEYS.txt fingerprint list); otherwise anchored=no (valid signature, identity unanchored).
# Usage: verify_signatures.sh <reverify_dir> <anchors_dir>
set -uo pipefail
dir=$1; anchors=$2
export GNUPGHOME="$dir/gnupg-all"; rm -rf "$GNUPGHOME"; mkdir -p "$GNUPGHOME" "$dir/fetched-keys"
for k in "$anchors"/*.KEYS; do gpg --batch --quiet --import "$k" >/dev/null 2>&1; done
anchor_fprs=$(cat "$anchors"/*.KEYS | tr -d ' ' | grep -oE '[0-9A-F]{40}' | sort -u)
out="$dir/signatures.tsv"
printf 'file\tsig_status\tsigner_primary_fpr\tsig_created\tanchored\tkey_source\n' > "$out"
for asc in "$dir"/dl/*.asc; do
  f="${asc%.asc}"; name=$(basename "$f")
  st=$(gpg --batch --status-fd 1 --verify "$asc" "$f" 2>/dev/null)
  src=publisher_KEYS
  if ! grep -q '^\[GNUPG:\] VALIDSIG' <<<"$st"; then
    kid=$(grep -oE '^\[GNUPG:\] (NO_PUBKEY|ERRSIG) [0-9A-F]+' <<<"$st" | awk '{print $3}' | head -1)
    if [ -n "$kid" ]; then
      kf="$dir/fetched-keys/$kid.asc"
      [ -s "$kf" ] || curl -sS --retry 3 -o "$kf" "https://keyserver.ubuntu.com/pks/lookup?op=get&options=mr&search=0x$kid"
      gpg --batch --quiet --import "$kf" >/dev/null 2>&1
      st=$(gpg --batch --status-fd 1 --verify "$asc" "$f" 2>/dev/null); src=keyserver.ubuntu.com
    fi
  fi
  if grep -q '^\[GNUPG:\] VALIDSIG' <<<"$st"; then
    v=$(grep '^\[GNUPG:\] VALIDSIG' <<<"$st" | head -1); fpr=$(awk '{print $12}' <<<"$v"); ts=$(awk '{print $5}' <<<"$v")
    sig=GOOD; grep -q 'EXPKEYSIG' <<<"$st" && sig=GOOD_SIGNED_BEFORE_KEY_EXPIRY
    grep -q 'REVKEYSIG' <<<"$st" && sig=GOOD_BUT_KEY_REVOKED
    created=$(date -u -d "@$ts" +%Y-%m-%dT%H:%M:%SZ)
    anchored=$(grep -qx "$fpr" <<<"$anchor_fprs" && echo yes || echo no)
  else sig=NOT_VERIFIED; fpr=-; created=-; anchored=no; fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$name" "$sig" "$fpr" "$created" "$anchored" "$src" >> "$out"
done
echo "signatures=$(($(wc -l < "$out")-1))"; cut -f2,5 "$out" | tail -n +2 | sort | uniq -c
