# STOKORA — Refonte visuelle V2 : rapport d'acceptation technique

| Élément | Valeur |
|---|---|
| Périmètre | Frontend `services/web` uniquement (Next.js 16, React 19, Tailwind v4, GSAP 3.15) |
| Branche / commit de base | `opus/ui-redesign` / `7d02fb5` (point de retour arrière) |
| Image livrée | `stokora-web:ui-redesign-v3`, `sha256:a7c8ddeec3a6929081af177129184b4f8af215a7b78990ba27f43a83f404263b` (affinage final, §15) |
| Retour arrière | `stokora-web:ui-redesign-v2` (`b4716b638738`), puis `stokora-web:ui-redesign-s1` (`6f4c12be481d`), toutes deux conservées |
| Application | http://127.0.0.1:3012, projet Compose unique `stokora` |
| Preuves | `${USERPROFILE}\Documents\STOKORA\docs\evidence\ui-redesign-v2\` |
| Verdict technique | **CONDITIONAL PASS** : voir §15.10 (1 contrôle navigateur FAIL expliqué, acceptation visuelle en attente) |
| Acceptation visuelle propriétaire | **EN ATTENTE** : à prononcer par le propriétaire après inspection |
| Commit / push | **Aucun** : aucun commit n'est créé avant la revue du propriétaire |

## 1. Contexte et audit préliminaire
La V1 de la refonte (`ui-redesign-s1`) était fonctionnelle mais visuellement éloignée des références approuvées :
- Aivora pour la connexion ;
- Inventa pour l'analytique ;
- Orbix pour les tableaux opérationnels ;
- l'inventaire mobile pour le mobile.

Captures « avant » : `before/` (30 captures + `metrics.json`).

Les références dont nous disposions sont les quatre captures de l'addendum (`reference/`). Les images « tableau de bord maître » et « révélation du logo » citées dans la demande **n'ont pas été reçues**. Leur comparaison directe est donc `NOT RUN`, et l'implémentation suit le texte de la demande.

## 2. Ce qui a changé (résumé visuel)
- **Identité** :
  - fond lavande `#f8f7fc`, surfaces blanches, texte « midnight » `#10152f` ;
  - accent violet contrôlé ;
  - police Plus Jakarta Sans ;
  - cartes arrondies à ombres légères.
- **Logo** :
  - PNG transparent à canal alpha réel, en variantes claire et sombre ;
  - composant `AnimatedStokoraLogo` en couches : boîte, 3 barres, nom, signature.
