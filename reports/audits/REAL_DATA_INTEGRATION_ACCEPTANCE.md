# STOKORA — Intégration des données réelles V2 : rapport d'acceptation

| Élément | Valeur |
|---|---|
| Périmètre | Remplacement de M5 par FreshRetailNet-LT ; acquisition, provenance, profilage, adaptateur Bronze/Silver/Gold, registre et sélecteur de source, analyses de baselines et de censure |
| Espace de travail / branche / commit de base | `${USERPROFILE}\Documents\STOKORA-sec01-cycle01` / `opus/ui-redesign` / `7d02fb5` (modifications UI V2 non commitées préservées) |
| Preuves | `${USERPROFILE}\Documents\STOKORA\docs\evidence\real-data-v2\` |
| Image web livrée | `stokora-web:real-data-v1` (`sha256:99a46a7c8c0b…`) ; retour arrière `stokora-web:ui-redesign-v3` |
| Verdict global | **PARTIAL** : toutes les phases éligibles sont faites ; traitement Spark, MLlib et CDC réels **BLOCKED** par le portail de sécurité (`RD2-SEC-01`) ; Mendeley **DOWNLOAD_BLOCKED** |
| Commit / push | **Aucun** : à décider par le propriétaire |

## 1. Contexte et audit préliminaire

État constaté avant toute modification :
- Git : branche `opus/ui-redesign`, 21 fichiers web modifiés et non commités (UI V2), préservés.
- Docker : `stokora-web` (`ui-redesign-v3`), `stokora-api` (`ui-redesign-s1`) et `stokora-postgres` (`sec01-cycle05-f1`) sains ; volume `stokora_app_pgdata`.
- Registre de sécurité : runtime Spark/API à 0C/24H, autorisé « isolated synthetic dev only ».
- `data/external/rts_mendeley_27x8mjm8k4_v1` vide ; aucune trace des fichiers Mendeley dans les deux projets ni dans `Downloads`.

## 2. Flux

Voir [`docs/diagrams/real_data_v2_flow.mmd`](../../docs/diagrams/real_data_v2_flow.mmd). En résumé :

```
Hugging Face (révision épinglée) ─► load_dataset (hôte isolé) ─► Parquet originaux + manifeste ─► profilage DuckDB
                                                               └─► [SECURITY_BLOCKED] ─╳─► Spark Bronze/Silver/Gold réels
