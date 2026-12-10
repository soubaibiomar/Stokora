# FreshRetailNet-LT — Réconciliation des séries et observations manquantes

Révision `dcf724623c45d4b0029521297618eff1a95668ec`, split `train` uniquement. Le split `eval` n'est lu que pour la présence des clés (`store_id`, `product_id`, `dt`), jamais pour `sale_amount` ni une autre cible.

- Script : `tools/real_data/scripts/reconcile_series_frn.py` (DuckDB, lecture seule, hôte isolé `tools/real_data`).
- Sortie : `profiling/series_reconciliation.json` du répertoire de preuves `real-data-checkpoint` (hors Git).
- Exécution : 2026-12-10, n = 1 ; requêtes chronométrées 0,66 s au total (`timings_s`), chargement initial non chronométré.

## 1. Fenêtre et grille

| Élément | Valeur |
|---|---|
| Fenêtre train | 2023-06-05 → 2025-07-13 : 770 jours calendaires, les 770 présents dans le jeu |
| Séries magasin × produit | 22 939 |
| Grille complète (séries × 770 jours) | 17 663 030 cellules |
| Lignes observées | 7 869 549 |
| Cellules absentes de la grille | **9 793 481** |
| Jours absents pour l'ensemble du jeu | 0 |

## 2. Décomposition exacte des cellules absentes

| Composante | Jours | Définition |
|---|---|---|
| Trous internes | **1 449 312** | jours absents entre la première et la dernière observation d'une série |
| Avant la première observation | 4 003 557 | du 2023-06-05 jusqu'au premier jour observé de la série |
| Après la dernière observation | 4 340 612 | du dernier jour observé jusqu'au 2025-07-13 |
| **Total** | **9 793 481** | 1 449 312 + 4 003 557 + 4 340 612 : égalité exacte |

Les **1 449 312 observations quotidiennes manquantes** déjà rapportées sont donc les trous **internes**. Elles touchent 8 022 séries. Les 14 917 autres séries sont contiguës sur leur propre période.

Elles forment 12 501 plages de jours consécutifs (longueur min 1, médiane 99, p95 301, max 640) :

| Longueur de plage | Plages | Jours |
|---|---|---|
| 1 jour | 582 | 582 |
| 2–6 jours | 921 | 3 108 |
| 7–27 jours | 1 978 | 29 803 |
| 28–89 jours | 2 224 | 114 918 |
| ≥ 90 jours | 6 796 | 1 300 901 |

Presque tous les jours manquants (89,8 %) sont dans des plages de 90 jours ou plus. Cela correspond à un retrait puis un retour en assortiment, pas à des oublis ponctuels de saisie.

Il y a aussi 2 888 couples magasin × date où **tout le magasin** est absent à l'intérieur de sa propre période (40 magasins). La cause, fermeture ou trou de collecte, n'est pas documentée par l'éditeur.

## 3. Classes de cycle de vie

Une série est classée selon sa première observation (`d0`), sa dernière (`d1`) et ses trous internes. Les classes sont exclusives et couvrent toutes les séries.

| Classe | Règle | Séries | Avec trous | Présentes dans eval | Jours observés | Trous internes |
|---|---|---|---|---|---|---|
| `complete` | `d0` = début, `d1` = fin, aucun trou | 2 558 | 0 | 2 558 | 1 969 660 | 0 |
| `incomplete_full_span_with_gaps` | `d0` = début, `d1` = fin, au moins un trou | 1 887 | 1 887 | 1 886 | 1 162 488 | 290 502 |
| `newly_introduced` | `d0` > début, `d1` = fin | 5 560 | 1 672 | 5 556 | 1 575 394 | 356 978 |
| `discontinued_or_suspended` | `d0` = début, `d1` < fin | 5 675 | 1 710 | 0 | 1 790 994 | 317 460 |
| `introduced_then_discontinued_or_suspended` | `d0` > début, `d1` < fin | 7 259 | 2 753 | 0 | 1 371 013 | 484 372 |
| **Total** | | **22 939** | **8 022** | **10 000** | **7 869 549** | **1 449 312** |

Contrôles :
- La somme des séries par classe est égale à 22 939, et celle des jours observés à 7 869 549.
- Les 10 000 séries d'`eval` finissent toutes le dernier jour train.
- Aucune série terminée avant la fin du train n'apparaît dans `eval` (`early_end_but_present_in_eval = 0`). L'arrêt observé n'est donc jamais contredit par l'éval.

### Ce qui est identifiable et ce qui ne l'est pas

- **Identifiable** : la date de première et de dernière observation, et la présence ou non dans `eval`.
- **Non identifiable** : la cause. Une série « nouvelle » peut être un vrai lancement ou une série dont l'historique antérieur a été coupé par l'éditeur. Une série « arrêtée » peut être déréférencée, suspendue ou simplement absente de l'échantillon publié. Les noms de classe utilisent donc `discontinued_or_suspended`, jamais « déréférencé » seul.
- Aucune valeur n'est imputée. Un jour absent reste absent (`missing`). Il n'est jamais remplacé par un zéro.

## 4. Anomalie de hiérarchie produit (vérifiée)

| Contrôle | Résultat |
|---|---|
| Magasin → ville | 0 conflit |
| Produit → chemin complet (groupe, N1, N2, N3) | 0 conflit : chaque produit a un seul chemin |
| N2 → N1, N1 → groupe | 0 conflit |
| N3 → N2 | **1 anomalie : N3 `161`** |

Détail de N3 `161` (groupe de gestion `3` dans les deux cas) :

| N2 | N1 | Produits | Lignes train |
|---|---|---|---|
| 37 | 13 | 51, 327, 414, 439, 505 | 63 470 |
| 59 | 23 | 67, 375, 532 | 7 587 |

La même valeur N3 se trouve sous deux branches N1/N2 distinctes. C'est probablement une collision d'identifiant de l'éditeur. Conséquences :
- Toute agrégation par catégorie se fait sur le **chemin complet** `(groupe, N1, N2, N3)`, jamais sur `third_category_id` seul.
- La ligne n'est pas rejetée. Elle est signalée (`RD2-DATA-02`).

## 5. Conséquences pour les contrats

- **Éligibilité 7 jours** : n'est éligible qu'une série observée sur sa fenêtre d'historique et présente à l'origine. Les jours absents ne sont jamais complétés par zéro.
- **Éligibilité saisonnière** : seules les 2 558 séries complètes et une partie des séries `incomplete_full_span_with_gaps` peuvent couvrir deux cycles annuels. Les 3 071 séries avec au moins 730 jours observés (profilage V2) sont le plafond.
- **Évaluation finale** : les 10 000 séries d'`eval` sont des séries actives à la fin du train. Un modèle choisi sur des séries arrêtées n'est pas représentatif de l'éval.
