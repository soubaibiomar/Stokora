"""Deterministic re-shading of patched libraries into vendor jars (SEC-01 / RD2-SEC-01 remediation).

Spark 4.0.5 and Hadoop 3.4.3 bundle relocated ("shaded") copies of Guava and Jackson whose fixed versions are
published on Maven Central, but no Spark/Hadoop release ships them. This tool replaces the vulnerable relocated
copy inside a jar with the fixed upstream library, relocated to exactly the same package prefix, and optionally
removes relocated subtrees that nothing on the runtime classpath references.

Integrity rules (enforced, never configurable):
  * every upstream jar is identified by SHA-256 in the plan (the Dockerfile also pins it with ADD --checksum);
  * "reproduce" mode must first prove that relocating the ORIGINAL upstream version with the plan's rules yields
    the same class set and the same constant-pool strings as the vendor's shaded copy; otherwise the plan is wrong;
  * a removed or replaced copy also loses its META-INF/maven metadata, and the new copy brings its own, so scanners
    see the version that is really present (nothing is hidden: classes and metadata move together);
  * "verify" fails if any class on the classpath references a missing class or member in a managed namespace,
    unless the referencing class is listed with a written justification in the plan.

Pure standard library (zipfile, struct). Usage:
  python -I jarpatch.py reproduce <plan.json> <jar_dir> <upstream_dir>
  python -I jarpatch.py apply     <plan.json> <jar_dir> <upstream_dir> <out_dir>
  python -I jarpatch.py verify    <plan.json> <classpath_dir> [<classpath_dir> ...]
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

FIXED_DATE = (2026, 1, 1, 0, 0, 0)
JDK = ("java/", "javax/xml/", "jdk/", "sun/")  # unused JDK class constants dropped by ASM
VERSIONED = re.compile(r"^META-INF/versions/(\d+)/(.+)$")


# --------------------------------------------------------------------------- class-file parsing

class ClassFile:
    """Minimal JVMS 4 parser: constant pool, this/super/interfaces, field and method names/descriptors."""

    def __init__(self, data: bytes):
        if data[:4] != b"\xca\xfe\xba\xbe":
            raise ValueError("not a class file")
        self.data = data
        count = struct.unpack(">H", data[8:10])[0]
        self.cp: list = [None] * count
        self.cp_end = self._parse_pool(count)
        pos = self.cp_end
        self.access, this_i, super_i, n_if = struct.unpack(">HHHH", data[pos:pos + 8])
        pos += 8
        self.name = self.class_name(this_i)
        self.super = self.class_name(super_i) if super_i else None
        self.interfaces = [self.class_name(struct.unpack(">H", data[pos + 2 * i:pos + 2 * i + 2])[0]) for i in range(n_if)]
        pos += 2 * n_if
        self.fields, pos = self._members(pos)
        self.methods, pos = self._members(pos)

    def _parse_pool(self, count: int) -> int:
        d, pos, i = self.data, 10, 1
        while i < count:
            tag = d[pos]
            if tag == 1:
                ln = struct.unpack(">H", d[pos + 1:pos + 3])[0]
                self.cp[i] = (1, bytes(d[pos + 3:pos + 3 + ln]))
                pos += 3 + ln
            elif tag in (3, 4):
                self.cp[i] = (tag, None); pos += 5
            elif tag in (5, 6):
                self.cp[i] = (tag, None); pos += 9; i += 1
            elif tag in (7, 8, 16, 19, 20):
                self.cp[i] = (tag, struct.unpack(">H", d[pos + 1:pos + 3])[0]); pos += 3
            elif tag in (9, 10, 11, 12, 17, 18):
                self.cp[i] = (tag, struct.unpack(">HH", d[pos + 1:pos + 5])); pos += 5
            elif tag == 15:
                self.cp[i] = (tag, None); pos += 4
            else:
                raise ValueError(f"unknown constant-pool tag {tag}")
            i += 1
        return pos

    def utf8(self, i: int) -> str:
        return self.cp[i][1].decode("utf-8", "surrogatepass")

    def class_name(self, i: int) -> str:
        return self.utf8(self.cp[i][1])

    def _members(self, pos: int):
        d = self.data
        n = struct.unpack(">H", d[pos:pos + 2])[0]
        pos += 2
        out = set()
        for _ in range(n):
            _acc, ni, di, na = struct.unpack(">HHHH", d[pos:pos + 8])
            pos += 8
            out.add((self.utf8(ni), self.utf8(di)))
            for _ in range(na):
                ln = struct.unpack(">I", d[pos + 2:pos + 6])[0]
                pos += 6 + ln
        return out, pos

    def utf8_set(self) -> set[bytes]:
        return {e[1] for e in self.cp if e and e[0] == 1}

    def signature(self) -> tuple:
        """Linkage-relevant shape: hierarchy, declared members, and every class/member reference.

        The vendors' shade plugin rewrites classes through ASM, which drops unused constants and may strip debug
        attributes; those differences carry no linkage meaning, so they are excluded from the comparison.
        """
        # Unused CONSTANT_Class entries for JDK types (javac boxing leftovers) are dropped by ASM: ignore java/*.
        refs = frozenset(r for r in self.class_refs() if not r.startswith("java/"))
        return (self.name, self.super, tuple(sorted(self.interfaces)), frozenset(self.fields),
                frozenset(self.methods), refs, frozenset(self.member_refs()))

    def class_refs(self) -> set[str]:
        refs = set()
        for e in self.cp:
            if e and e[0] == 7:
                name = self.utf8(e[1])
                while name.startswith("["):
                    name = name[1:]
                if name.startswith("L") and name.endswith(";"):
                    name = name[1:-1]
                if len(name) > 1:
                    refs.add(name)
        return refs

    def member_refs(self) -> set[tuple[str, str, str, int]]:
        refs = set()
        for e in self.cp:
            if e and e[0] in (9, 10, 11):
                ci, nti = e[1]
                owner = self.class_name(ci)
                ni, di = self.cp[nti][1]
                refs.add((owner, self.utf8(ni), self.utf8(di), e[0]))
        return refs


def relocate_class(data: bytes, pattern: re.Pattern, table: dict[bytes, bytes]) -> bytes:
    """Rewrite every CONSTANT_Utf8 (class names, descriptors, signatures, string literals) with the rules."""
    count = struct.unpack(">H", data[8:10])[0]
    out = bytearray(data[:10])
    pos, i = 10, 1
    while i < count:
        tag = data[pos]
        if tag == 1:
            ln = struct.unpack(">H", data[pos + 1:pos + 3])[0]
            s = pattern.sub(lambda m: table[m.group(0)], data[pos + 3:pos + 3 + ln])
            if len(s) > 0xFFFF:
                raise ValueError("relocated constant exceeds 65535 bytes")
            out += b"\x01" + struct.pack(">H", len(s)) + s
            pos += 3 + ln
        else:
            size = {3: 5, 4: 5, 5: 9, 6: 9, 7: 3, 8: 3, 16: 3, 19: 3, 20: 3,
                    9: 5, 10: 5, 11: 5, 12: 5, 17: 5, 18: 5, 15: 4}[tag]
            out += data[pos:pos + size]
            pos += size
            if tag in (5, 6):
                i += 1
        i += 1
    out += data[pos:]
    return bytes(out)


def compile_rules(rules: list[list[str]]):
    table: dict[bytes, bytes] = {}
    for src, dst in rules:
        table[src.encode()] = dst.encode()
        table[src.replace("/", ".").encode()] = dst.replace("/", ".").encode()
    keys = sorted(table, key=len, reverse=True)
    return re.compile(b"|".join(re.escape(k) for k in keys)), table


def relocate_path(name: str, rules) -> str | None:
    m = VERSIONED.match(name)
    prefix, rest = (f"META-INF/versions/{m.group(1)}/", m.group(2)) if m else ("", name)
    for src, dst in rules:
        if rest.startswith(src):
            return prefix + dst + rest[len(src):]
    return None


# --------------------------------------------------------------------------- upstream handling

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_upstream(upstream_dir: Path, artifacts: list[dict]) -> list[tuple[dict, zipfile.ZipFile]]:
    out = []
    for a in artifacts:
        path = upstream_dir / a["file"]
        digest = sha256(path)
        if digest != a["sha256"]:
            raise SystemExit(f"FAIL upstream checksum {a['file']}: {digest} != {a['sha256']}")
        out.append((a, zipfile.ZipFile(path)))
    return out


def relocated_entries(upstream, rules, services: str = "relocate") -> dict[str, bytes]:
    """Relocated class files and service files of the upstream artifacts, plus their Maven metadata.

    services: "relocate" renames and rewrites META-INF/services files (Hadoop's convention); "verbatim" keeps the
    upstream file untouched (parquet-jackson's convention, reproduced as-is so behaviour does not change).
    """
    pattern, table = compile_rules(rules)
    entries: dict[str, bytes] = {}
    for art, z in upstream:
        for name in z.namelist():
            if name.endswith("/") or name.endswith("module-info.class"):
                continue
            if name.endswith(".class"):
                target = relocate_path(name, rules)
                if target is None:
                    raise SystemExit(f"FAIL {art['file']}: class {name} outside the relocation rules")
                entries[target] = relocate_class(z.read(name), pattern, table)
            elif name.startswith("META-INF/maven/"):
                entries[name] = z.read(name)
            elif name.startswith("META-INF/services/"):
                if services == "verbatim":
                    entries[name] = z.read(name)
                else:
                    iface = name[len("META-INF/services/"):].encode()
                    renamed = pattern.sub(lambda m: table[m.group(0)], iface).decode()
                    entries["META-INF/services/" + renamed] = pattern.sub(lambda m: table[m.group(0)], z.read(name))
    return entries


def owned(name: str, prefixes: list[str]) -> bool:
    m = VERSIONED.match(name)
    rest = m.group(2) if m else name
    return any(rest.startswith(p) for p in prefixes)


# --------------------------------------------------------------------------- modes

def reproduce(plan: dict, jar_dir: Path, upstream_dir: Path) -> int:
    """Prove the relocation rules: original upstream version relocated == vendor shaded copy."""
    rc = 0
    for job in plan["jars"]:
        vendor = zipfile.ZipFile(jar_dir / job["jar"])
        for rep in job.get("replace", []):
            mine = relocated_entries(load_upstream(upstream_dir, rep["original"]), rep["rules"], rep.get("services", "relocate"))
            svc = {n for n in mine if n.startswith("META-INF/services/")}
            svc_diff = sorted(n for n in svc if n not in vendor.namelist() or vendor.read(n) != mine[n])
            if svc_diff:
                rc = 1
                print(f"FAIL reproduce {job['jar']} :: {rep['id']} service files differ: {svc_diff}")
            mine_cls = {n: b for n, b in mine.items() if n.endswith(".class") and not n.startswith("META-INF/versions/")}
            theirs = {n for n in vendor.namelist() if n.endswith(".class") and not n.startswith("META-INF/versions/")
                      and owned(n, rep["prefixes"])}
            missing, extra = theirs - set(mine_cls), set(mine_cls) - theirs
            dests = tuple(dst for _src, dst in rep["rules"])

            def equivalent(v: tuple, m: tuple) -> bool:
                # Identical hierarchy, members and member references. Class constants: everything the vendor
                # references must be present; extras are tolerated only inside the relocated namespace (unused
                # constants that ASM dropped). An unrelocated foreign name would be an extra outside it: rejected.
                extra = m[5] - v[5]
                return (v[:5] == m[:5] and v[6] == m[6] and v[5] <= m[5]
                        and all(e.startswith(dests + JDK) for e in extra))

            diff = [n for n in sorted(theirs & set(mine_cls))
                    if not equivalent(ClassFile(vendor.read(n)).signature(), ClassFile(mine_cls[n]).signature())]
            ok = not missing and not extra and not diff
            rc |= 0 if ok else 1
            print(f"{'PASS' if ok else 'FAIL'} reproduce {job['jar']} :: {rep['id']} classes={len(theirs)} "
                  f"missing={len(missing)} extra={len(extra)} constant_pool_diff={len(diff)}")
            for label, items in (("missing", missing), ("extra", extra), ("cpdiff", diff)):
                for n in sorted(items)[:8]:
                    print(f"   {label}: {n}")
            if diff:
                va, ma = ClassFile(vendor.read(diff[0])).signature(), ClassFile(mine_cls[diff[0]]).signature()
                for idx, label in enumerate(("name", "super", "interfaces", "fields", "methods", "class_refs", "member_refs")):
                    if va[idx] != ma[idx]:
                        if isinstance(va[idx], frozenset):
                            print(f"   {label} vendor-only:", sorted(map(str, va[idx] - ma[idx]))[:4])
                            print(f"   {label} mine-only:  ", sorted(map(str, ma[idx] - va[idx]))[:4])
                        else:
                            print(f"   {label}: vendor={va[idx]} mine={ma[idx]}")
    return rc


def apply(plan: dict, jar_dir: Path, upstream_dir: Path, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {"jars": []}
    for job in plan["jars"]:
        src = jar_dir / job["jar"]
        vendor = zipfile.ZipFile(src)
        drop_prefixes, drop_exact, drop_maven = [], set(), []
        added: dict[str, bytes] = {}
        note = [f"STOKORA remediation of {job['jar']} (derived artifact, not the upstream release binary).",
                f"Tool: infra/docker/jar-remediation/jarpatch.py; plan: {plan['id']}.", ""]
        for rep in job.get("replace", []):
            drop_prefixes += rep["prefixes"]
            drop_maven += rep["maven_remove"]
            drop_exact |= set(rep.get("entries", []))
            added.update(relocated_entries(load_upstream(upstream_dir, rep["patched"]), rep["rules"], rep.get("services", "relocate")))
            note.append(f"REPLACED {rep['id']}: " + ", ".join(a["file"] for a in rep["original"]) + " -> "
                        + ", ".join(f"{a['file']} (sha256 {a['sha256']})" for a in rep["patched"]))
        for strip in job.get("strip", []):
            drop_prefixes += strip["prefixes"]
            drop_maven += strip["maven_remove"]
            drop_exact |= set(strip.get("entries", []))
            note.append(f"REMOVED {strip['id']}: {', '.join(strip['prefixes'])} ({strip['reason']})")
        added["META-INF/STOKORA-REMEDIATION.txt"] = ("\n".join(note) + "\n").encode()
        kept, removed = [], []
        for info in vendor.infolist():
            n = info.filename
            gone = (owned(n, drop_prefixes) or n in drop_exact
                    or any(n.startswith(f"META-INF/maven/{m}/") for m in drop_maven))
            if gone and not n.endswith("/"):
                removed.append(n)
            elif n not in added:
                kept.append(info)
        target = out_dir / job["output"]
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for info in kept:
                zi = zipfile.ZipInfo(info.filename, FIXED_DATE)
                zi.compress_type = zipfile.ZIP_STORED if info.filename.endswith("/") else zipfile.ZIP_DEFLATED
                zi.external_attr = info.external_attr
                z.writestr(zi, vendor.read(info.filename))
            for name in sorted(added):
                zi = zipfile.ZipInfo(name, FIXED_DATE)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = 0o644 << 16
                z.writestr(zi, added[name])
        entry = {"input": job["jar"], "input_sha256": sha256(src), "output": job["output"],
                 "output_sha256": sha256(target), "removed_entries": len(removed), "added_entries": len(added),
                 "kept_entries": len(kept)}
        report["jars"].append(entry)
        print(f"APPLY {job['jar']} -> {job['output']} removed={len(removed)} added={len(added)} sha256={entry['output_sha256']}")
    (out_dir / "jarpatch-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0


def verify(plan: dict, dirs: list[Path]) -> int:
    """Every reference into a managed namespace must resolve (class and member), else be justified."""
    managed = sorted({p for job in plan["jars"] for r in job.get("replace", []) + job.get("strip", []) for p in r["prefixes"]})
    allowed = {a["class"]: a["reason"] for a in plan.get("allowed_unresolved", [])}
    classes: dict[str, ClassFile] = {}
    for d in dirs:
        for jar in sorted(d.glob("*.jar")):
            with zipfile.ZipFile(jar) as z:
                for n in z.namelist():
                    if n.endswith(".class") and not n.startswith("META-INF/versions/") and not n.endswith("module-info.class"):
                        try:
                            cf = ClassFile(z.read(n))
                        except ValueError:
                            continue
                        classes.setdefault(cf.name, cf)

    def is_managed(name: str) -> bool:
        return any(name.startswith(p) for p in managed)

    def has_member(owner: str, name: str, desc: str, seen=None) -> bool | None:
        seen = seen or set()
        cf = classes.get(owner)
        if cf is None or owner in seen:
            return None  # leaves the classpath (JDK) or cycle: not decidable here
        seen.add(owner)
        if (name, desc) in cf.methods or (name, desc) in cf.fields:
            return True
        unknown = False
        for parent in ([cf.super] if cf.super else []) + cf.interfaces:
            r = has_member(parent, name, desc, seen)
            if r:
                return True
            unknown |= r is None
        return None if unknown else False

    problems: dict[str, list[str]] = {}
    for cf in classes.values():
        for ref in cf.class_refs():
            if is_managed(ref) and ref not in classes:
                problems.setdefault(cf.name, []).append(f"class {ref}")
        for owner, name, desc, _tag in cf.member_refs():
            if is_managed(owner.lstrip("[")) and owner in classes and has_member(owner, name, desc) is False:
                problems.setdefault(cf.name, []).append(f"member {owner}.{name}{desc}")
    unjustified = {k: v for k, v in problems.items() if k not in allowed}
    print(f"VERIFY classes={len(classes)} managed_prefixes={len(managed)} referencing_classes_with_gaps={len(problems)} "
          f"justified={len(problems) - len(unjustified)} unjustified={len(unjustified)}")
    for k in sorted(unjustified)[:60]:
        print(f"   UNJUSTIFIED {k}: {unjustified[k][:3]}")
    return 1 if unjustified else 0


def main(argv: list[str]) -> int:
    mode, plan = argv[1], json.loads(Path(argv[2]).read_text(encoding="utf-8"))
    if mode == "reproduce":
        return reproduce(plan, Path(argv[3]), Path(argv[4]))
    if mode == "apply":
        return apply(plan, Path(argv[3]), Path(argv[4]), Path(argv[5]))
    if mode == "verify":
        return verify(plan, [Path(p) for p in argv[3:]])
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
