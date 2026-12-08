# PostgreSQL 16.16: Bookworm → Trixie runtime migration and rollback

**Scope.** SEC-01 Cycle 02 (r5, qualified as r6) moves the `postgres-runtime` image from `postgres:16.16-bookworm` to `postgres:16.16-trixie`. The PostgreSQL major and minor versions, the on-disk format (`pg_control` 1300, catalog 202307071), the service UIDs/GIDs (postgres 999:999, ssl-cert 101) and the volume layout are unchanged. Only the C library changes: glibc 2.36 → 2.41. PostgreSQL records the glibc version as the collation version of every `en_US.utf8` database, so an existing Bookworm cluster opens with a collation-version mismatch warning until its collation-dependent indexes are rebuilt and the version is refreshed.

A **fresh** cluster created by the r5 image needs none of this.

**Authority.** Running this procedure on the canonical `stokora-local` volumes is an adoption decision that belongs to the project owner. Agents rehearse it on copies only.

## Verified rehearsal

`docs/evidence/sec-01-cycle02-claude/pgmig.sh` (engineering checkout, not published) copies a source volume through a read-only mount, then starts only the copy:

| Source (read-only) | System identifier | Before (glibc 2.36) | After (glibc 2.41), before REINDEX | REINDEX + REFRESH | After restart |
| --- | --- | --- | --- | --- | --- |
| `stokora-local_pg` (canonical, 4 events) | 7709565779775143976, unchanged | 510 B-tree indexes pass `bt_index_parent_check(heapallindexed)`; 10 collation-dependent | Same 510 pass; mismatch warning on `postgres`, `stokora`, `template1` | ≤ 0.08 s per database | No warning; slot `stokora_sales` (pgoutput, logical) and row count unchanged; 510 pass |
| `stokora-sec01-cycle02-qualify_pg` (r4 CDC fixture, 32 events) | 7715137643136241690, unchanged | Same | Same | ≤ 0.08 s per database | Same |

amcheck reported no ordering violation under glibc 2.41 *before* the rebuild for this synthetic data. The rebuild is still mandatory: amcheck proves the current keys are ordered, not that every future key compares identically.

**Full-stack upgrade rehearsal (release set r6).** `upgrade_rehearsal.sh` copied all ten inherited qualify volumes through read-only mounts; every copy is SHA-256-identical to its source. It migrated the PostgreSQL copy with this procedure under the r6 image, then started PostgreSQL r6, Kafka r3, Connect r3 and Spark r6, which were healthy in 42 s. System ID 7715137643136241690, the `stokora_sales` slot, the Kafka `meta.properties` hash and the Delta log hash are unchanged, and the collation version reads 2.41. One new insert produced exactly one new Kafka record from the stored offsets (42 → 43), with no re-snapshot. The r6 image differs from r5 only by Debian security updates (OpenSSL, zstd, login); glibc is the same 2.41-12+deb13u5.

## Procedure (owner-approved adoption only)

1. Record the baseline: image IDs of the four containers, `pg_controldata` system identifier, `SELECT * FROM pg_replication_slots`, `SELECT datname, datcollversion FROM pg_database`, Kafka `meta.properties` SHA-256, Connect offsets topic end offsets, and the Delta `_delta_log` hashes.
2. Stop the stack with `docker compose -f infra/compose/local.yml stop` (graceful, 45 s grace). Never use `down -v`.
3. Back up every `stokora-local_*` volume to a new named volume, copying through a read-only mount (`cp -a`). Verify the copies with `sha256sum` before continuing.
4. Build the r5 images with `docker compose -f infra/compose/local.yml build`. Start **only** PostgreSQL: `docker compose -f infra/compose/local.yml up -d postgres`.
5. As the `postgres` OS user, in each of `postgres`, `stokora` and `template1`, run:
   ```sql
   CREATE EXTENSION IF NOT EXISTS amcheck;
   SELECT bt_index_parent_check(i.indexrelid, heapallindexed => true)
     FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid JOIN pg_am a ON a.oid = c.relam
    WHERE a.amname = 'btree' AND c.relpersistence <> 't' AND i.indisvalid;
   REINDEX DATABASE <db>;
   ALTER DATABASE <db> REFRESH COLLATION VERSION;
   ```
   Abort and roll back if any amcheck call raises an error.
6. Restart PostgreSQL. Confirm that no `collation version mismatch` warning appears, the system identifier and slot match the baseline, and amcheck passes again. Drop `amcheck` if the owner does not want the extension to remain.
6a. Before starting any other role on Cycle 02+ images, rotate the legacy demonstration CA with the [TLS CA rotation runbook](TLS_CA_ROTATION.md) on the same stopped stack and the same backup set (CPython 3.13 rejects the legacy CA). Rehearsed together with this procedure in SEC-01 Cycle 03.
7. Start the remaining services. Verify health, the Connect task state, the Kafka cluster ID, and that a new synthetic change reaches Bronze exactly once.

## Rollback

* **Before step 5** (no REINDEX done): stop PostgreSQL and start the previous image. The data files are unchanged apart from normal WAL activity.
* **After step 5**: indexes rebuilt under glibc 2.41 must not be served by glibc 2.36. Restore the PostgreSQL volume backup from step 3, together with the matching Kafka, credential and stream volumes from the same consistent backup set, then start the previous images. Do not mix a post-migration PostgreSQL volume with pre-migration Kafka offsets.
* Keep the backup set until the owner has accepted the migrated state.

