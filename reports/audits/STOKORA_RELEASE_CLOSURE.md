# STOKORA — Clôture de version : sécurité finale, corrections visuelles et préparation de publication

| Champ | Valeur |
|---|---|
| Worktree / branche | `STOKORA-sec01-cycle01` / `opus/ui-redesign` |
| Commit de départ vérifié | `6ec5d3e` (rapport de qualification de la version finale, verdict CONDITIONAL PASS) |
| Date | 2026-12-11 (UTC) |
| Preuves (hors dépôt) | `${USERPROFILE}\Documents\STOKORA\docs\evidence\release-closure\` (désigné `EV/` ci-dessous) |
| Candidat final | `stokora-web:final-r2` `sha256:97c17038919e4708def5136509dd39787aa14413c02bef705a4f2cde9ea91294` |
| Verdict technique | **PASS (qualification technique)** — voir §20 ; validation visuelle, publication et déploiement relèvent du propriétaire |

Statuts utilisés : PASS / PARTIAL / FAIL / BLOCKED / NOT TESTED / PLANNED / N/A. Chaque statut cite sa preuve.

## 1. Commit de départ vérifié

`git log -1` au départ : `6ec5d3e docs(release): …` sur `opus/ui-redesign`, arbre propre hormis
`services/web/tsconfig.tsbuildinfo` (artefact de compilation, jamais commité). Aucun conteneur de mission actif. Le
rapport `STOKORA_FINAL_RELEASE_QUALIFICATION.md` et `EV/../final-release/` ont été relus ; les faits repris ci-dessous
(évaluation externe, compactage, 23/23, `final-r1`) ont été revérifiés là où ce cycle les touche.

## 2. Modifications du code source

| Commit | Objet | Fichiers principaux |
|---|---|---|
| `e56f092` | `fix(security): enforce application content security policy` | `services/web/src/lib/csp.ts` (nouveau), `src/proxy.ts` (ex-`middleware.ts`, convention Next 16), `src/app/layout.tsx` (rendu dynamique), `src/app/not-found.tsx` (nouveau), `tests/csp.test.ts`, `scripts/ui/csp_acceptance.mjs` |
| `25a9d56` | `fix(ui): correct responsive decision filter layout` | `src/components/ui/primitives.tsx` (`SegmentedControl fill`), `src/app/decisions/page.tsx`, `scripts/ui/decision_filters_layout.mjs` |
| `78ca9e6` | `fix(streaming): clarify and verify event ordering and identity guarantees` | `pipelines/realdata/kafka_replay.py`, `tests/integration/streaming/test_replay_identity.py` (nouveau), 3 tests streaming (révision du jeu synthétique déclarée) |
| `016f29a` | `feat(storage): finalize Delta maintenance procedure` | `pipelines/realdata/replay_maintenance.py` (action `maintain`), `tests/integration/streaming/test_replay_compaction.py` |
| `0c41c62` | `test(release): add decision-store recovery browser suite and maintenance procedure` | `scripts/ui/db_recovery.mjs`, `docs/data/REPLAY_DELTA_MAINTENANCE.md` |
| (dernier) | `docs(release): complete final release evidence` | ce rapport, documentation française, diagrammes `.mmd`, `infra/compose/stokora.yml` → `final-r2` |

Aucune fonctionnalité nouvelle hors périmètre ; aucun changement de modèle, de données ou de critère d'acceptation.

## 3. Content-Security-Policy appliquée

Architecture inspectée : Next.js 16.5.1 (sortie `standalone`), React 19.3.1, recharts, GSAP ; pas de WebSocket, pas de
worker, pas de ressource externe ; le navigateur ne parle qu'à la même origine (BFF `/api/*`). Toutes les pages étaient
pré-rendues statiquement : un nonce était impossible. Correctif : rendu dynamique (`await connection()` dans la mise en
page racine) et proxy Next qui génère un nonce de 128 bits par requête, le transmet au rendu (en-tête de requête CSP,
que Next applique à ses scripts et styles) et envoie la politique **bloquante** :

```
default-src 'self'; script-src 'self' 'nonce-<128 bits>'; style-src 'self' 'nonce-<128 bits>';
style-src-attr 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; script-src-attr 'none';
worker-src 'none'; manifest-src 'self'; media-src 'none'; object-src 'none'; frame-src 'none'; base-uri 'none';
form-action 'self'; frame-ancestors 'none'
```

Routes `/api/*` (BFF, y compris réponses d'erreur 401/403/503) : `default-src 'none'; frame-ancestors 'none';
base-uri 'none'; form-action 'none'`.

| Choix | Justification (preuve) |
|---|---|
| Pas de `'unsafe-eval'`, pas de `'unsafe-inline'` pour les scripts | Aucun besoin mesuré ; 0 violation légitime (`EV/browser-final/csp/`) |
| `'strict-dynamic'` retiré | Mesuré : il laissait un script de confiance insérer un script d'une origine étrangère (1 requête reçue par le serveur étranger de test, `EV/browser/csp_probe2.log`) |
| `script-src-attr 'none'` | Bloque les gestionnaires en ligne (`onload=…`) |
| Exception `style-src-attr 'unsafe-inline'` | 88 violations légitimes mesurées sans elle (attributs `style` produits par React/recharts, valeurs dynamiques : hachages inapplicables). Limitée aux **attributs** ; les éléments `<style>` restent soumis au nonce (`EV/browser/csp_probe.log`) |
| Page 404 personnalisée | La 404 par défaut de Next insérait un `<style>` en ligne côté client, bloqué par la politique ; remplacée par une page française conforme |
| Pas de `upgrade-insecure-requests` ni HSTS | L'application est servie en HTTP sur 127.0.0.1 ; ces en-têtes relèvent du proxy TLS de déploiement (non qualifié ici) |

Autres en-têtes vérifiés sur l'image exacte (`EV/browser-final/runtime_headers.txt`) : `X-Content-Type-Options: nosniff`,
`X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(),
microphone=(), geolocation=()`, pas de `X-Powered-By`. Présents sur `/connexion`, sur les redirections 307 des pages
protégées (`/`, `/decisions`, `/donnees-reelles`, page inexistante) et sur la réponse 401 du BFF.

## 4. Preuves CSP (tests et navigateur)

| Contrôle | Résultat | Preuve |
|---|---|---|
| Tests unitaires (format et unicité du nonce, directives, absence de joker/`unsafe-eval`/`strict-dynamic`, une seule exception `unsafe-inline`, nonce malformé refusé, politique API) | 5/5 PASS | `node --test services/web/tests/csp.test.ts` (`EV/regression/web_csp_unit.log`) |
| Recette navigateur sur l'image exacte `final-r2` | **30/30 PASS** | `EV/browser-final/csp_acceptance.log`, `csp/` |
| Violations légitimes sur 11 pages × bureau 1440 / mobile 390 | 0 | idem |
| Graphiques rendus (/, /ventes, /donnees-reelles, /previsions), authentification, appels BFF, animations | PASS | idem |
| Nonce renouvelé à chaque requête, présent sur chaque script | PASS | idem |
| Charges utiles inoffensives bloquées : script en ligne injecté, script d'une origine étrangère, `setTimeout` à chaîne, gestionnaire `onload`, URL `javascript:`, `fetch` étranger, image et `url()` CSS étrangères, `<base>`, soumission de formulaire étrangère, intégration en cadre | PASS (violations attendues, étiquetées « négatives » et séparées des violations légitimes) ; 0 requête reçue par le serveur étranger | idem |

Remarque de méthode : le code évalué par l'outil de pilotage (CDP) est exempté de CSP par le navigateur ; les sondes
`eval` initiales ne mesuraient donc rien et ont été remplacées par des charges exécutées par la page elle-même.

## 5. Filtre « Rejetées » : correction responsive

Cause mesurée : le `SegmentedControl` des statuts (« Toutes », « En attente », « Approuvées », « Rejetées ») était un
`inline-flex` à défilement horizontal masqué ; sa largeur intrinsèque dépassait la colonne disponible (débordement de
19 px à 1440 px, 30 px à 360 px, mesure sur l'élément et non sur le parent dont `clientWidth` inclut le padding).
Correction minimale : propriété `fill` — grille 2×2 sous 640 px, une ligne pleine largeur au-delà, indicateur animé
replacé par `ResizeObserver` ; tokens, typographie, couleurs et animation GSAP inchangés. Seule la page Décisions
l'utilise.

| Largeur | Débordement | 4 filtres visibles, aucun libellé tronqué | « Rejetées » sélectionnable, indicateur aligné |
|---|---|---|---|
| 360 / 390 (2 lignes) | 0 | PASS | PASS |
| 768 / 1024 / 1280 / 1440 / 1920 (1 ligne) | 0 | PASS | PASS |

Clavier (flèches, focus visible), mouvement réduit (indicateur placé sans animation) et redimensionnement 1440 → 390 :
PASS. Total **18/18** sur l'image exacte (`EV/browser-final/decision_filters_layout.log`). Captures :
`EV/browser-final/filters/decisions_filters_<largeur>.png` et `decisions_page_<largeur>.png`. La validation visuelle
reste du ressort du propriétaire.

## 6. Enquête sur `partition_order_violations = 2 614 082`

| Question | Réponse (preuve) |
|---|---|
| Implémentation | Fenêtre par partition Kafka ordonnée par offset ; compte les enregistrements dont la `sequence` globale est inférieure à celle du précédent (`kafka_replay.reconcile`, avant `78ca9e6`) |
| Propriété mesurée | Ordre global (date, magasin, produit, type) **entre séries** dans une partition Kafka — ni l'ordre d'arrivée par série, ni l'ordre Parquet |
| Dépend de l'ordre physique des lignes ? | Non : calculé depuis les colonnes `partition`/`offset` stockées (1re livraison) ; d'où la valeur identique avant et après compactage |
| Garantie documentée ? | Non. Kafka garantit l'ordre par clé (`store|product`) ; le consommateur ne dépend que de l'ordre par série (filigrane, retards) |
| Cause | Le publicateur (`repartition(4,"key").sortWithinPartitions("sequence")`) écrit dans chaque partition Kafka depuis plusieurs tâches Spark, dont le hachage diffère du partitionneur de Kafka : les séries s'entrelacent |
| Décomposition sur la table acceptée `Cfull` (lecture seule) | total 2 614 082 = **2 614 082 entre séries + 0 dans une même série** ; `per_series_order_violations = 0` ; identique sur la copie compactée (`EV/streaming/ordering_diag_Cfull.log`) |
| Impact métier (prévision, agrégats, identité) | Aucun : réconciliation exacte avec Silver, 0 doublon, identifiants stables |

Décision : métrique **informative** ; renommée `partition_sequence_inversions_informational {total, cross_series,
same_series}` et documentée (non supprimée). Le critère d'acceptation (`per_series_order_violations = 0`) est inchangé.
Une inversion dans une même série serait comptée par les deux vues (test `test_ordering_metrics_distinguish_…`).
Preuves d'origine conservées (`final-release/compaction/`). Aucun rejeu complet nécessaire (aucun changement de
comportement sur les données réelles).

## 7. Garanties de doublon et de collision

Revue du consommateur : l'identifiant est le SHA-256 de (jeu, révision, split, magasin, produit, date, type),
recalculé et comparé (`EVENT_ID_MISMATCH`) ; la recherche se limite aux partitions de dates du lot. **Défaut réel
trouvé** : la date et la révision étaient des chaînes libres. Un enregistrement renvoyé avec une date non canonique
(« 2024-3-1 ») ou une autre révision, accompagné d'un identifiant recalculé, recevait un identifiant différent et était
validé comme second événement (ancien code : 22 événements au lieu de 20 —
`EV/streaming/identity_old_code_no_impossible.log`). Une date impossible (« 2024-02-30 ») faisait échouer tout le
micro-lot (`CAST_INVALID_INPUT`, message bloquant — `EV/streaming/identity_old_code.log`).
Correctif : `INVALID_BUSINESS_DATE` (date réelle au format canonique exigée) et `UNEXPECTED_SOURCE_REVISION`
(révision rejouée exigée, épinglée par défaut).

| Cas | Comportement vérifié | Test |
|---|---|---|
| Doublon ancien (partition compactée) | absorbé (`already_committed`), original intact | `test_replay_identity` |
| Doublon récent | absorbé | idem |
| Identifiant existant, contenu modifié (partition compactée et récente) | `EVENT_ID_COLLISION`, original jamais modifié | idem |
| Identifiant existant, date modifiée (identifiant non recalculé) | `EVENT_ID_MISMATCH` | idem |
| Date non canonique ou impossible, identifiant recalculé | `INVALID_BUSINESS_DATE`, aucune partition créée | idem |
| Autre révision, identifiant recalculé | `UNEXPECTED_SOURCE_REVISION` | idem |
| Arrivée tardive | insérée et comptée `late_arrivals` | idem |
| Reprise sur le même point de contrôle, rejeu intégral après compactage | 0 insertion, tout absorbé | idem |
| Reprise après écriture interrompue | idempotence `txnAppId/txnVersion` | `test_replay_v2_recovery` (5/5) |

Résultats : `test_replay_identity` 2/2 (nouveau code), échec démontré sur l'ancien ; compaction 3/3, multibatch 1/1,
recovery 5/5 (`EV/streaming/*.log`). La recherche partitionnée n'est pas modifiée (performance conservée).

## 8. Procédure de maintenance du compactage

Document : `docs/data/REPLAY_DELTA_MAINTENANCE.md`. Action opérationnelle `replay_maintenance maintain` :
verrou de maintenance exclusif résistant aux pannes (flock noyau ; second passage refusé), plan d'éligibilité
(≥ `--min-files` fichiers actifs par partition, mesurés dans l'instantané Delta), `OPTIMIZE` restreint par lots de dates
(un commit par lot), vérification de la version d'avant contre celle d'après (aucune ligne perdue ou modifiée, lignes
supplémentaires = ajouts concurrents uniquement, aucun doublon), `SetTransaction` monotone (aucun identifiant
d'application perdu ni reculé), rapport JSON atomique, code de sortie non nul en cas d'échec. Jamais de `VACUUM` ni de
`RESTORE`.

| Contrôle | Résultat | Preuve |
|---|---|---|
| Verrou : second passage refusé | PASS | `test_operational_maintain_lock_report_and_concurrent_consumer` |
| Maintenance pendant une consommation active | PASS (originaux exacts, ajouts comptés) | idem |
| Rapport atomique, reprise idempotente | PASS | idem |
| Copie complète `Cfull_ctl` : 4 234 → 770 fichiers, 8 commits, 150 s de compactage (402 s au total avec vérification) | PASS, 15 739 098 lignes identiques, somme d'empreintes `3872090757437518640663` inchangée | `EV/maintenance/maintain_Cfull_ctl.log`, `report_Cfull_ctl.json.txt` |
| Table acceptée `/work/replay/Cfull` | **non modifiée** ; adoption préparée (procédure §5 du document), décision du propriétaire | — |

Premier essai du test : la vérification `SetTransaction` exigeait l'égalité stricte et échouait légitimement quand le
consommateur avançait pendant la maintenance ; corrigé en « aucun recul, aucune perte » (le critère de sécurité
réel), le test ne fut pas affaibli (`EV/streaming/test_replay_compaction_maintain_attempt1_txn.log`).

## 9. Reprise de la base de données

Correctif `84e74cb` conservé. Nouvelle suite `scripts/ui/db_recovery.mjs` (navigateur authentifié → BFF → API →
PostgreSQL réel), exécutée sur l'image exacte : **14/14 PASS** (`EV/browser-final/db_recovery.log`,
`db_recovery/db_recovery_results.json`).

| Scénario | Mesure |
|---|---|
| Base saine, 24 requêtes concurrentes (> pool de 8) | 24 × 200 ; 6 sessions API côté serveur (≤ 8) |
| Pool périmé après redémarrage de PostgreSQL | 1er lot : 11 × 200 + 1 × 503, aucun 500 ; lot suivant 12 × 200 ; API non redémarrée |
| Panne, 16 requêtes concurrentes | 16 × 503 `decision_store_unreachable` |
| Requêtes pendant le redémarrage (lancées avant le `docker start`) | 503 puis 200, jamais 500 ; reprise complète ≈ 0,8 s après le démarrage |
| Fuite de connexions : 5 × 24 requêtes après reprise | sessions [6, 6, 6, 6, 6], stables, ≤ 8 |
| Page Décisions après les scénarios | rendue |

La suite `decision_workflow` (23/23) couvre en plus l'état d'erreur affiché pendant la panne et l'intégrité des
décisions validées après reprise. Un 503 seul n'est pas présenté comme preuve de reprise : la reprise est prouvée par
les réponses 200 consécutives sans redémarrage de l'API.

## 10. Identifiants de l'image finale

| Élément | Valeur |
|---|---|
| Image | `stokora-web:final-r2` `sha256:97c17038919e4708def5136509dd39787aa14413c02bef705a4f2cde9ea91294` |
| Commit source | `016f29af83a5dcbfda22a5ad4f7b797d9e6fefda` (le code web est identique dans les commits suivants, qui ne touchent pas `services/web`) |
| Construction | `git archive <commit> services/web` → `docker build` (aucun fichier de travail non commité) ; étiquettes OCI `org.stokora.source_commit`, `org.stokora.source_manifest_sha256` |
| Manifeste source | 63 fichiers, `sha256(manifest) = 971dac5f942d51aea939faad2d1d74f62904b67d8e0afcd1d90aebe0cbfdc0d9` (`EV/web/source_manifest_r2.sha256`) |
| Fichiers de verrouillage | `package-lock.json` `22498807…`, `package.json` `b7f044a9…` (`EV/web/lockfiles_r2.sha256`) |
| Image de base | `node:24-alpine3.24@sha256:0a86784c…` (épinglée par digest) |
| SBOM | CycloneDX, 39 composants ; versions npm cohérentes avec le verrou (next 16.5.1, react 19.3.1) ; `react-is` canari embarqué par Next (dépendance interne) |
| Exécution | utilisateur `1000:1000` (node), système de fichiers en lecture seule, `cap-drop ALL`, `no-new-privileges`, 512 Mo, 128 PID, port lié à 127.0.0.1 uniquement |
| Retour arrière | `stokora-web:final-r1` (`sha256:161b4602…`), puis `real-data-v1` |

`final-r1` n'a pas été écrasé ; les images d'essai `csp-probe*` sont des images de découverte, non candidates.

## 11. Résultats des analyses de sécurité

| Analyse | Résultat | Preuve |
|---|---|---|
| Trivy 0.77.0 image `final-r2` (vulnérabilités, base `a5a3526c…` du 2026-12-11 16:44 UTC, Java DB `e325e6c0…`) | **0 CRITICAL / 0 HIGH / 0 au total** | `EV/web/scan/web-final-r2.vuln.json` |
| Trivy verrou npm (dépendances de développement incluses, 159 paquets) | 0 | `EV/web/scan/web-r2-lockfile.vuln.json` |
| Trivy secrets dans l'image | 0 | `EV/web/scan/web-final-r2.secret.json` |
| Gitleaks 8.30.1 sur chaque commit du cycle | 0 fuite (`r1_csp`, `r2_filters`, `r3_streaming`, `r4_maintain`, `r5_dbrec`, `r6_docs`) | `EV/gitleaks/` |
| Gitleaks sur tout le correctif `origin/main..HEAD` (4,7 Mo) | 0 fuite | `EV/publication/gitleaks_publication_range.txt` |
| Autorisation backend, isolement tenant, CSRF, refus non authentifié | PASS (`functional_ui` 30/30, `decision_workflow` 23/23) | `EV/browser-final/` |
| Liste d'autorisation du proxy BFF | 19/19 | `EV/browser-final/bff_restrictions.log` |
| Intégrité des capacités de jeux de données, repli du catalogue | 36/36 | `EV/browser-final/capture_data_sources.log` |
| Liaison de rôle runtime et intégrité de la source montée (API/Spark) | images API et Spark inchangées ; clearance hôte vérifiée avant chaque exécution Spark (`EV/maintenance/host_clearance_*.txt`, régression) | PASS |

Aucune exception de vulnérabilité ni suppression n'a été ajoutée. Une analyse de dépendances propre ne prouve pas la
sécurité applicative : celle-ci repose sur les recettes ci-dessus.

## 12. Recette navigateur (image exacte `final-r2`, pile isolée)

Pile : PostgreSQL (clone `finalui-pgdata-r3` du volume applicatif, original non touché), API (image exacte, source
montée en lecture seule, commit `0c41c62`), web `final-r2` sur 127.0.0.1:3014 (`EV/browser-final/stack.txt`).

| Suite | Couverture | Résultat |
|---|---|---|
| `functional_ui` | connexion, rôles, optimisation, approbation, rejet, 409, isolement des listes, CSRF, panne API, session expirée, **déconnexion**, mouvement réduit, clavier | 30/30 |
| `decision_workflow` | réponse 200 réelle, hypothèses et avis « simulé », persistance après rechargement, double approbation, course, empreinte périmée, inter-tenant, non authentifié, panne et reprise | 23/23 |
| `db_recovery` | §9 | 14/14 |
| `real_data_page` main / corrupt / recovered | page FreshRetailNet-LT, analyses réelles, prévisions et métriques, états de rejeu, bureau/tablette/mobile, clavier ; **instantané corrompu → 503 sans chiffres ; restauration octet pour octet → chiffres revenus** | 32/32, 1/1, 1/1 |
| `capture_data_sources` | sélection jeu synthétique / réel, capacités Bronze/Silver/Gold confirmées par le serveur, **repli du catalogue** étiqueté « non confirmée par le serveur » | 36/36 |
| `a11y_v2` | 11 pages : langue, repères, titres, contraste, contrôles nommés, images | 0 défaut |
| `bff_restrictions` | liste d'autorisation du proxy | 19/19 |
| `csp_acceptance` | §4 | 30/30 |
| `decision_filters_layout` | §5 | 18/18 |
| `capture_v2` | captures 390 / 768 / 1440 des pages principales | voir `EV/browser-final/screens/` |

La distinction données réelles / prévisions dérivées / hypothèses simulées reste affichée (avis sur chaque décision ;
page FreshRetailNet-LT sans quantités, coûts ni commandes). Aucune donnée opérationnelle n'a été fabriquée.

**Dossier de revue visuelle** : `EV/browser-final/screens/` (pages principales × 3 largeurs) et
`EV/browser-final/filters/` (filtres × 7 largeurs). Limites de conception relevées, sans correction (hors périmètre
« défauts fonctionnels ») : sous 640 px, les filtres passent sur deux lignes (choix de lisibilité, à valider) ; la page
404 reprend les composants existants sans illustration. **La validation visuelle du propriétaire n'est pas déclarée.**

## 13. Résultats de régression

Exécution complète sur le commit propre `0c41c62` (`dirty=0`), images API et Spark exactes, un conteneur à la fois
(`EV/regression/summary.txt`, 2026-12-11 18:27 → 18:47 UTC). Rien n'a été sauté ni réutilisé : la suite entière est
moins coûteuse que la justification d'exclusions.

| Suite | Lien avec les modifications | Résultat |
|---|---|---|
| Hôte (contrats du dépôt, clearance runtime, audit d'historique Delta) | non touché | 28/28 |
| API (routes données réelles, contrats, magasin de décisions indisponible et pool périmé) | non touché (correctif `84e74cb` conservé) | 46/46 |
| Spark données | non touché | 45/45 |
| Spark sécurité / contrats | non touché | 57/57 |
| Batch FreshRetailNet-LT | non touché | 16/16 |
| Rejeu multibatch | `kafka_replay` modifié | 1/1 |
| Rejeu v2 reprise | `kafka_replay` modifié | 5/5 |
| Compactage (+ `maintain`) et identité | `replay_maintenance`, `kafka_replay` modifiés | 5/5 |
| Verrous d'évaluation finale (v1, v2) | intégrité de l'évaluation | 12/12 |
| Fuite de données, références, benchmark figé STEP 07 | non touché | PASS ; `run_id f37da8a1…`, somme de caractéristiques, empreinte des métriques **identiques** au cycle précédent |
| Lambda : Bronze DATA-01, marts BUSINESS-01, SCALE-01 | non touché | 3 × rc=0 |
| STEP 08 de bout en bout | non touché | 10/10 |
| STEP 09 matérialisation + STEP 09AB | non touché | rc=0, 9/9 |
| DECISION-01 solveur | non touché | 20/20 |
| CSP unitaire (`node --test`) | nouveau | 5/5 |
| Vérification de types TypeScript | web modifié | OK |
| Synchronisation du registre des sources | non touché | 4/4 |

Suites navigateur : §12 (toutes PASS sur l'image exacte). Aucune assertion retirée, aucun saut ajouté.

## 14. Intégrité de l'évaluation externe

| Contrôle | Résultat |
|---|---|
| Journal des tentatives v2 | 1 `started` + 1 `completed` (2026-12-11 15:51 UTC, paquet `f0a9ab89…`, résultat `26644902…`) ; aucune entrée ultérieure |
| Fichier de résultat | SHA-256 `26644902d9c608e374697b9e18a07e64bbc49d23999652d7205f0ece645e15af`, inchangé |
| Paquet `d460e869…` | statut `PENDING_OWNER_AUTHORIZATION`, jamais exécuté |
| Code d'évaluation, modèle, caractéristiques | non modifiés dans ce cycle (`git log` des chemins concernés : dernier commit `6fe9407`) |
| Réentraînement, réglage, nouvelle évaluation | aucun |

Rappel des résultats (inchangés) : forêt aléatoire v2 MAE 0,5646, RMSE 0,9034, WAPE 0,3093, MASE 0,9590 ; meilleure
que les trois références en MAE, WAPE et MASE, mais RMSE supérieure à la moyenne mobile 28 j (0,8899) et pas sur tous
les horizons. Aucun critère d'acceptation prédéfini : pas de verdict d'acceptation du modèle.

## 15. État Git final

Commits locaux de ce cycle (identité `Omar Soubaibi`, sans bandeau de co-auteur, Gitleaks avant chacun) :
`e56f092`, `25a9d56`, `78ca9e6`, `016f29a`, `0c41c62`, puis le commit `docs(release): complete final release evidence`
qui contient ce rapport (son identifiant n'est pas inscriptible dans son propre contenu : `git log -1`). Après ce
commit : `opus/ui-redesign` = 63 commits en avance sur `origin/main`, 0 en retard ; arbre propre hormis
`services/web/tsconfig.tsbuildinfo` (artefact de compilation non commité). Rien n'a été poussé ; le `main` local et les
worktrees sont intacts.

## 16. Ascendance distante actuelle

Vérifiée en lecture seule (`EV/publication/ancestry.txt`, `branch_protection.txt`) :

| Élément | Valeur |
|---|---|
| Dépôt | `https://github.com/soubaibiomar/Stokora.git` — **public** |
| `refs/heads/main` distant (`git ls-remote`) | `7fd0c1194ecf45ef7b26ee5215b09948fe16b630` (= `origin/main` local) |
| Branches distantes | `main` uniquement |
| `origin/main` ancêtre de HEAD | oui (avance rapide possible) |
| Protection de `main` | désactivée (`protected: false`, aucune vérification requise — API GitHub publique) |
| `main` local | `a304005`, sans ancêtre commun avec la branche (historique distinct) : ne pas fusionner |
| Worktrees | `STOKORA` (main), `STOKORA-sec01-cycle01` (cette branche), 3 worktrees « prunable » laissés tels quels |
| Auteur des commits à publier | `Omar Soubaibi` uniquement |
| Contenu | aucun fichier > 1 Mo, aucun jeu de données brut, aucune cible protégée, aucun fichier d'environnement ; les CSV/TSV sont des rapports de sécurité et une liste d'artefacts (`EV/publication/content_check.txt`) |
| Bandeaux de co-auteur IA | 2 commits antérieurs à ce cycle (`1e41114`, `b3b11b5`, 2026-12-10) contiennent `Co-Authored-By: Claude Sonnet 5.5`. Les retirer exigerait une réécriture de l'historique : **non fait**, décision du propriétaire |

## 17. Procédure de publication proposée (non exécutée)

```powershell
git -C ${USERPROFILE}\Documents\STOKORA-sec01-cycle01 fetch origin
git -C ${USERPROFILE}\Documents\STOKORA-sec01-cycle01 merge-base --is-ancestor origin/main opus/ui-redesign
git -C ${USERPROFILE}\Documents\STOKORA-sec01-cycle01 push origin opus/ui-redesign:refs/heads/main
```

Le `fetch` revérifie que `main` distant n'a pas bougé ; si `merge-base --is-ancestor` échoue, s'arrêter (plus
d'avance rapide). Le `push` sans `--force` est refusé par le serveur si ce n'est pas une avance rapide. Résultat
attendu : `refs/heads/main` passe de `7fd0c11` au dernier commit de `opus/ui-redesign`, arbre identique à ce commit.
Le dépôt étant public, tout le contenu des commits devient visible. Aucune règle de revue n'impose de demande de
fusion ; une demande de fusion reste possible si le propriétaire la préfère (`git push origin opus/ui-redesign` puis
ouverture de la PR). Retour arrière : `git push origin 7fd0c1194ecf45ef7b26ee5215b09948fe16b630:refs/heads/main
--force-with-lease=main:<nouveau>` (réécriture du distant, accord explicite requis). Ne pas fusionner ni réinitialiser
le `main` local, ne supprimer aucun worktree. **Non exécuté.**

## 18. Déploiement et retour arrière

`infra/compose/stokora.yml` : service `web` → `stokora-web:final-r2` (secrets injectés au lancement par
`scripts/stokora.ps1`, jamais versionnés ; port 127.0.0.1:3012). Retour arrière web : `stokora-web:final-r1`
(sans CSP ni correctif de filtres), puis `real-data-v1`. Retour arrière du code : `git revert` des commits du §2
(indépendants). Compactage : aucune table de référence modifiée ; sur une table compactée, `RESTORE` vers la version
d'avant reste possible (aucun `VACUUM`). Le déploiement réel n'a pas été effectué dans ce cycle.

## 19. Décisions restantes du propriétaire

1. **Validation visuelle** de l'interface V2/V3, y compris les filtres sur deux lignes sous 640 px (§5, §12).
2. **Publication** sur `main` (dépôt public) selon §17, ou par demande de fusion.
3. **Bandeaux de co-auteur** de `1e41114` et `b3b11b5` : les conserver ou autoriser une réécriture avant publication.
4. **Adoption du compactage** sur la table de rejeu acceptée (procédure prête, non exécutée).
5. **`VACUUM`** : non exécuté ; exige une autorisation séparée et une rétention vérifiée.
6. **Déploiement TLS** : HSTS et `upgrade-insecure-requests` à ajouter au proxy TLS du déploiement.
7. Critère d'acceptation du modèle : aucun n'était prédéfini ; à fixer pour une future évaluation sur de nouvelles
   données (pas sur le split protégé déjà utilisé).

## 20. Verdict technique

| Domaine | Statut | Preuve |
|---|---|---|
| CSP appliquée et vérifiée dans le navigateur | PASS | §3, §4 |
| Filtre « Rejetées » | PASS (fonctionnel) ; validation visuelle : propriétaire | §5 |
| Métrique d'ordre de partition | PASS (informative, décomposée, documentée) | §6 |
| Garanties de doublon et de collision | PASS (défaut réel corrigé et prouvé) | §7 |
| Procédure de maintenance Delta | PASS (copie complète) ; adoption sur la table acceptée : PLANNED | §8 |
| Reprise de la base | PASS | §9 |
| Image finale et sécurité | PASS (0 CRITICAL / 0 HIGH) | §10, §11 |
| Recette navigateur complète | PASS | §12 |
| Régression | PASS | §13 |
| Intégrité de l'évaluation externe | PASS | §14 |
| Publication GitHub | PLANNED (préparée, non exécutée) | §16, §17 |
| Déploiement réel | NOT TESTED | §18 |
| Validation visuelle du propriétaire | NOT TESTED (non déclarée) | §12 |

**Verdict de qualification technique : PASS.** Les faiblesses techniques connues au départ (CSP absente, filtre tronqué,
métrique d'ordre ambiguë) sont résolues ; un défaut d'identité des événements, trouvé pendant ce cycle, est corrigé.
STOKORA est un prototype académique vérifié sur données réelles et décisions simulées, pas une plateforme certifiée pour
la production. La publication et le déploiement attendent les décisions du §19.

## Addendum — préparation de publication (2026-12-11)

- **Défaut de déploiement corrigé** (`0ec7291`, `fix(deploy)`) : `infra/compose/stokora.yml` déployait encore
  `stokora-api:ui-redesign-s1` (24 HIGH) avec le code intégré à l'image, sans les routes FreshRetailNet-LT ni le
  correctif de pool `84e74cb`, et un réseau unique avec sortie. Il déploie maintenant `stokora-api:rd2-sec01-d2`
  (0 C / 0 H) avec ce checkout monté en lecture seule et les instantanés publiés, comme qualifié ; `stokora-net` est
  interne et seul le web rejoint `stokora-edge`. Validation depuis ce fichier Compose sur un volume cloné :
  fonctionnel 30/30, décisions 23/23, reprise 14/14, données réelles 32/32, sources 36/36, CSP 30/30, BFF 19/19
  (`docs/evidence/release-publication/compose-preview/`). Premier essai sur le réseau unique : 22/23 (état d'erreur
  affiché trop tard, résolution DNS de ~3,9 s mesurée), conservé dans `attempt1_single_bridge/`.
- Notes de version proposées : `docs/release/RELEASE_NOTES_v1.0.0.md` ; runbook : `docs/DEPLOYMENT_RUNBOOK.md`.
- Aucune image reconstruite ; aucune fonctionnalité ajoutée ; évaluation externe et table de rejeu acceptée intactes.
