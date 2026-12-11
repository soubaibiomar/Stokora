# STOKORA — Qualification à pleine échelle (rejeu, sécurité, reproductibilité, intégration)

| Élément | Valeur |
|---|---|
| Branche / arbre de travail | `opus/ui-redesign` — `${USERPROFILE}\Documents\STOKORA-sec01-cycle01` |
| Point de départ | `f737bf1` (CONDITIONAL PASS du 2026-12-11) |
| Preuves brutes | `docs/evidence/frn-real-data-execution/` (arbre `${USERPROFILE}\Documents\STOKORA`, hors Git) — abrégé `EVR/` |
| Runtime | Spark `sha256:2b9e13ad…92b7`, API `sha256:35a7faf4…2dc6` (`rd2-sec01-d2`) |
| Verdict global | voir §23 |

Statuts : PASS / PARTIAL / FAIL / BLOCKED / NOT TESTED / PLANNED / N/A. Chaque verdict cite sa preuve.

---

## 1. Point de départ vérifié

HEAD `f737bf1`, seuls fichiers non validés : travaux UI V2/V3 du propriétaire (25 fichiers sous `services/web`, scripts
`scripts/ui/*`, `infra/compose/stokora.yml`). Images d2 présentes avec leurs IDs. Rejeu borné A/B PASS (consommateur v1),
rejeu complet C NOT TESTED, image web candidate non scannée, modèle réentraîné de la prévision verrouillée non persisté.

## 2. Goulot d'étranglement du rejeu (mesuré)

Analyse du code `89ddd72` : à partir du lot 1, chaque micro-lot relisait `replay_events` **au moins cinq fois**
(décompte `already`, recomputation pour `fresh`, `groupBy` complet pour les arrivées tardives, `MERGE` non partitionné
sur des identifiants de hachage aléatoires — aucune statistique min/max exploitable —, recomputation pour les collisions ;
une sixième lecture à chaque rejet).

Banc d'essai (`scripts/replay/bench_consumer.py`, gestionnaire v1 figé `scripts/replay/consumer_v1_baseline.py`,
40 lots identiques de 40 000 événements réels de la charge C, table croissant de 0 à 1,6 M lignes, métriques de l'API REST
Spark par lot) :

| Par micro-lot | v1 | v2 |
|---|---|---|
| Octets Delta lus (« size of files read ») | 28 Mo → **931 Mo** (linéaire) | **5–7 Mo** (constant) |
| Fichiers Delta lus | 62 → **738** | 15 → 44 (borné) |
| Shuffle lu | 29 Mo → **431 Mo** | ≈ 28–29 Mo |
| Durée moyenne 10 premiers / 10 derniers lots | 17,5 s → 19,4 s | 18,5 s → 15,8 s |
| Débit global | 2 117 év./s | 2 307 év./s |
| Événements validés / distincts | 1 600 000 / 1 600 000 | 1 600 000 / 1 600 000 |

Plans (`EVR/replay-v2/bench/plan_*.txt`) : sur la table v2, la recherche porte `PartitionFilters: [business_date IN (…)]`
(élagage réel) ; appliqué à la table v1 non partitionnée, le même filtre n'est qu'un `PushedFilter` au niveau des groupes
de lignes (tous les fichiers ouverts). L'optimisation tient donc à la disposition partitionnée **et** à la recherche
restreinte aux dates du lot.

Amortissement (v2, 8 lots de 200 000 événements, mêmes 1,6 M) : 26–28 s par lot, **6 175 év./s**, ≈ 19 Mo lus par lot.

## 3. Alternatives évaluées

| Option | Analyse | Décision |
|---|---|---|
| A — recherche ciblée + MERGE | une jointure sur les identifiants entrants ne borne pas le scan (plans v1 : table entière) ; les identifiants SHA-256 aléatoires rendent le saut de données inopérant | rejetée seule |
| B — compartiments de hachage sur `event_id` | un lot de 40 000 identifiants aléatoires touche tous les compartiments : aucun élagage, fichiers plus petits | rejetée |
| C — index d'identité durable séparé | deux tables à garder cohérentes sans transaction commune ; infrastructure supplémentaire | non nécessaire |
| **Retenue — partitionnement par `business_date`** | l'identifiant **hache la date** (refus `EVENT_ID_MISMATCH` sinon) : tout doublon ou collision réside dans la partition de date de l'original ; Kafka livre chaque partition dans l'ordre des dates, donc un lot couvre peu de dates | **retenue** |

