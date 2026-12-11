# STOKORA — Exécution réelle FreshRetailNet-LT : rapport d'acceptation intégrée

| Élément | Valeur |
|---|---|
| Branche / arbre de travail | `opus/ui-redesign` — `${USERPROFILE}\Documents\STOKORA-sec01-cycle01` |
| Période | 2026-12-10 → 2026-12-11 |
| Commit de départ (reprise) | `3e2104f` |
| Preuves brutes | `docs/evidence/frn-real-data-execution/` (arbre `${USERPROFILE}\Documents\STOKORA`, hors Git) — abrégé `EVR/` ci-dessous |
| Runtime | Spark `sha256:2b9e13ad…92b7`, API `sha256:35a7faf4…2dc6` (`rd2-sec01-d2`) |
| Verdict global | **CONDITIONAL PASS** — voir §24 (rejeu complet C non qualifié, évaluation externe non exécutée) |

Statuts : PASS / PARTIAL / FAIL / BLOCKED / NOT TESTED / PLANNED / N/A. Chaque verdict cite sa preuve.

---

## 1. Point de départ vérifié

| Élément | Constat | Preuve |
|---|---|---|
| Runtime Spark 4.2.1 / Delta 4.4.1 / Jetty 12.1.16, images d2 | présentes, IDs identiques | `EVR/clearance/recheck_v2_20261211.txt` |
| RD2-SEC-01 | CLOSED (APPROVED 2026-12-10), commit `a253690` | `contracts/security/runtime_clearance.json`, registre |
| Bronze/Silver/Gold A, B, C | PASS (rapports existants réutilisés, non relancés) | `EVR/workloads/{A500,B1000,Cfull}/` |
| Prévisions A, B, C + 30 runs MLflow | PASS | `EVR/workloads/*/forecast_report.json` |
| Rejeu Kafka (2026-12-10) | **FAIL** : 39 999 / 354 004 événements | `EVR/replay/A500/reconcile_final.json` (conservé), copie `replay/A500_preserved_failed_20261210` dans le volume |
| Instantané de service / navigateur / rapport | non faits | — |
| Travaux UI V2/V3 du propriétaire | 25 fichiers modifiés + 6 non suivis sous `services/web`, préservés | `git status` |

## 2. Cause racine de l'échec du rejeu historique

Traceback complet (`EVR/replay/A500/consume_resume.log`) :
`kafka_replay.py:181 from delta.tables import DeltaTable` → `ModuleNotFoundError: No module named 'delta'`.

Le micro-lot 0 crée `replay_events` par simple *append* (aucun import). Tous les lots suivants font un `MERGE`
via l'API Python `delta.tables`, or l'image qualifiée d2 contient les jars Delta (JVM) mais **pas le paquet Python
`delta-spark`**. D'où exactement 39 999 événements (lot 0) puis échec systématique au lot 1. Le point de contrôle
n'avait jamais validé le lot 1 (`offsets/1` sans `commits/1`) : aucun offset n'a été marqué traité à tort.

## 3. Modifications de code source

