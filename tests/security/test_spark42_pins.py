"""RD2-SEC-01 candidate D1+D2: pinning consistency and jarpatch behaviour (host, standard library only).

No network, no Docker: checks that the committed Dockerfile is exactly the generated one, that every upstream and
direct artifact is pinned by SHA-256 to a Maven Central URL, that the fixed versions are the ones the plan claims,
and the jarpatch rules added for the Spark 4.2.1 plan (ServiceLoader parsing, modified UTF-8 literals, upstream
baseline gaps, tolerated constants).
"""
import importlib.util
import json
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "infra/docker/jar-remediation"
DOCKERFILE = ROOT / "infra/docker/spark42.Dockerfile"
SHA = re.compile(r"^[0-9a-f]{64}$")
CENTRAL = "https://repo.maven.apache.org/maven2/"

spec = importlib.util.spec_from_file_location("jarpatch", HERE / "jarpatch.py")
jarpatch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jarpatch)


def plan():
    return json.loads((HERE / "plan-spark-4.2.1.json").read_text(encoding="utf-8"))


def artifacts():
    return [line.split("\t") for line in (HERE / "spark42-artifacts.tsv").read_text(encoding="utf-8").splitlines()
            if line and not line.startswith("#")]


class PinTests(unittest.TestCase):
    def test_dockerfile_is_generated_output(self):
        rc = subprocess.run([sys.executable, "-I", str(HERE / "gen_spark42_dockerfile.py"), str(ROOT), "--check"]).returncode
        self.assertEqual(rc, 0, "spark42.Dockerfile differs from gen_spark42_dockerfile.py output")

    def test_every_upstream_artifact_is_pinned_in_dockerfile(self):
        text = DOCKERFILE.read_text(encoding="utf-8")
        urls = json.loads((HERE / "spark42-upstream-urls.json").read_text(encoding="utf-8"))
        seen = set()
        for job in plan()["jars"]:
            for rep in job["replace"]:
                for a in rep["original"] + rep["patched"]:
                    self.assertRegex(a["sha256"], SHA)
                    self.assertTrue(urls[a["file"]].startswith(CENTRAL) and urls[a["file"]].endswith("/" + a["file"]))
                    self.assertIn(f"--checksum=sha256:{a['sha256']} {urls[a['file']]} /tmp/upstream/{a['file']}", text)
                    seen.add(a["file"])
        self.assertEqual(len(seen), len(urls))

    def test_every_direct_artifact_is_pinned_in_dockerfile(self):
        text = DOCKERFILE.read_text(encoding="utf-8")
        dirs = {"spark": "/opt/spark/jars", "bronze": "/opt/bronze-jars", "kafka": "/opt/kafka-jars"}
        rows = artifacts()
        self.assertEqual(len(rows), 38)
        for f, sha, url, target in rows:
            self.assertRegex(sha, SHA)
            self.assertTrue(url.startswith(CENTRAL) and url.endswith("/" + f), url)
            self.assertIn(f"--checksum=sha256:{sha} {url} {dirs[target]}/{f}", text)

    def test_base_images_are_digest_pinned(self):
        for line in DOCKERFILE.read_text(encoding="utf-8").splitlines():
            if line.startswith("FROM ") and " AS " in line:
                ref = line.split()[1]
                if "@" in ref or ref.startswith(("spark42-", "api42-", "ml42-")):
                    continue
                self.fail(f"unpinned base image: {line}")
        self.assertIn("spark:4.2.1-python3@sha256:", DOCKERFILE.read_text(encoding="utf-8"))

    def test_fixed_versions_are_the_remediating_ones(self):
        # Fixed versions per the Trivy DB of 2026-12-10: Jetty CVE-2026-10050 >= 12.1.10, CVE-2026-2332 >= 12.1.7;
        # Guava CVE-2026-102554 >= 33.7.2; Jackson 2.18 line >= 2.18.11, 2.21 line >= 2.21.7.
        patched = {a["file"] for job in plan()["jars"] for rep in job["replace"] for a in rep["patched"]}
        jetty = [f for f in patched if f.startswith("jetty-")]
        self.assertEqual(len(jetty), 14)
        self.assertTrue(all(f.endswith("-12.1.16.jar") for f in jetty), jetty)
        self.assertIn("guava-33.7.2-jre.jar", patched)
        self.assertTrue({"jackson-core-2.18.12.jar", "jackson-databind-2.18.12.jar",
                         "jackson-core-2.21.9.jar", "jackson-databind-2.21.9.jar"} <= patched)
        direct = {r[0] for r in artifacts()}
        self.assertTrue({"netty-handler-4.2.22.Final.jar", "snappy-java-1.1.10.12.jar", "lz4-java-1.11.4.jar",
                         "jackson-databind-2.21.9.jar", "guava-33.7.2-jre.jar",
                         "delta-spark_4.2_2.13-4.4.1.jar", "spark-sql-kafka-0-10_2.13-4.2.1.jar"} <= direct)

    def test_every_allowed_gap_has_a_reason(self):
        allowed = plan()["allowed_unresolved"]
        self.assertEqual(len(allowed), 15)
        for a in allowed:
            self.assertGreater(len(a["reason"]), 40, a["class"])