## 4. Optimisation implémentée (`1e470e6`)

- `replay_events` partitionnée par `business_date` ; une seule recherche mise en cache, restreinte aux dates du lot et à
  `(event_id, payload_sha256)`, classe chaque événement en *nouveau / déjà validé / collision*.
- Insertion par ajout Delta idempotent (`txnAppId`/`txnVersion` = identifiant du lot) au lieu d'un `MERGE` non partitionné ;
  un lot rejoué après panne retrouve ses propres événements et n'ajoute rien.
- Petite table de filigrane par série (≤ 22 939 lignes) pour les arrivées tardives, recalculée à partir de tous les
  événements valides (réparée par un lot rejoué).
- Tous les compteurs dans des agrégats uniques calculés **avant** toute écriture.
- Verrou `flock` noyau : un second consommateur est refusé, le verrou est libéré à la mort du processus.
- Crochet d'injection de panne inerte par défaut (tests de reprise).
- Producteur (`e68b30d`) : numérotation globale distribuée (décalage par date + rang dans la date), identique à l'ancienne
  numérotation sur les 354 004 (A) et 696 772 (B) événements (`EVR/replay-v2/sequence_equivalence.txt`).

## 5. Couverture de régression du consommateur

| Suite | Résultat |
|---|---|
| Test multi-lots d'origine (4 lots) contre v2 | OK |
| `tests/integration/streaming/test_replay_v2_recovery.py` | **5/5** : création partitionnée, doublons intra-lot / inter-lots / très anciens, collisions inter-lots et intra-lot, JSON invalide, champ manquant, arrivée tardive, redémarrage, panne avant validation, panne après validation avant point de contrôle (aucun doublon, filigrane réparé), lot vide, consommateur concurrent refusé |
| Panne du broker | couverte par le harnais Kafka réel (§7) |

