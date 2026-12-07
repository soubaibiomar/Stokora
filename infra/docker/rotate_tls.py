"""Offline TLS rotation for a stopped STOKORA stack (SEC-01 Cycle 03).

Replaces the demonstration CA and re-issues every leaf certificate with the same subjects, SANs, EKUs, file paths,
owners and modes as service.provision(). SASL passwords, the CDC password, the REST keystore password, PostgreSQL
data, KRaft identity, Connect offsets and Delta state are not touched. The new CA carries keyUsage and SKI and each
leaf carries keyUsage, AKI and SKI, which strict X.509 verification (Python 3.13+) requires.

The CA private key exists only in a private temporary directory and is destroyed at exit, exactly as at first
provisioning, so a later renewal is again a full rotation. All four roles must be stopped: the change of trust is
then atomic. Run as root in a one-off container with the credential volumes mounted at the canonical paths:

  python rotate_tls.py --root /var/lib/postgresql/data --backup /backup [--days 90] [--negative-fixtures DIR]

--backup receives a byte-exact copy of the replaced files (private keys included) for rollback; it must be an
empty, private location. --negative-fixtures (rehearsal only) also writes an EXPIRED operator certificate signed
by the new CA so that expiry rejection can be tested; never use it on canonical state.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LEAVES = (("pg", "postgres", "postgres", "tls"), ("broker", "kafka", "broker", "tls"),
          ("connector", "localhost", "connector", "tls"), ("connector", "operator", "root", "operator"))
REPLACED = ["trust/ca.pem", "pg/tls.crt", "pg/tls.key", "broker/tls.crt", "broker/tls.key", "broker/server.pem",
            "connector/tls.crt", "connector/tls.key", "connector/server.pem", "connector/operator.crt",
            "connector/operator.key", "connector/rest.p12"]
RETIRED = ["connector/trust.p12"]  # persistent legacy truststore holding the old CA; Cycle 02+ builds it under /run
UNCHANGED = ["broker/server.properties", "broker/kafka.properties", "connector/worker.properties",
             "connector/database", "connector/rest.pass", "pg/cdc_password", "reader-auth/client.properties",
             "reader-auth/reader.jaas", "trust/format-1"]


def run(*args, **kw):
    return subprocess.run([str(a) for a in args], check=True, capture_output=True, text=True, **kw)


def ids(user):
    import pwd
    p = pwd.getpwnam(user)
    return p.pw_uid, p.pw_gid


def place(src, dst, user, mode):
    tmp = dst.with_name("." + dst.name + ".new")
    shutil.copyfile(src, tmp)
    uid, gid = ids(user)
    os.chown(tmp, uid, gid); os.chmod(tmp, mode)
    os.replace(tmp, dst)  # atomic per file


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fingerprint(cert):
    return run("openssl", "x509", "-in", cert, "-noout", "-fingerprint", "-sha256").stdout.strip().split("=", 1)[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True); ap.add_argument("--backup", required=True)
    ap.add_argument("--days", type=int, default=90); ap.add_argument("--negative-fixtures")
    a = ap.parse_args()
    root, backup = Path(a.root), Path(a.backup)
    if os.geteuid() != 0:
        sys.exit("must run as root to preserve service ownership")
    missing = [p for p in REPLACED + UNCHANGED if not (root / p).is_file()]
    if missing:
        sys.exit(f"refusing: incomplete credential state {missing}")
    if any(backup.iterdir()):
        sys.exit("refusing: backup location is not empty")
    old_ca = root / "trust/ca.pem"
    unchanged_before = {p: digest(root / p) for p in UNCHANGED}
    report = {"old_ca_sha256_fingerprint": fingerprint(old_ca), "replaced": {}, "retired": [], "unchanged": {}}

    # 1. Byte-exact backup (owners and modes preserved) for rollback.
    for p in REPLACED + RETIRED:
        if (root / p).exists():
            (backup / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / p, backup / p)
            st = (root / p).stat(); os.chown(backup / p, st.st_uid, st.st_gid)
    os.chmod(backup, 0o700)

    with tempfile.TemporaryDirectory(prefix="rotate-") as scratch:
        s = Path(scratch); os.chmod(s, 0o700)
        ca_key, ca = s / "ca.key", s / "ca.pem"
        run("openssl", "req", "-x509", "-newkey", "rsa:3072", "-nodes", "-days", a.days, "-subj", "/CN=stokora-demo-ca",
            "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            "-addext", "subjectKeyIdentifier=hash", "-keyout", ca_key, "-out", ca)
        issued = {}
        for directory, name, user, stem in LEAVES:
            key, csr, crt, ext = s / f"{name}.key", s / f"{name}.csr", s / f"{name}.crt", s / f"{name}.ext"
            ext.write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
                           "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid:always\n"
                           + ("extendedKeyUsage=clientAuth\n" if name == "operator" else
                              f"extendedKeyUsage=serverAuth\nsubjectAltName=DNS:{name}\n"))
            run("openssl", "req", "-new", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=" + name, "-keyout", key, "-out", csr)
            run("openssl", "x509", "-req", "-in", csr, "-CA", ca, "-CAkey", ca_key, "-CAserial", s / "serial",
                "-CAcreateserial", "-days", a.days - 1, "-extfile", ext, "-out", crt)
            run("openssl", "verify", "-x509_strict", "-CAfile", ca, crt)
            if subprocess.run(["openssl", "verify", "-CAfile", old_ca, crt], capture_output=True).returncode == 0:
                sys.exit(f"new {name} certificate unexpectedly verifies against the old CA")
            issued[name] = (directory, user, stem, key, crt)
        if a.negative_fixtures:
            n = Path(a.negative_fixtures); n.mkdir(parents=True, exist_ok=True)
            ext = s / "expired.ext"; ext.write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
                                                    "authorityKeyIdentifier=keyid:always\nextendedKeyUsage=clientAuth\n")
            run("openssl", "req", "-new", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=operator", "-keyout", n / "expired-operator.key",
                "-out", s / "expired.csr")
            run("openssl", "x509", "-req", "-in", s / "expired.csr", "-CA", ca, "-CAkey", ca_key, "-CAserial", s / "serial",
                "-not_before", "20250101000000Z", "-not_after", "20250201000000Z", "-extfile", ext, "-out", n / "expired-operator.crt")
            os.chmod(n / "expired-operator.key", 0o400)
        # 2. Install: leaves first, the trust anchor last.
        for name, (directory, user, stem, key, crt) in issued.items():
            folder = root / directory
            place(key, folder / f"{stem}.key", user, 0o400)
            place(crt, folder / f"{stem}.crt", user, 0o444)
            if name in ("kafka", "localhost"):
                pem = s / f"{name}.pem"; pem.write_text(key.read_text() + crt.read_text())
                place(pem, folder / "server.pem", user, 0o600)
        p12 = s / "rest.p12"
        run("openssl", "pkcs12", "-export", "-inkey", root / "connector/tls.key", "-in", root / "connector/tls.crt",
            "-out", p12, "-passout", "file:" + str(root / "connector/rest.pass"))
        place(p12, root / "connector/rest.p12", "connector", 0o600)
        place(ca, old_ca, "root", 0o444)
        ca_key.unlink()  # the CA key never leaves the private scratch directory
    for p in RETIRED:
        if (root / p).exists():
            (root / p).unlink(); report["retired"].append(p)

    # 3. Post-conditions.
    new_ca = root / "trust/ca.pem"
    for directory, name, user, stem in LEAVES:
        crt = root / directory / f"{stem}.crt"
        run("openssl", "verify", "-x509_strict", "-CAfile", new_ca, crt)
        mod_c = run("openssl", "x509", "-in", crt, "-noout", "-pubkey").stdout
        mod_k = run("openssl", "pkey", "-in", root / directory / f"{stem}.key", "-pubout").stdout
        assert mod_c == mod_k, f"key mismatch for {name}"
        report["replaced"][name] = {"fingerprint": fingerprint(crt),
                                    "not_after": run("openssl", "x509", "-in", crt, "-noout", "-enddate").stdout.strip()}
    for p in UNCHANGED:
        report["unchanged"][p] = "identical" if digest(root / p) == unchanged_before[p] else "CHANGED"
    assert all(v == "identical" for v in report["unchanged"].values()), report["unchanged"]
    report["new_ca_sha256_fingerprint"] = fingerprint(new_ca)
    report["new_ca_extensions"] = run("openssl", "x509", "-in", new_ca, "-noout", "-ext",
                                      "basicConstraints,keyUsage,subjectKeyIdentifier").stdout.split("\n")
    report["modes"] = {p: oct((root / p).stat().st_mode & 0o777) + f" {(root / p).stat().st_uid}:{(root / p).stat().st_gid}"
                       for p in REPLACED}
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
