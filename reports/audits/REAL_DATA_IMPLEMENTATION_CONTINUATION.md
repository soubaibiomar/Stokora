# STOKORA — Intégration de données réelles, remédiation sécurité et exécution des pipelines (continuation)

| Champ | Valeur |
|---|---|
| Date | 2026-12-10 |
| Checkout canonique | `${USERPROFILE}\Documents\STOKORA-sec01-cycle01`, branche `opus/ui-redesign` |
| Commit de base | `aa580bd` |
| Commits créés (locaux, non poussés) | `be4aa9d` contrats données réelles + catalogue serveur · `5e15b4e` remédiation RD2-SEC-01 · `3ca1f74` sémantique cycle de vie / hiérarchie Spark · commit de clôture (ce rapport, texte de blocage, test navigateur) |
| Preuves (hors Git) | `${USERPROFILE}\Documents\STOKORA\docs\evidence\real-data-implementation\` (ci-après `EV/`) |
| **Verdict global** | **PARTIAL** : remédiation 24 → 2 HIGH validée sur données synthétiques ; gate données réelles **BLOCKED** (décision propriétaire RD2-SEC-01 requise). Aucune donnée réelle n'a été traitée par Spark, MLlib, MLflow ou Kafka. |

Légende : PASS / PARTIAL / FAIL / BLOCKED / NOT TESTED / PLANNED / N/A. « Synthétique » = fixtures générées et marquées `is_simulated` ; « réel » = FreshRetailNet-LT.

## 1. Synthèse

| # | Élément | Statut | Nature des données | Preuve |
|---|---|---|---|---|
| 1 | Réconciliation des deux checkouts | PASS | — | `EV/checkouts/reconciliation.txt` |
| 2 | Deuxième commit local (contrats données réelles) | PASS | synthétique + métadonnées réelles | `be4aa9d`, `EV/commit/` |
| 3 | Nettoyage cache Arrow redondant | PASS | réel (fichiers) | `EV/cache/` |
| 4 | Suppression volume jetable `stokora-rdcp_features` | PASS | synthétique | `EV/volume/` |
| 5 | Inventaire CVE complet (base) | PASS | — | `EV/security/baseline/` |
| 6 | Remédiation des dépendances (re-shading) | PASS (24 → 2 HIGH) | — | `5e15b4e`, `EV/security/build/`, `EV/security/candidate/` |
| 7 | SBOM + scans des candidats | PASS (intégrité) / 2 HIGH résiduels | — | `EV/security/candidate/*.sbom.cdx.json`, `*.vuln.json` |
| 8 | Régression synthétique sur candidats épinglés | PASS | synthétique | `EV/tests/`, `EV/security/probe/` |
| 9 | Gate sécurité données réelles | **BLOCKED** | — | `PRE_STEP_08_ISSUE_REGISTER.md` (RD2-SEC-01) |
| 10 | Bronze réel (500 puis 1 000 séries) | BLOCKED (gate) | réel | — |
| 11 | Silver réel : cycle de vie et hiérarchie | Implémenté + PASS synthétique ; réel BLOCKED | synthétique | `3ca1f74`, `EV/tests/candidate_spark_frn.log` |
| 12 | Gold réel | Implémenté (agrégat par chemin) ; réel BLOCKED | synthétique | idem |
| 13 | Prévision MLlib sur données réelles | BLOCKED (gate) | — | — |
| 14 | Suivi MLflow réel | BLOCKED (gate) | — | — |
| 15 | Rejouage CDC historique Kafka/Lambda | BLOCKED (gate) | — | — |
| 16 | `GET /api/v1/datasets/capabilities` serveur | PASS | métadonnées | `be4aa9d`, `EV/tests/candidate_api_realdata.log` |
| 17 | Sélecteur frontend (navigateur desktop + mobile + repli) | PASS 33/33 | métadonnées | `EV/ui/browser/` |
| 18 | Performance / résilience | PARTIAL (mesures synthétiques seulement) | synthétique | §7 |
| 19 | Régression et sécurité (Gitleaks, tests) | PASS | — | §5 |
| 20 | Documentation française + Mermaid | PASS | — | §3 |
| 21 | Évaluation verrouillée (70 000 lignes) | PASS (non utilisée) | — | tests `LockedEvaluationTests`, `test_window_ignores_eval` |
| 22 | Push / déploiement | N/A (non autorisé, non fait) | — | `git log` local |

## 2. Contexte et audit préliminaire

- **Checkouts.** `STOKORA` (`main`, `a304005`, 3 commits) et `STOKORA-sec01-cycle01` (`opus/ui-redesign`, 28 commits avant cette session) sont deux worktrees du même dépôt **sans ancêtre commun** (`git merge-base` rc=1). Trois autres worktrees sont `prunable`. Le remote `origin` n'a pas été contacté. `STOKORA-sec01-cycle01` est le checkout canonique pour les données réelles et l'interface ; `STOKORA` contient l'arborescence de preuves non suivie `docs/evidence/`. **Stratégie d'intégration proposée (non exécutée)** : pas de fusion automatique (historiques disjoints, travail UI V2/V3 non commité) ; le propriétaire choisit entre (a) faire de `opus/ui-redesign` la branche de référence après commit de l'UI V2/V3, ou (b) une intégration par `cherry-pick` revue commit par commit vers une nouvelle branche — sur accord explicite uniquement.
- **Travail préservé.** L'UI V2/V3 non commitée (pages `services/web/src/app/*`, `AppShell.tsx`, composants, assets de marque, scripts `*_v2.mjs`, `infra/compose/stokora.yml`, `tsconfig.tsbuildinfo`) n'a été ni commitée, ni modifiée, ni écrasée. Seul `services/web/src/lib/data-sources.ts` (déjà commité dans `be4aa9d`) a reçu une correction de texte.

## 3. Fichiers modifiés et raisons

| Fichier | Commit | Raison |
|---|---|---|
| `contracts/datasets/registry.json`, `pipelines/realdata/*`, `services/api/dataset_routes.py`, `services/api/app.py`, proxy et `DataSourceMenu.tsx` / `data-sources.ts`, tests `tests/realdata/*` | `be4aa9d` | Contrats données réelles, catalogue serveur des capacités (21 fichiers, +1419/−12) |
| `infra/docker/Dockerfile` | `5e15b4e` | Stage `spark-jar-remediation`, copie de `/opt/spark` corrigé, `verify` fail-closed |
| `infra/docker/jar-remediation/{jarpatch.py,plan.json,runtime_probe.py}` | `5e15b4e` | Outil de re-shading vérifié, plan épinglé SHA-256, sonde d'exécution |
| `docs/security/RD2_SEC_01_JAR_REMEDIATION.md`, `docs/diagrams/rd2_sec01_jar_remediation.mmd` | `5e15b4e` | Documentation française + diagramme |
| `reports/audits/PRE_STEP_08_ISSUE_REGISTER.md` | `5e15b4e` + clôture | RD2-SEC-01 mis à jour (toujours OPEN), RD2-DATA-04 CLOSED |
| `pipelines/batch/import_freshretailnet.py` | `3ca1f74` | `train_window`, `series_lifecycle_frame`, `grid_decomposition_frame`, `hierarchy_dimension`, `category_path_stockout`, `publish_lifecycle` |
| `tests/integration/batch/test_freshretailnet_lifecycle_spark.py`, `docs/diagrams/frn_lifecycle_hierarchy.mmd` | `3ca1f74` | Test Spark vs oracle Python, diagramme |
| `contracts/datasets/registry.json`, `services/web/src/lib/data-sources.ts` | clôture | Texte de blocage exact : runtime actif 24 HIGH, candidat 2 HIGH en attente de décision |
| `scripts/ui/capture_data_sources.mjs` | clôture | Assertions : catalogue serveur 200 et « confirmée par le serveur », repli 503 étiqueté « non confirmée », absence de chemins/secrets |

## 4. Concepts et code expliqués

- **Re-shading vérifié.** Les jars Spark/Hadoop/Parquet embarquent des copies « relocalisées » (renommage des paquets) de Guava et Jackson. `jarpatch.py reproduce` reconstruit chaque copie depuis l'upstream d'origine en appliquant les règles de relocation du plan et exige l'égalité (classes, signatures de liaison, fichiers de service) : la relocation est donc prouvée avant d'être réappliquée à l'upstream corrigé (`apply`). `verify` résout toutes les références de classes et de membres sur le classpath final ; 13 classes justifiées (démons/serveurs HTTP Hadoop, client YARN, helper XSD) ont des références vers JLine/Jetty retirés et ne sont pas utilisées en mode `local[*]`.
- **Cycle de vie des séries.** `series_lifecycle_frame` calcule par (magasin, produit), sur le split train uniquement : premier/dernier jour observé, nombre de jours observés, trous internes (via `lag` sur une fenêtre ordonnée), et la classe parmi 5. Un jour absent est compté comme manquant, jamais rempli par zéro. `grid_decomposition_frame` vérifie l'identité `manquants = internes + avant premier + après dernier`.
- **Hiérarchie.** Une catégorie N3 peut avoir plusieurs parents ; la clé composite `management_group/N1/N2/N3` les sépare et `shared_level3_id` les signale sans choisir de parent. `category_path_stockout` agrège par chemin complet : la somme par chemin égale le total Silver (pas de double comptage).
- **Gate.** `require_real_data_runtime_clearance()` lève `SECURITY_BLOCKED` sans condition ; seule une décision propriétaire RD2-SEC-01 inscrite au registre peut modifier ce code.

## 5. Commandes exécutées et résultats

| Commande (résumé) | Résultat | Preuve |
|---|---|---|
| Tests hôte `python -m unittest tests.realdata.test_contracts tests.data.test_freshretailnet_adapter` (arbre indexé puis après modifications) | 45/45 OK (×2) | `EV/commit/host_unittest_staged.log`, `EV/tests/host_unittest_after.log` |
| Gitleaks v8.30.1 (diff indexé de chaque commit, arbre indexé) | no leaks found | `EV/security/gitleaks_*.txt` |
| `docker build --target ml-ubi-runtime` / `api-ubi-runtime` (`rd2-sec01-c1`) | rc=0 ; `reproduce` 5×PASS, `apply` 3 jars, `VERIFY classes=122609 … unjustified=0` | `EV/security/build/build_spark.log`, `build_api.log` |
| `trivy_scan.sh spark-ubi` base figée (DB `b07b07e7…`, java DB `d565aada…`) | Spark `0C/2H` (base `0C/24H`), API `0C/2H` (base `0C/24H`), 0 nouvelle vulnérabilité toutes sévérités ; MEDIUM 35→15, LOW 2→1 | `EV/security/candidate/` |
| Sonde `runtime_probe.py` base vs candidat (`--network none --read-only --cap-drop ALL`) | Résultats identiques : `delta_versions=3`, `rows=637`, `gbt_reloaded_mae=0.027624`, `lr_coefficients=4` ; 5 sockets LISTEN, tous `127.0.0.1` ; 0 classe Jetty d'écoute chargée | `EV/security/probe/` |
| FRN Spark (`test_freshretailnet_lifecycle_spark` + `test_freshretailnet_spark_fixture`) sur `stokora-spark:rd2-sec01-c1` | 11/11 OK (104,9 s) | `EV/tests/candidate_spark_frn.log` |
| API (`tests.realdata.test_dataset_route`, `test_contracts`) sur `stokora-api:rd2-sec01-c1` | 30/30 OK | `EV/tests/candidate_api_realdata.log` |
| `tests.data.test_freshretailnet_adapter`, `test_business_contracts` sur candidat | 21/21 OK | `EV/tests/candidate_unittest_data_only_scripts_not_executed.log` |
| `test_data01_bronze_ingestion`, `test_business01_marts`, `test_scale01_distributed` (scripts) | PASS ×3 | `EV/tests/candidate_tests.integration.lambda.*.log` |
| `test_leakage.py` ; `run_baselines` ; `test_pre_step08.py` (Gold STEP 06 synthétique en lecture seule) | 8/8 PASS ; run `ce12a62d…` reproduit ; 8/8 PASS (métriques figées identiques) | `EV/tests/candidate_leakage_prestep08.log` |
| `check_data_sources_sync.mjs`, `test_data_sources_merge.mjs`, `tsc --noEmit` | 4 entrées OK, 5/5, rc=0 | sortie console (clôture) |
| `capture_data_sources.mjs` (Chromium, stack isolée API + web candidats) | 33/33 PASS sur `c1` ; après correction du texte de blocage, 33/33 PASS sur `stokora-api:rd2-sec01-c2` (`sha256:bade58c3…`, scan `0C/2H`, SBOM 544) + `stokora-web:rd2-sec01-c2` (`sha256:58963f1f…`) ; sans session → 307 `/connexion` | `EV/ui/browser/`, `EV/ui/browser-c2/` (3 captures + JSON chacun) |

## 6. Tableau des tests

| Suite | PASS | FAIL | BLOCKED | NOT RUN |
|---|---|---|---|---|
| Hôte (contrats + adaptateur) | 45 | 0 | 0 | 0 |
| API candidat | 30 | 0 | 0 | 0 |
| FRN Spark candidat | 11 | 0 | 0 | 0 |
| Données candidat (unittest) | 21 | 0 | 0 | 0 |
| Scripts Spark synthétiques (DATA-01, BUSINESS-01, SCALE-01, leakage, pre-STEP-08) | 5 | 0 | 0 | 0 |
| Navigateur sélecteur | 33 | 0 | 0 | 0 |
| Merge / sync frontend | 5 + 1 | 0 | 0 | 0 |
| `test_step08_e2e`, `test_step09ab` (exigent les jeux DATA-01 matérialisés `/datasets`) | 0 | 0 | 0 | 2 |
| Pipelines réels (Bronze/Silver/Gold/MLlib/MLflow/CDC) | 0 | 0 | 6 | 0 |

**Échecs conservés (aucune assertion modifiée)** :
- Sonde, tentative 1 : `python -I` ignore `PYTHONPATH` → `ModuleNotFoundError: pyspark` (`candidate_attempt1_FAILED_isolated_mode_ignores_PYTHONPATH.log`).
- Sonde, tentative 2 : défaut de classement de **mon** outil (adresses `::ffff:127.0.0.1` marquées non locales) ; décodeur corrigé et vérifié sur 6 cas, base et candidat relancés (`candidate_attempt2_socket_label_bug.log`).
- Premier lot unittest : les modules `tests.ml.*` / `tests.integration.lambda.*` sont des scripts ; 21 tests seulement exécutés, ce qui a été détecté et corrigé en relançant les scripts.
- `test_leakage` / `test_pre_step08`, tentative 1 : volume Gold STEP 06 non monté (`FileNotFoundException …/lambda_snapshot/_delta_log`) ; relancés avec le volume en lecture seule → PASS.

## 7. Mesures (unité, protocole)

| Mesure | Valeur | Protocole |
|---|---|---|
| Durée `verify` dans le build | 539,6 s (build Spark, première passe) ; 115,3 s (build API) | horodatage BuildKit, hôte 16 CPU / 8,2 Go alloués à Docker |
| Durée totale du build Spark candidat | 10 min 34,6 s | `time docker build` |
| CVE HIGH (occurrences) | 24 → 2 par image | Trivy 0.77.0 hors ligne, base figée |
| Composants SBOM | Spark 584 → 565 ; API 563 → 544 | CycloneDX Trivy |
| `run_baselines` synthétique | à froid 12,65 s, à chaud 1,68 s, pic mémoire 1 292 439 552 o | `memory.peak` cgroup, `--memory 4g` |
| BUSINESS-01 pic mémoire | 2 253 156 352 o | `memory.peak` cgroup |
| Espace disque récupéré (cache Arrow) | 3 391 188 992 o | `free` avant/après |
| Données réelles traitées | 0 ligne | gate fermé |

## 8. Sécurité et matrice

- Aucun secret dans le code, les journaux ou ce rapport (Gitleaks ×4 négatif). Les identifiants de démonstration de la stack isolée ont été lus depuis le fichier d'environnement éphémère du projet, transmis par fichiers `--env-file` en mode 0700 dans le scratchpad, jamais affichés.
- Stack de test isolée : API sur un réseau Docker `--internal` sans port publié ; web publié uniquement sur `127.0.0.1:3013` ; conteneurs `--read-only --cap-drop ALL --security-opt no-new-privileges`, limites mémoire/PIDs. Accès sans session au proxy des capacités → 307 vers `/connexion`. La stack (conteneurs, réseaux, fichiers d'environnement temporaires) a été supprimée après les tests ; la stack `stokora` du propriétaire n'a pas été touchée.
- Aucun constat n'a été supprimé et aucune sévérité modifiée : les 2 HIGH résiduels restent dans le gate.
- Évaluation verrouillée : non lue pour l'ingénierie de variables, le réglage ou la sélection ; la fenêtre du cycle de vie l'exclut (test dédié).

## 9. Questions / réponses

1. **Pourquoi le gate reste-t-il bloqué malgré 22 HIGH supprimés ?** Deux HIGH subsistent (Jetty 11.0.24 dans `spark-core`), et la politique exige 0 HIGH ou une décision du propriétaire ; un agent ne peut pas accepter ce risque.
2. **Ces deux CVE sont-elles exploitables dans STOKORA ?** Elles exigent un connecteur HTTP Jetty actif ; la sonde montre qu'aucune classe de connecteur n'est chargée et que seuls des sockets `127.0.0.1` écoutent. Elles sont présentes, non atteignables dans la configuration testée — ce qui fonde l'option A, sans la décider.
3. **Le re-shading peut-il casser Spark de façon silencieuse ?** Trois garde-fous : reproduction exacte de la copie d'origine, vérification de liaison fail-closed, régression fonctionnelle identique (sonde, Delta, MLlib, suites DATA-01/BUSINESS-01/SCALE-01, fuite temporelle).
4. **Les comptes de cycle de vie réels (2 558 / 1 887 / 5 560 / 5 675 / 7 259) sont-ils reproduits en Spark ?** Pas encore : l'implémentation Spark est validée contre l'oracle Python sur fixture synthétique ; la réconciliation réelle exige le gate.
5. **Que voit l'utilisateur si l'API des capacités tombe ?** Le catalogue local s'affiche avec la mention « disponibilité non confirmée par le serveur » ; seules les données synthétiques restent sélectionnables (test navigateur avec 503 injecté).
6. **Pourquoi les SHA-256 des jars diffèrent entre hôte et image ?** Le contenu décompressé, l'ordre et les horodatages des entrées sont identiques ; seule la compression zlib diffère (`jar_host_vs_image_comparison.json`).

## 10. Bugs et correctifs

| Bug | Correctif |
|---|---|
| Texte de blocage FRN obsolète (« 24 élevées ») après remédiation | Registre et miroir local précisent runtime actif vs candidat ; sync 4/4, merge 5/5, tests 45/45 |
| Classement des sockets IPv4-mappés dans la sonde | Décodage `/proc/net/tcp6` corrigé, vérifié |
| Copie Guava Hadoop étiquetée 33.4.8 mais égale à 32.0.1 | Plan corrigé (règles et empreintes d'origine), consigné dans `plan.json` |

## 11. Limites et dettes

- Pipelines réels (Bronze 500/1 000 séries, Silver, Gold, MLlib, MLflow, CDC) **non exécutés** : gate fermé.
- `test_step08_e2e` et `test_step09ab` NOT RUN (jeux DATA-01 matérialisés absents localement).
- Images candidates non adoptées par `infra/compose/stokora.yml` (fichier contenant du travail UI non commité, non modifié) ; l'adoption demande la décision RD2-SEC-01 puis une mise à jour de compose.
- Les images web de test incluent l'UI V2/V3 non commitée (label `org.stokora.worktree=includes-uncommitted-ui-v2-v3`).
- Intégration des deux checkouts : stratégie proposée, non exécutée.

## 12. État final et gate

- `opus/ui-redesign` : commits locaux `be4aa9d`, `5e15b4e`, `3ca1f74` + commit de clôture ; **aucun push**.
- **Gate données réelles : BLOCKED** jusqu'à la décision du propriétaire sur RD2-SEC-01 (options A/B/C, `docs/security/RD2_SEC_01_JAR_REMEDIATION.md` §6).
- Étape suivante, après décision A ou C : adopter `rd2-sec01-c*`, puis Bronze réel sur 500 séries (échantillonnage déterministe `xxhash64`), réconciliation, 1 000 séries, Silver/Gold, puis MLlib/MLflow/CDC.
