# STOKORA — Système de design de la refonte UI (`ui-redesign`)

**Implémentation :** `services/web/` → image `stokora-web:ui-redesign-s1` (`sha256:6f4c12be481d…`).  
**Remplace pour l'interface :** `UI_DESIGN_SYSTEM.md` (UI-01) et `COMPLETE_UI_DESIGN_SYSTEM.md`, conservés comme historique.  
**Statut :** implémenté et vérifié par tests automatisés et revue de captures ; **validation visuelle du propriétaire : non obtenue.**

## 1. Direction

Produit d'intelligence des stocks premium, sobre et analytique — pas un panneau d'administration générique.

- **Hiérarchie numérique d'abord :** une valeur principale par bloc, très lisible (chiffres tabulaires), le contexte en dessous.
- **Proportions variées :** le tableau de bord combine un héros de disponibilité, un panneau sombre de valeur immobilisée, une tendance pleine largeur, des files de travail, des classements par site, etc. Plus de grille de cartes identiques.
- **Couleur porteuse de sens :** rouge = rupture uniquement, ambre = surstock uniquement, vert = sain. Les statuts de workflow (en attente, rejetée) n'utilisent jamais le rouge ni l'ambre.
- **Divulgation progressive :** la provenance technique (run, snapshot, empreintes) passe derrière « Détails techniques ».
- **Honnêteté des données :** « Données simulées », « Calendrier simulé », « Association observée », seuils « expérimentaux » et hypothèses par défaut sont affichés là où la valeur est lue.

## 2. Marque

- Logo **approuvé** inchangé : `public/brand/stokora-logo-transparent-fidele.png` (copie de `07_REFERENCES/branding`). Il est posé sur une plaque blanche dans la barre latérale navy, pour garder les couleurs du logo intactes. Aucune icône inventée.
- Palette dérivée des tokens approuvés (navy `#0B153B`, violet `#6B39D3`, bleu `#267CF6`, ciel `#24C5F6`). L'indigo d'action `#4B3BD0` est échantillonné sur la face de la boîte du logo.

## 3. Tokens (`src/app/globals.css`, exposés à Tailwind v4 via `@theme inline`)

| Token | Valeur | Rôle |
|---|---|---|
| `--stk-midnight` | `#0b153b` | Barre latérale, panneau financier sombre, écran de connexion |
| `--stk-indigo` / `-strong` | `#4b3bd0` / `#3a2bb5` | Action principale, série principale, sélection |
| `--stk-violet` | `#6b39d3` | Accent (classifieur P02) |
| `--stk-blue` / `--stk-blue-ink` | `#267cf6` / `#1a5fc7` | Focus, série secondaire / texte bleu (5,3:1) |
| `--stk-sky` | `#24c5f6` | Surlignage sur fond sombre uniquement |
| `--stk-lavender` / `-2` | `#eae7fc` / `#f4f2fe` | Puces, états sélectionnés |
| `--stk-canvas` / `surface` / `surface-2` / `sunken` | `#f5f6fa` / `#fff` / `#f9fafc` / `#eef0f6` | Fonds |
| `--stk-ink` → `ink-4` | `#121a36` `#39415f` `#5a6280` `#8a90a8` | Texte ; `ink-3` = 5,8:1 sur blanc ; `ink-4` décoratif uniquement |
| `--stk-line` / `-2` | `#e6e8f0` / `#d5d9e6` | Filets, bordures de champs |
| `--stk-healthy` (+ink, soft) | `#16866d` | Disponibilité, état sain |
| `--stk-warning` (+ink, soft) | `#c58a26` | **Surstock uniquement**, avertissements méthodologiques |
| `--stk-critical` (+ink, soft) | `#cb4457` | **Rupture uniquement**, erreurs |
| `--stk-chart-1…6`, `--stk-chart-grid` | — | Palette graphique (voir `components/ui/charts.tsx`) |
| `--stk-radius-xs…xl` | 6 / 10 / 14 / 20 / 28 px | Géométrie |
| `--stk-shadow-1…3` | — | Élévation (cartes / flottants / dialogues) |
| `--stk-dur-micro/component/route` | 150 / 240 / 380 ms | Transitions CSS (alignées sur `lib/motion.ts`) |
| `--stk-sidebar` / `-collapsed` / `--stk-topbar` | 264 / 80 / 64 px | Gabarit de la coquille |

