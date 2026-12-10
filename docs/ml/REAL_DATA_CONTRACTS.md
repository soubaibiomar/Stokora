# Contrats par source de données (`pipelines/realdata/`)

Ces contrats sont en Python pur, sans Spark. Ils sont vérifiés sur des fixtures synthétiques (`tests/realdata/`). Les appliquer à des lignes FreshRetailNet-LT réelles dans le runtime Spark/API reste **SECURITY_BLOCKED** (`RD2-SEC-01`).

| Module | Contrat | Garde principale |
|---|---|---|
| `evaluation.py` | Fenêtres chronologiques par source : historique de sélection, *cutoffs* de validation, horizon, test final verrouillé | `guard_selection_dates` lève `LockedEvaluationAccess` pour toute date du test verrouillé ou postérieure à l'historique. `final_evaluation_window` n'est libéré qu'avec `model_frozen=True` |
| `history.py` | États journaliers `observed` / `missing_internal` / `before_first_observation` / `after_last_observation`, 5 classes de cycle de vie, plages de trous, décomposition exacte de la grille | Aucune imputation : un jour absent n'est jamais un zéro |
| `features.py` | Variables au point dans le temps (≤ cutoff, `available_at` ≤ `as_of`) et sensibles aux ruptures | Futur perturbé ⇒ variables identiques. Les jours censurés sont exclus de `mean_uncensored_28` (support ≥ 7 jours, sinon `null`). Un zéro censuré n'est pas une demande nulle |
| `eligibility.py` | Éligibilité 7 jours (codes `NOT_YET_INTRODUCED`, `ABSENT_AT_CUTOFF`, `SHORT_TENURE`, `INSUFFICIENT_OBSERVED_HISTORY`, `TARGET_DAYS_MISSING`, `TARGET_IN_LOCKED_TEST`) et éligibilité saisonnière (`DATASET_SHORTER_THAN_REQUIRED_CYCLES`, `NO_PRIOR_SEASON_k`, `LOW_PRIOR_SEASON_COVERAGE_k`) | Le score lit la **présence** des cibles, jamais leur valeur |
| `units.py` | Unité de chaque métrique par source | FreshRetailNet-LT : `normalized_sales_index`. Chiffre d'affaires, valeur de stock, surstock, rotation et quantité d'achat sont `UNAVAILABLE` (exception). Les métriques absolues ne sont pas comparables entre sources |
| `replay.py` | Adaptateur de rejeu CDC historique : enveloppe `historical_observation` v1 (`operation = "r"`), 2 observations par ligne (ventes, disponibilité horaire) | Identifiants et ordre déterministes, application idempotente, collision refusée. Lignes invalides mises en quarantaine (codes Silver). Split eval refusé. Source réelle refusée (`SECURITY_BLOCKED`). Aucun champ transactionnel fabriqué (quantité, prix, commande, réception, stock) |
| `api_contracts.py` | Catalogue des capacités côté serveur et réponses de métriques par source | Valeur non disponible ⇒ `null` avec un motif, jamais `0`. Une valeur produite pour une source non sélectionnable est refusée |

## Conventions

- **Cutoff** : dernier jour d'historique. Les cibles vont de cutoff + 1 à cutoff + horizon. L'« origine » STEP 07 vaut cutoff + 1 : les fenêtres synthétiques figées sont reprises telles quelles (cutoffs de validation du 31/03 au 23/04/2024, test verrouillé en mai 2024).
- **FreshRetailNet-LT** : historique 2023-06-05 → 2025-07-13 ; cutoffs de validation 2025-06-29 et 2025-07-06 (plis A/B de l'étude des baselines) ; test verrouillé = split `eval` éditeur, 2025-07-14 → 2025-07-20.
- **Saisonnalité** : décalage de 364 jours (même jour de semaine). Sur FreshRetailNet-LT (770 jours), deux cycles ne sont possibles que pour des cutoffs à partir du 2025-06-01 (première cible le 2025-06-02 ; vérifié).

## Catalogue des capacités côté serveur

- `GET /api/v1/datasets/capabilities` (`services/api/dataset_routes.py`) exige un principal authentifié. Le catalogue est global (aucune donnée de tenant ou de site). Il est servi avec `Cache-Control: no-store` et renvoie 503 si le registre manque ou est invalide.
- Le BFF autorise ce seul chemin en GET (`api/proxy/[...path]/route.ts`).
- Le sélecteur web (`DataSourceMenu`) lit ce catalogue. Le serveur fait autorité sur la sélectionnabilité, le cycle de vie, les capacités et la nature de la source. La liste statique n'apporte que les libellés français. Si le catalogue serveur est illisible, elle s'affiche avec la mention « Catalogue local : disponibilité non confirmée par le serveur ».
- État : **code et tests seulement**. Les images `stokora-api` et `stokora-web` n'ont pas été reconstruites ni redéployées. Le comportement en exécution reste à qualifier.