## Cycle 04 candidate: UBI 10 + PGDG (`postgres-ubi-runtime`)

SEC-01 Cycle 04 qualified a second runtime candidate, `stokora-postgres:sec01-cycle04-u2` (`sha256:3f82b8f2…`), built from `registry.access.redhat.com/ubi10/ubi-minimal` (pinned by digest) with PostgreSQL 16.16 from the PGDG repository (`postgresql16-server-16.16-1PGDG.rhel10.3`). It is **not adopted**: `infra/compose/local.yml` still builds `postgres-runtime` (Debian), and the canonical stack is unchanged. Adoption is an owner decision.

What changes relative to the Debian image, and what the procedure must account for:

| Item | Debian (`postgres-runtime`) | UBI candidate (`postgres-ubi-runtime`) |
| --- | --- | --- |
| C library / collation version | glibc 2.36 (Bookworm cluster) or 2.41 (Trixie) | glibc 2.39 (`glibc-2.39-147.el10_3`); `en_US.utf8` collation version 2.39 |
| Server binaries | `/usr/lib/postgresql/16/bin` | `/usr/pgsql-16/bin` (on `PATH`; scripts must not hard-code the Debian path) |
| libxml2 | 2.9.14 (Trixie `+really2.9.14`), CVE-2026-6653 affected | 2.12.5-15.el10_3.2 (not affected per Trivy and Red Hat data) |
| OpenSSL / Python | Debian packages; CPython 3.13 launcher | OpenSSL 3.5.9; distro CPython 3.12.16 with the hash-pinned schema subset (`postgres-ubi-schema.lock`) |
| Service identities | postgres 999:999 | postgres 999:999 (created before the RPM install), broker 1000, connector 1001, reader 1003 |
| Tools absent | — | `tar` (UBI minimal). Operational scripts that stream files into the container must use another method (Python `tarfile` was used in the rehearsal) |
| On-disk format | `pg_control` 1300, catalog 202307071 | identical |

The procedure above applies unchanged, except that step 4 builds/uses the UBI target and the collation refresh moves the stored version to **2.39** instead of 2.41. **Rehearsal (2026-12-07, copies only)** — `docs/evidence/sec-01-cycle04-claude/ca-rotation/` (engineering checkout): copy of the canonical Bookworm-initialised cluster (system identifier 7709565779775143976). Before REINDEX, all 510 B-tree indexes pass `bt_index_parent_check(heapallindexed)` (10 collation-dependent) and the 2.36→2.39 mismatch warning appears; REINDEX + REFRESH takes ≤ 0.04 s per database; after restart, no warning, collation 2.39/2.39, slot `stokora_sales` (pgoutput, logical) and the 4 rows unchanged, 510 indexes pass. Combined with the CA rotation, the release set (UBI PostgreSQL u2, Kafka c1, Connect c1, Spark s1) was healthy in 41 s; Debezium resumed from stored offsets (8 → 9, exactly one record); Bronze resumed with one commit and stayed idempotent; rollback to `stokora:local` on the backup set restored collation 2.36, the legacy CA and CDC (45 PASS / 0 FAIL). A first run failed 2 checks only because the harness used `tar` inside the UBI container; it is archived as `run1-harness-defect-no-tar/`.

**Rollback** is the same as above: after REINDEX under glibc 2.39, never serve the volume with a glibc 2.36 or 2.41 image; restore the consistent backup set instead.

## Cycle 05 additions (candidates, not adopted)

**PostgreSQL `pg_walinspect`.** From Cycle 05, `boot_postgres` creates the contrib extension `pg_walinspect` in the `postgres` maintenance database (not `stokora`) if absent. It is read-only and superuser-only, and is used by `scripts/ops/cdc_health.py` to count pending changes after the slot's confirmed position. On an existing cluster it is created at the first boot of a Cycle 05 image. Rollback to an earlier image leaves the extension in place, which is harmless; `DROP EXTENSION pg_walinspect` in `postgres` removes it.

**Connect rebalance delay.** `boot_connect` now writes `scheduled.rebalance.max.delay.ms` from the image's `infra/kafka/connectors/worker.properties` into the runtime worker file at every boot. The credential volume is untouched, so a rollback image reverts to Kafka's 300 s default with no data change.

**Spark on UBI 10 (`spark-ubi-runtime`).** No on-disk format changes: Delta tables, checkpoints and the forecast store are JVM/Parquet data, and the accounts keep the same numeric IDs (jobs 1002:1002, reader 1003:1003, forecast 1004:1004, verified in s2 and u1). The runtime changes from Temurin 17 + CPython 3.13 to Red Hat OpenJDK 21 + CPython 3.12. Before adoption: run the full qualification suite and frozen parity on the exact image; keep `stokora-spark:sec01-cycle04-s2` (or the canonical `stokora:local`) as the rollback image; take a volume backup of `stream`, `batch`, `gold` and `forecast`. Rollback = stop the stack, select the previous Spark image, start, and verify Bronze idempotence (a replay produces no new Delta version).

## Not covered

* The legacy canonical credentials use a CA without the Key Usage extension. Rotate it with the [TLS CA rotation runbook](TLS_CA_ROTATION.md) (rehearsed on copies in SEC-01 Cycle 03; canonical rotation still needs owner authorization).
* Real M5 data, other locales and ICU collations were not exercised.