Les classes de composants (`.panel`, `.field`, `.data-table`, `.num`, `.eyebrow`…) sont dans `@layer components`, pour que les utilitaires Tailwind puissent les surcharger. C'est ce qui corrige les champs de connexion trop étroits.

## 4. Typographie

- **Manrope** (variable), chargée par `next/font/google` et **auto-hébergée au build** : aucune requête réseau vers Google à l'exécution. Repli : `ui-sans-serif, system-ui, Segoe UI, Roboto`.
- Échelle : titre de page 2.25rem/700 ; titres de panneaux 1rem/700 ; valeurs héros 3–3.5rem/800 ; corps 0.8125–0.9375rem ; eyebrows 0.6875rem majuscules espacées 0.12em.
- Toutes les valeurs analytiques et monétaires utilisent `.num` (`tabular-nums lining-nums`). Le formatage est en fr-FR (`lib/format.ts`) : espace fine insécable pour les milliers, virgule décimale, « MAD », « % ».

## 5. Architecture des composants

| Module | Contenu |
|---|---|
| `components/AppShell.tsx` | Coquille : barre latérale repliable (5 groupes, codes A01…D01 en métadonnée), barre supérieure (fil d'Ariane, espace et sites, date métier simulée, publication, jeu de données, menu profil), navigation mobile en tiroir, lien d'évitement, transition de route |
| `components/WorkspaceContext.tsx` | Snapshot courant et métadonnées de prévision, chargés une fois par session et par jeu de données |
| `components/ui/primitives.tsx` | `PageHeader`, `Panel`, `StatusPill`, `SegmentedControl`, `FilterSelect`, `RatioBar`, `Notice`, états vide / erreur / chargement, `Pagination`, `SortHeader` |
| `components/ui/overlays.tsx` | `useModal` (capture et restitution du focus, piège Tab, Échap, verrouillage du défilement), `Drawer`, `Dialog`, tiroir gauche mobile |
| `components/ui/charts.tsx` | Palette, axes et grille, `ChartTooltip`, `Legend`, `ChartFrame` (figure, légende sr-only, tableau « Voir les données ») |
| `components/ui/DataContext.tsx` | Bandeau de provenance (Données simulées, publication, périmètre, Détails techniques) |
| `lib/hooks.ts` | `useApi` (annulation, conservation des données pendant le rechargement, redirection 401 avec `reason=expired`), `usePageReveal` |
| `lib/labels.ts` | Libellés français (catégories, sites, événements, statuts, rôles), `authorizedSites` (une liste vide signifie tous les sites de l'espace) |
| `lib/motion.ts` | Système GSAP (voir `GSAP_MOTION_SYSTEM.md`) |

Composants supprimés : `KpiCard.tsx`, `MotionSection.tsx`, `StatusStates.tsx` (remplacés par les primitives).

## 6. Règles de visualisation

- Graphiques Recharts, avec un tableau de données accessible pour chaque graphique (`ChartFrame`).
- Lignes **non lissées** (`type="linear"`) et **aucun intervalle de confiance** affiché, faute d'intervalle calculé par le modèle.
- Taux agrégés en **ratio des sommes**, jamais en moyenne de taux.
- Les rangs sont **calculés par site**, et les classements sont affichés séparément par site.
- Pas d'animation de comptage des nombres.

## 7. Responsive

Points de rupture Tailwind (`sm 640`, `md 768`, `lg 1024`, `xl 1280`, `2xl 1536`, `3xl 1792`). La barre latérale apparaît à partir de `lg` ; en dessous, un tiroir est disponible. Les tableaux défilent horizontalement dans leur conteneur, et la page ne déborde pas. Ce dernier point est mesuré (0 px à 360, 390, 768, 1024 et 1920 px) dans `docs/evidence/ui-redesign/after/metrics.json`.
