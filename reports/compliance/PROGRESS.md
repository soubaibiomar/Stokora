# STOKORA — Cahier des charges compliance remediation: persistent progress

Resume from this file after any interruption. Update after every phase/sub-step.

## Fixed starting state (verified 2026-12-11)

| Item | Value | Evidence |
|---|---|---|
| Remote | `https://github.com/soubaibiomar/Stokora.git` | `git remote -v` |
| `refs/heads/main` (remote) | `e9e2f701ab024b336daa20262014e95d4636c89d` | `git ls-remote origin` |
| `refs/tags/v1.0.0` | tag object `dada811a…`, peeled `e9e2f701…` | `git ls-remote origin` |
| Source tree | `4675f074e9e21d6b6c0c58146dcaf817b84f1a01` | `git rev-parse HEAD^{tree}` |
| Worktree | `C:\Users\omar\Documents\STOKORA-sec01-cycle01` | `git worktree list` |
| Branch | `compliance/cdc-full` created from `e9e2f70` | `git switch -c` |
| Untracked, preserved | `docs/guide-comprehension-big-data/` (comprehension guide) | `git status` |
| Docker engine | 29.10.1, VM **8 GB RAM**, 16 CPUs | `docker info` |
| Scanner | `aquasec/trivy:0.77.0` (local image) | `docker images` |

Rules in force: no commit / push / next STEP without explicit owner agreement (AGENTS.md); no VACUUM; protected
external evaluation split never read; no history rewrite; no AI co-author.

## Authoritative sources

- `07_REFERENCES/cahier_des_charges_STOKORA.pdf` (sha256 `fdcc8e3d…`) and corrected
  `corrected/cahier_des_charges_STOKORA_Salma-Chah.pdf` (`9b5eef94…`). **Only difference: author name "Salam" → "Salma"**
  (`pdftotext` diff, 1 line). No scope conflict.
- `07_REFERENCES/dossier_conception_STOKORA.pdf` (`92547ab3…`) and corrected (`245c7dfd…`), same name-only correction.
- EMSI "support pédagogique transmis" cited by the CDC: **not present locally** (searched Documents/Downloads).

## Phase status

| Phase | Status | Notes |
|---|---|---|
| C01 traceability audit | DONE (v1) | `reports/compliance/C01_TRACEABILITY_MATRIX.md` |
| C05-F09 modify workflow | PARTIAL | Retained live 23/23 and API regression 50/50. UI edit/history added, browser qualification outstanding. |
| C05-F08 order date / reservations / warnings | PARTIAL | Eight decision tests passed including the 35-unit example. UI renders the formula, reservations and warning fields. |
| C05-F07/F10 risk and KPIs | PARTIAL | Spark fixture verifies missing-date gaps, duration and warning text. UI wired to live endpoints, browser qualification outstanding. |
| C05-F13 CSV export | PARTIAL | Scoped SQL projection, row cap, formula protection and URL downloads tested at unit/database level. Browser and large-workload checks outstanding. |
| C05-F14 product scope | PARTIAL | Signed fail-closed grants and isolated PostgreSQL tests passed. Analytical cache, reporting, and permission revocation need full acceptance. |
| C04 Great Expectations | PARTIAL | Added train Silver pre-publication check against a pinned Bronze version. Fresh Spark fixture proves malformed-date quarantine, duplicate/hierarchy rejection and recovery. |
| C02 Airflow (secure image + end-to-end DAG) | BLOCKED | Slim 3.4.1 candidate had 3 CRITICAL and 120 HIGH against the December 11 database. Existing DAG remains incomplete. |
| C03 Prometheus/Grafana | BLOCKED | Prometheus LTS candidate 0 CRITICAL / 0 HIGH and self-scrape PASS. Grafana Ubuntu 0 CRITICAL / 4 HIGH. Integrated monitoring remains open. |
| C07 metadata catalog | PENDING | |
| C08 R01–R09 | PENDING | |
| C09 academic deliverables | PENDING | EMSI source missing |
| C10 final gate | PENDING | |

