# FreshRetailNet-LT — Dictionnaire de données

Révision `dcf724623c45d4b0029521297618eff1a95668ec`. Source : Dingdong Inc., CC BY 4.0 (voir [provenance](FRESHRETAILNET_LT_PROVENANCE.md)).

La colonne « Vérification locale » donne le résultat du profilage DuckDB sur **tout** le jeu : 7 869 549 lignes train et 70 000 lignes eval. Script : `tools/real_data/scripts/profile_frn*.py`. Une donnée de la fiche éditeur n'est jamais présentée comme vérifiée sans ce profilage.

## 1. Grain et clé

- Une ligne = un couple magasin × produit × jour, avec 24 valeurs horaires imbriquées.
- Clé source : `store_id, product_id, dt`, unique dans chaque split (0 doublon de clé, 0 ligne entièrement dupliquée).
- Clé STOKORA : `dataset_identity, source_split, store_id, product_id, business_date`, et `observation_key = sha256(identité|split|store|product|dt)`.
- Aucun chevauchement de clé entre `train` et `eval` (0 ligne).

## 2. Champs source

| Champ | Type (Parquet) | Définition éditeur | Vérification locale | Libellé STOKORA (FR) |
|---|---|---|---|---|
| `city_id` | int64 | identifiant de ville encodé | 18 valeurs ; 0 null | Ville (identifiant anonymisé) |
| `store_id` | int64 | identifiant de magasin encodé | 1 057 valeurs ; chaque magasin appartient à une seule ville (0 conflit) | Site (identifiant anonymisé) |
| `management_group_id` | int64 | groupe de gestion | 7 valeurs | Groupe de gestion |
| `first_category_id` | int64 | catégorie niveau 1 | 29 valeurs ; parent unique | Catégorie N1 |
| `second_category_id` | int64 | catégorie niveau 2 | 69 valeurs ; parent unique | Catégorie N2 |
| `third_category_id` | int64 | catégorie niveau 3 | 171 valeurs ; **1 anomalie** : la N3 `161` a deux parents N2 (`37`, `59`) et deux N1 (`13`, `23`), sur 8 produits (5 + 3). Agréger sur le chemin complet (voir `FRESHRETAILNET_LT_SERIES_RECONCILIATION.md`) | Catégorie N3 |
| `product_id` | int64 | identifiant de produit encodé | 576 valeurs ; chaque produit a un seul chemin hiérarchique (0 conflit) | Produit (identifiant anonymisé) |
| `dt` | string | date | format ISO `YYYY-MM-DD`, 0 invalide ; train 2023-06-05 → 2025-07-13 (770 dates) ; eval 2025-07-14 → 2025-07-20 (7 dates) | Date métier |
| `sale_amount` | double | ventes quotidiennes après normalisation globale (multipliées par un coefficient) | min 0, max 83,7, moyenne 1,686 ; 0 négatif ; 430 133 jours à 0 ; 97,4 % à une décimale | **Ventes normalisées** (indice sans unité physique) |
| `hours_sale` | list<double> | ventes horaires normalisées | 24 valeurs sur 100 % des lignes ; min 0, max 29 ; `sale_amount = Σ hours_sale` sur 100 % des lignes (écart max 2,8·10⁻¹⁴) | Ventes horaires normalisées |
| `stock_hour6_22_cnt` | int32 | nombre d'heures en rupture entre 6 h et 22 h | 0 à 16 ; égal au nombre de `1` sur les indices horaires 6 à 21 sur **100 %** des lignes | Heures de rupture observées (06 h–22 h) |
| `hours_stock_status` | list<int32> | statut de rupture horaire | 24 valeurs ; domaine {0, 1} ; **1 = rupture** (voir §3) | Disponibilité horaire observée |
| `discount` | double | taux de remise (1,0 = aucune remise, 0,9 = −10 %) | 0,3 à 1,0 ; 0 valeur hors (0, 1] ; 3 048 619 jours remisés | Ratio du prix régulier (**pas un prix**) |
| `holiday_flag` | int32 | indicateur de jour férié | {0, 1} ; constant par date ; **motif observé** : week-ends et jours fériés à 1, jours de rattrapage travaillés à 0 | Jour non ouvré (motif observé) |
| `activity_flag` | int32 | indicateur d'activité | {0, 1} ; varie selon le produit dans un même magasin-jour ; toujours remisé quand = 1 | Activité commerciale |
| `precpt` | double | précipitations totales | 0 à 34,58 ; constant par magasin-jour | Précipitations (observation) |
| `avg_temperature` | double | température moyenne | −10,11 à 35,93 | Température moyenne (observation) |
| `avg_humidity` | double | humidité moyenne | 0 à 95,69 | Humidité moyenne (observation) |
| `avg_wind_level` | double | force moyenne du vent | 0 à 6,25 | Force du vent (observation) |

