# STOKORA — Recette de la refonte UI (`ui-redesign`)

| Élément | Valeur |
|---|---|
| Branche / worktree | `opus/ui-redesign` / `${USERPROFILE}\Documents\STOKORA-sec01-cycle01` |
| Commit de base | `453ce41f6751ee5f7cabadb0f1fc162306e355b2`. Ce rapport est livré dans le commit local de la refonte, autorisé explicitement par le propriétaire le 2026-12-09 ; aucun push. |
| Recette fonctionnelle | **PASS** : navigateur 30/30, API live 90/90, hachages protégés 74/74 |
| Recette visuelle | **EN ATTENTE** de la revue du propriétaire sur l'application réelle. Aucun changement de design ne sera fait avant cette revue. |
| Preuves | `${USERPROFILE}\Documents\STOKORA\docs\evidence\ui-redesign\{before,after,functional,regression,security}` |
| Verdict de recette technique | **CONDITIONAL PASS** : tous les tests automatisés exécutés sont PASS. Conditions : revue visuelle du propriétaire non effectuée et limites du §30. |
| Statuts de sécurité inchangés | SEC-01 : **PARTIAL** · Supply-chain assurance : **FAIL** · Production release : **BLOCKED** · Profils Airflow, Superset, Prometheus et Grafana : bloqués, **non lancés** |
| Validation visuelle propriétaire | **NON OBTENUE**. Aucune conformité visuelle n'est revendiquée sur la seule base des tests automatisés. |

---

## 1. Références de design réellement consultées
Inventa (dribbble 27876812) ; Orbix (dribbble 27114868, 27075362) ; mobile (dribbble 27711713) ; minimaliste (dribbble 27695175, 27790082). Maglo (uihut, dev.to) et l'ERP Behance n'ont été consultés que par leur couverture. Les recherches Dribbble (ERP, split-screen login) étaient des listes de résultats. Détail : `docs/frontend/REDESIGN_REFERENCE_MAPPING.md`.

## 2. Références inaccessibles
Figma Maglo ; dribbble 27287547 ; awwwards.com et /websites ; gsap.com/docs/v3 ; gsap.com/resources/React ; gsap.com/showcase (rendu noir, inexploitable). Les originaux approuvés (Master Minds ERP, mobile lavande) ne sont **pas** présents localement.

## 3. Direction et justification
Produit premium sobre : hiérarchie numérique forte, proportions variées, sémantique de couleur stricte (rouge = rupture, ambre = surstock), provenance en divulgation progressive, honnêteté sur les données simulées et les limites des modèles. Voir `REDESIGN_DESIGN_SYSTEM.md` §1.

## 4. Logo et tokens
Logo approuvé inchangé (`public/brand/stokora-logo-transparent-fidele.png`), posé sur plaque blanche. Tokens `--stk-*` : midnight `#0b153b`, indigo `#4b3bd0`, violet `#6b39d3`, bleu `#267cf6`, ciel `#24c5f6`, sain `#16866d`, surstock `#c58a26`, rupture `#cb4457`. Tableau complet : `REDESIGN_DESIGN_SYSTEM.md` §3.

## 5. Typographie
Manrope variable, auto-hébergée au build (`next/font`), chiffres tabulaires (`.num`), formatage fr-FR (`lib/format.ts`).

## 6. Architecture des composants
`AppShell`, `WorkspaceContext`, `ui/primitives`, `ui/overlays` (`useModal`), `ui/charts` (`ChartFrame` avec tableau accessible), `ui/DataContext`, `lib/hooks` (`useApi`), `lib/labels`, `lib/motion`. Composants supprimés : `KpiCard`, `MotionSection`, `StatusStates`.