Défaut de test corrigé pendant l'exécution : l'ordre des fichiers d'entrée dépendait de leur date de modification
(lot « collision » traité avant l'original) — dates de modification rendues explicites, critères inchangés.

## 6. Requalification A et B (consommateur v2, sorties isolées)

| | A (3 publications + invalides + collision) | B |
|---|---|---|
| Enregistrements du topic = consommés | 1 062 018 | 696 772 |
| Événements uniques (attendu 2 × Silver) | **354 004** | **696 772** |
| Doublons absorbés / rejets | 708 008 / 6 | 0 / 0 |
| Identité des compteurs | 354 004 + 708 008 + 6 = 1 062 018 | — |
| Décalage, violations d'ordre, écarts clés/valeurs vs Silver | 0, 0, 0 | 0, 0, 0 |
| Arrêt du consommateur → reprise ; panne du broker → reprise | PASS (reprise 234 s) | PASS (150 s) |
| Partitions de dates | 770 | 770 |

Preuves : `EVR/replay/A500v2/`, `EVR/replay/B1000v2/`. Tentative avortée conservée : `A500v2_attempt1_aborted*`
(la porte de clearance modifiée en cours d'exécution l'a correctement refusée).

**Erratum (rapport précédent)** : « 1 062 016 consommés » et « 6 rejets » provenaient de deux phases différentes.
Phase panne : 1 062 016 = 354 004 + 708 008 + 4 ; phases collision : 1 062 018 = 354 004 + 708 008 + 6
(`reconcile_final_resume.json`, `reconcile_after_collision.json`). Les preuves ne sont pas modifiées.

## 7. Rejeu complet C (PASS) — `6ca57c4`

Contrat vérifié avant exécution : 2 événements par observation Silver (vérifié sur A et B) ; Silver C = 7 869 549 lignes,
attendu **15 739 098** événements uniques. Topic dédié, SASL_SSL, ACL deny-by-default, identités séparées, réseau interne,
micro-lots de 200 000 enregistrements, points de contrôle durables, étapes reprenables (marqueurs).

| Contrôle | Résultat |
|---|---|
| Publication complète | 15 739 098 événements, 15 739 098 identifiants distincts, 265 s ; offsets 3 898 024 + 3 919 706 + 4 014 124 + 3 907 244 = 15 739 098 |
| Arrêt du consommateur (5 lots validés) → reprise | PASS |
| Panne du broker en consommation active (8 lots validés) → reprise | PASS (broker prêt 70 s après l'arrêt) |
| Republication d'un **sous-ensemble** de doublons (séquences ≤ 2 000 000) | 2 000 000 absorbés, 0 inséré — couverture bornée, pas une republication complète |
| Enregistrements du topic = consommés | 17 739 098 |
| Événements uniques / lignes / identifiants distincts | **15 739 098** / 15 739 098 / 15 739 098 |
| Clés manquantes / en trop vs Silver | 0 / 0 |
| Écarts ventes / heures de rupture / classes de censure et d'état | 0 / 0 / 0 ; total des ventes 13 266 595,027 des deux côtés |
| Violations d'ordre par série | 0 |
| Offsets du point de contrôle = offsets finaux du topic ; décalage | égaux sur les 4 partitions ; 0 |
| Débit (temps actif) | 6 702 év./s ; consommation du reste (≈ 14,1 M) en 43 min |

Coût par lot à mesure que la table grandit (`EVR/replay/Cfull/batch_scaling.txt`) :

| Quart | Lignes de la table | Durée médiane | Max | Partitions de dates lues (médiane) |
|---|---:|---:|---:|---:|
| 1 | ≤ 3,8 M | 33,4 s | 59,8 s | 36 |
| 2 | ≤ 7,6 M | 34,4 s | 43,0 s | 52 |
| 3 | ≤ 11,4 M | 26,6 s | 41,5 s | 74 |
| 4 | ≤ 15,7 M | 25,6 s | 34,9 s | 61,5 |

Aucune dégradation avec la taille de la table. Point de contrôle : 1,4 Mo pour 90 validations. Limite mesurée :
4 241 fichiers Parquet pour 1,4 Go (≈ 340 Ko en moyenne, 770 partitions) — compactage Delta périodique à prévoir.
Cycle de vie et hiérarchie : les événements ne portent ni classe de cycle de vie ni chemin de catégorie ; l'égalité clé par
clé avec Silver (qui porte ces attributs) les couvre par construction. Injection d'invalides et de collision : qualifiée sur
A/B, non répétée à pleine volumétrie.

## 8. Autorisation du runtime : rôle, configuration, source (`e68b30d`, `5fe4266`)

Constats et correctifs :
- **Confusion de rôle** : le contenu de l'image Spark sans `/opt/mlflow` est identique à l'image API ; la porte retournait
  le rôle trouvé. Le traitement réel exige désormais le rôle `spark` ; un contenu équivalent à un autre rôle est refusé.
- **Source montée** : un montage en lecture seule n'établit pas que la source est approuvée. L'hôte émet un manifeste
  SHA-256 par fichier d'un commit propre (`pipelines`, `services/api`, `contracts`) ; la porte rehache le code exécuté.
- **Configuration d'exécution** : politique du registre (racine en lecture seule, `no_new_privs`, aucune capacité, non-root)
  vérifiée via `/proc` ; le premier essai acceptait les capacités par défaut de Docker (ensemble effectif vide pour un
  utilisateur non-root) — corrigé : ensembles effectif **et** de bornage vides.

Matrice réelle (`EVR/clearance/role_source_binding_20261211.txt`) : D2 Spark autorisé ; bloqués : manifeste absent,
fichier monté modifié, fichier Python installé modifié, fichier JVM modifié, MLflow masqué (rôle), image API demandant
`spark`, utilisateur root, racine inscriptible, sans `no-new-privileges`, capacités par défaut, enregistrement révoqué /
sans politique / empreinte falsifiée / absent, D1, C1, step09, image C1 re-taguée.
Exécutions antérieures : non affectées (options durcies, image Spark complète) ; leur source n'était attestée que par
commit + nombre de fichiers non validés, sans manifeste.

## 9. Modèle final de prévision (`0825b8c`)

L'objet du modèle réentraîné du 2026-12-10 n'existe plus : aucune prétention de restauration.
Réentraînement contrôlé (configuration figée, graine 42, 16 origines 2025-03-23 → 2025-07-06, 513 783 étiquettes non censurées) :

| Élément | Valeur |
|---|---|
| Artefact MLflow (nouveau run) | `16a7342b5e614c38ba52cbc463d6a5f8`, modèle SHA-256 `ef19501f…df23` |
| Prédictions réentraînées / émises (SHA-256) | `851ef30a…` / `b02f49a6…` |
| Comparaison | 70 035 lignes, 0 non appariée, **toutes différentes**, écart max 4,83, écart absolu moyen 0,070 (3,8 % de la moyenne 1,84), corrélation 0,981, totaux 128 945 contre 128 960 |
| Déterminisme du réentraînement | 2e réentraînement indépendant : **0 ligne différente** |
| Publication | v1 émise inchangée ; v2 réentraînée publiée dans `forecast_latest_refit_v2` |

Cause la plus cohérente (non démontrable formellement, l'objet d'origine n'étant pas conservé) : l'échantillonnage
bootstrap de la forêt aléatoire dépend du partitionnement de l'entrée ; le modèle d'origine a été ajusté dans la longue
session de prévision, après les deux plis.

Périmètre vs split verrouillé (sans l'ouvrir) : les 10 005 séries complètes sur les 42 jours précédant l'origine ont toutes
une prévision ; le profil enregistré établit que les 10 000 séries d'évaluation en font partie, donc toutes sont couvertes.
70 035 = 10 005 × 7 ; 70 000 = 10 000 × 7 : périmètres différents, cohérents.

## 10. Préparation de l'évaluation externe (`7f20983`) — PRÊTE, NON EXÉCUTÉE

Paquet figé (`_final_evaluation_package.json`, SHA-256 `d460e869…557b`) : prévision émise + trois références à l'origine
2025-07-13, 70 035 lignes / 10 005 séries, empreinte des prévisions `90530537…`, code et contrat hachés, identité runtime,
`locked_split_opened = false`. `execute` refuse avant tout accès au split tant que
`contracts/evaluation/frn_locked_evaluation_authorization.json` n'est pas AUTHORIZED par le propriétaire pour ce digest
(statut actuel : `PENDING_OWNER_AUTHORIZATION`). Tests de verrouillage 3/3.

## 11. Sécurité de l'image web (PASS après remédiation) — `01fa149`

| Candidat | Base | Scan Trivy 0.77.0 (DB `432099b4…`, Java DB `e325e6c0…`, 2026-12-11) | Vérificateur d'intégrité |
|---|---|---|---|
| `frn-real-c1` `sha256:178e3c8c…` (recette navigateur précédente, construit après le dernier changement de source frontend) | Alpine 3.25 | 0 constat | **FAIL** : « This OS version is not on the EOL list (alpine 3.25) » — couverture OS non vérifiable ; avertissement **non** mis en liste blanche |
| `frn-real-c2` `sha256:7233d6cb…` | `node:24-alpine3.24@sha256:0a86784c` (Alpine 3.24.4, Node 24.24.0) | **0 CRITICAL / 0 HIGH, 0 constat**, SBOM 39 composants | **PASS** |

Dépendances JavaScript empaquetées (non attribuables par le scan d'image) : scan du `package-lock.json`, 0 constat sur
109 paquets de production et 158 au total. Trivy 0.77.0 est aussi la dernière version publiée : aucune mise à jour du
scanner ne levait le problème. Preuves : `EVR/web-security/` (SBOM, inventaires, journaux, verdicts).

## 12. Défauts applicatifs (500 / 503 de la page d'accueil)

- `/api/v1/decisions` → 500 : **défaut réel**. Base de décisions injoignable → exception `pg8000` non traitée. Corrigé
  (`0825b8c`) : 503 `decision_store_unreachable`, emplacement du pool libéré ; test qui échoue sur l'ancien code.
- `/api/v1/snapshots/current` → 503 : comportement voulu (`snapshot_unavailable`) quand aucun instantané métier n'est
  publié dans la pile de test isolée.

## 13. Application et navigateur (PASS sur le périmètre testé)

Pile intégrée jetable (API d2 exacte avec source revue montée en lecture seule et manifeste de source, réseau interne ;
web `frn-real-c2` sur `127.0.0.1:3013` ; instantanés réels) :

| Suite | Résultat |
|---|---|
| `real_data_page.mjs` (navigation, chiffres réels, unités normalisées, filtres avec requêtes réelles, prévisions, couverture, états du pipeline dont le rejeu tel que déclaré par le serveur, 503/409 injectés, non authentifié, clavier, focus, mouvement réduit, 1440/768/390) | **32/32** |
| `capture_data_sources.mjs` (catalogue serveur, repli conservateur, lien) | **36/36** |
| Instantané corrompu côté backend → 503 → rétablissement | **2/2** |

Page d'accueil synthétique : `/api/v1/decisions` répond désormais 503 (base absente dans cette pile, voulu) au lieu de 500.
Limite : les parcours de décision synthétiques complets (approbation, audit) exigent la base PostgreSQL de décision, absente
de cette pile isolée ; ils sont couverts par STEP 09AB / DECISION-01 (§15), pas par ce navigateur.

## 14. Instantané de service et API

Instantanés inchangés (aucune nouvelle capacité ni version de prévision servie) ; l'état du rejeu provient du registre.
Tests API et contrats : **43/43** (42 existants + base de décisions injoignable), dont intégrité, manifeste, version,
lectures concurrentes pendant remplacement, clearance révoquée, authentification et portée.

## 15. Régression intégrée (PASS) — source `70662de`

Images d2 exactes, un conteneur à la fois (`EVR/harness/regression_suite.sh`, `EVR/regression/summary.txt`). Seuls fichiers
non validés dans le périmètre : scripts UI V2/V3 du propriétaire. Aucun échec, aucun test ignoré, premier passage.

| Suite | Résultat |
|---|---|
| Hôte : contrats du dépôt, clearance (rôle, configuration, source), audit Delta | 28/28 |
| API d2 : routes FRN, catalogue, contrats, base de décisions injoignable | 43/43 |
| Spark d2 : découverte `tests/data` (portée image) | 45/45 |
| Spark d2 : clearance, épinglage Spark 4.2, contrats | 57/57 |
| Spark d2 : historique Delta, sélection, cycle de vie FRN, fixture | 16/16 |
| Rejeu multi-lots d'origine / reprise v2 | 1/1 · 5/5 |
| Verrou de l'évaluation finale | 3/3 |
| Fuite temporelle / benchmark STEP 07 figé / as-of | rc=0 ×3 ; benchmark identique (783 lignes, `-120892596235990129429`, run `f37da8a1…`) |
| DATA-01, BUSINESS-01, SCALE-01 | rc=0 ×3 |
| STEP 08 · STEP 09AB · DECISION-01 | 10/10 · 9/9 · 20/20 |
| Synchronisation catalogue UI / registre | PASS |
| Navigateur · scan image web · Gitleaks (historique de la mission) | 32/32 + 36/36 + 2/2 · PASS 0C/0H · aucune fuite |

## 16. Performance et résilience (mesures)

| Mesure | Valeur |
|---|---|
| Octets lus par lot (v1 → v2, table 1,6 M) | 931 Mo → 5–7 Mo |
| Débit consommateur | v1 2 117 év./s (lots 40 k) ; v2 2 307 (40 k), 6 175 (200 k, banc), 6 702 (rejeu C réel) |
| Publication | 59 440 év./s (C complet) |
| Reprises | consommateur A 234 s, B 150 s ; broker prêt ≈ 66–70 s après arrêt |
| Mesure d'empreinte runtime | ≈ 2,4 s (Spark, à chaud) |
| Numérotation de séquence | distribuée (évite un tri mono-tâche de 15,7 M lignes) |

Limites : petits fichiers Delta (§7) ; le surcoût fixe par lot (≈ 15–17 s : validations, commits Delta, filigrane) domine
avec de petits lots — d'où des lots de 200 000.

## 17. Commits locaux (non poussés, sans co-auteur IA, Gitleaks sans fuite à chaque commit)

`1e470e6` déduplication v2 et régression · `e68b30d` clearance rôle/configuration/source + séquence distribuée ·
`5fe4266` ensemble de bornage des capacités · `0825b8c` base de décisions 503 + réentraînement contrôlé ·
`7f20983` paquet d'évaluation finale · `3d2874b` sous-ensemble de republication · `01fa149` remédiation image web ·
`6ca57c4` rejeu complet C · `70662de` contrôle navigateur de l'état du rejeu · (+ commit de documentation et de ce rapport). Gitleaks sur l'historique `f737bf1..HEAD` : aucune fuite.

## 18. Intégration du dépôt et déploiement

Constats (`git worktree list`, `git merge-base`) : un seul répertoire Git commun ; `opus/ui-redesign` a **47 commits
d'avance et 0 de retard sur `origin/main` (`7fd0c11`)** — avance rapide possible sur la ligne publiée ; l'historique sans
ancêtre commun est la branche locale `main` (`a304005`, racine `f4c554d`, 3 commits) de l'arbre d'origine : elle n'a pas à
être fusionnée. Travaux UI V2/V3 du propriétaire non validés dans `opus/ui-redesign`.

Procédure proposée (non exécutée ; aucune fusion ni poussée sans autorisation) :
1. Le propriétaire valide puis committe ses travaux UI V2/V3 dans `opus/ui-redesign` (l'entrée de navigation est déjà
   présente dans sa copie).
2. `git tag archive/local-main-a304005 a304005` (conserve l'historique local sans ancêtre commun).
3. `git fetch origin` puis vérifier `git merge-base --is-ancestor origin/main opus/ui-redesign`.
4. Candidat d'intégration non destructif : `git branch integration/full-scale opus/ui-redesign`.
5. Publication (sur autorisation explicite uniquement) : avance rapide de `main` distant vers `integration/full-scale`.
6. Reconstruire les images depuis le commit intégré, rescanner (0 CRITICAL / 0 HIGH), re-mesurer l'empreinte runtime si le
   contenu change, émettre le manifeste de source du commit.
7. Retour arrière : `git reset` n'est pas utilisé ; revenir en publiant l'ancien SHA de `origin/main` (`7fd0c11`) par une
   nouvelle avance contrôlée, ou révoquer la clearance (`revoked: true`) pour bloquer immédiatement le traitement réel ;
   l'instantané de service se rétablit en repointant son manifeste vers le fichier précédent (fichiers immuables).

## 19. Blocages et réserves

| Point | Statut |
|---|---|
| Évaluation externe (split verrouillé) | PLANNED — paquet prêt (`d460e869…`), autorisation du propriétaire requise |
| Modèle d'origine de la prévision émise | non restaurable ; réentraînement reproductible publié en v2, écart documenté |
| Compactage des petits fichiers Delta du rejeu | PLANNED |
| Parcours de décision synthétiques dans la pile navigateur isolée | NOT TESTED ici (couverts par STEP 09AB / DECISION-01) |
| Injection d'invalides/collisions à pleine volumétrie | NOT TESTED (qualifiée sur A/B) |

## 20. Verdict

| Domaine | Statut | Preuve |
|---|---|---|
| Goulot de déduplication du rejeu | PASS (éliminé) | §2–5 |
| Requalification A et B | PASS | §6 |
| Rejeu complet C (15 739 098 événements) | PASS | §7 |
| Injection d'invalides/collisions à pleine volumétrie | NOT TESTED (qualifiée sur A/B) | §7 |
| Sécurité de l'image web | PASS (après remédiation) | §11 |
| Clearance : rôle, configuration, source | PASS (3 faiblesses corrigées) | §8 |
| Modèle final persisté et reproductible | PASS ; modèle d'origine non restaurable (écart documenté) | §9 |
| Évaluation externe | PLANNED — paquet prêt, autorisation requise | §10 |
| Application et navigateur | PASS sur le périmètre testé ; parcours de décision dans la pile navigateur NOT TESTED | §13 |
| Régression intégrée | PASS | §15 |
| Intégration du dépôt | PLANNED — avance rapide possible, non exécutée | §18 |

**Verdict global : CONDITIONAL PASS.** La plateforme est qualifiée à pleine échelle sur les données réelles (batch, vitesse,
prévision, service, interface, sécurité). Pas d'acceptation inconditionnelle tant que l'évaluation externe n'est pas
exécutée sous autorisation et que l'intégration dans la branche canonique n'est pas faite.

**Prochain jalon** : autorisation du propriétaire puis exécution de l'évaluation externe figée (`d460e869…`), suivie de
l'intégration par avance rapide sur `origin/main` après validation des travaux UI V2/V3.
