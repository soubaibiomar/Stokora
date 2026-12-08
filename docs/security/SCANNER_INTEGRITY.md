# Image scan integrity (SEC-01 Cycles 03–04)

A scan counts as qualification evidence only when `scripts/security/verify_scan.py` returns **PASS** for it. The verifier never filters, suppresses or rewrites findings. It refuses evidence that is incomplete, malformed or about the wrong thing. Raw JSON, SBOM and logs are always kept, whatever the verdict.

## Workflow

```
scripts/security/trivy_scan.sh <role> <image-ref> <label> <out-dir> <db-snapshot-dir> <db-sha256> <java-db-sha256>
```

* The scanner is pinned by digest (`aquasec/trivy@sha256:6c905f47…`, 0.77.0). It runs with `--network none`, `--offline-scan`, `--skip-db-update`, `--skip-java-db-update` and read-only database mounts.
* The image is resolved to its exact local ID before scanning. The ID is scanned, not the tag.
* The exit codes of the vulnerability scan and the SBOM run are captured rather than aborting the script, and are passed to the verifier.
* **Embedded SBOMs.** The script lists every third-party SBOM inside the image (`*.dist-info/sboms/*` from PEP 770 wheels, `*.cdx.json`, `*.spdx[.json]`, `bom.json`). It copies each one out and scans it with `trivy sbom`, using the same offline database. The image scan alone does not vulnerability-match these components (see below).
* The script's exit code is the verifier's verdict (0 PASS, 1 FAIL). `<label>.integrity.json` records every check, and `<label>.embedded/` holds the embedded SBOMs, their scans and logs.

## Mandatory checks

| Area | Check |
| --- | --- |
| Execution | Scan and SBOM exit codes are 0 |
| Identity | `ArtifactName`, `Metadata.ImageID` and the SBOM subject all equal the expected image ID. Layer DiffIDs are present, `ArtifactType` is `container_image` and the report schema is 2 |
| Databases | The vulnerability DB (schema 2) and Java DB (schema 1) metadata are readable. Both files are present and larger than 1 MB. The SHA-256 of each equals the hash recorded for the snapshot; if no hash is supplied, the check fails. The vulnerability DB `UpdatedAt` is no more than 72 h before the scan |
| Coverage | The OS family is the one expected for the role. Every expected result type is present and no unexpected ecosystem appears. The scan log shows that each required detector ran |
| Findings | Every finding has an ID, package, installed version and severity |
| SBOM | Parses as CycloneDX 1.x and is non-empty. Every expected purl ecosystem is present. Every component with a purl has a version |
| Embedded SBOMs | The discovery step ran (the list is mandatory, even when empty). Each listed SBOM was copied and scanned with exit code 0, and gives a schema-2 `cyclonedx` report with no error lines. A component whose ecosystem the scanner could not match must have a dated manual review in `scan-expectations.json` (`embedded_sbom.manual_review`). Embedded findings are reported separately as `embedded.*` and are never merged away |
| Logs | No `ERROR`, `FATAL`, `panic`, `failed to …` or `unable to analyze/open/read` line. Two informational warnings are allow-listed: vendor severity selection and CycloneDX SPDX licence marshalling. The Trivy "Third-party SBOM" warnings are accepted only when every embedded SBOM passed the checks above. Any other `WARN` fails |

## Why embedded SBOMs are scanned separately

In Cycle 03 the verifier failed the Spark candidate on an unexpected warning: *Third-party SBOM may lead to inaccurate vulnerability detection*. The cause: the `cryptography` 50.0.2 and `pydantic_core` 2.50.4 wheels in the GX layer ship PEP 770 SBOMs. These list 140 Rust crates compiled into the wheels and an OpenSSL 4.0.3 statically linked into `cryptography`. The image scan produced **no** `cargo` result, so those components went unchecked. The Cycle 02 `r6` image contains the same files.

Scanning the embedded SBOMs directly gives full `cargo` coverage: 40 + 102 packages, 0 findings under the 2026-12-07 database. `pkg:generic/openssl@4.0.3` cannot be matched by any scanner ecosystem. It was reviewed manually on 2026-12-07 against the OpenSSL advisories:
* CVE-2026-120665 (Moderate, ECH server-name check bypass after HelloRetryRequest) affects 4.0.x before 4.0.4.
* CVE-2026-120667 (Moderate) is published, but whether it applies to 4.0.3 is unconfirmed.
* No CRITICAL or HIGH advisory is open against 4.0.3.

