# STOKORA — Point de contrôle des données réelles et suite des travaux éligibles

| Élément | Valeur |
|---|---|
| Date | 2026-12-10 |
| Espace / branche | `${USERPROFILE}\Documents\STOKORA-sec01-cycle01` / `opus/ui-redesign` |
| Commit de base | `7d02fb5` |
| Commit créé (autorisé, local, non poussé) | `aa580bdcd1e701d2ecfd107493e781d197a78aae` — `feat(data): integrate FreshRetailNet-LT provenance and real-data adapters` (35 fichiers, identité propriétaire, sans co-auteur) |
| Preuves | `${USERPROFILE}\Documents\STOKORA\docs\evidence\real-data-checkpoint\` (hors Git) |
| Verdict global | **PARTIAL** : le point de contrôle et les contrats éligibles sont faits et testés. Le traitement réel Spark/MLlib/CDC reste **BLOCKED** (`RD2-SEC-01`). Les nouveaux contrats ne sont **pas commités** : ils attendent l'accord du propriétaire. |

## 1. Avant / après

| | Avant | Après |
|---|---|---|
| Travail données réelles | Non commité, mêlé à l'UI V2/V3 | Commit `aa580bd` ciblé. L'UI V2/V3 reste non commitée et intacte (21 fichiers modifiés et ressources non suivies inchangés) |
| `test_leakage.py` | NOT RUN | PASS 8/8 dans une image figée |
| 1 449 312 jours manquants | Total seul | Décomposés et classés (§3) |
| Sélecteur | Liste statique | Catalogue serveur `GET /api/v1/datasets/capabilities`, liste statique en secours signalé (non commité, non déployé) |
| Cache Arrow de 3,39 Go | Non qualifié | Doublon exact prouvé. Procédure de nettoyage ciblée rédigée, **non exécutée** |

## 2. Flux

```
registry.json ──► dataset_registry (portails) ──► api_contracts.capability_catalogue ──► GET /api/v1/datasets/capabilities
                                                                                         └► BFF /api/proxy ──► DataSourceMenu (secours statique signalé)