## Log

- 2026-12-12: resumed from `d2177664761f5f7b8fcc130d18d1714d6676fb32` with a clean
  tracked tree and the private guide untracked. The flattened Grafana 13.4.0 Ubuntu candidate
  retained patched glibc and excluded the standalone Tempo plugin. Exact candidate
  `sha256:e9f47461bb35671eb945cbc5eddab69cc1010b666743bc1ccda0d23fa247dbf1` scanned
  0 CRITICAL / 0 HIGH in `blockers-grafana.json`.
- The first extended Airflow run completed all seven tasks. It used 2,808 train, 1,809 validation
  and 2,318 synthetic internal test rows. Linear MLlib MAE was 6.733019; the historical
  28-day baseline was selected at 4.037732. MLflow comparison, replay, denial and integrated
  Grafana tests are tracked in the `blockers-*` evidence.

- 2026-12-12: R01 and R02 passed in project `stokora-compliance-cdc`. Four healthy containers used
  independently scanned images, isolated volumes and no ports. The PostgreSQL transaction reached Gold;
  the oracle confirmed provenance and three SIM_A units. A fresh Spark checkpoint received all eight
  records from offset zero and reported `committed=false`. Logs `final-cdc-*.log`.
- Final acceptance: Prometheus outage/recovery and 14-table synthetic Delta catalogue are in commit
  `1fade8584b0915cd5b40deed083808915f935e68`. Airflow published and replayed the Bronze/Silver/Gold
  workflow and blocked an invalid workspace after one retry on its 0/0 scanned image. Commit
  `09cca951581d69ad09f284767effcee603c8bb11`. Grafana glibc was patched and two HIGH Tempo findings
  remain. Training and MLflow remain outside the current DAG. See the
  [original requirements acceptance report](../audits/STOKORA_FINAL_CAHIER_DES_CHARGES_COMPLIANCE.md).
- Browser and application milestone `128a16c2ef0a6a74f39cfff7a0ba9a2f5f8928f0` passed real
  Chromium modification, persistence after reload, stale HTTP 409, scoped CSV, risk and KPI routes,
  and unauthorized read/write checks. Evidence `final-browser-verified.log`. CDC and browser
  fixture containers were stopped after the tests. Their isolated volumes were retained.
- FRN module import initially failed because the qualified runtime bundles Delta JVM jars without
  a Delta Python package. The native SQL history query passed a pinned-version test and was
  committed in `04c75fa857ca54f5032ab29739caeb667efae06c`. Regenerated both exact-role
  source manifests for 74 files using the existing gate. Evidence `final-source-clearance-retest.log`.
- Exact-source FreshRetailNet A500 training-only retest PASS. Validated one Delta commit and three
  train parts, reconciled all 177,002 Bronze/Silver rows and nine Gold marts, and passed all ten GX
  checks. Publication took 85.271 seconds with isolated outputs. No evaluation split was mounted.
  Evidence `final-frn-train-only-retest.log`. Final verdict PARTIAL due to Grafana and remaining Airflow ML orchestration.

- Continuation recovery: branch `compliance/cdc-full` at `e9e2f701`, source tree `4675f074…`, no staged changes.
  The interrupted patch and selected implementation files were backed up in local temp
  `stokora-compliance-preflight-20261211-211714`. The private Big Data guide stayed outside the snapshot.
  The compliance database is `stokora_step09`, system ID `7718150972930867213`, with writable
  `stokora_cq_pgdata` and internal network `stokora-cq_stokora-net`. The released database was not used.
- F14 in progress: explicit signed wildcard, missing/empty product grants deny access to data, authorized Spark
  rows are filtered before aggregation, and unreconstructable reference aggregates are refused. Decision reads,
  lists, audit, modification and transitions require the complete authorized scenario. Tests and coverage review pending.
- F09 frontend wiring added to the existing decision page, including modified state, quantity editing, reason,
  row version and immutable line history. TypeScript check passed. Current offline decision suites passed 12/12.
  Browser verification and live migration qualification remain open. F07/F10/F13 routes are registered.
