# STOKORA — Performance de la refonte UI (avant / après)

## Protocole

- **Outil :** `scripts/ui/capture_ui.mjs` avec `METRICS_ONLY=1` (puppeteer-core et Chromium headless local `ms-playwright/chromium-1243`), contre la pile locale réelle `http://127.0.0.1:3012` (web, API et PostgreSQL).
- **Session :** `analyst_a` (SIM_A), viewport 1440×900, **une seule passe** par route, après connexion.
- **Mesures :** `navMs` = de `goto` à l'état prêt (h1 présent, aucun `aria-busy`) ; requêtes comptées sur `requestfinished` ; LCP, CLS et long tasks via `PerformanceObserver`.
- **AVANT :** image `stokora-web:step10-s1` (2026-12-09T10:24:53.584Z). **APRÈS :** image `stokora-web:ui-redesign-s1` `6f4c12be481d` (2026-12-09T11:06:13.034Z).
- **Limites :** une passe par route sur une machine de développement (16 Go), sans limitation réseau ni CPU. Ce sont des **ordres de grandeur locaux** : ni benchmark statistique, ni mesure de production.

## Résultats par route

| Route | Nav. (ms) avant → après | Requêtes API | Requêtes totales | JS (Ko) | LCP (ms) | CLS | Long tasks (ms) |
|---|---|---|---|---|---|---|---|
| `/` | 163 → 206 | 5 → 9 | 49 → 55 | 1285 → 1220 | 40 → 228 | 0.012 → 0.006 | 57 → 55 |
| `/stocks` | 92 → 139 | 3 → 6 | 47 → 52 | 1285 → 1220 | 36 → 136 | 0.010 → 0.004 | 0 → 0 |
| `/ruptures-surstocks` | 109 → 142 | 3 → 5 | 47 → 51 | 1285 → 1220 | 32 → 80 | 0.009 → 0.090 | 0 → 0 |
| `/ventes` | 121 → 152 | 4 → 6 | 48 → 52 | 1285 → 1220 | 36 → 164 | 0.013 → 0.004 | 0 → 0 |
| `/saisonnalite-evenements` | 115 → 153 | 3 → 6 | 47 → 52 | 1285 → 1220 | 36 → 76 | 0.022 → 0.069 | 0 → 0 |
| `/previsions` | 158 → 198 | 5 → 6 | 49 → 52 | 1285 → 1220 | 36 → 136 | 0.041 → 0.026 | 0 → 0 |
| `/previsions-saisonnieres` | 128 → 168 | 3 → 5 | 47 → 51 | 1285 → 1220 | 36 → 76 | 0.069 → 0.011 | 0 → 55 |
| `/reapprovisionnement` | 135 → 142 | 3 → 4 | 47 → 50 | 1285 → 1220 | 32 → 72 | 0.001 → 0.003 | 0 → 0 |
| `/decisions` | 142 → 144 | 4 → 6 | 48 → 51 | 1285 → 1220 | 32 → 60 | 0.001 → 0.003 | 0 → 0 |
| `/parametres` | 37 → 89 | 4 → 5 | 48 → 50 | 1285 → 1220 | 64 → 80 | 0.006 → 0.003 | 0 → 0 |

Fichiers bruts : `docs/evidence/ui-redesign/before/metrics-v2.json` et `docs/evidence/ui-redesign/after/metrics-v2.json`.

## Débordement horizontal (responsive)

| Viewport | Route | Débordement avant | après |
|---|---|---|---|
| 1920 | `/` | 0 px | 0 px |
| 1920 | `/previsions` | 0 px | 0 px |
| 1920 | `/decisions` | 0 px | 0 px |
| 1024 | `/` | 0 px | 0 px |
| 1024 | `/previsions` | 0 px | 0 px |
| 1024 | `/decisions` | 0 px | 0 px |
| 768 | `/` | 0 px | 0 px |
| 768 | `/previsions` | 0 px | 0 px |
| 768 | `/decisions` | 0 px | 0 px |
| 390 | `/` | 0 px | 0 px |
| 390 | `/previsions` | 0 px | 0 px |
| 390 | `/decisions` | 0 px | 0 px |
| 360 | `/` | 0 px | 0 px |
| 360 | `/previsions` | 0 px | 0 px |
| 360 | `/decisions` | 0 px | 0 px |

## Lecture

- **JavaScript :** il baisse légèrement (≈ 1 285 → 1 220 Ko non compressés), malgré GSAP et des graphiques plus riches. Les composants obsolètes ont été retirés.
- **Requêtes API :** elles augmentent de 1 à 4 par page. C'est voulu : les valeurs viennent désormais d'agrégats serveur sur la **population complète** (`/sales/summary`, `/inventory/trend`, événements complets) au lieu de calculs sur une page de résultats côté client. Contrepartie : +30 à +60 ms de navigation locale.
- **LCP :** il passe de 30–60 ms à 60–230 ms (blocs héros plus grands, qui attendent leurs données), très en dessous du seuil de 2,5 s.
- **CLS :** il reste sous 0,1 partout. Points à surveiller : `/ruptures-surstocks` (0,090) et `/saisonnalite-evenements` (0,069), dus à l'arrivée des tableaux par site. Réserver la hauteur des panneaux en chargement est une amélioration à prévoir.
- **Long tasks :** au plus une tâche d'environ 55 ms par route.
- **Débordement horizontal :** 0 px sur toutes les combinaisons mesurées.
