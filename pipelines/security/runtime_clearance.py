"""Fail-closed runtime clearance for real-data processing (RD2-SEC-01).

The clearance is an owner decision recorded in `contracts/security/runtime_clearance.json` (committed, reviewed).
It is never read from an environment variable and never granted by an image tag. A runtime is cleared only when:

1. the record is APPROVED, not revoked, bound to RD2-SEC-01, and its policy is 0 CRITICAL / 0 HIGH / no suppression;
2. the scan recorded for the matching runtime reports 0 CRITICAL and 0 HIGH with no suppression;
3. the *measured* identity of the running container equals the approved fingerprint (scheme v2): SHA-256 of the
   actual content of every file, and the target of every symlink, under /opt (Spark distribution and jars, the
   remediation provenance, the Kafka client, and the Python environments /opt/{gx,api,mlflow}), the JVM
   (/usr/lib/jvm) and the Python standard library. v1 hashed Python distribution RECORD metadata only, so an
   edited .py file with an unchanged RECORD kept the fingerprint, and the JVM and stdlib were not measured.

Any missing file, parse error, mismatch or revocation raises SECURITY_BLOCKED. The exact image ID is checked on the
host by `scripts/security/check_runtime_clearance.py` before a container is started (a container cannot read its
own image ID); the in-container fingerprint proves the content did not drift from that image.
"""

from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path

RECORD_PATH = Path(__file__).resolve().parents[2] / "contracts" / "security" / "runtime_clearance.json"
ISSUE = "RD2-SEC-01"
JAR_DIRS = ("/opt/spark/jars", "/opt/bronze-jars", "/opt/kafka-jars", "/opt/kafka-client")
PROVENANCE_FILES = ("/opt/spark/STOKORA-jar-remediation.json", "/opt/spark/STOKORA-jars.sha256",
                    "/opt/spark/STOKORA-upstream-linkage-gaps.json")
PYTHON_ROOTS = ("/opt/gx", "/opt/api", "/opt/mlflow")
# Content trees measured file by file (v2). The application source (/app, or the reviewed /src mount) is not part
# of the runtime identity: it is bound per run by its source commit.
CONTENT_TREES = ("/opt", "/usr/lib/jvm", "/usr/lib64/python3.12")
FINGERPRINT_SCHEME = "stokora-runtime-fingerprint-v2"


class ClearanceError(RuntimeError):
    code = "SECURITY_BLOCKED"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def measure_runtime(base: str = "/") -> dict:
    """Content inventory of the running image (paths relative to `base`, for tests). Fails closed on any unreadable
    file: every regular file is hashed by content, every symlink is recorded by its target (never followed)."""
    import os
    root = Path(base)
    entries = []
    for tree in CONTENT_TREES:
        top = root / tree.lstrip("/")
        if not top.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(top, followlinks=False):
            dirnames.sort()
            here = Path(dirpath)
            for name in sorted(filenames) + sorted(d for d in dirnames if (here / d).is_symlink()):
                f = here / name
                rel = "/" + f.relative_to(root).as_posix()
                try:
                    if f.is_symlink():
                        entries.append((rel, "symlink:" + os.readlink(f)))
                    elif f.is_file():
                        entries.append((rel, _sha256(f)))
                except OSError as error:
                    raise ClearanceError(f"Runtime content unreadable ({type(error).__name__}): {rel}") from None
    jars = sum(1 for path, _ in entries if path.endswith(".jar") and any(path.startswith(d + "/") for d in JAR_DIRS))
    if jars == 0:
        raise ClearanceError("No JVM runtime found: not a STOKORA Spark/API runtime.")
    entries.sort()
    digest = hashlib.sha256("\n".join(f"{p}\t{h}" for p, h in entries).encode()).hexdigest()
    return {"scheme": FINGERPRINT_SCHEME, "fingerprint": digest, "files": len(entries), "jars": jars}


@functools.lru_cache(maxsize=1)
def _measured() -> dict:
    return measure_runtime()


def load_record(path: Path = RECORD_PATH) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ClearanceError(f"Clearance record unreadable: {type(error).__name__}") from None


def evaluate(record: dict, measured: dict) -> dict:
    """Pure decision function. Returns the matched runtime entry or raises ClearanceError."""
    if record.get("issue") != ISSUE:
        raise ClearanceError("Clearance record is not bound to RD2-SEC-01.")
    if record.get("status") != "APPROVED" or record.get("revoked") is not False:
        state = "REVOKED" if record.get("revoked") is not False else record.get("status", "ABSENT")
        raise ClearanceError(f"Real-data runtime clearance is {state}.")
    policy = record.get("policy") or {}
    if policy.get("max_critical") != 0 or policy.get("max_high") != 0 or policy.get("suppressions_allowed") is not False:
        raise ClearanceError("Clearance policy is weaker than 0 CRITICAL / 0 HIGH / no suppression.")
    for field in ("approved_by", "approval_date", "source_commit"):
        if not record.get(field):
            raise ClearanceError(f"Clearance record lacks {field}.")
    if measured.get("scheme") != FINGERPRINT_SCHEME:
        raise ClearanceError("Unknown runtime fingerprint scheme.")
    for runtime in record.get("runtimes") or []:
        if runtime.get("fingerprint") != measured.get("fingerprint"):
            continue
        scan = runtime.get("scan") or {}
        if scan.get("critical") != 0 or scan.get("high") != 0 or scan.get("suppressions") != 0:
            raise ClearanceError("Recorded scan of this runtime is not 0 CRITICAL / 0 HIGH without suppression.")
        if not str(runtime.get("image_id", "")).startswith("sha256:"):
            raise ClearanceError("Approved runtime lacks an exact image ID.")
        return runtime
    raise ClearanceError("Running runtime does not match any approved runtime fingerprint.")


def require_clearance(record_path: Path = RECORD_PATH) -> dict:
    """Raise ClearanceError unless this exact runtime is cleared; return provenance for manifests."""
    record = load_record(record_path)
    runtime = evaluate(record, _measured())
    return {"issue": ISSUE, "status": record["status"], "approval_date": record["approval_date"],
            "source_commit": record["source_commit"], "role": runtime.get("role"),
            "image_id": runtime["image_id"], "fingerprint": runtime["fingerprint"],
            "scan_date": (runtime.get("scan") or {}).get("date"),
            "vulnerability_db": (runtime.get("scan") or {}).get("db")}