- Added explained alerts, stockout-episode summaries and decision statistics to the web interface. Bounded
  recommendation downloads in PostgreSQL at the line grain and added exact-scope client cache invalidation.
  PostgreSQL scope and recovery suite 9 PASS, metadata/FRN route fixtures 16 PASS, Spark Great Expectations
  fixture 1 PASS, and Spark KPI and Delta access cache suite 2 PASS.
  Private logs are in the original checkout under `docs/evidence/compliance-cdc/continuation-*`.
- Next action after the worktree review is qualifying source, service dependencies and synthetic analytical/browser
  acceptance together. Keep the real workload and protected model frozen until the exact source manifest is authorized.
  Check `CONTINUATION_REPORT.md` for acceptance gaps and image evidence. No commit was created at this checkpoint.

- 2026-12-11: state verified, branch created, sources extracted, C01 matrix v1 written.
- 2026-12-11: F09 implemented — `services/decision/modification.py`, `decision_store.modify_decision/get_modifications`,
  routes `POST /api/v1/decisions/{id}/modify`, `GET …/modifications`, migration `infra/sql/compliance_01_decision_modification.sql`
  (wired in `stokora.yml` init). Isolated stack: `-p stokora-cq -f stokora.yml -f compliance-isolated.yml` (volume
  `stokora_cq_pgdata`; NEVER run a second project on `stokora.yml` alone: its volume name is pinned to the app DB).
  Throwaway env: scratchpad `c05/c05.env`. Note: trigger message reuses the audit function text (cosmetic).

## Clôture des blocages Airflow–Grafana

- Source locale `5a16580172848ec461a7b0ae5102c82507377aac`. F08, F11, F12 et R08 PASS en recette isolée.
- Grafana exact `e9f47461bb35` sans Tempo, 0 CRITICAL / 0 HIGH. Rendu Chromium, refus anonymes, métriques réelles du fixture et panne/reprise de l’API observés.
- Deux exécutions intégrales Airflow, un échec avec une relance bornée, run MLflow et modèle rechargés indépendamment. Catalogue synthétique de 22 tables et vues.
- Huit tests de décision et six tests API/Spark passent. Une vérification DB ciblée reste NOT RUN dans cette relance. Les gates d’image Spark/API et les 74 entrées du manifeste source final passent.
- Conformité PARTIAL. Provenance par champ, rapprochement complet des KPI, autorisations de toutes les projections et exploitation durable restent ouverts. Preuves locales `docs/evidence/compliance-cdc/blockers-*`. Les contributions individuelles restent à confirmer.

## Vérification des exigences résiduelles

- F01 PASS. Provenance des sept CSV simulés et des 19 champs FreshRetailNet vérifiée et publiée dans le catalogue. Rotation inconnue et rotation zéro séparées dans Gold et l’API.
- KPI de stock réconciliés en navigateur. F10/R04 restent PARTIAL, car les mesures historiques de prévision n’ont pas de tenant. Le filtrage refuse leur restitution.
- Test PostgreSQL mixte exécuté et PASS. F14/R09 restent PARTIAL pour les projections restantes et les jetons déjà émis.
- Scheduler Airflow redémarré. Deux runs en succès sans chevauchement, 14 journaux conservés. Preuves locales `docs/evidence/compliance-cdc/outstanding-*`.

## Clôture ciblée — 12 décembre 2026

Code `ce3b78f`. F10/R04, F13 et F14/R09 PASS avec le profil de révocation activé. Bilan fonctionnel 14/14 et 9/9. Les réserves du point précédent sur ces cinq identifiants sont levées. [Recette et limites](../audits/STOKORA_FINAL_CAHIER_DES_CHARGES_COMPLIANCE.md). Preuves locales `targeted-*`. Signatures et attributions à confirmer par Soubaibi Omar et Salma Chah. Aucun changement de v1.0.0.