The review must be repeated whenever the `cryptography` wheel changes. A later `cryptography` release that bundles OpenSSL ≥ 4.0.4 would close CVE-2026-120665 (not yet checked).

## Expected coverage per role (`scripts/security/scan-expectations.json`)

| Role | OS | Result types | SBOM purl types | Rationale |
| --- | --- | --- | --- | --- |
| postgres | debian | debian, python-pkg | deb, pypi | CPython launcher with the hash-pinned schema subset. There is no JVM, so `jar` is forbidden |
| kafka | alpine | alpine, jar | apk, maven | JVM broker (Temurin 17 JRE since Cycle 03). Alpine `python3` ships no site-packages distributions |
| connect | alpine | alpine, jar | apk, maven | JVM worker and Debezium plugin |
| spark | debian | debian, jar, python-pkg | deb, maven, pypi | JVM Spark/Delta plus Great Expectations wheels. Embedded wheel SBOMs add `cargo` |
| postgres-ubi (Cycle 04 candidate) | redhat | redhat, python-pkg | rpm, pypi | UBI 10 minimal + PGDG PostgreSQL 16.16. Distro CPython 3.12 with the hash-pinned schema subset. `jar` forbidden |
| postgres-alpine-assessment, postgres-ubi-assessment | alpine / redhat | assessment only | — | Used only to scan the alternatives evaluated in Cycle 04. Not release roles |

Analysers irrelevant to a role (for example Go binaries or npm) are not required.

## Verifier tests

`docs/evidence/sec-01-cycle03-claude/scanner-integrity/run_verifier_tests.py` (engineering checkout) checks 22 cases:
* **Must PASS (4):** the four Cycle 03 candidate scans.
* **Must FAIL (18):** corrupted copies or arguments:
  * wrong image ID;
  * role/analyser mismatch;
  * missing JAR analyser;
  * DB hash mismatch;
  * scanner non-zero exit;
  * truncated report;
  * silently dropped JAR results;
  * empty SBOM;
  * malformed SBOM;
  * package-analysis error in the log;
  * unexpected warning;
  * malformed finding;
  * truncated databases;
  * embedded-SBOM directory not supplied;
  * embedded scan non-zero exit;
  * embedded scan result missing;
  * third-party-SBOM warning with no embedded scans;
  * unmatched embedded component without a review.

Result on 2026-12-07: **22/22 as expected**. Earlier version: 17/17 against the Cycle 02 scans. Defects found and fixed while building it:
* a verifier crash on a finding without severity;
* a POSIX path handed to Windows Python by the wrapper;
* a shadowed variable that misreported the SBOM component count (the checks themselves were unaffected).

## Cycle 04 changes

* **Detector check generalised.** Trivy logs `[redhat] Detecting RHEL/CentOS vulnerabilities...` on UBI. The verifier now requires `[<type>] Detecting ` for each expected result type instead of a per-distro phrase. 22/22 verifier tests re-run and as expected after the change.
* **New package helper `infra/docker/dnf-fail-closed.sh`** (UBI stages). Exit 90 on `gpgcheck=0`, `sslverify=0` or `skip_if_unavailable=1`; exit 91 if any enabled repository lacks `gpgcheck=1` or uses a non-HTTPS URL, or if the CA bundle is missing. Then refresh, upgrade, install, a second upgrade that must report nothing to do (92), and `rpm -Va` dependency verification (93). The PGDG repository key is pinned by SHA-256 in the Dockerfile (`ADD --checksum`) and the repository has `gpgcheck=1` and `repo_gpgcheck=1`.
* **Negative tests: 25/25 as expected** (`docs/evidence/sec-01-cycle04-claude/failclosed/results.txt`): the 15 Cycle 03 tests unchanged, plus the UBI build without network and 9 `microdnf` cases (gpgcheck off, sslverify off, skip-if-unavailable, plain HTTP, missing gpgcheck, unreachable repository, TLS verification against an untrusted fixture CA, no network, positive control).

**Integrity PASS is not vulnerability acceptance.** The verifier proves a scan is complete and about the right image. It says nothing about whether the findings are acceptable. A release set with integrity PASS on every image can still fail SEC-01 on its CRITICAL/HIGH findings. No suppression, waiver or exception is applied anywhere in this workflow.
