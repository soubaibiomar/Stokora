#!/usr/bin/env bash
# Offline, fail-closed Trivy scan of one exact local image (SEC-01 Cycle 03).
# Usage: trivy_scan.sh <role> <image-ref> <label> <out-dir> <db-snapshot-dir> <db-sha256> <java-db-sha256>
# The snapshot dir holds db/{metadata.json,trivy.db} and java-db/{metadata.json,trivy-java.db}, mounted read-only.
# Raw findings, SBOM and logs are always retained; the exit code is the integrity verdict (0 PASS, 1 FAIL).
set -uo pipefail
export MSYS_NO_PATHCONV=1
ROLE="$1"; IMAGE="$2"; LABEL="$3"; OUT="$4"; SNAP="$5"; DBSHA="$6"; JDBSHA="$7"
HERE="$(cd "$(dirname "$0")" && { pwd -W 2>/dev/null || pwd; })"  # pwd -W: Windows path for a Windows Python under Git Bash
TRIVY="aquasec/trivy@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36"
ID=$(docker image inspect --format '{{.Id}}' "$IMAGE") || { echo "image not found: $IMAGE" >&2; exit 1; }
CACHE="stokora-scan-fanal-$LABEL"
mkdir -p "$OUT"
docker volume create "$CACHE" >/dev/null
run() {
  docker run --rm --network none \
    -v //var/run/docker.sock:/var/run/docker.sock:ro \
    -v "$CACHE:/cache" -v "$SNAP/db:/cache/db:ro" -v "$SNAP/java-db:/cache/java-db:ro" -v "$OUT:/out" \
    "$TRIVY" image --cache-dir /cache --skip-db-update --skip-java-db-update --offline-scan \
    --scanners vuln --pkg-types os,library --timeout 30m "$@"
}
run --format json --output "/out/$LABEL.vuln.json" "$ID" 2> "$OUT/$LABEL.scan.log"; SCAN_RC=$?
run --format cyclonedx --output "/out/$LABEL.sbom.cdx.json" "$ID" 2> "$OUT/$LABEL.sbom.log"; SBOM_RC=$?
# Embedded third-party SBOMs (e.g. PEP 770 files shipped inside wheels) describe components that the image scan
# does not vulnerability-match. Every one is extracted and scanned on its own; the verifier requires these results.
EMB="$OUT/$LABEL.embedded"; mkdir -p "$EMB"
docker run --rm --network none --entrypoint sh "$ID" -c   'find / -xdev -type f \( -path "*.dist-info/sboms/*" -o -name "*.cdx.json" -o -name "*.spdx.json" -o -name "*.spdx" -o -name "bom.json" \) 2>/dev/null | sort'   > "$EMB/list.txt"; LIST_RC=$?
echo "$LIST_RC" > "$EMB/list.rc"
if [ -s "$EMB/list.txt" ]; then
  CID=$(docker create "$ID")
  i=0
  while IFS= read -r f; do
    i=$((i+1))
    docker cp "$CID:$f" "$EMB/$i.sbom.json" >/dev/null; echo "$?" > "$EMB/$i.cp.rc"
    run_sbom() { docker run --rm --network none -v "$CACHE:/cache" -v "$SNAP/db:/cache/db:ro" -v "$SNAP/java-db:/cache/java-db:ro"       -v "$EMB:/emb" "$TRIVY" sbom --cache-dir /cache --skip-db-update --skip-java-db-update --offline-scan       --scanners vuln --format json --output "/emb/$i.trivy.json" "/emb/$i.sbom.json"; }
    run_sbom 2> "$EMB/$i.log"; echo "$?" > "$EMB/$i.rc"
  done < "$EMB/list.txt"
  docker rm "$CID" >/dev/null
fi
docker volume rm "$CACHE" >/dev/null
# Cycle 05: RPM vendor inventory. Trivy's RHEL detector skips non-Red Hat RPMs; the verifier requires each one reviewed.
docker run --rm --network none --entrypoint sh "$ID" -c \
  'command -v rpm >/dev/null && rpm -qa --qf "%{NAME}-%{VERSION}-%{RELEASE}|%{VENDOR}\n" | sort || true' > "$OUT/$LABEL.os-vendors.txt"
echo "$LABEL $ROLE $IMAGE $ID scan_rc=$SCAN_RC sbom_rc=$SBOM_RC" >> "$OUT/images.txt"
python "$HERE/verify_scan.py" --role "$ROLE" --image-id "$ID" \
  --vuln "$OUT/$LABEL.vuln.json" --sbom "$OUT/$LABEL.sbom.cdx.json" \
  --scan-log "$OUT/$LABEL.scan.log" --sbom-log "$OUT/$LABEL.sbom.log" \
  --db-dir "$SNAP/db" --java-db-dir "$SNAP/java-db" --db-sha256 "$DBSHA" --java-db-sha256 "$JDBSHA" \
  --scan-rc "$SCAN_RC" --sbom-rc "$SBOM_RC" --embedded-dir "$EMB" --os-vendors "$OUT/$LABEL.os-vendors.txt" > "$OUT/$LABEL.integrity.json"
RC=$?
python -c "import json,sys;d=json.load(open(sys.argv[1]));print(sys.argv[2],d['verdict'],'C',d['critical'],'H',d['high'],'distinct',d['distinct_critical_high'],'sbom',d['sbom_components']);[print('  FAIL',c['check'],c['detail']) for c in d['checks'] if c['status']!='PASS']" "$OUT/$LABEL.integrity.json" "$LABEL"
exit $RC
