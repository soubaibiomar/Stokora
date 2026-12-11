# STOKORA — Qualification de la version finale (évaluation externe, stockage Delta, application)

| Champ | Valeur |
|---|---|
| Worktree / branche | `STOKORA-sec01-cycle01` / `opus/ui-redesign` |
| Commit de départ | `72eb3fa` (rapport de qualification à pleine échelle) |
| Date | 2026-12-11 (UTC) |
| Preuves (hors dépôt) | `${USERPROFILE}\Documents\STOKORA\docs\evidence\final-release\` (désigné `EV/` ci-dessous) |
| Verdict global | **CONDITIONAL PASS** (voir §24) |

Statuts utilisés : PASS / PARTIAL / FAIL / BLOCKED / NOT TESTED / PLANNED / N/A. Chaque statut cite sa preuve.

## 1. État de départ vérifié

| Fait annoncé | Vérification | Statut |
|---|---|---|
| 15 739 098 événements uniques, rejeu C complet, 0 écart, lag 0 | Réconciliation de `/work/replay/Cfull` relue ; recalculée après compactage (`EV/compaction/reconcile_after.log`) | PASS |
| « 4 241 fichiers Parquet ≈ 1,4 Go » | 4 234 fichiers **actifs** (1 444 086 029 o) + 7 obsolètes = 4 241 physiques (`EV/compaction/inspect_*.log`) | PASS (précisé) |
| Paquet d'évaluation `d460e869…` préparé, non exécuté | Digest recalculé identique ; aucun résultat ni tentative antérieurs (`EV/eval/verify_frozen_pre_authorization.log`) | PASS |
| Modèle réentraîné dans MLflow | Run `16a7342b5e614c38ba52cbc463d6a5f8`, arbre du modèle `ef19501f…` vérifié | PASS |
| Modifications UI V2/V3 non commitées | 21 fichiers modifiés (+1 713/−1 005) + fichiers non suivis (`EV/ui_review/owner_ui_full.diff`) | PASS |
| `opus/ui-redesign` en avance sur `origin/main`, 0 retard | 56 en avance / 0 en retard au moment de la vérification (§21) | PASS |
| Aucun conteneur de mission actif, volumes conservés | `docker ps` vide au départ ; volumes intacts | PASS |

Écart constaté au départ : le paquet `d460e869…` évaluait la prévision **émise v1** (modèle non persisté) et non la
prévision reproductible v2 ; sa notation laissait `by_lifecycle` vide. Le split protégé n'a pas été ouvert ; la décision a
été remontée au propriétaire (§3).

## 2. Somme de contrôle complète du paquet d'évaluation

| Élément | SHA-256 |
|---|---|
| Paquet v1 autorisé initialement (conservé, **non exécuté**) | `d460e869…` (fichier paquet `e11a257f…`) |
| **Paquet v2 exécuté** | `f0a9ab89368fb0b8adce20f72fa0ffa100d2e541fa0b88733a03691cde6151cf` |
| Prévisions figées v2 (table) | `c6cb9ff3…`, arbre `2c2e3550…` |
| Code d'évaluation v2 | `a49f12eb…` (`pipelines/ml/frn_final_evaluation_v2.py`, commit `40ea1cc`) |
| Source du split verrouillé | `370ca7f995d2a059744e1659eb681e60db694bec2f80a84252426afdd2b6d626` (vérifiée avant lecture) |
| Révision du jeu de données | `dcf724623c45d4b0029521297618eff1a95668ec` |
| Image runtime Spark | `sha256:2b9e13adfe9fb4d80b445d62ae9cacfddce307189d1c5913eb05dbd735d692b7` |

## 3. Autorisation de l'évaluation externe

1. Le propriétaire a autorisé `d460e869…`. Vérification : intègre, mais il contient v1 seule et pas la ventilation par
   cycle de vie. **Décision du propriétaire** : conserver `d460e869…` intact et non exécuté ; figer un second paquet avec
   v1 et v2 côte à côte, préparé **sans accès au split**.
2. Paquet v2 figé (commit `40ea1cc`) : méthode principale déclarée `refit_v2` ; `issued_v1`, naïve, saisonnière naïve
   et moyenne 28 j notées ; **aucun critère d'acceptation de performance prédéfini** (déclaré dans le paquet).
3. **Autorisation du propriétaire « J'autorise f0a9ab89 »**, enregistrée dans
   `contracts/evaluation/frn_locked_evaluation_authorization_v2.json` (commit `6fe9407`) et liée au digest exact. Le
   portail vérifie : digest, fichier d'autorisation, empreintes du code, image runtime, absence de résultat antérieur et
   motif obligatoire pour toute réexécution. Tests de verrouillage : 9 tests v2 + tests v1, PASS.

## 4. Exécution de l'évaluation externe

| Élément | Valeur | Statut |
|---|---|---|
| Tentatives | 1 (registre `_final_evaluation_v2_attempts.jsonl` : début 15:51:17, fin 15:51:58 UTC) | PASS |
| Résultat | `_final_evaluation_v2_result.json`, SHA-256 `26644902d9c608e374697b9e18a07e64bbc49d23999652d7205f0ece645e15af` | PASS |
| Commit d'exécution | `6fe9407` (source montée identique au manifeste) | PASS |
| Réexécution | aucune ; aucun réentraînement, aucun réglage après lecture des cibles | PASS |

Preuves : `EV/eval/execute.log`, `EV/eval/_final_evaluation_v2_result.json` (agrégats seulement : aucune cible n'est
versionnée).

## 5. Performance du modèle et couverture

Couverture : 70 000 observations, 10 000 séries (2025-07-14 → 2025-07-20, horizon 1 à 7 jours) ; clés appariées 70 000 ;
manquantes 0 ; en trop 35 (5 séries figées absentes du split) ; lignes notées 70 000 ; séries notées 10 000 ; non notées 0 ;
couverture 1,0 ; cibles nulles 0 (aucune valeur manquante traitée comme zéro). Unité : indice de ventes normalisé.
MASE : 0 dénominateur invalide.

| Global (70 000) | MAE | RMSE | WAPE | MASE |
|---|---|---|---|---|
| **refit_v2 (principale)** | 0,5646 | 0,9034 | 0,3093 | 0,9590 |
| issued_v1 | 0,5611 | 0,8865 | 0,3074 | 0,9582 |
| naïve | 0,7771 | 1,1601 | 0,4258 | 1,3571 |
| saisonnière naïve | 0,6669 | 1,0452 | 0,3654 | 1,1425 |
| moyenne 28 j | 0,5945 | 0,8899 | 0,3257 | 1,0295 |

| Non censuré (35 785) | MAE | RMSE | WAPE | MASE |
|---|---|---|---|---|
| refit_v2 | 0,4768 | 0,7357 | 0,2475 | 0,8791 |
| issued_v1 | 0,4734 | 0,7112 | 0,2457 | 0,8779 |
| moyenne 28 j | 0,5491 | 0,8127 | 0,2851 | 1,0078 |

| Cycle de vie (refit_v2 vs meilleure référence) | n | WAPE refit | RMSE refit | Meilleure référence (WAPE / RMSE) |
|---|---|---|---|---|
| complete | 17 906 | 0,2682 | 0,8050 | moyenne 28 j : 0,2710 / **0,7391** |
| incomplete_full_span_with_gaps | 13 202 | 0,2704 | 0,6479 | saisonnière naïve : 0,2948 / 0,7178 |
| newly_introduced | 38 892 | 0,3410 | 1,0139 | moyenne 28 j : 0,3607 / **0,9964** |

Par horizon : la moyenne 28 j a un WAPE meilleur que refit_v2 aux horizons 1 à 5 (h1 : 0,3100 contre 0,3147) ;
refit_v2 est meilleur aux horizons 6 et 7.

Distinction demandée :
- **Exécution du protocole** : PASS (paquet intègre, autorisation liée au digest, exécution unique, couverture complète).
- **Performance réelle** : refit_v2 bat les trois références en MAE, WAPE et MASE globaux ; la moyenne 28 j garde un RMSE
  global meilleur (0,8899 contre 0,9034) et un WAPE meilleur aux horizons courts ; v1 est marginalement meilleure que v2.
- **Critères d'acceptation** : N/A — aucun critère n'était prédéfini ; aucun seuil n'a été inventé après coup, la méthode
  principale n'a pas été changée.

Limite liée aux ruptures : 48,9 % des lignes sont censurées par rupture ; la demande y est sous-estimée par les ventes
observées. Les métriques non censurées sont publiées à part.

## 6. Prévision émise d'origine et prévision reproductible

| Version | Origine | Modèle | Prédictions (SHA-256) |
|---|---|---|---|
| issued_v1 | émise le 2026-12-10 | réentraînement **non persisté** | `b02f49a648242441fdf54bafe8aeb419f33b0c46f4ee9e0d2e25a492e7a78fb6` |
| refit_v2 | réentraînement reproductible, graine 42 | MLflow run `16a7342b…`, artefact `ef19501f…` | `851ef30a7d5f94fd66c935c12f7e52efc46571128a60b141e32eff1fbd7f261e` |

Corrélation 0,981 : les versions ne sont pas équivalentes. Le paquet exécuté référence explicitement les deux sommes de
contrôle ; la méthode principale (`refit_v2`) a été déclarée avant l'exécution et n'a pas été changée.

## 7. Identifiants MLflow

Run `16a7342b5e614c38ba52cbc463d6a5f8` (stockage MLflow établi, aucun artefact de modèle dans Git). Le résultat de
l'évaluation référence le run, le SHA-256 du modèle, l'image runtime et le commit d'exécution.

## 8. Conception du compactage Delta

`pipelines/realdata/replay_maintenance.py` (commit `b167fb4`), diagramme `docs/diagrams/frn_replay_compaction.mmd` :
`inspect` (fichiers actifs via `inputFiles`), `plan` (partitions au-dessus d'un seuil), `compact` (`OPTIMIZE … WHERE
business_date IN (lot)`, un commit par lot), `verify` (empreintes par ligne entre deux versions, comptes par partition,
`SetTransaction`). Jamais de `VACUUM`. Exécuté sur des copies (`Cfull_cmp`, `Cfull_cmp2`, témoin `Cfull_ctl`) ;
`/work/replay/Cfull` non modifiée. Maintenance périodique et ciblée, pas après chaque micro-lot.

## 9. Fichiers avant / après

| Mesure | Avant (v78) | Après (v86) |
|---|---|---|
| Fichiers actifs | 4 234 | 770 |
| Octets actifs | 1 444 086 029 | ≈ 1,344 Go |
| Fichiers par partition | 4 – 7 (médiane 6) | 1 |
| Fichiers physiques | 4 241 | 5 012 (anciennes versions conservées, pas de VACUUM) |
| Journal Delta | 18,1 Mo, 79 commits | 23,2 Mo, 87 commits |

Statut : PASS (`EV/compaction/`).

## 10. Performance du stockage avant / après

Comparaison à version la plus récente (copie témoin contre copie compactée, `EV/compaction/bench_reads*.log`) :

| Mesure | Avant | Après |
|---|---|---|
| Planification | 0,33 – 0,38 s | inchangée |
| Recherche ciblée 5 dates | 0,448 s | 0,439 s |
| Recherche 60 dates consécutives | 0,895 s ; 334 fichiers ; 110,6 Mo | 0,610 s ; 60 fichiers ; 102,1 Mo |
| Recherche 60 dates dispersées | 0,783 s | 0,707 s |
| Agrégat tout l'historique | 1,94 s (4 234 fichiers) | 0,87 s (770 fichiers) |
| Série unique | 3,65 s | 1,58 s |
| Micro-lot 200 000 doublons (médiane, 8 lots) | 20,08 s ; 68 fichiers ; 20,95 Mo ; 7 730 év./s | 20,70 s ; 24 fichiers ; 19,53 Mo ; 8 040 év./s |
| Durée de maintenance | — | 162 – 171 s |

Lecture : gain net pour les lectures historiques larges ; **aucun gain de débit significatif revendiqué** pour le
consommateur (la recherche par partition lisait déjà peu de données). Le banc par voyage dans le temps surestimait la
planification (reconstruction d'un ancien instantané à chaque requête) ; il est conservé mais non retenu. Statut : PASS.

## 11. Réconciliation après compactage

Versions 78 et 86 : 15 739 098 lignes et identifiants, 0 manquant, 0 en trop, 0 doublon, 770 partitions, 0 écart de
compte, somme d'empreintes `3872090757437518640663` identique ; `txn frn-replay-Cfull-events = 78` conservée. Lecteurs
concurrents (versions 78/80/83/85) : empreinte identique (1re tentative en échec « No space left on device » conservée ;
reprise avec un volume de débordement). Réconciliation avec Silver : uniques 15 739 098, consommés 17 739 098,
doublons 2 000 000, lag 0, 0 écart de valeur/rupture/classe, totaux 13 266 595,027 des deux côtés. Diagnostic hors gate
`partition_order_violations` = 2 614 082, identique avant/après (préexistant, non signalé auparavant). Statut : PASS.

## 12. Régression du streaming

| Test | Portée | Statut |
|---|---|---|
| `test_replay_compaction` (fichier) : nouveaux, doublons anciens/actuels, collision, invalide, tardif, reprise | contrôlé | PASS |
| Kafka réel, charge A (`EV/compaction_stream/suite.txt`) : arrêt brutal (2 commits) puis reprise | A | PASS |
| Collision + 3 invalides injectés après compactage | A | PASS |
| Compactage concurrent d'une consommation, arrêt brutal pendant maintenance (8 commits) | A | PASS |
| Panne du broker pendant consommation (échec borné), reprise 66 s | A | PASS |
| Deux compactages, `verify` identique, réconciliation finale | A | PASS |
| Événements tardifs sur topic réel | — | NOT TESTED (couvert par le test fichier) |

Portée conservée : rejeu initial complet sur 15 739 098 événements ; doublons sur un sous-ensemble de 2 millions ;
injection d'invalides et de collisions sur A et B seulement, pas sur tout C. Le rejeu complet n'a pas été répété.

## 13. Validation des décisions dans un navigateur réel

Pile isolée : `finalui-postgres` (clone du volume applicatif), `finalui-api` (image API qualifiée, source montée en
lecture seule), `finalui-web` (`stokora-web:final-r1`, 127.0.0.1:3014), réseaux interne et périphérique.
`scripts/ui/decision_workflow.mjs` : **23/23 PASS** (`EV/browser/decision_workflow.log`).

Défaut trouvé et corrigé (commit `84e74cb`) : première exécution 18/23 (`decision_workflow_attempt1_500.log`). Après un
redémarrage de PostgreSQL, les connexions mortes du pool (`pg8000 InterfaceError: network error`) donnaient un 500 qui
persistait après le retour de la base. Désormais : connexion fermée, pool vidé, 503 `decision_store_unreachable`,
reconnexion à la requête suivante. Test unitaire qui échoue sur l'ancien code (2 erreurs) et passe sur le nouveau.
Deux contrôles du script ont aussi été corrigés sans assouplir le critère : l'accès non authentifié est refusé par une
redirection 307 vers `/connexion` sans données (et non par un 401) ; les en-têtes de tableau sont en majuscules CSS, donc
le texte est vérifié via `textContent`.

Couvert : authentification, liste (200 réel), prévisions, hypothèses, explication, approbation, rejet, persistance après
rechargement, transitions et audit, approbation par analyste refusée (403), inter-tenant (403), double approbation (409),
course approbation/rejet (un 200, un 409), empreinte obsolète (409), panne et restauration de la base.

## 14. Données réelles et données simulées

- FreshRetailNet-LT : ventes normalisées observées, prévisions dérivées, rejeu historique ; aucune quantité de stock,
  aucun coût, prix, revenu ni commande n'est fabriqué.
- Décisions : uniquement sur le jeu synthétique ; chaque décision affiche « Recommandation simulée — hypothèses de
  démonstration » (coûts, stock, réceptions, délais, MOQ et budget = hypothèses de scénario ; aucune commande
  transmise ; indisponibles pour FreshRetailNet-LT). Vérifié dans le navigateur (`data-decision-provenance`).
- Capacités réelles affichées seulement si le registre les déclare PASS (`real_data_page` 32/32, `capture_data_sources` 36/36).

## 15. Intégration UI V2/V3

Diff complet relu (`EV/ui_review/owner_ui_full.diff`). Commité (`30b0d70`) : travail du propriétaire tel que livré
(composants de marque et logos, shell, jetons, primitives, pages, sélecteur de source, scripts a11y/motion/capture,
rapport V2) + avis de provenance sur les décisions + script de contrôle BFF. Exclus : `services/web/tsconfig.tsbuildinfo`
(artefact de build, laissé modifié non commité) ; `infra/compose/stokora.yml` traité dans le commit de version.
Contrôles : a11y 11 pages sans défaut (contraste, titres, noms accessibles), aucun débordement horizontal sur 7 routes
× 1440/768/390, 0 erreur console, clavier et mouvement réduit (`functional_ui` 30/30).
Observation cosmétique laissée au propriétaire : l'onglet « Rejetées » de la file de décisions est rogné à droite à
1440 px. **Acceptation visuelle : appartient au propriétaire (PLANNED).**

## 16. Identifiants des images finales

| Rôle | Image | ID |
|---|---|---|
| Web | `stokora-web:final-r1` | `sha256:161b46020518293fff11461d8408c5845fd4baacd4c74c2fe596d29477a3625c` (utilisateur 1000:1000, label manifeste `fdea8ebb…`, commit de base `b167fb4`) |
| API | qualifiée d2 | `sha256:35a7faf44501dfddb338cc5b39a823c1469bc9a09ec049fba2cb3ad126612dc6` |
| Spark | qualifiée d2 | `sha256:2b9e13adfe9fb4d80b445d62ae9cacfddce307189d1c5913eb05dbd735d692b7` |

Manifeste source web `fdea8ebb6857fbdba71b120085ee07cb09ff31af019091864787c34de97b56ec` : 60 fichiers revérifiés
contre l'arbre commité (0 écart).

## 17. Analyses de sécurité

| Contrôle | Résultat | Preuve | Statut |
|---|---|---|---|
| Trivy 0.77.0 image web (base du 2026-12-11, `a5a3526c…` / java `e325e6c0…`) | 0 CRITICAL, 0 HIGH, aucune vulnérabilité ; SBOM CycloneDX 39 composants ; intégrité vérifiée | `EV/web/scan/web-final-r1.*` | PASS |
| Lockfile npm (dépendances de dev incluses) | 0 vulnérabilité ; lockfiles inchangés depuis HEAD | `web-lockfile.vuln.json` | PASS |
| Secrets dans l'image | 0 | `web-final-r1.secret.json` | PASS |
| Gitleaks avant chaque commit | 0 fuite (7 analyses, dont celle de ce commit) | `EV/gitleaks/` | PASS |
| Runtime web | racine en lecture seule, `cap_drop ALL`, `no-new-privileges`, uid 1000, port lié à 127.0.0.1 | `docker inspect` | PASS |
| En-têtes | nosniff, `X-Frame-Options DENY`, Referrer-Policy, Permissions-Policy, pas de X-Powered-By | `bff_restrictions.log` | PASS |
| Content-Security-Policy | absente | idem | PARTIAL (risque résiduel) |
| BFF authentifié : liste blanche (metrics, docs, OpenAPI, traversées encodées → 404), PUT/DELETE/PATCH → 405, approbation par analyste → 403 | 19/19 | `bff_restrictions.log` | PASS |
| Images API/Spark | inchangées ; résultats antérieurs applicables à ces ID exacts | rapport de pleine échelle | PASS |

## 18. Recette applicative complète (pile isolée, image exacte `final-r1`)

| Suite | Résultat |
|---|---|
| `functional_ui` (connexion, rôles, optimisation, approbation, rejet, 409, CSRF, tenant, session, dialogues, mouvement réduit) | 30/30 |
| `decision_workflow` | 23/23 |
| `real_data_page` (capacités Bronze/Silver/Gold/rejeu, analyses réelles, prévisions, métriques ; 1440/768/390) | 32/32 |
| `capture_data_sources` (sélection synthétique / réel) | 36/36 |
| `bff_restrictions` | 19/19 |
| `a11y_v2` | 11 pages, 0 défaut |
| Responsive (`capture_v2`) | 21 captures, 0 débordement, 0 erreur console |

Statut : PASS (`EV/browser/`). La publication atomique de l'instantané et la validation du hachage sont conservées (tests
`test_frn_routes` dans la régression, §19).

## 19. Résultats de régression

Régression complète sur le commit propre `30b0d70` (`dirty=0`), images qualifiées exactes, un conteneur à la fois
(`EV/regression/summary.txt`, harnais `EV/harness/regression_final.sh` = suite établie + nouveaux tests) :

| Suite | Résultat | Statut |
|---|---|---|
| Hôte (contrats dépôt, clearance runtime, audit historique Delta) | 28 tests OK | PASS |
| API données réelles + magasin de décisions (dont `test_decision_store_stale_pool`) | 46 tests OK | PASS |
| Spark : périmètre image données | 45 tests OK | PASS |
| Spark : contrats sécurité, épinglage Spark 4.2 | 57 tests OK | PASS |
| Batch FRN (historique Delta, sélection, cycle de vie, fixture) | 16 tests OK | PASS |
| Rejeu multi-lots / reprise v2 / compactage | 1 + 5 + 2 tests OK | PASS |
| Verrous d'évaluation v1 + v2 | 12 tests OK | PASS |
| Fuite temporelle, références figées STEP 07, pré-STEP 08 | rc 0 ; couverture et métriques figées identiques | PASS |
| Lambda DATA-01, BUSINESS-01, SCALE-01 | rc 0, 0 échec | PASS |
| STEP 08 e2e | 10/10 | PASS |
| STEP 09 matérialisation + STEP 09AB | rc 0 ; 9/9 | PASS |
| DECISION-01 solveur | 20/20 | PASS |
| Synchronisation registre des sources | 4 entrées | PASS |

Aucune assertion retirée, aucun test ignoré. Le benchmark STEP 07 a été rejoué par la suite établie (code ML touché
uniquement par un nouveau module) : métriques figées inchangées.

## 20. Commits locaux

| Commit | Objet |
|---|---|
| `40ea1cc` | feat(ml) : paquet d'évaluation v2 figé (non exécuté) |
| `6fe9407` | chore(ml) : autorisation du propriétaire pour `f0a9ab89…` |
| `b167fb4` | feat(streaming) : compactage Delta par partition |
| `ed69fa1` | perf(streaming) : banc de lecture à version la plus récente |
| `84e74cb` | fix(api) : connexions mortes du pool → 503 et reconnexion |
| `30b0d70` | feat(web) : intégration UI V2/V3 et avis de provenance |
| (ce commit) | docs/release : rapport final, documentation, compose → `final-r1` |

Identité propriétaire, sans co-auteur IA, Gitleaks avant chaque commit, aucun push.

## 21. Procédure d'intégration canonique (non exécutée)

Vérifié : `origin` = `https://github.com/soubaibiomar/Stokora.git` ; `git ls-remote` : `refs/heads/main` =
`7fd0c1194ecf45ef7b26ee5215b09948fe16b630` (= `origin/main` local) ; `opus/ui-redesign` absente du distant ;
`origin/main` ancêtre de HEAD ; local `main` (`a304005`) **sans ancêtre commun** (historique distinct, worktree
`${USERPROFILE}\Documents\STOKORA` avec preuves non suivies). Worktrees : STOKORA, STOKORA-sec01-cycle01, et trois
worktrees « prunable » laissés tels quels.

