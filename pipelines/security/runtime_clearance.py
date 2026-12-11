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


# --------------------------------------------------------------------------------------------- role, source, config
SOURCE_ROOTS = ("pipelines", "services/api", "contracts")
SOURCE_SUFFIXES = (".py", ".json")
SOURCE_MANIFEST = Path("/run/stokora/source_manifest.json")
SOURCE_SCHEME = "stokora-source-manifest-v1"
APP_ROOT = Path(__file__).resolve().parents[2]


def source_files(root: Path) -> dict:
    """{relative path: sha256} of the executable application source under SOURCE_ROOTS (caches excluded)."""
    out = {}
    for top in SOURCE_ROOTS:
        base = root / top
        if not base.is_dir():
            continue
        for f in sorted(base.rglob("*")):
            if f.is_file() and f.suffix in SOURCE_SUFFIXES and "__pycache__" not in f.parts:
                out[f.relative_to(root).as_posix()] = _sha256(f)
    return out


def verify_source(manifest_path: Path = SOURCE_MANIFEST, root: Path = APP_ROOT) -> dict:
    """The code actually executing must equal the host-issued manifest of a clean commit (no modified, extra or
    missing file). A read-only mount only stops writes from inside the container; this binds it to reviewed source."""
    try:
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ClearanceError(f"Source manifest unreadable: {type(error).__name__}") from None
    if manifest.get("scheme") != SOURCE_SCHEME or not manifest.get("commit") or manifest.get("clean") is not True:
        raise ClearanceError("Source manifest is not a clean-commit manifest.")
    expected, actual = manifest.get("files") or {}, source_files(root)
    if not expected:
        raise ClearanceError("Source manifest lists no file.")
    if actual != expected:
        changed = sorted(k for k in set(actual) | set(expected) if actual.get(k) != expected.get(k))
        raise ClearanceError(f"Executing source differs from the approved manifest ({len(changed)} file(s), e.g. {changed[0]}).")
    digest = hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()
    return {"commit": manifest["commit"], "manifest_sha256": digest, "files": len(expected)}


def measure_execution(proc: Path = Path("/proc")) -> dict:
    """Container execution configuration as seen from inside (read-only rootfs, no_new_privs, capabilities, uid)."""
    status = {}
    try:
        status_text, mounts_text = (proc / "self" / "status").read_text(), (proc / "mounts").read_text()
    except OSError as error:
        raise ClearanceError(f"Execution configuration unreadable ({type(error).__name__}).") from None
    for line in status_text.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            status[k.strip()] = v.strip()
    root_opts = next((ln.split()[3] for ln in mounts_text.splitlines() if ln.split()[1:2] == ["/"]), "")
    return {"read_only_rootfs": root_opts.split(",")[0] == "ro", "no_new_privileges": status.get("NoNewPrivs") == "1",
            # approved = --cap-drop ALL: both the effective AND the bounding set must be empty (a non-root process
            # already has CapEff=0 with Docker's default bounding set, which is not the approved configuration)
            "no_capabilities": int(status.get("CapEff", "1"), 16) == 0 and int(status.get("CapBnd", "1"), 16) == 0,
            "non_root": status.get("Uid", "0").split()[0] not in ("", "0")}  # real uid; absent line -> root (fail closed)


def evaluate(record: dict, measured: dict, role: str = "spark", execution: dict | None = None) -> dict:
    """Pure decision function. Returns the approved runtime entry for `role` or raises ClearanceError.

    The measured content must match the entry of the REQUESTED role: a runtime whose filesystem happens to equal
    another approved role (e.g. the Spark image with /opt/mlflow removed equals the API image) gets no clearance for
    the requested role. The execution configuration must satisfy the record's execution policy."""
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
    matches = [r for r in record.get("runtimes") or [] if r.get("fingerprint") == measured.get("fingerprint")]
    runtime = next((r for r in matches if r.get("role") == role), None)
    if runtime is None:
        if matches:
            raise ClearanceError(f"Running content matches the approved {matches[0].get('role')!r} runtime, "
                                 f"not the requested {role!r} role.")
        raise ClearanceError("Running runtime does not match any approved runtime fingerprint.")
    scan = runtime.get("scan") or {}
    if scan.get("critical") != 0 or scan.get("high") != 0 or scan.get("suppressions") != 0:
        raise ClearanceError("Recorded scan of this runtime is not 0 CRITICAL / 0 HIGH without suppression.")
    if not str(runtime.get("image_id", "")).startswith("sha256:"):
        raise ClearanceError("Approved runtime lacks an exact image ID.")
    required = record.get("execution_policy")
    if not isinstance(required, dict) or not required:
        raise ClearanceError("Clearance record lacks an execution policy.")
    observed = execution or {}
    unmet = sorted(k for k, v in required.items() if v is True and observed.get(k) is not True)
    if unmet:
        raise ClearanceError(f"Execution configuration not approved: {', '.join(unmet)}.")
    return runtime


def require_clearance(record_path: Path = RECORD_PATH, role: str = "spark",
                      manifest_path: Path = SOURCE_MANIFEST) -> dict:
    """Raise ClearanceError unless this exact runtime, role, execution configuration and source are cleared."""
    record = load_record(record_path)
    runtime = evaluate(record, _measured(), role, measure_execution())
    source = verify_source(manifest_path)
    return {"issue": ISSUE, "status": record["status"], "approval_date": record["approval_date"],
            "source_commit": record["source_commit"], "role": runtime.get("role"),
            "image_id": runtime["image_id"], "fingerprint": runtime["fingerprint"],
            "scan_date": (runtime.get("scan") or {}).get("date"),
            "vulnerability_db": (runtime.get("scan") or {}).get("db"),
            "execution_source_commit": source["commit"], "execution_source_manifest_sha256": source["manifest_sha256"]}