## 7. Pages refaites
`/connexion`, `/` (vue d'ensemble), `/stocks`, `/ruptures-surstocks` (vues Ruptures et Surstocks), `/ventes`, `/saisonnalite-evenements`, `/previsions` (P01), `/previsions-saisonnieres` (P02), `/reapprovisionnement` (D01, 5 étapes), `/decisions` (validations et audit), `/parametres` (6 sections), plus la coquille, la navigation mobile et le menu profil.

## 8. Défauts fonctionnels de présentation corrigés
1. **Rangs :** l'ancienne liste mélangeait des rangs calculés **par site** dans une seule liste (deux « n°1 »). Les classements sont désormais affichés par site, avec la colonne « Rang site » et une notice de lecture.
2. **Ventes :** les indicateurs étaient calculés sur la page affichée. Ils viennent maintenant d'un agrégat serveur sur la population complète (`/sales/summary`, 480 lignes, 527 445 unités, conforme à l'oracle).
3. **Tendance stocks :** les taux sont calculés en ratio des sommes sur la population filtrée (`/inventory/trend`), plus en moyenne de taux par page.
4. **P02 :**
   - L'affirmation « 100 séries » était fausse. L'écran indique maintenant « 160 séries évaluées sur 160 publiées » (`total_count`).
   - Les métriques du RF classifier (non retenu) ne sont plus attribuées au classifieur logistique retenu.
   - Le score brut est libellé « non calibré, pas une probabilité ».
   - Une matrice d'accord et un filtre « Désaccords » ont été ajoutés.