Aucune valeur nulle, sur aucune colonne, dans aucun des deux splits.

## 3. Sémantique vérifiée de la rupture

La fiche dit « hourly out-of-stock status » sans préciser si `1` signifie rupture. Le code de référence public de l'éditeur ne le précise pas non plus. Le profilage le démontre sur les deux splits :

| Hypothèse | Lignes concordantes (train) |
|---|---|
| `stock_hour6_22_cnt` = nombre de `1` sur les indices 6–21 | **7 869 549 / 7 869 549 (100 %)** |
| = nombre de `1` sur les indices 6–22 | 4 334 771 (55,1 %) |
| = nombre de `0` sur les indices 6–21 | 205 493 (2,6 %) |

Indices concordants :
- ventes horaires moyennes de 0,0937 quand le statut vaut 0, contre 0,0070 quand il vaut 1 ;
- 95,9 % des heures à statut 1 ont des ventes nulles ;
- le maximum de `stock_hour6_22_cnt` est 16, soit le nombre d'heures de la fenêtre 06:00–22:00 (fin exclue).

**Conclusion :** `1` = rupture. La fenêtre métier publiée couvre les heures 6 à 21, soit 16 heures. Le même résultat (100 %) est obtenu sur `eval`.

Points d'attention :
- les heures de nuit (0–5 et 22–23) ont un taux de statut 1 de 34 à 45 %. Pour les indicateurs, la fenêtre métier 06 h–22 h est le dénominateur de référence. La journée de 24 h est exposée à part ;
- 2 092 764 des 51 152 216 heures en rupture (4,1 %) ont des ventes positives. Le statut est donc une annotation horaire, pas une mesure d'inventaire ;
- 72 773 jours ont 16 heures de rupture et des ventes positives (hors fenêtre ou heure partielle).

## 4. Distinctions conservées en Silver

| `sales_state` | Condition | Sens |
|---|---|---|
| `observed_positive` | ventes > 0, aucune rupture 06–22 h | ventes observées non censurées |
| `observed_positive_censored` | ventes > 0, ≥ 1 h de rupture | ventes observées, borne basse de la demande |
| `observed_zero_available` | ventes = 0, aucune rupture | **zéro observé** (50 438 jours en train) |
| `observed_zero_censored` | ventes = 0, ≥ 1 h de rupture | zéro censuré par la rupture (379 695 jours) |

Les autres états restent distincts : une date absente d'une série est une **observation manquante** (jamais remplacée par 0), et une ligne rejetée est **invalide** et part en quarantaine avec un code de motif. `censoring_class` ∈ {`uncensored`, `partially_censored`, `fully_censored_business_window`}.

## 5. Limites imposées par la source

- **Ventes normalisées.** Coefficient inconnu, non publié. Aucune conversion en unités physiques, en quantités d'achat ou en montant.
- **Aucun prix, coût, chiffre d'affaires, fournisseur, réception ou niveau de stock.** Le statut de rupture est binaire et ne permet pas de déduire une quantité en stock.
- **Remise = ratio**, jamais un prix monétaire.
- **Identifiants anonymisés** : aucun nom réel d'enseigne, de ville ou de produit.
- **Météo observée** : jamais utilisable comme prévision connue à l'avance.
- Une vente nulle n'est pas une rupture : 50 438 jours ont 0 vente et aucune heure de rupture.

## 6. Couverture

| Indicateur | Valeur vérifiée |
|---|---|
| Séries magasin × produit (train) | 22 939 |
| Séries complètes (770 jours) | 2 558 |
| Séries avec trous internes | 8 022 (1 449 312 jours manquants en tout ; médiane 36,1 % du span pour les séries trouées) |
| Cycle de vie des séries | 2 558 complètes ; 1 887 incomplètes sur toute la période ; 5 560 nouvelles ; 5 675 arrêtées ou suspendues ; 7 259 nouvelles puis arrêtées. La grille compte 9 793 481 cellules absentes : 1 449 312 trous internes + 4 003 557 avant la première observation + 4 340 612 après la dernière (voir `FRESHRETAILNET_LT_SERIES_RECONCILIATION.md`) |
| Jours observés par série | min 42, p5 61, médiane 236, p95 770, max 770 |
| Séries ≥ 365 jours observés · ≥ 730 | 9 090 · 3 071 |
| Dates de début distinctes · de fin distinctes | 479 · 432 |
| Lignes par date (train) | 9 177 à 11 444 (moyenne 10 220) |
| Séries eval | 10 000, toutes présentes en train et toutes terminées le 2025-07-13 ; les 42 jours précédents sont complets pour les 10 000 |
| Cycles annuels | 770 jours = 2 cycles annuels complets (2023-06-05 → 2025-06-04) + 39 jours |
