"""Host-side check: refuse to start real-data work unless the exact local image ID is an approved runtime.

Usage: python scripts/security/check_runtime_clearance.py <image-ref> [<image-ref> ...]
Resolves each reference to its immutable image ID with `docker image inspect` (a tag is never trusted) and requires
an APPROVED, non-revoked RD2-SEC-01 record listing that ID. Exit 0 only if every image is approved.
"""
import json
import subprocess
import sys
from pathlib import Path

RECORD = Path(__file__).resolve().parents[2] / "contracts" / "security" / "runtime_clearance.json"


def main(refs):
    try:
        record = json.loads(RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print("SECURITY_BLOCKED clearance record absent or unreadable")
        return 2
    if record.get("issue") != "RD2-SEC-01" or record.get("status") != "APPROVED" or record.get("revoked") is not False:
        print(f"SECURITY_BLOCKED clearance status={record.get('status')} revoked={record.get('revoked')}")
        return 2
    approved = {r["image_id"]: r for r in record.get("runtimes", [])}
    ok = True
    for ref in refs:
        out = subprocess.run(["docker", "image", "inspect", ref, "--format", "{{.Id}}"], capture_output=True, text=True)
        image_id = out.stdout.strip()
        runtime = approved.get(image_id)
        if out.returncode or not runtime:
            ok = False
            print(f"SECURITY_BLOCKED ref={ref} image_id={image_id or 'unresolved'} not approved")
        else:
            print(f"CLEARED ref={ref} image_id={image_id} role={runtime['role']} fingerprint={runtime['fingerprint'][:16]}")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