def _class_bytes(name: str, strings: list[bytes]) -> bytes:
    """Smallest valid class file: this/super classes plus extra CONSTANT_String entries."""
    pool = []
    def utf8(b: bytes):
        pool.append(b"\x01" + struct.pack(">H", len(b)) + b)
        return len(pool)
    this_u = utf8(name.encode()); pool.append(b"\x07" + struct.pack(">H", this_u)); this_c = len(pool)
    sup_u = utf8(b"java/lang/Object"); pool.append(b"\x07" + struct.pack(">H", sup_u)); sup_c = len(pool)
    for s in strings:
        u = utf8(s); pool.append(b"\x08" + struct.pack(">H", u))
    body = b"".join(pool)
    return (b"\xca\xfe\xba\xbe" + struct.pack(">HHH", 0, 61, len(pool) + 1) + body
            + struct.pack(">HHHH", 0x21, this_c, sup_c, 0) + struct.pack(">HHH", 0, 0, 0))


class JarpatchRuleTests(unittest.TestCase):
    def test_providers_ignore_comments_and_blank_lines(self):
        upstream = b"#\n# licence header\n#\norg.example.A\n\norg.example.B # trailing\n"
        self.assertEqual(jarpatch.providers(upstream), ["org.example.A", "org.example.B"])
        self.assertEqual(jarpatch.providers(b"org.example.A\norg.example.B\n"), jarpatch.providers(upstream))

    def test_modified_utf8_literal_does_not_crash(self):
        cf = jarpatch.ClassFile(_class_bytes("a/B", [b"\xc0\x80", b"org.sparkproject.jetty.Missing"]))
        lits = cf.string_literals()
        self.assertIn("org.sparkproject.jetty.Missing", lits)
        self.assertEqual(len(lits), 2)

    def _verify(self, classes: dict[str, bytes], services: dict[str, bytes], plan_obj: dict, **kw):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "cp"; d.mkdir()
            import zipfile
            with zipfile.ZipFile(d / "x.jar", "w") as z:
                for n, b in classes.items():
                    z.writestr(n, b)
                for n, b in services.items():
                    z.writestr(n, b)
            extra = {k: Path(tmp) / v for k, v in kw.items()}
            for k, v in kw.items():
                if k == "baseline":
                    (Path(tmp) / v).write_text(json.dumps({"a/B": ["reflective org.sparkproject.jetty.Missing"]}))
            return jarpatch.verify(plan_obj, [d], extra.get("report"), extra.get("emit"), extra.get("baseline"))

    PLAN = {"jars": [{"jar": "x", "replace": [{"prefixes": ["org/sparkproject/jetty/"]}]}], "allowed_unresolved": []}

    def test_reflective_name_gap_fails_without_baseline(self):
        cls = {"a/B.class": _class_bytes("a/B", [b"org.sparkproject.jetty.Missing"])}
        self.assertEqual(self._verify(cls, {}, self.PLAN), 1)

    def test_identical_upstream_gap_is_inherited_not_failed(self):
        cls = {"a/B.class": _class_bytes("a/B", [b"org.sparkproject.jetty.Missing"])}
        self.assertEqual(self._verify(cls, {}, self.PLAN, baseline="base.json"), 0)

    def test_package_resources_are_relocated_with_their_package(self):
        # Regression (RD2-SEC-01 d1): apply dropped org/eclipse/jetty/http/mime.properties & co. when replacing Jetty.
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            jar = Path(tmp) / "up.jar"
            with zipfile.ZipFile(jar, "w") as z:
                z.writestr("org/eclipse/jetty/http/Mime.class", _class_bytes("org/eclipse/jetty/http/Mime", []))
                z.writestr("org/eclipse/jetty/http/mime.properties", b"txt=text/plain\n")
                z.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\n")
            entries = jarpatch.relocated_entries([({"file": "up.jar"}, zipfile.ZipFile(jar))],
                                                 [["org/eclipse/jetty/", "org/sparkproject/jetty/"]])
        self.assertEqual(entries["org/sparkproject/jetty/http/mime.properties"], b"txt=text/plain\n")
        self.assertIn("org/sparkproject/jetty/http/Mime.class", entries)
        self.assertNotIn("META-INF/MANIFEST.MF", entries)

    def test_written_entries_pin_platform_independent_zip_metadata(self):
        # Static check (RD2-SEC-01 reproducibility): zipfile records create_system=0 on Windows and 3 on
        # Linux, which made host and image JARs differ on every entry. Every ZipInfo written must pin it.
        import inspect
        source = inspect.getsource(jarpatch.apply)
        self.assertEqual(jarpatch.ZIP_UNIX, 3)
        self.assertGreater(source.count("zipfile.ZipInfo("), 0)
        self.assertEqual(source.count("zipfile.ZipInfo("), source.count("zi.create_system = ZIP_UNIX"))

    def test_missing_service_provider_fails(self):
        cls = {"org/sparkproject/jetty/I.class": _class_bytes("org/sparkproject/jetty/I", [])}
        svc = {"META-INF/services/org.sparkproject.jetty.I": b"org.sparkproject.jetty.Impl\n"}
        self.assertEqual(self._verify(cls, svc, self.PLAN), 1)
        cls["org/sparkproject/jetty/Impl.class"] = _class_bytes("org/sparkproject/jetty/Impl", [])
        self.assertEqual(self._verify(cls, svc, self.PLAN), 0)


if __name__ == "__main__":
    unittest.main()