Procédure (avance rapide uniquement, réversible) :

```powershell
git -C ${USERPROFILE}\Documents\STOKORA-sec01-cycle01 fetch origin
git -C ${USERPROFILE}\Documents\STOKORA-sec01-cycle01 merge-base --is-ancestor origin/main opus/ui-redesign
git -C ${USERPROFILE}\Documents\STOKORA-sec01-cycle01 push origin opus/ui-redesign:refs/heads/main
```

Le `push` sans `--force` est refusé par le serveur si ce n'est pas une avance rapide. Destination attendue :
`refs/heads/main` passe de `7fd0c11` au dernier commit de `opus/ui-redesign` (arbre identique à ce commit). Retour
arrière : `git push origin 7fd0c1194ecf45ef7b26ee5215b09948fe16b630:refs/heads/main --force-with-lease=main:<nouveau>`
(nécessite l'accord explicite du propriétaire). Ne pas fusionner le `main` local (historique distinct), ne pas le
réinitialiser, ne supprimer aucun worktree. **Non exécuté : push non autorisé dans ce cycle.**

## 22. Déploiement et retour arrière

Déploiement : `infra/compose/stokora.yml` pointe `web` sur `stokora-web:final-r1` (secrets injectés au lancement par
`scripts/stokora.ps1`, jamais versionnés). Retour arrière web : `stokora-web:real-data-v1`, puis `ui-redesign-v3`,
`ui-redesign-v2`, `ui-redesign-s1` (images présentes localement). Retour arrière du correctif API : commit `84e74cb`
réversible (`git revert`). Compactage : aucune table de référence modifiée ; sur une table compactée, le voyage dans le
temps vers la version pré-compactage reste possible (pas de VACUUM).

## 23. Limites restantes et décisions du propriétaire

1. Aucun critère d'acceptation de performance n'était prédéfini : pas de verdict « modèle accepté ». Décision à prendre
   pour toute évaluation future (critère à fixer **avant** exécution).
2. La moyenne 28 j reste compétitive (RMSE global, horizons 1 à 5) : à documenter comme référence forte.
3. v1 (émise) provient d'un modèle non persisté ; seule v2 est reproductible.
4. Paquet `d460e869…` conservé non exécuté ; il ne doit pas être exécuté sur ce split (ce serait une évaluation répétée).
5. Content-Security-Policy absente (durcissement à planifier, avec nonce Next.js).
6. Événements tardifs non testés sur topic Kafka réel ; injections non répétées sur tout C.
7. `partition_order_violations` (diagnostic préexistant, hors gate) à analyser.
8. Acceptation visuelle UI V2/V3 et onglet « Rejetées » rogné : décision du propriétaire.
9. Push et intégration canonique : en attente d'autorisation.
10. Décisions d'approvisionnement fondées sur des hypothèses simulées ; STOKORA n'est pas une plateforme de
    distribution certifiée en production.

### Questions / réponses

1. **Pourquoi un second paquet au lieu d'exécuter `d460e869…` ?** Il évaluait la prévision v1 au modèle non persisté et
   n'avait pas de ventilation par cycle de vie ; le propriétaire a choisi un paquet figé avant toute lecture du split.
2. **Le modèle est-il « accepté » ?** Non : aucun critère n'était prédéfini. Il bat les références en MAE/WAPE/MASE mais
   pas la moyenne 28 j en RMSE.
3. **Le compactage améliore-t-il le streaming ?** Pas de façon significative ; il améliore les lectures historiques
   larges et réduit les fichiers actifs de 82 %.
4. **Le compactage a-t-il pu altérer des données ?** Non : comparaison ligne à ligne v78/v86 identique et réconciliation
   avec Silver PASS.
5. **Pourquoi un 503 n'était-il pas une preuve suffisante ?** Le 503 ne couvrait que l'échec d'ouverture ; la recette
   réelle a montré un 500 persistant après redémarrage de la base, corrigé et revérifié (23/23).

## 24. Verdict final

**CONDITIONAL PASS.** Évaluation externe exécutée selon le protocole (PASS d'exécution, aucune acceptation de
performance prononcée faute de critère prédéfini) ; compactage qualifié (exactitude PASS, gain limité aux lectures) ;
validation des décisions qualifiée dans un navigateur réel après correction d'un défaut ; image web `final-r1` qualifiée
(0 HIGH / 0 CRITICAL) et recette complète sur cette image exacte. Conditions restantes : acceptation visuelle du
propriétaire, CSP, autorisation du push d'avance rapide.
