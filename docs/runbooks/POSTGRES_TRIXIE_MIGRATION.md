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

## Not covered

* The legacy canonical credentials use a CA without the Key Usage extension. Rotate it with the [TLS CA rotation runbook](TLS_CA_ROTATION.md) (rehearsed on copies in SEC-01 Cycle 03; canonical rotation still needs owner authorization).
* Real M5 data, other locales and ICU collations were not exercised.