Fixture synthétique ─► Spark Bronze (Delta, idempotent) ─► Silver (+ quarantaine) ─► Gold (8 marts) ─► tests
registry.json ─► sélecteur web (synthétique actif ; FreshRetailNet-LT et Mendeley listés, non sélectionnables)
```

## 3. Fichiers créés ou modifiés

| Fichier | Raison |
|---|---|
| `tools/real_data/{pyproject.toml,uv.lock}` | Environnement hôte isolé, figé avec empreintes |
| `tools/real_data/scripts/{resolve_revision,acquire_frn,build_manifest,profile_frn,profile_frn_extra,baseline_censoring_frn}.py` | Acquisition officielle, manifeste, profilage complet, baselines, censure |
| `pipelines/adapters/freshretailnet.py` | Contrat source, vérification du manifeste, oracle Silver, fixture synthétique, garde `SECURITY_BLOCKED` |
| `pipelines/batch/import_freshretailnet.py` | Bronze/Silver/Gold Spark + Delta ; mode réel refusé |
| `pipelines/adapters/dataset_registry.py`, `contracts/datasets/registry.json` | Registre des sources ; sélection dérivée des portails ; M5 jamais sélectionnable |
| `tests/data/test_freshretailnet_adapter.py` | 15 tests de contrat |
| `tests/integration/batch/test_freshretailnet_spark_fixture.py` | 5 tests Spark/Delta sur fixture |
| `services/web/src/lib/data-sources.ts`, `src/components/DataSourceMenu.tsx`, `AppShell.tsx` | Sélecteur de source dans l'en-tête, sans refonte |
| `scripts/ui/{check_data_sources_sync,capture_data_sources}.mjs` | Synchronisation registre ↔ UI ; captures et contrôles du sélecteur |
| `infra/compose/stokora.yml` | Tag web `real-data-v1`, retour arrière documenté |
| `docs/data/*` (4), `docs/ml/*` (2), `reports/performance/REAL_DATA_BASELINE.md`, ce rapport | Livrables |
| `AGENTS.md`, `docs/architecture-contract.md`, `docs/requirements/BUSINESS_TRACEABILITY_MATRIX.md`, `reports/audits/PRE_STEP_08_ISSUE_REGISTER.md`, `contracts/data.md`, `data/README.md`, `docs/diagrams/real_data_v2_flow.mmd` | Addenda datés ; historique conservé |

Non modifiés : fichiers et importeurs M5, `require_real_m5_clearance()`, artefacts figés STEP 07/08, MLflow, Delta historiques, points de contrôle CDC, images de retour arrière, API.

## 4. Concepts clés

- **Bronze idempotent** : append Delta avec `txnAppId = stokora-frn-bronze-<split>-<sha256[:32]>` et `txnVersion = 1`. Delta ignore un second commit de même identifiant, ce qui rend une reprise après échec ou un rejeu sans effet. C'est prouvé sur fixture : le total Bronze reste égal au nombre de lignes source après 2 passes.
- **Oracle** : `evaluate_row` en Python pur, comparé aux expressions Spark motif par motif (11 codes, tous exercés).
- **Sémantique de rupture** : établie par rapprochement à 100 % (§6), pas supposée.
- **Pas d'expansion horaire matérialisée** : 188,9 M positions évitées.

## 5. Commandes principales

```
uv lock --python 3.13 ; uv sync                                  # tools/real_data
docker run aquasec/trivy:0.77.0 fs --offline-scan … /src/uv.lock # 0 C/H/M
uv run python -I scripts/resolve_revision.py                     # sha dcf72462…
HF_HOME=…\raw\hf_home uv run python -I scripts/acquire_frn.py <sha> <root>
mklink /H parquet\<split>\<split>.parquet <blob du hub>          # 0 octet dupliqué
uv run python -I scripts/build_manifest.py … ; profile_frn.py ; profile_frn_extra.py ; baseline_censoring_frn.py
python -m unittest tests.data.test_freshretailnet_adapter        # hôte, 15/15
docker run --network none --read-only … stokora-spark:step09-s1 -m unittest tests.integration.batch.test_freshretailnet_spark_fixture   # 5/5
docker run … stokora-spark:step09-s1 -m unittest tests.data.test_step02   # 18/18
docker run --network none … sha256sum -c protected-bronze.sha256 / original-stream-before.sha256   # 74/74
npx tsc --noEmit ; node scripts/ui/check_data_sources_sync.mjs ; docker build -t stokora-web:real-data-v1
docker rm -f stokora-web ; scripts/stokora.ps1 -Action start
node scripts/ui/functional_ui.mjs <ev>/functional                # 30/30
node scripts/ui/capture_data_sources.mjs <ev>/screenshots        # 16/16
trivy image stokora-web:real-data-v1 (base 2026-12-07)           # 0 C / 0 H, 0 secret
gitleaks dir (16 chemins nouveaux/modifiés)                      # aucune fuite
```

## 6. Résultats de données (vérifiés localement)

| Élément | Résultat |
|---|---|
| Lignes train / eval | 7 869 549 / 70 000 (total 7 939 549) : égal à la fiche |
| Période | train 2023-06-05 → 2025-07-13 (770 dates) ; eval 2025-07-14 → 2025-07-20 (7 dates) |
| Villes, magasins, produits | 18, 1 057, 576 |
| Catégories (groupe, N1, N2, N3) | 7, 29, 69, 171 |
| Séries magasin × produit | 22 939 en train ; 10 000 en eval, toutes incluses dans le train |
| Couverture par série | min 42, médiane 236, p95 770 jours ; 2 558 séries complètes ; 8 022 avec trous (1 449 312 jours manquants) |
| Cycles annuels | 2 complets au niveau du jeu ; 3 071 séries ≥ 730 jours observés |
| Nuls, doublons de clé, lignes dupliquées, chevauchement train/eval | 0, 0, 0, 0 |
| Tableaux horaires | 24/24 sur 100 % des lignes ; statut ∈ {0, 1} |
| Rupture | `1` = rupture ; `stock_hour6_22_cnt` = nombre de 1 sur les heures 6–21 (100 % train et eval) |
| Ventes quotidiennes = Σ horaires | 100 % (écart max 2,8·10⁻¹⁴) |
| Remise | 0,3–1,0 ; ratio, pas un prix |
| Magasin → ville / produit → hiérarchie | 0 conflit / 0 conflit ; 1 anomalie N3 → N2 (`RD2-DATA-02`) |
| `holiday_flag` | motif observé : jours non ouvrés (week-ends et fériés ; jours de rattrapage = 0) |

## 7. Tableau des tests

| Test | Statut | Preuve |
|---|---|---|
| Scan des dépendances (`uv.lock`) | PASS (0 C/H/M) | `security/trivy_uvlock_real_data.txt` |
| SHA-256 local = SHA-256 LFS du Hub (2 fichiers) | PASS | `manifests/freshretailnet_lt_manifest.json` |
| Nombre de lignes conforme à la fiche | PASS | `acquisition.json` |
| Profilage complet (2 passes) | PASS | `profiling/profile_v1*.json` |
| Contrat de l'adaptateur (hôte et image Spark) | PASS 15/15 (×2) | `tests/host_adapter_contract.log`, `tests/regression_tests_data_test_freshretailnet_adapter.log` |
| Régression Spark de l'adaptateur (fixture) | PASS 5/5 | `tests/spark_fixture_regression.log` |
| Contrats STEP 02 existants | PASS 18/18 | `tests/regression_tests_data_test_step02.log` |
| Contrats métier existants / DATA-01 | PASS 3/3 + 3/3 | exécution hôte |
| `tests/ml/test_leakage.py` | NOT RUN | module sans `unittest.TestCase` (0 test collecté) ; pytest absent de l'image |
| Hachages protégés (32 Bronze + 42 CDC) | PASS 74/74 | `tests/protected-hashes.txt` |
| Garde M5 inchangée | PASS | `test_m5_rights_gate_unchanged` |
| Mode réel refusé (`SECURITY_BLOCKED`) | PASS | `test_real_mode_refused`, `test_real_data_runtime_gate_is_closed` |
| Type-check web | PASS | `tsc --noEmit` |
| Synchronisation registre ↔ UI | PASS (4 entrées) | `check_data_sources_sync.mjs` |
| Suite fonctionnelle navigateur (rôles, D01, 409, CSRF, tenant SIM_B, reduced-motion…) | PASS 30/30 | `functional/functional_run.log` |
| Sélecteur : desktop et mobile (contenu, M5 absent, unités, attribution, débordement, Échap/focus) | PASS 16/16 (après correctif mobile, 1 FAIL initial) | `screenshots/data_source_menu_results.json` |
| Trivy `stokora-web:real-data-v1` | PASS 0 C / 0 H / 0 secret | `security/trivy_stokora-web_real-data-v1.txt` |
| Gitleaks, fichiers nouveaux ou modifiés | PASS | `security/gitleaks_new_files.txt` |
| Gitleaks, historique Git | NOT RUN | aucun commit créé |
| Bronze/Silver/Gold réels | BLOCKED | `RD2-SEC-01` |
| MLlib et MLflow réels | BLOCKED | idem |
| Rejeu CDC historique | BLOCKED (adaptateur PLANNED, non implémenté) | idem |
| Web Vitals après ajout du sélecteur | NOT TESTED | — |
| Acceptation visuelle propriétaire | NOT RUN | à faire |

## 8. Mesures

Voir [REAL_DATA_BASELINE.md](../performance/REAL_DATA_BASELINE.md). Principales :
- acquisition : 190 s ;
- profilage complet : 33 s ;
- baselines et censure : 16 s ;
- régression Spark (fixture) : 40 s.

Toutes sont des essais uniques (n = 1). Métriques de prévision : voir [REAL_DATA_MODEL_EVALUATION.md](../../docs/ml/REAL_DATA_MODEL_EVALUATION.md) (MA7 WAPE 0,357 / 0,330). Censure : voir [STOCKOUT_CENSORING_ANALYSIS.md](../../docs/ml/STOCKOUT_CENSORING_ANALYSIS.md).

## 9. Questions / réponses

1. **Pourquoi ne pas avoir lancé Spark sur les données réelles ?** Le runtime porte 24 HIGH (16 CVE) et son autorisation se limite au synthétique isolé. Aucune exception n'a été accordée. Spark 4.2.0 ne corrige pas Jackson (2.21.2 < 2.21.4 / 2.21.7). L'adaptateur est donc prouvé sur fixture, et le mode réel lève `SECURITY_BLOCKED`.
2. **Comment sait-on que `1` signifie rupture ?** Par rapprochement exhaustif : le compteur publié égale le nombre de `1` sur les heures 6–21 dans 100 % des 7 939 549 lignes. Les ventes horaires moyennes sont 13 fois plus faibles quand le statut vaut 1.
3. **Peut-on calculer un surstock ou une valeur immobilisée avec FreshRetailNet-LT ?** Non. La source n'a ni quantité de stock, ni prix, ni coût. Ces indicateurs restent « Indisponible », avec un état explicatif.
4. **Le jeu `eval` a-t-il été utilisé ?** Il a été profilé (structure, couverture, absence de chevauchement), jamais utilisé pour évaluer ou choisir un modèle. Il reste le test final verrouillé.
5. **Pourquoi le profilage DuckDB n'est-il pas une plateforme parallèle ?** Il n'ajoute ni service ni stockage partagé. C'est un outil d'analyse hôte en lecture seule sur des fichiers Parquet, comme le permet la phase « Host Python profiling ». Les marts de l'application restent produits par Spark/Delta.
6. **Les baselines réelles sont-elles comparables au MAE synthétique de 2,9181 ?** Non. Les ventes sont normalisées par un coefficient inconnu ; seules WAPE et MASE se comparent qualitativement.

## 10. Sécurité

- Aucun secret créé ni journalisé. Les identifiants de démonstration sont lus par les scripts dans le fichier éphémère existant et ne sont jamais affichés.
- Aucun service nouveau ni port exposé. L'application reste sur `127.0.0.1:3012`. Les profils bloqués (Airflow, Superset, Prometheus, Grafana) n'ont pas été lancés.
- Les exécutions Spark se font avec `--network none`, `--read-only`, `cap-drop ALL` et `no-new-privileges`. La source y est montée en lecture seule.
- Données réelles : CC BY 4.0, attribution présente (UI, manifeste, docs). Aucun fichier de données dans Git.

## 11. Limites et dettes

- `RD2-SEC-01` : tout le traitement réel distribué, MLlib, MLflow et le rejeu CDC.
- `RD2-DATA-01` : Mendeley.
- `RD2-DATA-04` : cache Arrow de 3,39 Go à arbitrer.
- Rejeu CDC historique : adaptateur PLANNED. Les événements prévus sont « observation de ventes historique » et « observation de disponibilité horaire », sans commande ni réception fabriquées.
- Changement effectif de source dans l'UI : PLANNED, car aucune deuxième source n'est éligible.

## 12. État final et portail suivant

**Verdict : PARTIAL.**

Pour lever le blocage, le propriétaire peut choisir l'une de ces voies :
- accorder une décision de sécurité formelle pour le traitement de données publiques CC BY 4.0 sur le runtime actuel ;
- attendre une version Spark ou Hadoop qui embarque Jackson ≥ 2.21.7 / 2.18.11, Guava ≥ 33.7.2, Jetty ≥ 11.0.31 et JLine ≥ 3.30.15, puis requalifier. Note : `CVE-2026-56741` (jline-remote-telnet) n'avait aucune version corrigée dans le scan ; ce composant devra être absent du runtime, ou une décision formelle sera nécessaire.

Aucun commit, aucun push, aucune étape suivante sans accord explicite.

## 13. Point de contrôle avant commit (2026-12-10)

Le propriétaire a autorisé un commit local ciblé, sans push. Vérifications refaites avant le commit. Preuves : `${USERPROFILE}\Documents\STOKORA\docs\evidence\real-data-checkpoint\`.

| Vérification | Statut | Preuve |
|---|---|---|
| La révision épinglée se résout vers le SHA complet `dcf724623c45d4b0029521297618eff1a95668ec` ; `main` n'a pas bougé | PASS | `provenance/hub_revision_recheck.json` |
| SHA-256 recalculé = SHA-256 LFS du Hub (train, eval) ; fiche identique au snapshot Hub | PASS | `provenance/sha256_recheck.txt` |
| Données brutes hors Git (`/data/*` ignoré ; Parquet = liens physiques du blob Hub, 2 liens) | PASS | `git check-ignore`, `stat` |
| Réconciliation des 22 939 séries en 5 classes exclusives (somme exacte) | PASS | `profiling/series_reconciliation.json`, [réconciliation](../../docs/data/FRESHRETAILNET_LT_SERIES_RECONCILIATION.md) |
| 1 449 312 jours manquants = trous internes ; grille 9 793 481 = 1 449 312 + 4 003 557 + 4 340 612 | PASS | idem |
| Anomalie N3 `161` → N2 `37`/`59` (N1 `13`/`23`, 5 + 3 produits) ; 0 autre conflit | PASS | idem |
| `tests/ml/test_leakage.py` (exécuté comme script, 8 assertions groupées) dans `stokora-spark:step09-s1` (`c8f32184…`), `--network none`, lecture seule, Gold synthétique en lecture seule | PASS 8/8 | `tests/test_leakage.log` |
| `tests/ml/test_pre_step08.py` après le benchmark figé (run_id `ce12a62d…` = référence STEP 07) | PASS 8/8 (1re tentative en échec : artefact du benchmark absent, puis droits du volume jetable ; corrigé dans le harnais) | `tests/benchmark_run_baselines.log`, `tests/test_pre_step08.log` |
| Garde du split eval verrouillé (3 nouveaux tests) | PASS | `LockedEvaluationTests` |
| Contrat de l'adaptateur sur l'arbre indexé (hôte + image Spark) | PASS 18/18 ×2 | `tests/staged_tests.data.test_freshretailnet_adapter.log` |
| Fixture Spark sur l'arbre indexé | PASS 5/5 | `tests/staged_tests.integration.batch.test_freshretailnet_spark_fixture.log` |
| Régression STEP 02 sur l'arbre indexé | PASS 18/18 | `tests/staged_tests.data.test_step02.log` |
| `tsc --noEmit` sur l'arbre indexé (sans les fichiers UI V2) | PASS | `tests/staged_web_tsc.log` |
| Synchronisation registre ↔ UI | PASS (4 entrées) | `check_data_sources_sync.mjs` |
| Garde `require_real_data_runtime_clearance()` inchangée | PASS | `test_real_data_runtime_gate_is_closed` |

Périmètre du commit : seuls les fichiers des données réelles sont indexés. Restent **non commités** avec le travail UI V2/V3 :
- `AppShell.tsx`, qui monte `<DataSourceMenu />` dans l'en-tête refondu. Le composant est donc commité, mais il n'est pas monté dans l'arbre commité ;
- `infra/compose/stokora.yml`, dont le tag `stokora-web:real-data-v1` est construit à partir des sources UI V2 non commitées ;
- `scripts/ui/functional_ui.mjs`, ainsi que tous les fichiers de la refonte visuelle.