| Commit | Objet |
|---|---|
| `02bca14` | `MERGE` insert-only en SQL sur la session du micro-lot (aucun changement d'image) ; comptage des arrivées tardives **avant** l'écriture (le `MERGE` invalidait le cache, compte toujours 0) ; détection explicite du JSON invalide (Spark 4 `from_json` rend une structure nulle, étiquetée à tort `MISSING_FIELD`) ; scripts du broker isolé ; test multi-lots |
| `c67c472` | CDC-D2-01 : tests de contenu du dépôt déplacés vers `tests/repository` (portée hôte), assertions inchangées |
| `89ddd72` | topic par charge de travail ; décalage consommateur calculé sur le dernier lot **validé** (et non planifié) |
| `c679c35` | instantané de service atomique et versionné ; API `/api/v1/frn/*` ; registre v3 ; vérification MLflow |
| `440b108` | page `/donnees-reelles`, navigation, menu des sources, proxy BFF, tests navigateur |
| `a83a221` | empreinte runtime v2 (contenu réel des fichiers, JVM, stdlib) — §18 |
| `7b9e937` | l'ancienne CLI ne construit plus la fixture synthétique pour une demande réelle — §22 |

## 4. Régression multi-lots

`tests/integration/streaming/test_replay_multibatch.py` (fixture **synthétique**, 4 micro-lots, doublon, JSON
invalide, collision d'identifiant, événement tardif, relivraison complète, redémarrage sur point de contrôle).

| Exécution | Résultat | Preuve |
|---|---|---|
| Gestionnaire d'avant correctif monté sur l'image d2 | **FAIL** — `ModuleNotFoundError: No module named 'delta'` (reproduction de l'échec réel) | `EVR/replay/regression/before_fix.log` |
| Gestionnaire corrigé | **PASS** (1 test, 24 événements uniques, insertions `[9, 8, 7, 0]`, 1 tardif, quarantaine `MALFORMED_JSON`+`EVENT_ID_COLLISION`) | `EVR/replay/regression/after_fix.log` |

## 5. Réconciliation du rejeu historique — charge A (PASS)

Reprise du point de contrôle préservé (lot 1 rejoué sur la même plage d'offsets ; aucun reset).

| Mesure | Valeur | Attendu |
|---|---:|---:|
| Enregistrements du topic (3 publications complètes + invalides) | 1 062 016 | — |
| Consommés | 1 062 016 | = topic |
| Événements uniques validés | **354 004** | 2 × 177 002 lignes Silver |
| Lignes de la table = identifiants distincts | 354 004 = 354 004 | égal |
| Clés présentes seulement côté vitesse / seulement côté batch | 0 / 0 | 0 |
| Écarts de ventes / heures de rupture / classes | 0 / 0 / 0 | 0 |
| Total des ventes rejeu = Silver | 299 417,06 = 299 417,06 | égal |
| Violations d'ordre par série | 0 | 0 |
| Décalage consommateur (4 partitions) | 0, 0, 0, 0 | 0 |

Preuves : `EVR/replay/A500/reconcile_final_resume.json`, `reconcile_after_collision.json`, `suite.txt`.

## 6. Doublons

Deuxième puis troisième publication complète : **708 008** doublons absorbés (`already_committed`), 0 ligne
ajoutée ; l'identité reste 354 004 (MERGE insert-only sur `event_id`). **PASS**.

## 7. Événements invalides et collisions

| Cas | Résultat |
|---|---|
| 3 invalides volontaires (JSON invalide, opération `u`, split `eval` + champ transactionnel `unit_price_minor` + identité recalculée fausse) | quarantaine avec codes `MALFORMED_JSON`, `NOT_A_HISTORICAL_READ`, `FOREIGN_DATASET`, `MISSING_FIELD`, `LOCKED_OR_UNKNOWN_SPLIT`, `FABRICATED_TRANSACTIONAL_FIELD`, `EVENT_ID_MISMATCH` |
| Collision réelle : événement publié `72aa94d9…` renvoyé avec `sales` 1,0 → 1001,0 | quarantaine `EVENT_ID_COLLISION`, l'original reste 1,0 (0 écart avec Silver) — **PASS** |
| 2 enregistrements vides produits par des sondes défaillantes du harnais (erreurs de test, corrigées) | quarantaine `MALFORMED_JSON` (comptés dans les 6 rejets) |

Rejets totaux : 6, aucun événement valide corrompu.

## 8. Reprise après arrêt du consommateur

A : consommateur tué (SIGKILL) avec les lots 0–2 validés, reprise en **278 s** jusqu'au décalage 0.
B : tué après 3 validations, reprise en **320 s**. Aucun doublon, aucune perte. **PASS**.

## 9. Reprise après panne du broker

Broker arrêté pendant une consommation active (3e publication) : échec borné du consommateur (code 1, pas de
boucle infinie), broker restauré prêt en 72 s, reprise et rattrapage en **120 s**, décalage 0. **PASS**.
Remarque : la latence de 72 s inclut l'attente de l'échec du consommateur ; la disponibilité propre du broker
après `docker start` est de 4–5 s (`suite.txt`).

## 10. Rejeu A / B / C

| Charge | Événements attendus | Validés | Débit publication | Débit consommation (temps actif) | Statut |
|---|---:|---:|---:|---:|---|
| A | 354 004 | 354 004 | 10 703 – 17 813 év./s | 2 833 év./s | **PASS** |
| B | 696 772 | 696 772 | 9 982 év./s | 2 189 év./s | **PASS** |
| C | 15 739 098 | — | — | — | **NOT TESTED** |

Le contrat (2 événements par observation : vente + disponibilité horaire) est vérifié par les publications
(`distinct_event_ids` = 2 × lignes Silver). Le rejeu complet C n'est pas qualifié : à ~2 200 év./s il demanderait
environ 2 h, et chaque micro-lot relit toute la table d'événements pour la déduplication et les collisions
(coût croissant). Le registre indique `historical_replay = PARTIAL` (rejeu borné A/B).
Rappel : le rejeu historique n'est **pas** un CDC ; le CDC réel (PostgreSQL → Debezium → Kafka → Spark) a été
requalifié séparément le 2026-12-10 (`EVR/cdc/`).

## 11. Traitement batch complet (rappel, non relancé)

| Charge | Séries | Observations | Débit Bronze | Silver = Bronze + quarantaine | Gold réconcilié | Republication |
|---|---:|---:|---:|---|---|---|
| A | 500 | 177 002 | 10 807 enr./s | 177 002 + 0 | 9/9 | identique |
| B | 1 000 | 348 386 | 19 929 enr./s | 348 386 + 0 | 9/9 | identique |
| C | 22 939 | 7 869 549 | 140 581 enr./s | 7 869 549 + 0 | 9/9 | identique |

C : grille 17 663 030 = 7 869 549 observées + 9 793 481 manquantes (1 449 312 internes) ; cycles de vie
2 558 / 1 887 / 5 560 / 5 675 / 7 259 ; chemins `3/13/37/161` (5 produits) et `3/23/59/161` (3 produits).
Reprise Bronze après interruption pendant l'écriture : PASS.

## 12. Prévisions : métriques et couverture

Protocole : historique 28 j, horizon 7 j, pli A (origine 2025-06-29, sélection) et pli B (2025-07-06,
confirmation) ; sélection par WAPE du pli A ; variables à l'origine uniquement ; jours en rupture exclus des
étiquettes ; semaine verrouillée jamais lue. Unité : indice normalisé.

Couverture (éligibilité série × origine sur les 17 origines d'un pli ; séries évaluées = 7 jours cibles observés
à l'origine de validation) :

| Charge | Pli | Éligibles | Absentes à l'origine | Historique < 28 j | < 28 j observés | Séries évaluées |
|---|---|---:|---:|---:|---:|---:|
| A | A / B | 3 914 / 3 913 | 302 / 309 | 161 / 158 | 624 / 625 | 227 / 218 |
| B | A / B | 7 488 / 7 496 | 601 / 608 | 296 / 293 | 1 257 / 1 251 | 448 / 435 |
| C | A / B | 168 434 / 168 819 | 13 567 / 13 674 | 7 481 / 7 424 | 28 834 / 28 646 | 10 262 / 10 005 |

Charge C (WAPE ; MAE ; RMSE ; MASE) :

| Méthode | Pli A | Pli B |
|---|---|---|
| Naïf J-1 | 0,4700 ; 0,8084 ; 1,2068 ; 1,4584 | 0,4754 ; 0,8580 ; 1,3338 ; 1,4848 |
| Naïf saisonnier J-7 | 0,3989 ; 0,6861 ; 1,0586 ; 1,2146 | 0,3879 ; 0,7000 ; 1,0962 ; 1,2102 |
| Moyenne mobile 28 j (meilleure référence) | 0,3901 ; 0,6709 ; 0,9937 ; 1,2120 | 0,3666 ; 0,6616 ; 0,9645 ; 1,1658 |
| GBT | 0,3625 ; 0,6236 ; **1,0129** ; 1,0646 | 0,3442 ; 0,6212 ; **1,0148** ; 1,0382 |
| Forêt aléatoire (retenue) | **0,3576** ; 0,6151 ; 0,9715 ; 1,0590 | **0,3366** ; 0,6075 ; 0,9574 ; 1,0275 |

Gain relatif de WAPE de la forêt aléatoire sur la meilleure référence : 8,33 % (A) et 8,18 % (B).
Résultats à ne pas surinterpréter :
- le GBT a un RMSE **moins bon** que la moyenne mobile sur les deux plis de C ;
- sur la charge B, la forêt aléatoire a un RMSE **moins bon** que les références (1,0908 contre 0,9354 au pli A ;
  1,1070 contre 0,9493 au pli B) malgré un meilleur WAPE ;
- séries « complètes » (C, pli B) : WAPE 0,2953 contre 0,2979 (écart marginal) ;
- les jours en rupture sous-estiment la demande : métriques aussi publiées sur les seules cibles non censurées.

## 13. Références MLflow (30 runs, tous relus — PASS)

Expériences : `stokora_frn_real_7d_A500` (`422650415810224514`), `…_B1000` (`915518070088845063`),
`…_Cfull` (`770494965947825533`). Run retenu (C, forêt aléatoire, pli B) : `c9bfe1bc27d743d392bd2016843f8d8b`.
Liste complète des identifiants : `EVR/mlflow/verify.log` et `EVR/workloads/*/forecast_report.json`.
Contrôle : 30/30 runs `FINISHED`, métriques identiques aux rapports d'entraînement, étiquettes de provenance
présentes, `locked_test_read=false` (`scripts/ml/verify_frn_mlflow.py`).

## 14. Rechargement du modèle

Le modèle forêt aléatoire du pli B (C), rechargé depuis son artefact MLflow dans un processus Spark neuf, re-score
les variables de validation : **70 035 / 70 035** prédictions identiques aux prédictions publiées (écart maximal
0,0), 16 variables. **PASS**. Limite : le modèle réentraîné sur la dernière fenêtre pour la prévision de la semaine
verrouillée n'a pas été journalisé comme artefact (seuls les modèles des plis le sont).

## 15. Publication de l'instantané de service (PASS)

| Charge | Fichier | SHA-256 | Taille |
|---|---|---|---:|
| C | `frn_snapshot-0c4f6076fa2c6943.json` | `0c4f6076…b9f2` | 970 239 o |
| B | `frn_snapshot-e9465c99977c247e.json` | `e9465c99…ef44` | 748 733 o |
| A | `frn_snapshot-d1ee40f996e04d25.json` | `d1ee40f9…cfe` | 674 396 o |

Publication atomique (fichier adressé par contenu, puis `os.replace` du manifeste) ; manifeste avec version du
format, révision, versions des tables Gold, empreinte runtime. Vérification indépendante de C : 22 939 séries,
7 869 549 observations, 9 793 481 manquantes, cycles de vie identiques au rapport Silver, somme des ventes
journalières = Silver (13 266 595,027), WAPE identiques au rapport de prévision, aucun champ monétaire ou de stock.

## 16. Vérification de l'API (PASS)

42/42 tests (`tests.realdata.test_frn_routes`, `test_dataset_route`, `test_contracts`) : authentification requise,
portée de jeu de données, indépendance du tenant (données de référence publiques, aucune donnée de tenant),
paramètres invalides (422), liste blanche des charges (404), instantané manquant / manifeste manquant / hachage
faux / version incompatible / nom de fichier hors motif (503), clearance révoquée (503), capacité indisponible (409),
20 lectures concurrentes pendant un remplacement atomique (jamais de mélange ni de 5xx), revenus jamais produits.
Sur la pile intégrée : appels réels 200, sans session 307 vers la connexion.

## 17. Navigateur (PASS)

Pile intégrée jetable : API d2 exacte (source revue montée en lecture seule, réseau interne sans port publié),
web `stokora-web:frn-real-c1` (`sha256:178e3c8c…`) sur `127.0.0.1:3013`, instantanés réels.

| Suite | Résultat |
|---|---|
| `scripts/ui/real_data_page.mjs` (navigation, chiffres réels, unités, filtres avec requêtes réelles, prévisions, couverture, états du pipeline, 503/409 injectés, accès non authentifié, clavier, focus visible, mouvement réduit, 1440/768/390) | **31/31** |
| `scripts/ui/capture_data_sources.mjs` (catalogue serveur, repli conservateur, lien vers `/donnees-reelles`) | **36/36** |
| Instantané corrompu côté backend puis restauré | 503 affiché sans chiffre, puis rétablissement — **2/2** |

Captures : `EVR/browser/donnees_reelles_desktop_1440.png`, `…_tablet-768.png`, `…_mobile-390.png`,
`…_injected_503.png`, `…_injected_409.png`, `…_corrupt_snapshot.png`.
Défauts de test corrigés pendant l'exécution (et non des critères assouplis) : suivi de redirection par `fetch`,
table d'accessibilité `sr-only` comptée comme table visible. Libellé corrigé : la couverture affichée porte sur
17 origines, non sur la seule origine de validation.
Limite UX : l'en-tête global affiche toujours « Données synthétiques » (source active des pages métier), la page
réelle étant une destination distincte.

## 18. Autorisation du runtime (PASS après correctif)

La re-vérification du 2026-12-11 a révélé que l'empreinte v1 ne hachait que les métadonnées `RECORD` Python et
ignorait la JVM et la stdlib : un fichier `/opt/mlflow/mlflow/version.py` modifié restait **autorisé** (démontré).
Empreinte v2 (`a83a221`) : contenu de chaque fichier et cible de chaque lien sous `/opt`, `/usr/lib/jvm`,
`/usr/lib64/python3.12`, échec fermé sur fichier illisible ; enregistrement amendé (mêmes images, re-mesure).

| Cas | Résultat v2 |
|---|---|
| D2 Spark / D2 API | autorisés (`de31d6e6…`, `d1f52e73…`, déterministes) |
| D1, C1 Spark, C1 API, step09 | bloqués |
| Fichier `.py` MLflow modifié, `kafka-client` vidé | bloqués |
| Enregistrement révoqué / empreinte falsifiée / scan HIGH / valeurs v1 / absent | bloqués |
| Image C1 re-taguée `rd2-sec01-d2` (contrôle hôte) | bloquée (code 2) |
| Spark sans `/opt/mlflow` | autorisé comme **api** : contenu identique à l'image API approuvée |

Les traitements réels antérieurs ne sont pas affectés (images exactes vérifiées par ID, aucune surcharge des
chemins mesurés). Coût de mesure : ~2,4 s (Spark, à chaud ; 9,7 s à froid), ~1,5 s (API).
Limite : le code applicatif (`/src` monté en lecture seule) n'est pas dans l'empreinte ; il est lié à chaque run
par son commit et le nombre de fichiers non validés (`EVR/workloads/runs.txt`).

## 19. CDC-D2-01 (RÉSOLU)

Cause : 4 tests lisaient `docs/` et `tools/`, exclus de l'image par `.dockerignore`. Disposition : tests déplacés
sans modification dans `tests/repository` (portée hôte), image inchangée et minimale. Preuves : découverte
`tests/data` dans l'image d2 avec `docs/` et `tools/` absents **45/45 OK** ; `tests/repository` sur l'hôte **4/4 OK**
(`EVR/cdc-d2-01/`). La chaîne CDC n'a pas été relancée (aucun impact sur le comportement d'exécution). Le
`/app/tests` intégré à l'image d2 garde l'ancienne disposition jusqu'à sa prochaine construction.

## 20. Constats de sécurité restants

- 5 MEDIUM suivis (`docs/security/RD2_SEC_01_MEDIUM_DEBT.md`) ; 0 CRITICAL / 0 HIGH (scan du 2026-12-10).
- 52 artefacts signés sans ancre de clé publiée par l'éditeur (limite documentée).
- Broker de rejeu : SASL_SSL, identités séparées, ACL deny-by-default, réseau interne, aucun secret dans les
  journaux (`PASS no credential material in logs`) ; 5/5 tests d'authentification/autorisation.
- Images web `frn-real-c1` et API montée sur source : candidats d'intégration, non scannés dans ce cycle
  (le web n'exécute pas de traitement réel) — à scanner avant toute adoption canonique.

## 21. Performance et résilience (mesures réelles)

| Mesure | Valeur |
|---|---|
| Bronze C | 140 581 enr./s (ingestion), hachage des sources 1,1 s |
| Silver/Gold C | publication 290 s, republication 320 s |
| Prévisions C | 386 s au total (GBT 47,5 s / RF 37,2 s d'ajustement au pli A) |
| Rejeu : publication | 9 982 – 17 813 év./s |
| Rejeu : consommation | 2 189 – 2 833 év./s (lots ≤ 40 000, ~18 s par lot) |
| Reprise consommateur / broker | 278 s et 320 s / 120 s |
| Instantané de service | export 46–48 s, 970 Ko pour C ; API sans Spark (lecture JSON) |
| Mesure d'empreinte | 1,4 – 2,4 s à chaud |

Risque principal mesuré : la déduplication du rejeu relit toute la table d'événements à chaque lot (coût linéaire
dans la taille de la table) — à remplacer par une jointure bornée (partitionnement par date ou index d'identifiants)
avant le rejeu complet C.

## 22. Régression complète (source `a83a221`, puis retests après correctifs)

Exécutée conteneur par conteneur avec les images d2 exactes (`EVR/harness/regression_suite.sh`,
`EVR/regression/summary.txt`). Seuls fichiers non validés dans le périmètre : scripts UI V2/V3 du propriétaire.

| Suite | Résultat |
|---|---|
| Hôte : contrats du dépôt, clearance v2, audit Delta | 24/24 OK |
| API d2 : routes FRN, catalogue, contrats | 42/42 OK |
| Spark d2 : découverte `tests/data` (portée image, sans `docs/`/`tools/`) | 45/45 OK |
| Spark d2 : clearance, épinglage Spark 4.2, contrats | 53/53 OK |
| Spark d2 : historique Delta, sélection, cycle de vie FRN, fixture | 1er passage **15/16 (1 FAIL)** → correctif `7b9e937` → **16/16 OK** |
| Spark d2 : rejeu multi-lots | 1/1 OK |
| Fuite temporelle / benchmark STEP 07 figé / as-of | 3 scripts rc=0 ; benchmark identique (783 lignes, somme de contrôle `-120892596235990129429`, run `f37da8a1…`) |
| DATA-01, BUSINESS-01, SCALE-01 | rc=0 (3/3) |
| STEP 08 de bout en bout | 10/10 PASS |
| Matérialisation STEP 09 | rc=0 |
| STEP 09AB | 1er passage **FAIL** (montage `/step09_data` en lecture seule dans mon harnais, même défaut que l'historique du 2026-12-10) → retest montage inscriptible **9/9 PASS** |
| DECISION-01 | 20/20 PASS |
| Synchronisation catalogue UI / registre | PASS (4 entrées) |
| Navigateur (pile intégrée) | 31/31 + 36/36 + 2/2 |

Échec du premier passage expliqué : `test_real_mode_refused` supposait la porte toujours fermée ; il a révélé un
**vrai défaut** — dans le runtime autorisé, l'ancienne CLI `import_freshretailnet --source` construisait la fixture
synthétique au lieu de refuser. Corrigé (refus explicite `UNSUPPORTED_ENTRYPOINT`, aucune sortie), le test vérifie
désormais les deux cas.

## 23. Commits locaux (non poussés)

`02bca14`, `c67c472`, `89ddd72`, `c679c35`, `440b108`, `a83a221`, `7b9e937` (+ le commit de documentation de ce rapport).
Identité Git du propriétaire, sans co-auteur IA. Gitleaks : aucune fuite sur chaque commit.

## 24. Blocages et réserves

| Point | Statut |
|---|---|
| Rejeu complet C (15 739 098 événements) | NOT TESTED — déduplication à rendre bornée |
| Évaluation externe (semaine verrouillée, 70 000 lignes) | NOT TESTED — protocole contrôlé à exécuter |
| Scan des images candidates web/intégration | PLANNED |
| Modèle de la prévision verrouillée non journalisé comme artefact | PARTIAL |

## 25. Déploiement et réconciliation des arbres de travail

1. Le propriétaire valide puis committe ses travaux UI V2/V3 (l'entrée de navigation `Données réelles` est déjà
   présente dans sa copie de `AppShell.tsx`, fins de ligne CRLF préservées).
2. Fusion non automatique de `opus/ui-redesign` vers la branche canonique, revue des commits listés en §23 ;
   les historiques sans ancêtre commun ne sont pas fusionnés automatiquement.
3. Reconstruire et scanner les images web/API depuis le commit fusionné (0 CRITICAL / 0 HIGH) ; requalifier
   l'empreinte runtime si le contenu mesuré change.
4. Publier les instantanés depuis le volume candidat avec le manifeste atomique ; monter le répertoire en lecture
   seule dans l'API.
5. Retour arrière : repointer le manifeste vers l'instantané précédent (fichiers immuables), ou passer
   `revoked: true` dans l'enregistrement de clearance (blocage immédiat, fail-closed).

## 26. Prochain jalon

Rendre la déduplication du rejeu bornée puis qualifier le rejeu complet C ; ensuite exécuter l'évaluation externe
de la semaine verrouillée selon le protocole contrôlé.