Fixture synthétique ──► realdata.{evaluation, history, features, eligibility, units, replay} ──► tests
Lignes réelles ─╳─ require_real_data_runtime_clearance() : SECURITY_BLOCKED (inchangé)
```

## 3. Vérifications avant commit

| # | Demande | Résultat | Preuve |
|---|---|---|---|
| 1 | Révision et manifestes SHA-256 | PASS. Le SHA complet `dcf72462…68ec` se résout sur le Hub et `main` n'a pas bougé. SHA-256 recalculés = LFS du Hub (train `e744c537…`, eval `370ca7f9…`) ; fiche identique | `provenance/` |
| 2 | Données brutes hors Git | PASS. `/data/*` est ignoré ; 0 fichier de données indexé. Les Parquet sont des liens physiques (2 liens) du blob Hub | `security/staged_content_audit.txt` |
| 3 | Réconciliation des 22 939 séries | PASS. 2 558 complètes, 1 887 incomplètes sur toute la période, 5 560 nouvelles, 5 675 arrêtées ou suspendues, 7 259 nouvelles puis arrêtées (somme exacte). Les 10 000 séries eval sont toutes actives à la fin du train | `profiling/series_reconciliation.json` |
| 4 | 1 449 312 jours manquants | PASS. Ce sont les trous **internes** de 8 022 séries, en 12 501 plages (89,8 % des jours dans des plages ≥ 90 jours). Grille : 9 793 481 = 1 449 312 + 4 003 557 + 4 340 612 | `docs/data/FRESHRETAILNET_LT_SERIES_RECONCILIATION.md` |
| 5 | Anomalie de hiérarchie | PASS. Unique : N3 `161` sous N2 `37` / N1 `13` (5 produits) et sous N2 `59` / N1 `23` (3 produits), groupe `3`. 0 conflit produit → chemin | idem |
| 6 | Tests de fuite | PASS 8/8 `test_leakage.py` + 8/8 `test_pre_step08.py` dans `stokora-spark:step09-s1` (`sha256:c8f32184…`), `--network none`, lecture seule, Gold synthétique `stokora-step06-baseline_derived` en lecture seule. Le benchmark rejoue le run figé STEP 07 (`ce12a62d…`, MAE 0,86125 / 0,03 / 0,73806) | `tests/test_leakage.log`, `tests/test_pre_step08.log` |
| 7 | Split eval de 70 000 lignes | PASS. Jamais lu par le code de modélisation, et protégé par 3 tests (`LockedEvaluationTests`). Le profilage antérieur a lu des valeurs eval pour des contrôles d'intégrité seulement (longueurs, Σ horaire), jamais pour la sélection | `tests/data/test_freshretailnet_adapter.py` |
| 8 | Sélecteur | PASS. `freshretailnet_lt` a 4 portails BLOCKED, donc `selectable: false` (« Profilée — ingestion bloquée ») ; synchronisation 4/4 | `tests/web_sync_check.log` |
| 9 | Restrictions Spark | PASS. `require_real_data_runtime_clearance()` est inchangée et lève toujours une exception | test `test_real_data_runtime_gate_is_closed` |
| 10 | Gitleaks sur l'index | PASS. Aucune fuite sur les 35 fichiers indexés ni sur `git diff --cached` (v8.30.1) | `security/gitleaks_staged_*.txt` |

Tests sur l'arbre indexé exporté (le contenu exact du commit) : adaptateur 18/18 (hôte) et 18/18 (image Spark), fixture Spark 5/5, STEP 02 18/18, `tsc --noEmit` PASS.

Exclus du commit, car mêlés à l'UI V2/V3 :
- `AppShell.tsx`, qui monte le sélecteur. Le composant est commité mais n'est pas monté au commit ;
- `infra/compose/stokora.yml`, dont le tag web est construit avec l'UI non commitée ;
- `scripts/ui/functional_ui.mjs` ;
- `tsconfig.tsbuildinfo`.

## 4. Travaux éligibles réalisés (non commités)

| Demande | Implémentation | Tests |
|---|---|---|
| Contrats d’évaluation chronologique par source | `pipelines/realdata/evaluation.py` | 4 |
| Dates manquantes et historique d'assortiment | `history.py` | 4 |
| Variables au point dans le temps | `features.py` | 3 (futur perturbé, arrivée tardive, absents comptés) |
| Contrats de variables sensibles aux ruptures | `features.py` (`FEATURE_CONTRACT`) | 3 |
| Éligibilité 7 jours | `eligibility.py` | 2 |
| Éligibilité saisonnière | `eligibility.py` | 1 (5 cas) |
| Unités de métriques par source | `units.py` | 3 |
| Adaptateur de rejeu CDC historique | `replay.py` | 4 |
| Contrats de réponse API par source | `api_contracts.py` | 3 |
| Registre des capacités côté serveur | `services/api/dataset_routes.py`, `app.py` (+2 lignes), allowlist BFF (+1) | 3 (image API) |
| Sélecteur alimenté par le serveur | `data-sources.ts` (`mergeServerCatalogue`, `fetchDataSources`), `DataSourceMenu.tsx` | 5 (Node) + `tsc` PASS |

Correctif trouvé par les tests : le texte `blocker` de Mendeley exposait un chemin local (`data/external/…`) dans la vue publique. Le texte du registre a été corrigé et un test l'empêche désormais.

Correction documentaire (non commitée) : `FRESHRETAILNET_LT_SERIES_RECONCILIATION.md` du commit `aa580bd` indiquait une durée « environ 2 s » non mesurée. Elle est remplacée par la mesure réelle des requêtes (0,66 s).

## 5. Commandes et résultats

| Commande | Statut |
|---|---|
| `uv run --frozen python -I reconcile_series_frn.py` (hôte) | PASS ; requêtes chronométrées 0,66 s au total (n = 1, chargement initial non chronométré) |
| `docker run … stokora-spark:step09-s1 python -u tests/ml/test_leakage.py` | PASS 8/8 |
| `… python -m pipelines.ml.run_baselines` puis `tests/ml/test_pre_step08.py` | PASS 8/8. 2 tentatives initiales en échec, cause : harnais (artefact du benchmark absent, puis droits du volume jetable) ; journaux conservés |
| `python -m unittest tests.realdata.test_contracts tests.data.test_freshretailnet_adapter` (hôte) | PASS 45/45 |
| `docker run … stokora-api:ui-redesign-s1 python -m unittest tests.realdata.test_dataset_route tests.realdata.test_contracts` | PASS 30/30. 2 tentatives initiales en échec (PYTHONPATH, puis API FastAPI des routeurs inclus) |
| `node scripts/ui/test_data_sources_merge.mjs` | PASS 5/5 |
| `node scripts/ui/check_data_sources_sync.mjs` | PASS 4/4 |
| `tsc --noEmit` (arbre de travail complet, avec UI V2) | PASS. `tsconfig.tsbuildinfo` restauré octet par octet ensuite |
| `verify_arrow_cache_redundancy.py` (hôte, lecture seule) | PASS : 7 939 549 lignes comparées, 0 bloc différent |
| Gitleaks sur les nouveaux fichiers non commités | PASS, aucune fuite |

| Test | Statut |
|---|---|
| Image web/API reconstruite avec la route | NOT RUN (adoption runtime non autorisée) |
| Navigateur : sélecteur alimenté par le serveur | NOT RUN |
| Traitement réel Bronze/Silver/Gold, MLlib, rejeu Kafka | BLOCKED (`RD2-SEC-01`) |

## 6. Cache de téléchargement de 3,39 Go : constat et procédure (non exécutée)

| Élément | Octets | Redondant ? | Décision proposée |
|---|---|---|---|
| `raw/hf_home/datasets/Dingdong-Inc___fresh_retail_net-lt/default/0.0.0/dcf72462…/*.arrow` (8 fichiers) | 3 391 350 952 | **Oui** : contenu identique aux Parquet, ligne à ligne ; aucun script STOKORA ne le lit | Supprimable |
| `…/dataset_info.json` dans le même dossier | 1 759 | Oui (métadonnées du cache) | Supprimable avec le cache |
| `raw/hf_home/hub/.../snapshots/.../*.parquet` | 317 408 002 | Non : liens physiques des fichiers `parquet/` (suppression = 0 octet libéré) | **Conserver** |
| `raw/hf_home/xet/logs/*.log` | 110 491 | Non : trace de l'acquisition | Conserver |
| `parquet/`, `metadata/`, `manifests/`, `profiling/` | — | Non | Conserver |

Procédure ciblée, à exécuter seulement après accord explicite :
1. Relancer `verify_arrow_cache_redundancy.py`. Exiger `all_identical: true`.
2. Noter les SHA-256 de `parquet/train/train.parquet` et de `parquet/eval/eval.parquet`.
3. Simulation, puis suppression **de ce seul dossier** :
   `Remove-Item -LiteralPath "${USERPROFILE}\Documents\STOKORA-sec01-cycle01\data\external\freshretailnet_lt\raw\hf_home\datasets\Dingdong-Inc___fresh_retail_net-lt\default\0.0.0\dcf724623c45d4b0029521297618eff1a95668ec" -Recurse -WhatIf`, puis la même commande sans `-WhatIf`.
4. Après suppression : SHA-256 Parquet inchangés, nombre de liens = 2, `test_freshretailnet_adapter` et `reconcile_series_frn.py` identiques.

Conséquence : un futur `load_dataset` régénérerait le cache à partir du cache Hub local, sans nouveau téléchargement s'il est lancé hors ligne. Aucune sauvegarde n'est nécessaire, car le contenu est reconstructible depuis les Parquet vérifiés.

## 7. Questions / réponses

1. **Pourquoi `test_leakage.py` était-il « NOT RUN » ?** C'est un script (`main()`), pas un `TestCase` : `unittest` collectait 0 test. Il est exécuté comme dans le harnais qualifié d'origine (`python -u tests/ml/test_leakage.py`), avec la Gold synthétique figée.
2. **Pourquoi `step09-s1` et non l'image du harnais d'origine ?** L'image candidate `stokora-sec01-spark-runtime@sha256:d30d48…` n'existe plus localement. `step09-s1` est l'image Spark épinglée du profil Compose, autorisée pour le synthétique isolé. Le benchmark redonne exactement le run figé (`ce12a62d…`).
3. **Une série « arrêtée » est-elle déréférencée ?** Ce n'est pas identifiable. Seules la première et la dernière observation le sont. La classe s'appelle donc `discontinued_or_suspended`.
4. **Le front peut-il encore afficher une source réelle comme disponible ?** Non. Le serveur décide de la sélectionnabilité à partir des portails. Un indicateur client contraire est ignoré, et un registre qui déclare `selectable` sans portails est rejeté. En secours, la liste statique est signalée comme non confirmée.
5. **Le rejeu CDC peut-il créer des ventes ou des commandes ?** Non. Le rejeu émet seulement deux types d'observation, avec `operation = "r"`. Les champs transactionnels sont refusés, le split eval aussi, et une source réelle lève `SECURITY_BLOCKED`.

## 8. Sécurité

- Aucun secret. Gitleaks est propre sur l'index et sur le nouveau travail.
- Conteneurs : `--network none`, racine en lecture seule, `cap-drop ALL`, `no-new-privileges`. Volume Gold synthétique en lecture seule.
- Route du catalogue : authentification obligatoire, aucune donnée de tenant, 503 si le registre est absent (pas de repli client).
- Le volume jetable `stokora-rdcp_features` (artefacts du benchmark synthétique, étiqueté `disposable-real-data-checkpoint`) est conservé. Sa suppression est laissée au propriétaire : `docker volume rm stokora-rdcp_features`.

## 9. Limites, dettes et portail suivant

- `RD2-SEC-01` : tout traitement réel dans Spark/API et tout rejeu Kafka.
- Route et sélecteur serveur non déployés. Une reconstruction des images et un test navigateur exigent une autorisation.
- Montage du sélecteur (`AppShell.tsx`) et tag web Compose : à commiter avec l'UI V2/V3.
- Nettoyage du cache : décision du propriétaire (§6).

**Portail : PARTIAL.** Rien n'est commité au-delà de `aa580bd`, rien n'est poussé, et aucune étape suivante n'est engagée sans accord.
