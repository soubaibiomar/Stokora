# STOKORA demonstration CA rotation

**Scope.** Local synthetic profile, single node. Rotates the demonstration CA and every leaf certificate of a stopped stack. It is the prerequisite for running the SEC-01 Cycle 02+ images (CPython 3.13 strict X.509) on credentials created before Cycle 02. **Status:** rehearsed on isolated copies only (SEC-01 Cycle 03). Canonical rotation needs a separate owner authorization.

## Why

* The canonical CA (`CN=stokora-demo-ca`) has `basicConstraints` but no `keyUsage` and no `subjectKeyIdentifier`. Its leaves have no `keyUsage` and no `authorityKeyIdentifier`. CPython 3.13 enables `VERIFY_X509_STRICT` by default and rejects this chain. Spark and Connect start-up checks fail on Cycle 02+ images.
* The CA private key was never retained (it lives only in a temporary directory during provisioning). A "renewal" is therefore always a full rotation: new CA, all leaves re-issued.
* The canonical certificates also expire: CA `notAfter` 2027-02-16, leaves 2027-02-15 (inventory taken 2026-12-07, public metadata only). Rotation is required before then whatever image runs.

## What changes and what does not

| Changed (backed up first) | Retired | Unchanged (verified by hash) |
| --- | --- | --- |
| `trust/ca.pem`; `pg/tls.{crt,key}`; `broker/tls.{crt,key}`, `broker/server.pem`; `connector/tls.{crt,key}`, `connector/server.pem`, `connector/operator.{crt,key}`, `connector/rest.p12` | `connector/trust.p12` (persistent legacy truststore holding the old CA; Cycle 02+ builds it under `/run` at each start) | SASL passwords and JAAS, `server.properties`, `kafka.properties`, `worker.properties`, CDC password, REST keystore password, `reader-auth/*`, `trust/format-1`; all data volumes |

Subjects, SANs, EKUs, paths, owners (postgres 999, broker 1000, connector 1001, operator root) and modes (keys `0400`, certificates `0444`, PEM bundles and PKCS12 `0600`) are those of first provisioning. New CA: RSA 3072, `CA:TRUE` critical, `keyCertSign,cRLSign` critical, SKI, 90 days. Leaves: RSA 2048, `CA:FALSE`, `digitalSignature,keyEncipherment`, SKI, AKI, 89 days.

## Procedure

1. Obtain owner authorization naming the stack, the images to run afterwards and the backup location.
2. Stop all four roles (`docker compose -f infra/compose/local.yml stop`). Rotation is offline; with every role stopped the trust change is atomic and no dual-trust window is needed.
3. Take a consistent backup of all ten volumes (copy through read-only mounts; compare a file-tree SHA-256 of each copy with its source). If PostgreSQL moves to the Trixie image, follow the [collation runbook](POSTGRES_TRIXIE_MIGRATION.md) on the same backup set.
4. Run the tool as root in a one-off, network-less container of the PostgreSQL image with the five credential volumes at their canonical paths and an **empty private** backup volume at `/backup`:
   `python infra/docker/rotate_tls.py --root /var/lib/postgresql/data --backup /backup`
   It refuses incomplete state or a non-empty backup location, verifies every new leaf with `openssl verify -x509_strict`, checks each key matches its certificate, checks no new leaf verifies against the old CA, and asserts the unchanged files are byte-identical. It prints fingerprints and expiry dates only, never key material. `--negative-fixtures` is for rehearsals only.
5. Start the stack. Verify: all roles healthy; Debezium task RUNNING (PostgreSQL `verify-full` and Kafka SASL_SSL with the new CA); Connect REST accepts the new operator certificate and rejects missing, old, expired and foreign client certificates; an old-CA client cannot verify Kafka or PostgreSQL; no credential file still carries the old CA fingerprint; PostgreSQL system identifier, replication slot, KRaft `meta.properties` and Delta logs are unchanged; one new insert yields exactly one new Kafka record and one new Bronze commit; a second run adds no commit.
6. Keep the backup set until the owner accepts the rotated state.

## Rollback

Stop the stack, restore **all ten** volumes from the consistent backup set taken in step 3 and start the previous images. Do not restore only the credential files onto a PostgreSQL volume that has been reindexed under another glibc, and do not mix the post-rotation Kafka volume with pre-rotation PostgreSQL state. The `/backup` copy of the replaced files exists for forensic comparison and partial recovery; it contains private keys and must stay private (`0700`) and out of Git, reports and screenshots.

## Evidence

Rehearsal driver, outputs and verdicts: engineering checkout `docs/evidence/sec-01-cycle03-claude/ca-rotation/` (unpublished). Summary in the [Cycle 03 audit](../../reports/audits/SEC_01_CYCLE_03.md).

Rehearsal result (2026-12-07, run 2): **45 PASS / 0 FAIL** on byte-identical copies of the canonical volumes, combined with the [collation migration](POSTGRES_TRIXIE_MIGRATION.md) (2.36 → 2.41):
* **State preserved:** system identifier, active `stokora_sales` pgoutput slot, KRaft identity and Delta log.
* **Trust:** every new leaf passes strict verification; keys are 0400. The persistent legacy truststore is retired, and no credential file still carries the legacy CA.
* **Access checks:**
  * Connect mTLS accepts the new client.
  * Connect rejects missing, old, expired and foreign-CA clients, and old-CA clients.
  * Kafka and PostgreSQL `verify-full` reject the old CA.
* **Data continuity:** Debezium resumes from stored offsets with exactly one new record. The Bronze checkpoint resumes with one commit; a second run is idempotent; a full replay deduplicates.
* **Rollback:** the backup set runs on the previous image with the legacy CA. Identity and CDC resume are verified.

Run 1 failed one Connect mTLS check because of a harness defect (no `openssl` in the Alpine Connect image). It is kept as evidence. The canonical stack was not started.
