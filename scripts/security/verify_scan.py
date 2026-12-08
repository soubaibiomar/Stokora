"""Fail-closed integrity verification of one Trivy image scan (SEC-01 Cycle 03).

Usage:
  python verify_scan.py --role ROLE --image-id sha256:... --vuln X.vuln.json --sbom X.sbom.cdx.json
         --scan-log X.scan.log --sbom-log X.sbom.log --db-dir DIR --java-db-dir DIR
         [--db-sha256 HEX] [--java-db-sha256 HEX] [--scan-rc N] [--sbom-rc N] [--expectations FILE]
         [--embedded-dir DIR]   (output of trivy_scan.sh: list.txt, N.sbom.json, N.trivy.json, N.rc, N.log)

Every check is mandatory. The script never filters or rewrites findings; it only refuses evidence that is
incomplete, malformed, for a different image, produced with an incomplete database, or missing the analyser
coverage that the role's content requires. Exit 0 = PASS, 1 = FAIL. A JSON verdict is printed on stdout.
"""
import argparse
import collections
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_time(value):
    value = re.sub(r"(\.\d{6})\d*", r"\1", value.replace("Z", "+00:00"))
    return dt.datetime.fromisoformat(value)


def main(argv=None):
    p = argparse.ArgumentParser()
    for name in ("role", "image-id", "vuln", "sbom", "scan-log", "sbom-log", "db-dir", "java-db-dir"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--db-sha256"); p.add_argument("--java-db-sha256")
    p.add_argument("--scan-rc", type=int, default=0); p.add_argument("--sbom-rc", type=int, default=0)
    p.add_argument("--expectations", default=str(HERE / "scan-expectations.json"))
    p.add_argument("--embedded-dir")
    p.add_argument("--os-vendors", help="rpm NVR|VENDOR inventory (trivy_scan.sh); mandatory for redhat roles")
    a = p.parse_args(argv)
    exp = json.loads(Path(a.expectations).read_text(encoding="utf-8"))
    role = exp["roles"].get(a.role)
    checks = []
    os_unmatched = {}

    def check(name, ok, detail=""):
        checks.append({"check": name, "status": "PASS" if ok else "FAIL", "detail": detail})
        return ok

    check("role defined", role is not None, a.role)
    role = role or {"os_family": None, "result_types": [], "sbom_purl_types": [], "java_db_required": True,
                    "forbidden_result_types": []}
    check("scan exit code", a.scan_rc == 0, str(a.scan_rc))
    check("sbom exit code", a.sbom_rc == 0, str(a.sbom_rc))

    # Databases: complete, expected schema, recorded hash, fresh relative to the scan.
    dbs = {}
    for label, d, schema, file, want in (("vulnerability", a.db_dir, exp["scanner"]["vulnerability_db_schema"], "trivy.db", a.db_sha256),
                                         ("java", a.java_db_dir, exp["scanner"]["java_db_schema"], "trivy-java.db", a.java_db_sha256)):
        meta_path, db_path = Path(d) / "metadata.json", Path(d) / file
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 - any unreadable metadata fails closed
            check(f"{label} db metadata", False, repr(e)); continue
        dbs[label] = meta
        check(f"{label} db schema", meta.get("Version") == schema, str(meta.get("Version")))
        size = db_path.stat().st_size if db_path.exists() else 0
        check(f"{label} db present and non-trivial", size > 1_000_000, f"{size} bytes")
        if size:
            digest = sha256(db_path)
            if want:
                check(f"{label} db sha256 matches recorded snapshot", digest == want.lower(), digest)
            else:
                check(f"{label} db sha256 recorded", False, f"no expected hash supplied; actual {digest}")

    # Vulnerability report.
    try:
        v = json.loads(Path(a.vuln).read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        check("vulnerability json parses", False, repr(e)); v = {}
    else:
        check("vulnerability json parses", True)
    meta = v.get("Metadata") or {}
    check("schema version", v.get("SchemaVersion") == 2, str(v.get("SchemaVersion")))
    check("artifact type", v.get("ArtifactType") == "container_image", str(v.get("ArtifactType")))
    check("exact image id (artifact)", v.get("ArtifactName") == a.image_id, str(v.get("ArtifactName")))
    check("exact image id (metadata)", meta.get("ImageID") == a.image_id, str(meta.get("ImageID")))
    check("layer diff ids present", bool(meta.get("DiffIDs")), str(len(meta.get("DiffIDs") or [])))
    os_family = (meta.get("OS") or {}).get("Family")
    check("operating system detected", os_family == role["os_family"], f"{os_family} expected {role['os_family']}")
    created = v.get("CreatedAt")
    if created and dbs.get("vulnerability"):
        age = (parse_time(created) - parse_time(dbs["vulnerability"]["UpdatedAt"])).total_seconds() / 3600
        check("vulnerability db age at scan", 0 <= age <= exp["scanner"]["max_db_age_hours_at_scan"], f"{age:.1f} h")
    else:
        check("scan timestamp", False, "CreatedAt or db metadata missing")
    results = v.get("Results") or []
    types = collections.Counter(r.get("Type") for r in results)
    missing = sorted(set(role["result_types"]) - set(types))
    check("expected analyser coverage", not missing, f"present {dict(types)} missing {missing}")
    forbidden = sorted(set(role["forbidden_result_types"]) & set(types))
    check("no unexpected ecosystem", not forbidden, str(forbidden))
    malformed = [r.get("Target") for r in results for x in (r.get("Vulnerabilities") or [])
                 if not (x.get("VulnerabilityID") and x.get("PkgName") and x.get("InstalledVersion") and x.get("Severity"))]
    check("well-formed findings", not malformed, f"{len(malformed)} malformed")

    # SBOM.
    try:
        s = json.loads(Path(a.sbom).read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        check("sbom parses", False, repr(e)); s = {}
    else:
        check("sbom parses", True)
    check("sbom format", s.get("bomFormat") == "CycloneDX" and str(s.get("specVersion", "")).startswith("1."),
          f"{s.get('bomFormat')} {s.get('specVersion')}")
    subject = ((s.get("metadata") or {}).get("component") or {}).get("name")
    check("sbom subject is the exact image", subject == a.image_id, str(subject))
    comps = s.get("components") or []
    purls = collections.Counter((c.get("purl") or "pkg:none/").split(":", 1)[1].split("/", 1)[0] for c in comps)
    check("sbom non-empty", len(comps) > 0, str(len(comps)))
    missing_purls = sorted(set(role["sbom_purl_types"]) - set(purls))
    check("sbom ecosystem coverage", not missing_purls, f"{dict(purls)} missing {missing_purls}")
    no_version = [c.get("name") for c in comps if c.get("purl") and not c.get("version")]
    check("sbom components versioned", not no_version, f"{len(no_version)} without version")

    # Embedded third-party SBOMs: each must be extracted and scanned on its own. Components the scanner cannot
    # match (no supported purl ecosystem) must carry a recorded manual review; nothing is filtered.
    emb_sev, emb_ids, emb_entries, embedded_ok = collections.Counter(), set(), [], False
    emb_exp = exp.get("embedded_sbom", {})
    if a.embedded_dir:
        d = Path(a.embedded_dir)
        listed = [l for l in (d / "list.txt").read_text(encoding="utf-8").splitlines() if l.strip()] if (d / "list.txt").exists() else None
        list_rc = (d / "list.rc").read_text().strip() if (d / "list.rc").exists() else None
        embedded_ok = check("embedded sbom discovery ran", listed is not None and list_rc == "0", f"rc={list_rc}")
        for i, path in enumerate(listed or [], 1):
            entry = {"path": path}
            rc = (d / f"{i}.rc").read_text().strip() if (d / f"{i}.rc").exists() else None
            cp_rc = (d / f"{i}.cp.rc").read_text().strip() if (d / f"{i}.cp.rc").exists() else None
            try:
                src = json.loads((d / f"{i}.sbom.json").read_text(encoding="utf-8"))
                res = json.loads((d / f"{i}.trivy.json").read_text(encoding="utf-8"))
            except Exception as e:  # noqa: BLE001
                embedded_ok &= check(f"embedded sbom {i} readable", False, f"{path}: {e!r}"); continue
            log = (d / f"{i}.log").read_text(encoding="utf-8", errors="replace") if (d / f"{i}.log").exists() else ""
            bad = [l for l in log.splitlines() if re.search(r"\t(ERROR|FATAL)\t|panic:|failed to", l, re.I)]
            ok = check(f"embedded sbom {i} scanned", cp_rc == "0" and rc == "0" and res.get("SchemaVersion") == 2
                       and res.get("ArtifactType") == "cyclonedx" and not bad, f"{path} cp={cp_rc} rc={rc} {' | '.join(bad[:2])}")
            ecomps = src.get("components") or []
            eco = collections.Counter(((c.get("purl") or "pkg:none/").split(":", 1)[1].split("/", 1)[0]) for c in ecomps)
            matched = {r.get("Type") for r in res.get("Results") or []}
            unmatched = sorted({(c.get("purl") or c.get("name") or "?").split("?")[0] for c in ecomps
                                if ((c.get("purl") or "pkg:none/").split(":", 1)[1].split("/", 1)[0]) not in matched})
            reviewed = emb_exp.get("manual_review", {})
            missing_review = [u for u in unmatched if u not in reviewed]
            ok &= check(f"embedded sbom {i} unmatched components reviewed", not missing_review,
                        f"{path}: unreviewed {missing_review}")
            for r in res.get("Results") or []:
                for x in r.get("Vulnerabilities") or []:
                    emb_sev[x.get("Severity")] += 1
                    if x.get("Severity") in ("CRITICAL", "HIGH"):
                        emb_ids.add(x.get("VulnerabilityID"))
            entry.update(components=len(ecomps), ecosystems=dict(eco), matched=sorted(t for t in matched if t),
                         unmatched_reviewed={u: reviewed[u] for u in unmatched if u in reviewed})
            emb_entries.append(entry)
            embedded_ok &= ok
    else:
        check("embedded sbom discovery ran", False, "--embedded-dir not supplied")

    # Logs: complete analyser runs, no errors, only allow-listed warnings. The third-party-SBOM warnings are
    # accepted only when every embedded SBOM was scanned and reviewed above.
    allowed = list(exp["allowed_log_warnings"]) + (emb_exp.get("warnings", []) if embedded_ok and emb_entries else [])
    for label, path in (("scan", a.scan_log), ("sbom", a.sbom_log)):
        try:
            lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception as e:  # noqa: BLE001
            check(f"{label} log readable", False, repr(e)); continue
        bad = [l for l in lines if re.search(r"\t(ERROR|FATAL)\t|panic:|failed to|unable to (analyze|open|read)", l, re.I)]
        warns = [l for l in lines if "\tWARN\t" in l and not any(w in l for w in allowed)]
        check(f"{label} log free of errors", not bad, " | ".join(bad[:3]))
        check(f"{label} log free of unexpected warnings", not warns, " | ".join(warns[:3]))
        if label == "scan":
            text = "\n".join(lines)
            check("scan log OS detection", "Detected OS" in text)
            for t in role["result_types"]:
                tag = f"[{t}]"  # Trivy prefixes each detector log line with its type, e.g. [debian], [redhat], [jar]
                check(f"scan log ran {t} detector", f"{tag} Detecting " in text)  # e.g. "[redhat] Detecting RHEL/CentOS vulnerabilities..."
            # Cycle 05: the OS detector must have matched every installed OS package. Trivy's RHEL detector silently
            # skips RPMs whose vendor is not Red Hat (e.g. PGDG PostgreSQL), so a zero count can hide an unscanned
            # package. Each skipped package needs a dated manual review; gpg-pubkey pseudo-packages are not software.
            os_pkgs = [p for r in results if r.get("Class") == "os-pkgs" for p in (r.get("Packages") or [])]
            m = re.search(r"\] Detecting [^\n]*pkg_num=(\d+)", text)
            detected = int(m.group(1)) if m else None
            if role["os_family"] == "redhat":
                foreign, ok = [], True
                try:
                    for line in Path(a.os_vendors).read_text(encoding="utf-8").splitlines():
                        nvr, _, vendor = line.partition("|")
                        if line.strip() and not nvr.startswith("gpg-pubkey-") and vendor.strip() != "Red Hat, Inc.":
                            foreign.append(nvr.strip())
                except Exception as e:  # noqa: BLE001
                    ok = False; check("rpm vendor inventory captured", False, repr(e))
                if ok:
                    check("rpm vendor inventory captured", True, a.os_vendors)
                pseudo = [p for p in os_pkgs if p.get("Name") == "gpg-pubkey"]
                reviewed = exp.get("os_unmatched_review", {})
                unreviewed = [f for f in foreign if f not in reviewed]
                check("non-vendor OS packages have a dated manual review", ok and not unreviewed, f"unreviewed {unreviewed}")
                check("os detector matched every vendor OS package", ok and detected == len(os_pkgs) - len(pseudo) - len(foreign),
                      f"detected={detected} os_packages={len(os_pkgs)} pseudo={len(pseudo)} foreign={len(foreign)}")
                os_unmatched.update({f: reviewed[f] for f in foreign if f in reviewed})
            else:
                check("os detector matched every OS package", detected == len(os_pkgs),
                      f"detected={detected} os_packages={len(os_pkgs)}")

    sev = collections.Counter(x.get("Severity") for r in results for x in (r.get("Vulnerabilities") or []))
    ids = {x.get("VulnerabilityID") for r in results for x in (r.get("Vulnerabilities") or []) if x.get("Severity") in ("CRITICAL", "HIGH")}
    verdict = "PASS" if all(c["status"] == "PASS" for c in checks) else "FAIL"
    out = {"verdict": verdict, "role": a.role, "image_id": a.image_id,
           "critical": sev["CRITICAL"], "high": sev["HIGH"], "distinct_critical_high": len(ids),
           "sbom_components": len(comps), "sbom_sha256": sha256(a.sbom) if Path(a.sbom).exists() else None,
           "embedded": {"critical": emb_sev["CRITICAL"], "high": emb_sev["HIGH"], "medium": emb_sev["MEDIUM"],
                        "distinct_critical_high": len(emb_ids), "sboms": emb_entries},
           "os_unmatched_reviewed": os_unmatched,
           "db": dbs, "checks": checks}
    print(json.dumps(out, indent=1))
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
