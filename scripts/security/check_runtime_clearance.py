"""Host-side check: refuse to start real-data work unless the exact local image ID is approved for the intended role,
and issue the source manifest that binds the mounted application code to a clean, committed tree.

Usage:
  python scripts/security/check_runtime_clearance.py [--role spark|api] [--source-manifest OUT] <image-ref> [...]

Each reference is resolved to its immutable image ID with `docker image inspect` (a tag is never trusted) and must be
listed in the APPROVED, non-revoked RD2-SEC-01 record with the requested role. With --source-manifest, the runtime
source roots (pipelines, services/api, contracts) must have no uncommitted change; the manifest lists every source
file with its SHA-256 and the commit. It is mounted read-only into the container, where the gate re-hashes the code
actually executing (pipelines.security.runtime_clearance.verify_source). Exit 0 only if everything is approved.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
RECORD = ROOT / "contracts" / "security" / "runtime_clearance.json"
sys.path.insert(0, str(ROOT))


def source_manifest() -> dict:
    from pipelines.security.runtime_clearance import SOURCE_ROOTS, SOURCE_SCHEME, source_files
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=all", "--", *SOURCE_ROOTS],
                           capture_output=True, text=True, check=True).stdout.strip()
    if dirty:
        raise SystemExit(f"SECURITY_BLOCKED uncommitted runtime source:\n{dirty}")
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    files = source_files(ROOT)  # hashes the working files that will be mounted
    return {"scheme": SOURCE_SCHEME, "commit": commit, "clean": True, "roots": list(SOURCE_ROOTS),
            "files": files, "files_sha256": hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--role", default=None)
    p.add_argument("--source-manifest", type=Path, default=None)
    p.add_argument("refs", nargs="*")
    a = p.parse_args(argv)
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
    for ref in a.refs:
        out = subprocess.run(["docker", "image", "inspect", ref, "--format", "{{.Id}}"], capture_output=True, text=True)
        image_id = out.stdout.strip()
        runtime = approved.get(image_id)
        if out.returncode or not runtime:
            ok = False
            print(f"SECURITY_BLOCKED ref={ref} image_id={image_id or 'unresolved'} not approved")
        elif a.role and runtime.get("role") != a.role:
            ok = False
            print(f"SECURITY_BLOCKED ref={ref} image_id={image_id} approved for role={runtime.get('role')}, not {a.role}")
        else:
            print(f"CLEARED ref={ref} image_id={image_id} role={runtime['role']} fingerprint={runtime['fingerprint'][:16]}")
    if ok and a.source_manifest:
        manifest = source_manifest()
        a.source_manifest.parent.mkdir(parents=True, exist_ok=True)
        a.source_manifest.write_text(json.dumps(manifest, indent=1, sort_keys=True), encoding="utf-8")
        print(f"SOURCE_MANIFEST commit={manifest['commit'][:12]} files={len(manifest['files'])} sha={manifest['files_sha256'][:16]}")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