- **Connexion** :
  - écran scindé : formulaire blanc à gauche ;
  - à droite, panneau midnight/violet avec une scène isométrique originale (pas d'imagerie crypto) ;
  - titre « Anticipez la demande. Maîtrisez vos stocks. » ;
  - pas de connexion sociale, d'inscription ni de réinitialisation.
- **Navigation** :
  - barre latérale claire de 288 px : 10 entrées en 4 groupes, indicateur animé, repliable ;
  - tiroir mobile et barre inférieure mobile à 5 entrées ;
  - en-tête avec recherche, espace, fraîcheur, indicateur « Données synthétiques » et menu profil.
- **Pages** :
  - les 11 écrans sont restylés ;
  - tableaux compacts : en-têtes sur plusieurs lignes, marges latérales 20 px ;
  - filtres de Saisonnalité alignés à droite du titre à 1440 px ;
  - parcours de réapprovisionnement en 5 étapes et validation/audit conservés.

## 3. Flux (inchangé côté données)
```
Navigateur ──► BFF Next.js (/api/*, cookie de session, CSRF, tenant imposé) ──► stokora-api (agrégats côté serveur)
                                                                              └──► PostgreSQL (lecture seule pour l'UI)
```
Aucun appel direct du navigateur à l'API. Aucune donnée codée en dur. Les montants restent des décimales exactes fournies par le serveur.

## 4. Fichiers modifiés et raisons
| Fichier | Raison |
|---|---|
| `src/app/globals.css` | Jetons V2, tableaux compacts, fond décoratif, bloc reduced-motion |
| `src/app/layout.tsx` | Police, `themeColor`, icône du symbole |
| `src/components/AppShell.tsx` | Barre latérale, en-tête, tiroir et barre mobiles, menu profil ; réserve d'espace avant chargement de la session (CLS) |
| `src/components/brand/StokoraLogo.tsx` (nouveau) | Logo statique et animé (GSAP, sans boucle, reduced-motion = état final) |
| `src/components/brand/InventoryScene.tsx` (nouveau) | Scène isométrique SVG de la connexion |
| `src/components/ui/{primitives,charts,DataContext}.tsx` | Primitives restylées, palette des graphiques, bandeau de provenance (gabarit pendant le chargement) |
| `src/app/*/page.tsx` (11 écrans) | Restylage ; tableau de bord recomposé ; corrections de débordement et de contraste |
| `src/lib/format.ts` | `nf()` : séparateur de milliers en espace insécable compatible avec la police |
| `public/brand/*` (nouveau) | Logos transparents, couches du logo animé, `logo-layout.json` |
| `infra/compose/stokora.yml` | Tag web `ui-redesign-v2` ; rollback documenté |
| `scripts/ui/{capture_v2,motion_v2,a11y_v2}.mjs`, `scripts/ui/{motion_assemble,comparison_sheets}.py` (nouveaux) | Outillage de preuves reproductible, local uniquement |

`scripts/stokora.ps1` est revenu à l'identique : seul son BOM UTF-8 avait été perdu, il a été restauré et `git diff` est vide.

## 5. Concepts et choix techniques
- **Jetons CSS** (`--stk-*`) exposés à Tailwind via `@theme inline`. Les pages héritent du style sans valeurs en dur.
- **GSAP** :
  - `useGSAP` à portée (`scope`) et nettoyage automatique ;
  - `clearProps` après chaque animation ;
  - `prefersReducedMotion()` court-circuite toute animation ;
  - durées centralisées (`DUR`, `EASE`, `STAGGER` dans `lib/motion.ts`).
- **Logo animé** :
  - couches positionnées en % du canevas, ce qui donne un rendu net à toute largeur ;
  - chronologie : boîte 0–0,4 s, barres 0,25–0,85 s, masque du nom 0,65–1,2 s, signature 1,1–1,5 s.
- **Stabilité de mise en page** : les composants dépendant de la session ou d'un chargement réservent leur taille finale.

## 6. Commandes exécutées (extraits)
```
npx tsc --noEmit                                         # PASS (services/web)
docker build -t stokora-web:ui-redesign-v2 services/web  # PASS (inclut next build)
docker rm -f stokora-web ; scripts/stokora.ps1 -Action start   # web recréé seul, api/postgres intacts
node scripts/ui/functional_ui.mjs <ev>/functional        # 30/30
docker exec -i stokora-api python - < tests/integration/api/test_ui_redesign_aggregates_live.py   # 90/90
docker run --network none … sha256sum -c protected-bronze.sha256 / original-stream-before.sha256  # 74/74
node scripts/ui/a11y_v2.mjs <ev>/functional             # 0 échec de contraste, 0 contrôle sans nom
node scripts/ui/capture_ui.mjs <ev>/performance after    # métriques avant/après, même protocole
node scripts/ui/motion_v2.mjs <scratch>/motion ; python motion_assemble.py   # 10 séquences
docker run aquasec/trivy:0.77.0 image --severity CRITICAL,HIGH --scanners vuln,secret stokora-web:ui-redesign-v2
docker run --network none zricethezav/gitleaks:v8.30.1 dir …
```

## 7. Tableau des tests (image finale `b4716b638738`)
| Test | Statut | Preuve |
|---|---|---|
| Type-check TypeScript | PASS | `tsc --noEmit` sans sortie |
| Build de production (Docker, `next build`) | PASS | build exit 0 |
| Suite navigateur (rôles, D01, 409, CSRF, tenant SIM_B, session expirée, clavier, reduced-motion) | **PASS 30/30** | `functional/functional_run.log`, `functional_results.json` |
| Suite API live (agrégats vs oracle, 2 tenants, sites, 401/403/422) | **PASS 90/90** | `functional/api_aggregates_live.txt` |
| Hachages protégés (32 Bronze + 42 CDC) | **PASS 74/74**, ×2 | `functional/protected-hashes.txt`, `protected-hashes-final.txt` |
| Matrice sécurité et fixtures (`git diff --exit-code`) | PASS | idem |
| Audit accessibilité scripté (11 routes) | PASS | `functional/a11y_audit.json` |
| Débordement horizontal 360/390/768/1024/1440/1920 | PASS (0 px) | `performance/metrics.json` (`viewports`), journaux de capture |
| Erreurs console | PASS | seule erreur : le 401 attendu de la sonde de session sur `/connexion`, identique à la V1 |
| Trivy image web (CRITICAL/HIGH, secrets) | **PASS : 0 / 0 / 0** | `security/trivy_stokora-web_ui-redesign-v2_final-b4716b638738.txt` |
| Gitleaks (sources web, public, scripts/ui, compose, preuves) | PASS, aucune fuite | `security/gitleaks_summary.txt` |
| Gitleaks historique git | NOT RUN | le worktree n'expose pas son `.git` au conteneur (0 commit lu) ; aucun nouveau commit créé |
| Séquences de mouvement | PASS (images) | `motion/` : 10 GIF et 10 planches, `motion_summary.json` |
| Vidéo encodée des mouvements | NOT RUN | ffmpeg absent ; séquences horodatées et GIF temps réel à la place |
| Comparaison avec le tableau de bord maître et la révélation du logo de référence | NOT RUN | références non reçues |
| Acceptation visuelle propriétaire | NOT RUN | à faire par le propriétaire |

## 8. Métriques (Chromium headless, 1440×900, session approbateur, même protocole avant/après)
| Route | LCP avant/après (ms) | CLS avant/après | Requêtes avant/après | JS avant/après (KiB) | Tâches longues avant/après (ms) |
|---|---|---|---|---|---|
| `/` | 304 / 68 | 0.006 / 0.007 | 55 / 61 | 1220 / 1233 | 120 / 75 |
| `/stocks` | 204 / 68 | 0.027 / 0.007 | 52 / 55 | 1220 / 1233 | 0 / 0 |
| `/ruptures-surstocks` | 156 / 92 | 0.030 / 0.036 | 51 / 54 | 1220 / 1233 | 0 / 0 |
| `/ventes` | 220 / 72 | 0.004 / 0.039 | 52 / 55 | 1220 / 1233 | 61 / 0 |
| `/saisonnalite-evenements` | 132 / 68 | 0.067 / 0.007 | 52 / 55 | 1220 / 1233 | 61 / 0 |
| `/previsions` | 228 / 140 | 0.137 / 0.007 | 52 / 56 | 1220 / 1233 | 65 / 0 |
| `/previsions-saisonnieres` | 116 / 76 | 0.138 / 0.007 | 51 / 55 | 1220 / 1233 | 80 / 51 |
| `/reapprovisionnement` | 112 / 80 | 0.003 / 0.007 | 50 / 54 | 1220 / 1233 | 0 / 0 |
| `/decisions` | 84 / 80 | 0.003 / 0.007 | 51 / 55 | 1220 / 1233 | 0 / 0 |
| `/parametres` | 112 / 68 | 0.003 / 0.007 | 50 / 54 | 1220 / 1233 | 0 / 0 |

Ce sont des mesures locales sur une seule exécution, sans réseau contraint : ce n'est pas un benchmark de production.

Le premier passage V2 mesurait un CLS de 0,155 sur `/ventes` et de 0,166 sur `/previsions`. Le diagnostic, fait par sondes `layout-shift` avec nœuds sources, a trouvé trois causes, corrigées ensuite :
- le bloc utilisateur et l'en-tête rendus après la session ;
- le bandeau de provenance absent pendant le chargement ;
- un squelette `/ventes` plus court que le contenu final.

## 9. Mouvement (séquences enregistrées, horodatage navigateur)
| Séquence | Images | Durée |
|---|---|---|
| 01 Entrée de la connexion et révélation du logo | 154 | 2 649 ms |
| 02 Connexion avec `prefers-reduced-motion` (logo final immédiat) | 3 | 64 ms |
| 03 Transition de connexion réussie | 74 | 1 317 ms |
| 04 Entrée du tableau de bord (KPI, panneaux, graphiques) | 70 | 1 155 ms |
| 05 Navigation latérale (indicateur et transition de page) | 104 | 2 556 ms |
| 06 Repli / dépli de la barre latérale | 45 | 1 613 ms |
| 07 Menu profil | 11 | 1 161 ms |
| 08 Réapprovisionnement, passage à l'étape 2 | 35 | 1 442 ms |
| 09 Validations : changement de décision | 16 | 1 324 ms |
| 10 Tiroir mobile (390 px) | 30 | 1 155 ms |

Aucune erreur console n'a été relevée pendant les enregistrements. Il n'y a aucune animation en boucle, hors une dérive de faible amplitude sur la scène décorative de connexion.

## 10. Questions / réponses
1. **Les chiffres affichés ont-ils changé ?** Non. La suite API compare chaque agrégat à un oracle recalculé, à 90/90. Les montants restent des décimales serveur et seul le formatage des milliers a été corrigé.
2. **L'isolation tenant / site est-elle préservée ?** Oui. Côté navigateur :
   - SIM_B ne voit aucune décision SIM_A (403 en lecture directe) ;
   - le BFF rejette la surcharge de `tenant_id` et les POST sans CSRF (403).

   Côté API, la suite couvre deux tenants et un principal restreint à un site.
3. **Les décisions historiques sont-elles conservées ?** Oui. `dec-e924bd7fc5c44e9d` est toujours « rejetée » et `dec-7cea72d661ec4147` toujours « approuvée ». Chaque exécution de la suite navigateur ajoute 3 décisions de test en attente (11 → 14 à la dernière exécution). Aucune n'a été supprimée.
4. **Pourquoi pas de vidéo ?** ffmpeg n'est pas installé et aucun binaire n'a été téléchargé. Les images du screencast Chrome portent leur horodatage, et les GIF sont rééchantillonnés à 20 i/s sur ces horodatages, donc en vitesse réelle.
5. **Le logo approuvé a-t-il été redessiné ?** Non. Il a été détouré : projection sur les couleurs du logo, resserrement de l'alpha, séparation des couches par teinte. Sa netteté reste bornée par la résolution de la source (environ 1 230 px). Un liseré clair faible subsiste sur fond très sombre avec la variante non inversée ; la variante `on-dark` est utilisée sur les fonds sombres.
6. **Pourquoi la barre latérale est-elle claire alors que la référence Inventa l'encadre de violet ?** La demande impose une barre latérale claire et spacieuse. La référence Inventa sert au rythme des cartes et des graphiques.

## 11. Sécurité (contrôles concernés de `STOKORA_Matrice_Securite_70_Checks.csv`)
- Aucun nouvel appel réseau externe à l'exécution : polices auto-hébergées par `next/font`, aucun CDN.
- La matrice et les fixtures sont inchangées (`git diff --exit-code` = 0).
- Images :
  - web : 0 CRITICAL, 0 HIGH, 0 secret (base Trivy du 2026-12-09 07:28 UTC) ;
  - l'image API n'est pas modifiée.
- Le port web reste lié à `127.0.0.1:3012`. Le conteneur reste `read_only`, `cap_drop: ALL`, `no-new-privileges`.
- Les outils de preuve lisent les identifiants de démonstration depuis le fichier d'environnement éphémère et ne les écrivent jamais.

## 12. Bugs trouvés et corrigés pendant la qualification
| Défaut | Correctif |
|---|---|
| En-têtes de tableaux coupés à 1440 px (Saisonnalité, Ventes, Stocks) | En-têtes sur plusieurs lignes, marges latérales réduites |
| Chiffre d'affaires de Ventes passant à la ligne | Taille `xl` ajustée, colonnes 6/6 |
| Panneaux « Par catégorie / Par site » étirés à vide | `items-start` |
| Libellé « Unités recommand… » tronqué | Libellé « Quantité » + unité |
| Placeholder de recherche Stocks tronqué | Raccourci |
| 22 textes sous 4,5:1 (`text-ink-4` sur du texte informatif) | `text-ink-3` (5,2:1) ; `ink-4` reste réservé aux icônes et séparateurs |
| CLS 0,13–0,17 | Réservation d'espace (§8) |
| BOM UTF-8 perdu sur `scripts/stokora.ps1` | Restauré |

## 13. Limites connues
- Sur mobile, les tableaux larges (Stocks, Décisions) défilent horizontalement dans leur panneau ; il n'y a pas de vue en cartes.
- Le texte du panneau de connexion sur dégradé n'est pas mesurable automatiquement (1 nœud « non résolu »), mais il est visuellement blanc sur midnight.
- L'audit d'accessibilité est scripté (règles fixes), ni axe-core ni lecteur d'écran.
- Les métriques proviennent d'une seule exécution locale.
- Deux références (tableau de bord maître, révélation du logo) n'ont pas été reçues.

## 14. État final et gate
- Pile : `stokora-postgres` et `stokora-api` sont inchangés. Seul `stokora-web:ui-redesign-v2` a été recréé ; il est sain sur http://127.0.0.1:3012.
- Rien n'a été supprimé : aucun volume, aucun prune, aucun autre projet arrêté, aucun profil bloqué lancé.
- Verdict technique : **CONDITIONAL PASS**. Il ne deviendra PASS qu'avec :
  1. l'acceptation visuelle du propriétaire ;
  2. la fourniture, ou l'abandon explicite, des deux références manquantes.
- Aucun commit, aucun push. Le prochain pas exige l'accord explicite du propriétaire.

---

## 15. Affinage visuel final V3 (références maîtres reçues)

### 15.1 Identité
| Élément | Valeur |
|---|---|
| Image livrée | `stokora-web:ui-redesign-v3`, `sha256:a7c8ddeec3a6929081af177129184b4f8af215a7b78990ba27f43a83f404263b` |
| Retour arrière | `stokora-web:ui-redesign-v2` (`b4716b638738`), puis `stokora-web:ui-redesign-s1` (`6f4c12be481d`), toutes deux conservées |
| Compose | `infra/compose/stokora.yml` : seule la ligne `image:` du service web (`ui-redesign-v3`) et son commentaire changent |
| Pile | `stokora-web` (v3, healthy), `stokora-api` (`ui-redesign-s1`, inchangée), `stokora-postgres` (`sec01-cycle05-f1`, inchangée), volume `stokora_app_pgdata` conservé |
| Backend | Aucune modification, aucun réentraînement |
| Références | `reference/stokora_inventory_intelligence_dashboard.png` (maître bureau), `reference/stokora_logo_reveal_animation.png` (mouvement) |

### 15.2 Changements
- **Vue d'ensemble, alignée sur la référence maître.** La structure suit la référence : 4 tuiles KPI avec icône, valeur, écart et micro-courbe ; les ruptures par produit ; la saisonnalité et les événements ; la synthèse prévisionnelle. Toutes les valeurs viennent de l'API autorisée :
  - tuiles : 1,89 % / 1,14 % / 98,11 % / 63 751,67 MAD ;
  - écarts : −0,35 / −0,03 / +0,35 pt par rapport au mois précédent, calculés sur `inventory/trend` ;
  - ruptures : top 3 par site ;
  - événements : +41 % … +10 % sur 64 combinaisons ;
  - synthèse : 3 140,6 u sur 39 séries complètes à l'origine du 25 déc. 2025, 45 hausses sur 160 séries saisonnières, 1 décision en attente au moment des captures.

  Les valeurs de la référence (+12,6 %, +28,4 %, 14 SKU) n'ont pas été reprises.
- **Barre latérale et en-tête.** Largeur 264 px, bloc logo de 100 px (logo 52 px). Le lien actif porte un dégradé violet, les groupes sont séparés et le fond reprend une géométrie lavande. La recherche est élargie (560 px) et le pied de la barre latérale ne garde que le repli.
- **Logo animé, réellement transparent.** Les calques `public/brand/layers/*.png` n'ont ni rectangle ni halo : les 1 784 pixels de liseré ont été déplacés de la boîte vers les barres, et le rendu final est identique au pixel près sur blanc, midnight et lavande (écart maximal 0). La séquence GSAP s'enchaîne ainsi :
  1. révélation de la boîte ;
  2. 3 barres en décalé (de pâle à saturé) ;
  3. mot-symbole masqué ;
  4. slogan discret.

  Elle ne boucle pas ; en mouvement réduit, l'état final est immédiat.
- **Mobile (< 640 px).** Les tableaux portant `data-stack` deviennent des cartes libellées (`data-label`) sur Stocks, Prévisions saisonnières, Validations & audit et Réapprovisionnement (2 tableaux). L'écran Prévisions 7 jours était déjà en cartes. Les en-têtes triables (Stocks) restent accessibles sous forme de bande de boutons qui défile horizontalement : c'est le seul défilement horizontal local. Aucune donnée ni action n'est retirée, et la navigation basse est conservée.
- **Contraste.** `--stk-ink-3` passe à `#58607a`, soit 6,2:1 sur blanc et 4,85:1 sur lavande. L'audit scripté résout désormais les dégradés et les superpositions : le texte du panneau de connexion n'est plus « non résolu ».
- **Stabilité de mise en page.** `DataContext` recevait `null` pendant le chargement, ce qui masquait le bandeau de provenance puis le faisait apparaître et décalait la page de 100 px. Il reçoit maintenant `undefined`, ce qui garde le gabarit réservé ; `null` reste réservé aux erreurs. Pages corrigées : Vue d'ensemble, Ventes, Ruptures & surstocks, Saisonnalité & événements, Stocks.

### 15.3 Fichiers modifiés depuis V2 (frontend et outillage uniquement)
`services/web/src/app/page.tsx` (réécrit) · `components/AppShell.tsx` · `app/globals.css` · `components/ui/primitives.tsx` · `components/brand/StokoraLogo.tsx` · `public/brand/layers/*`, `public/brand/logo-layout.json` · `app/{stocks,decisions,reapprovisionnement,previsions-saisonnieres,ventes,ruptures-surstocks,saisonnalite-evenements,connexion}/page.tsx` · `infra/compose/stokora.yml` · `scripts/ui/{functional_ui,a11y_v2,motion_v2}.mjs`.

Note sur la suite navigateur : les clés de test sont remplacées en entier par `uitest-<horodatage>-<n>`, pour que les décisions de test ne puissent pas être confondues avec les décisions de démonstration.

### 15.4 Tests de régression ciblés (image finale `a7c8ddeec3a6` sauf mention)
| Contrôle | Résultat | Preuve |
|---|---|---|
| Suite navigateur (rôles, D01, approbation/rejet, 409, CSRF, isolation tenant, clavier, mouvement réduit) | **FAIL 29/30** : seul « exactement 3 nouvelles décisions » échoue (18 → 22), voir §15.6 | `functional-v3/functional_run.log` |
| Même suite, image intermédiaire `5199a5278937` (21:15 UTC) | PASS 30/30 (constaté en console) | **Journal non conservé** : `functional_run.log` a été écrasé par l'exécution finale. Seule trace persistante : les décisions `uitest-mxgmnrg7-1..3` et leurs 3 lignes d'audit d'approbation/rejet (`decision_inventory.txt`) |
| Agrégats API en direct | PASS 90/90 | `functional-v3/api_aggregates_live.txt` |
| Empreintes protégées (substitution d'image documentée) | PASS : OK=74, FAILED=0, tous les EXIT 0, fixtures/rapports sécurité inchangés | `functional-v3/protected-hashes-final.txt` |
| Accessibilité scriptée, 11 écrans | PASS : 0 contraste < 4,5:1, 0 non résolu | `functional-v3/a11y_audit.json` |
| Débordement horizontal 1440 / 390 px, 11 écrans | PASS : 0 px sur les 22 captures | `after-v3/` (sortie de `capture_v2.mjs`) |
| Erreurs console (captures, mouvement) | PASS : 0 (le seul 401 est la sonde de session attendue sur `/connexion`) | `after-v3`, `motion-v3/motion_summary.json` |
| Trivy image web (CRITICAL/HIGH, vuln+secret) | PASS : 0 sur 20 cibles | `security/trivy_stokora-web_ui-redesign-v3_final-a7c8ddeec3a6.txt` |
| Gitleaks, historique Git complet (toutes les références) | PASS : 29 commits, 0 fuite | `security/gitleaks_summary.txt`, `gitleaks_git_history_all.json` |
| Gitleaks, arborescence `services/web/src` + `scripts/ui` | PASS : 0 fuite | exécution de 21:35 UTC (sortie console) |
| `tsc --noEmit` | PASS | build Docker |

### 15.5 Métriques (Chromium headless, 1440×900, approbateur, même protocole que §8)
| Mesure | V2 | V3 final |
|---|---|---|
| CLS maximal (10 routes) | 0,0392 (`/ventes`) | **0,0073** (`/saisonnalite-evenements`) |
| LCP, routes hors Vue d'ensemble | — | 64–76 ms |
| LCP, Vue d'ensemble | 68 ms | 380 ms |
| JS transféré | — | 1 217 KiB (identique sur toutes les routes) |
| Longues tâches | — | 0 ms, sauf Prévisions saisonnières (51 ms) |

Pourquoi le LCP de la Vue d'ensemble passe à 380 ms : son élément LCP est désormais un texte de panneau rendu après réception des données. La page attend 11 appels API, dont la pagination des prévisions journalières (200 lignes par page). Une seule exécution locale ; preuve dans `performance-v3/metrics.json`.

**Logo**, mesuré sur l'enregistrement de l'image déployée : premier pixel visible à 116 ms, état stable à 1 499 ms, soit une révélation de **1 383 ms** sur 104 images, sans boucle. En mouvement réduit, la capture ne contient que 4 images sur 74 ms, et l'état final est affiché d'emblée. Preuves : `motion-v3/01_logo_reveal_timing.json`, `01_logo_reveal_timeline_sheet.png` et `logo_reveal_deployed_cropped.gif` (temps réel, lecture unique).

### 15.6 Décisions et journal d'audit (lecture seule, rien n'a été supprimé)
Inventaire complet : `functional-v3/decision_inventory.txt`. **22 décisions** et **42 lignes d'audit** ; le déclencheur `trg_step09_audit_immutable` reste actif.

| Classe | Repère | Nombre |
|---|---|---|
| démonstration | clés `demo-*-budget` | 2 |
| tests antérieurs | clés contenant `ui-redesign-` | 12 |
| tests V3 | clés `uitest-*` (2 exécutions de la suite) | 6 |
| autres | clé par défaut `budget-hebdo-s52`, créées par `approver_a` | 2 |

Origine des 2 décisions « autres » : non établie.
- `dec-80641a75f3cc4204`, à 20:59:05 UTC ;
- `dec-2d6d33135bc042ed`, à 21:30:06 UTC, intercalée entre les optimisations 2 et 3 de la suite.

Aucun script de preuve ne lance d'optimisation sous `approver_a`, et la suite effectue D01 sous `analyst_a` (vérifié par `grep` sur `scripts/ui/*`). Aucun autre processus local ne pilotait l'application, et le panneau navigateur intégré était resté sur `/connexion`. Il s'agit vraisemblablement d'actions manuelles dans un navigateur, à confirmer par le propriétaire. Elles ont été conservées.

Conséquence : le contrôle « exactement 3 nouvelles décisions » compte toutes les décisions du tenant. Une création concurrente le fait donc échouer, alors que les 3 décisions `uitest-mxgn62w9-1..3` sont distinctes et sans doublon (garde de duplication PASS). Le critère n'a pas été modifié. La suite n'a pas été relancée, pour ne pas ajouter 3 décisions de test supplémentaires.

### 15.7 Preuves visuelles (`docs/evidence/ui-redesign-v2/`)
- `comparison-v3/` :
  - `ref__master_dashboard_vs_actual.png` ;
  - `ref__aivora_vs_login.png` ;
  - `ref__orbix_vs_stocks.png` ;
  - `ref__mobile_inventory_vs_stocks_390.png` ;
  - `ref__logo_reveal_reference_vs_actual.png`.
- `after-v3/` : 11 écrans × (1440, 390 px), pleine page.
- `motion-v3/` : 10 GIF et planches (connexion avec révélation du logo, mouvement réduit, transition de connexion, entrée du tableau de bord, navigation, repli, menu profil, étapes D01, sélection de décision, tiroir mobile), plus le GIF du logo seul.
- Transparence du logo sur blanc, lavande et sombre : `after/logo_transparency_backgrounds_v2.png`. Elle reste valide, car le composite final est identique au pixel près après le déplacement du liseré.

### 15.8 Questions / réponses
1. **Les chiffres du tableau de bord viennent-ils de la référence ?** Non. Ils proviennent des endpoints autorisés (`dashboard/overview`, `inventory/trend`, `sales/events`, `forecasts/*`, `decisions`) ; la référence n'a servi qu'à la composition.
2. **Pourquoi « 3 140,6 u » et pas un pourcentage comme dans la référence ?** La référence affiche une hausse en % que l'API ne fournit pas comme mesure validée. Le total des séries hebdomadaires complètes est exact et traçable ; inventer une comparaison serait un faux KPI.
3. **Le logo a-t-il un fond ?** Non. Les calques sont des PNG RGBA sans rectangle ni halo. Le composite est identique sur trois fonds différents (écart 0), et la planche de transparence le montre.
4. **Que perd-on sur mobile ?** Rien. Chaque cellule devient une ligne libellée de la carte ; le tri, les liens et les actions restent présents. Le seul défilement horizontal est la bande des boutons de tri.
5. **La suite navigateur est-elle en échec ?** Un seul contrôle échoue, à cause d'une décision créée en parallèle par un autre client. Les fonctions testées passent. Le critère n'a pas été assoupli.
6. **Le backend a-t-il changé ?** Non. L'image API, la base et le volume sont inchangés ; seule l'image web change.

### 15.9 Limites
- Les tableaux de Stocks et des Décisions restent des tableaux complets à partir de 640 px. Entre 640 et 1024 px, ils défilent dans leur panneau.
- L'audit d'accessibilité est scripté : ce n'est ni axe-core ni un lecteur d'écran. Les arrière-plans en image `url()` restent hors périmètre.
- Les métriques sont celles d'une seule exécution locale.
- L'origine des 2 décisions `approver_a` reste à confirmer (§15.6).
- La référence de mouvement est une image fixe : la conformité porte sur la composition (boîte, barres, mot-symbole) et sur la séquence demandée, pas sur un minutage de référence.

### 15.10 État final et gate
- Application en service sur http://127.0.0.1:3012 avec `stokora-web:ui-redesign-v3` (healthy). Projet Compose unique `stokora`.
- Rien n'a été supprimé : aucun volume, aucun prune, aucun autre projet arrêté, aucun profil bloqué lancé, aucun enregistrement d'audit touché.
- Verdict technique : **CONDITIONAL PASS**. Conditions :
  1. acceptation visuelle par le propriétaire ;
  2. confirmation de l'origine des 2 décisions `approver_a`, ou relance de la suite navigateur avec son accord (elle crée 3 décisions `uitest-*`).
- **Aucun commit, aucun push.** L'acceptation visuelle n'est pas prononcée : elle appartient au propriétaire.