5. **A02 :** les codes bruts sont remplacés par des libellés lisibles, tous les sites sont affichés, avec les mentions « Association observée » et « Calendrier simulé ». L'extrait du tableau de bord ne vient plus seulement du site 1 : il porte sur toute la population (6 écarts les plus élevés, tous sites).
6. **Connexion :** le placeholder trompeur de l'identifiant est supprimé et aucun identifiant de compte n'est affiché. Les champs sont en pleine largeur (classes de composants dans `@layer components`).
7. **Périmètre « tous sites » :** une session dont la liste de sites est vide (règle serveur : tous les sites de l'espace) affichait « 0 sites autorisés » et des filtres vides. Elle affiche maintenant « Tous les sites de l'espace », et les options viennent des métadonnées du tenant (`authorizedSites`).
8. **Couleurs de statut :** « En attente » est en indigo et « Rejetée » en neutre ; le rouge et l'ambre restent réservés aux risques de stock.
9. **D01 :** les valeurs par défaut sont libellées « Hypothèse ». Un scénario inchangé ne peut pas être optimisé deux fois (vérifié : +3 décisions pour 3 optimisations, malgré un retour arrière).
10. **Barre latérale :** son fond couvre désormais toute la hauteur de page.

## 9. Changements backend
Ces changements sont étroits, en lecture seule et revus. Ils sont livrés par une surcouche de l'image qualifiée : `infra/docker/api-ui-redesign.Dockerfile` (`FROM stokora-api:step11-s1`, 2 modules Python remplacés).
- `services/api/serving.py` (+133 lignes) : `query_sales_summary`, `query_inventory_trend` et une liste blanche de tri pour l'inventaire.
- `services/api/app.py` (+44 lignes) : `GET /api/v1/sales/summary`, `GET /api/v1/inventory/trend` et `sort_by` / `sort_dir` sur les métriques d'inventaire. Mêmes contrôles d'authentification, de tenant, de site et de jeu de données que les routes existantes.
- BFF : ces deux routes GET ont été ajoutées à la liste d'autorisation du proxy.

Aucun modèle n'a été réentraîné. Aucune formule métier qualifiée n'a été modifiée. Aucune donnée simulée ne remplace un appel API.

## 10. Implémentation GSAP
GSAP 3.15.1 et `@gsap/react`, avec des jetons centralisés dans `lib/motion.ts` ; transform et opacity uniquement ; aucun comptage numérique. Catalogue : `docs/frontend/GSAP_MOTION_SYSTEM.md`.

## 11. Vérification du mouvement
Avec mouvement réduit émulé, 0 élément reste masqué ou transformé : **PASS**. Les captures AFTER montrent tout le contenu une fois stabilisé. La qualité perçue du mouvement reste **à juger par le propriétaire**.

## 12. Vérification responsive
Débordement horizontal de 0 px sur `/`, `/previsions` et `/decisions`, à 360, 390, 768, 1024 et 1920 px : **PASS** (`after/metrics.json`). Captures 360 à 1920 présentes. Navigation mobile en tiroir.

## 13. Accessibilité
Résultats automatisés **PASS** (`functional/functional_results.json`) :
- Le premier Tab atteint le lien d'évitement.
- Le dialogue reçoit le focus à l'ouverture ; Échap le ferme et rend le focus au déclencheur.
- Un motif vide est bloqué, avec un message accessible.
- Les erreurs de connexion ont un `role=alert` et `aria-invalid`.
- Le bouton d'affichage du mot de passe porte `aria-pressed`.

Contrastes visés : texte `ink-3` à 5,8:1 et `blue-ink` à 5,3:1. Chaque graphique a une alternative sous forme de tableau (`ChartFrame`). **Non exécutés :** audit axe-core complet et test avec lecteur d'écran réel. La conformité WCAG 2.2 AA n'est donc **pas certifiée**.

## 14. Recette A01 (navigateur)
`/stocks` : 1 440 lignes, 58 pages, tri serveur, filtres, densité et panneau de détail. Vue d'ensemble : disponibilité 98,1 %, rupture 1,89 %, surstock 1,14 %. `/ruptures-surstocks` : classements par site, 20 produits chacun. Contrôlé sur les captures AFTER et par la suite API live (90/90).

## 15. Recette A02 (navigateur)
64 combinaisons site × catégorie × type de jour, graphique groupé par site, leaders par saison, mentions « Association observée » et « Calendrier simulé ». Capture : `after/06_…`.

## 16. Recette P01 (navigateur)
Courbe journalière linéaire avec points, sans lissage ni intervalle ; synthèse produit et site. Les métriques affichées sont identiques aux valeurs qualifiées : MAE 3,0578, WAPE 23,17 % (« ce n'est pas un taux de précision »), RMSE 4,3756, MASE 0,6306, gain de MAE 16,47 % contre 3,6606. L'avertissement de censure des ruptures est conservé (MAE 10,5988 contre 2,9181, WAPE 119,73 %).

## 17. Recette P02 (navigateur)
Matrice d'accord : 34 / 11 / 1 / 114 = 160. Graphique des 20 séries avec seuil expérimental à +20 % (tous les libellés sont affichés). Cartes de modèles séparées :
- `p02_rf_regressor` : MAE 1,3356.
- `p02_logistic_classifier` : F1 0,8312 et PR-AUC 0,8725.
- RF classifier : « évalué, non retenu ».

## 18. Recette D01 (navigateur)
Trois optimisations réelles via l'interface en 5 étapes, chacune créant une décision `pending_human_approval`. La garde anti-doublon est vérifiée (5 → 8 décisions pour 3 optimisations). Captures : `functional/d01_step2_products.png` et `d01_step4_recommendations.png`.

## 19. Approbation et rejet
- **Approbation par `approver_a` :** message de succès et transition dans le journal d'audit. **PASS**.
- **Rejet :** confirmé côté serveur. **PASS**.
- **Conflit 409 :** une approbation concurrente est passée, puis le rejet devenu obsolète a été soumis. L'interface affiche « La décision a changé entre-temps », recharge l'état « Approuvée », et la requête n'est **pas rejouée** (1 seul POST). **PASS**.
- **Analyste :** il voit « Consultation seule », et une approbation forcée renvoie **403**. **PASS**.
- **Démonstrations conservées :** `dec-e924bd7fc5c44e9d` est toujours rejetée et `dec-7cea72d661ec4147` toujours approuvée. **PASS**.

## 20. Captures avant / après
`before/` (33 fichiers) et `after/` (32 PNG et JSON) partagent les mêmes noms. Captures fonctionnelles supplémentaires dans `functional/` : dialogue d'approbation, approuvée, conflit 409, panne API, SIM_B.

## 21. Performance
Voir `reports/performance/UI_REDESIGN_BASELINE.md`. JS ≈ 1 285 → 1 220 Ko. Requêtes API +1 à +4 par page (agrégats sur la population complète). Navigation locale +30 à +60 ms. LCP ≤ 228 ms. CLS < 0,1 partout, à surveiller : 0,090 sur `/ruptures-surstocks`.

## 22. Sécurité et autorisations
Résultats **PASS** (`functional/functional_results.json`) :
- Surcharge `tenant_id` dans le BFF : 403.
- POST sans jeton CSRF : 403.
- Approbation par l'analyste : 403.
- SIM_B ne voit aucune décision SIM_A, et la lecture directe d'une décision SIM_A depuis SIM_B renvoie 403.
- Session expirée : redirection vers `?reason=expired`.
- Après déconnexion, `/api/auth/session` renvoie 401.

Images (Trivy 0.77.0, CRITICAL et HIGH) :
- `stokora-web:ui-redesign-s1` (`6f4c12be481d`) : **0 CRITICAL, 0 HIGH** sur 20 cibles, sans secret détecté.
- `stokora-api:ui-redesign-s1` (`sha256:e8c75632843a…`, image du conteneur en service) : **0 CRITICAL, 24 HIGH**, soit 16 identifiants CVE. Ils touchent les jars Spark JVM hérités : `jackson-core` 2.12.7 et 2.18.1, `jackson-databind` 2.12.7.1 et 2.18.1, `guava` 33.4.0 et 33.4.8, `jetty-http` 9.4.57 et 11.0.24, `jetty-security` 11.0.24, `jline-builtins` et `jline-remote-telnet` 3.9.0.
- **Rapprochement** (`security/api_cve_reconciliation.txt`) :
  - L'ensemble CVE + paquet + version est **identique** à la référence archivée STEP-11 (`step-11/trivy/stokora-api-step11-s1.json`) et à un nouveau scan de `step11-s1` avec la même base Trivy : **0 ajout, 0 retrait**.
  - Les couches de `step11-s1` forment un préfixe exact de l'image déployée, plus 2 couches (les deux modules Python). La surcouche n'ajoute aucune dépendance.
  - IDs : CVE-2025-52999, CVE-2026-10050, -102554, -2332, -54512, -54513, -56740, -56741, -68494, -68497, -77422, -77423, -89407, -89425, -91776, -91777.
  - Correction : une version antérieure de ce rapport attribuait à tort les 24 HIGH au seul `jackson-core`.

## 23. Régressions
- Suite API live (`tests/integration/api/test_ui_redesign_aggregates_live.py`, exécutée dans `stokora-api`) : **90/90 PASS** (`regression/api_aggregates_live_final.txt`).
- Suite navigateur : **30/30 PASS**.
- `npm run build` et `tsc --noEmit` : PASS.
- `stokora.ps1 -Action validate` et `start` : PASS.

## 24. Hachages historiques protégés
**74/74 OK**, 0 NOT_OK : 32 Bronze et 42 Stream, vérifiés en lecture seule (`regression/protected-hashes-after.txt`).

## 25. Gitleaks
v8.30.1 : historique git (`--all`, 28 commits) sans fuite ; `services/web/src`, `public`, `scripts/ui`, `tests/integration/api`, `infra/compose` et les preuves sans fuite. Il y a 22 détections, **toutes** dans `services/web/.next/` : ce sont les clés de prévisualisation et d'actions serveur générées à chaque build Next.js. Ce dossier est ignoré par git et par Docker. Voir `security/gitleaks_summary.txt`.

## 26. Inventaire Docker final
Un seul projet Compose `stokora` :

| Conteneur | Image | État |
|---|---|---|
| `stokora-web` | `stokora-web:ui-redesign-s1` | healthy, `127.0.0.1:3012→3000` |
| `stokora-api` | `stokora-api:ui-redesign-s1` | healthy, interne (8000) |
| `stokora-postgres` | `stokora-postgres:sec01-cycle05-f1` | healthy, volume `stokora_app_pgdata` conservé (non recréé) |

Aucun profil Spark, CDC ou bloqué n'a été lancé. Le projet MAINTiDOC n'a pas été touché. Aucun `prune` global n'a été exécuté. Les images de retour arrière sont conservées : `stokora-web:step10-s1`, `stokora-web:ui01-s1`, `stokora-api:step11-s1`, `step09-s1` et `api01-s1`.

## 27. Image frontend en service
`stokora-web:ui-redesign-s1`, `sha256:6f4c12be481d9ecc15242a37b5726cc17b53d322c4668e9d645532c8b5abaf1a`, créée le 2026-12-09 à 11:05:04 UTC. Retour arrière : `stokora-web:step10-s1` (`8332ebbb611e`).

## 28. Commit local final
Ce rapport est contenu dans le commit local `feat(web): redesign STOKORA user experience and correct analytical presentation`, parent `453ce41f6751ee5f7cabadb0f1fc162306e355b2`. Un commit ne peut pas contenir son propre SHA : il est donné par `git log -1` sur la branche `opus/ui-redesign`. Identité : celle du propriétaire, sans attribution IA. **Aucun push.** Exclus du commit : `services/web/tsconfig.tsbuildinfo` (fichier de build), `.next/`, `node_modules/` et les fichiers d'environnement.

## 29. URL
http://127.0.0.1:3012 (locale uniquement).

## 30. Limites restantes
- **Revue visuelle :** la revue du propriétaire n'a pas eu lieu, et la qualité perçue du mouvement n'est pas évaluée.
- **Accessibilité :** ni audit axe-core ni test avec un lecteur d'écran réel ; WCAG 2.2 AA non certifié.
- **Références :** plusieurs étaient inaccessibles (§2), et les originaux approuvés sont absents.
- **Mise en page A02 :** les filtres de l'en-tête s'empilent verticalement à 1440 px (cosmétique).
- **CLS :** 0,090 sur `/ruptures-surstocks` ; il faudrait réserver la hauteur des panneaux pendant le chargement.
- **Données de test :** registre complet dans `functional/decision_register.txt`. Total SIM_A : 8 décisions. Rien n'a été supprimé et l'historique d'audit est conservé.

  | Classe | Décisions | Repère |
  |---|---|---|
  | **Démonstration d'origine (2)** | `dec-7cea72d661ec4147` approuvée, `dec-e924bd7fc5c44e9d` rejetée | clés `demo-approved-budget` / `demo-rejected-budget`, créées par `approver_a` le 2026-12-09 à 09:47 UTC ; inchangées |
  | **Tests de la refonte (6)** | exécution `mxg0yf9f` : `dec-4d4d97a7bfa643c4` approuvée, `dec-e50e469c5b40419f` rejetée, `dec-ae49c58e7eca45b5` approuvée (test 409) ; exécution `mxg10hz5` : `dec-b2c8df685ff94413` approuvée, `dec-41cbd6b00f7f458f` rejetée, `dec-02ae7a1757c449e8` approuvée (test 409) | clés contenant `ui-redesign-`, créées par `analyst_a` le 2026-12-09 entre 11:08 et 11:10 UTC |

  Le préfixe `budget-hebdo-s52` des clés de test est la valeur D01 par défaut : le script a ajouté son marqueur au lieu de la remplacer. C'est un artefact du test, sans impact fonctionnel.
- **Fichier de build :** `services/web/tsconfig.tsbuildinfo` a été modifié par le build. Il est exclu du commit et reste modifié dans le worktree : il est suivi par git depuis un commit antérieur, et je ne l'ai pas écrasé.
- **Performance :** mesures locales en une passe, sans valeur de benchmark.
- **Statuts globaux :** SEC-01 PARTIAL, supply chain FAIL, production BLOCKED (inchangés). L'image API garde 24 HIGH hérités (16 CVE des jars Spark JVM), dont l'ensemble est identique à `step11-s1`.
