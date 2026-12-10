# Évaluation des modèles sur données réelles (FreshRetailNet-LT)

## 0. Statut

| Élément | Statut |
|---|---|
| Entraînement Spark MLlib sur FreshRetailNet-LT (régression linéaire, Random Forest, GBT ; P02 logistique et RF) | **BLOCKED** : runtime non autorisé pour les données réelles |
| Suivi MLflow d'une expérience réelle | **BLOCKED** (dépend de l'entraînement) ; aucun artefact créé |
| Baselines statistiques (dernier observé, naïf saisonnier, moyennes mobiles, moyenne historique) | **PASS** : évaluation hôte DuckDB, déterministe, sans paramètre ajusté |
| Jeu `eval` éditeur | **Verrouillé** : jamais lu par le script d'évaluation, car la sélection de modèle n'est pas terminée |
| Modèles synthétiques et artefacts figés STEP 07/08 | Inchangés |

Les métriques ci-dessous viennent de **baselines**, pas de modèles appris. Elles servent de plancher de comparaison pour une future expérience MLlib.

## 1. Protocole

- Source : split `train`, révision `dcf72462…`. Script : `tools/real_data/scripts/baseline_censoring_frn.py`. Sortie : `profiling/baseline_censoring_v1.json`.
- Plis chronologiques (horizon 1 à 7 jours) :
  - pli **A** : origine 2025-06-29, cibles du 2025-06-30 au 2025-07-06 ;
  - pli **B** : origine 2025-07-06, cibles du 2025-07-07 au 2025-07-13.
- Éligibilité : 28 jours d'historique et les 7 cibles observés. Le pli A compte 10 262 séries, le pli B 10 005.
- Aucune information future :
  - les prévisions n'utilisent que les jours ≤ origine ;
  - météo et statut de rupture des jours cibles ne sont jamais des entrées ;
  - les profils horaires de récupération sont ajustés sur des jours **antérieurs au 2025-06-02**.
- Unité : ventes normalisées par l'éditeur. **Les MAE ne sont pas comparables aux MAE synthétiques de STEP 07/08** (2,9181 non censuré, 10,5988 censuré). Les échelles diffèrent : unités simulées d'un côté, indice normalisé à coefficient inconnu de l'autre. Seuls WAPE et MASE, sans dimension, se prêtent à une comparaison qualitative, et sur des populations différentes.
- Compatibilité avec le jeu eval éditeur (vérifiée) :
  - 7 jours (2025-07-14 → 2025-07-20) immédiatement après la fin du train ;
  - 10 000 séries, avec les 42 jours précédents complets ;
  - le code de référence éditeur évalue sur les lignes `stock_hour6_22_cnt == 0`.

  Il convient donc au protocole P01 à 7 jours comme **test verrouillé final**, sans modification.

## 2. Résultats globaux

| Modèle | Pli | n | MAE | RMSE | WAPE | Biais relatif | MASE |
|---|---|---|---|---|---|---|---|
| **MA7** | A | 71 834 | 0,6147 | 0,9370 | **0,3574** | −8,2 % | **1,027** |
| MA28 | A | 71 834 | 0,6709 | 0,9937 | 0,3901 | −8,1 % | 1,139 |
| Naïf saisonnier (J−7) | A | 71 834 | 0,6861 | 1,0586 | 0,3989 | −8,2 % | 1,114 |
| MA28, jours disponibles | A | 71 834 | 0,6991 | 1,0729 | 0,4065 | +1,0 % | 1,164 |
| Moyenne historique | A | 71 834 | 0,7849 | 1,1338 | 0,4564 | −18,5 % | 1,320 |
| Dernier observé | A | 71 834 | 0,8084 | 1,2068 | 0,4700 | +12,9 % | 1,345 |
| **MA7** | B | 70 035 | 0,5960 | 0,9098 | **0,3303** | −3,3 % | **0,932** |
| MA28 | B | 70 035 | 0,6616 | 0,9645 | 0,3666 | −9,5 % | 1,048 |
| MA28, jours disponibles | B | 70 035 | 0,6882 | 1,0677 | 0,3814 | +1,1 % | 1,069 |
| Naïf saisonnier (J−7) | B | 70 035 | 0,7000 | 1,0962 | 0,3879 | −3,3 % | 1,073 |
| Moyenne historique | B | 70 035 | 0,8092 | 1,1202 | 0,4484 | −21,5 % | 1,317 |
| Dernier observé | B | 70 035 | 0,8580 | 1,3338 | 0,4754 | +19,7 % | 1,323 |

Définitions :
- MASE : moyenne par série de MAE ÷ MAE in-sample du naïf J−7 sur les 28 jours d'historique ; 0 série exclue pour échelle nulle ;
- WAPE : Σ|e| ÷ Σy ;
- biais relatif : Σ(f − y) ÷ Σy ;
- couverture : 100 % des séries éligibles reçoivent une prévision.

Baseline retenue sur validation : **MA7** (meilleure sur les deux plis, en WAPE comme en MASE). Elle n'a pas été évaluée sur le jeu eval verrouillé.

## 3. Ventilations (MA7 sauf mention)

- **Horizon** (2 plis) : MAE de 0,50 à 0,55 pour h = 1 à 5, puis 0,83 et 0,80 pour h = 6 et 7. Les deux plis partent d'un dimanche : h6 et h7 tombent donc un samedi et un dimanche, jours non ouvrés à ventes plus élevées. C'est un effet calendaire observé, non corrigé par la baseline.
- **Exposition à la rupture du jour cible** (WAPE) : 0 h → 0,288 ; 1–7 h → 0,286 ; 8–15 h → 0,497 ; 16 h → 21,1. Pour 16 h, la vente observée est quasi nulle : l'erreur reflète la censure, pas la qualité de la prévision.
- **Intermittence** (≥ 30 % de jours à 0 dans l'historique) : 2 100 points, WAPE 0,976, contre 0,335 pour les autres.
- **Catégorie N1, cibles non censurées, MA28** : WAPE de 0,239 (cat. 15) à 0,447 (cat. 25) ; catégories avec ≥ 500 points uniquement.
- **Ville, cibles non censurées, MA28** : WAPE min 0,281, médiane 0,309, max 0,343 (18 villes).

## 4. P02 : éligibilité saisonnière

- Niveau jeu : 2 cycles annuels complets. Niveau série : 3 071 séries ont ≥ 730 jours observés, 5 615 un span ≥ 2 ans.
- Pli B (10 005 séries) : 6 592 ont la semaine homologue à −364 jours complète, 4 379 aussi celle à −728 jours.
- Naïf annuel (J−364) sur les 46 521 points éligibles : WAPE 0,603, contre 0,338 pour le naïf hebdomadaire et 0,327 pour MA28 sur les **mêmes** lignes. Le niveau de l'an passé prédit mal la semaine cible.
- Conclusion : une affirmation de saisonnalité annuelle fiable n'est pas soutenue à ce stade. P02 reste partiel. Les modèles de classification (seuil expérimental de +20 %) sont BLOCKED. Il faudra les qualifier avec des identités distinctes régression / classification quand MLlib sera autorisé.

## 5. Traçabilité

| Élément | Valeur |
|---|---|
| Révision du jeu | `dcf724623c45d4b0029521297618eff1a95668ec` |
| Contrat de caractéristiques | baselines v1 (fenêtres 7 et 28 jours, J−7, J−364), défini dans le script |
| Fenêtres | historique O−27..O ; validation A et B ci-dessus ; test = eval éditeur, verrouillé |
| Environnement | hôte, DuckDB 2.0.1, CPython 3.13.15 (`tools/real_data/uv.lock`) ; pas d'image runtime |
| Durée | 16 s de bout en bout (chargement, profils, 2 plis, 8 baselines, expérience de pseudo-rupture) |
| Artefact | `data/external/freshretailnet_lt/profiling/baseline_censoring_v1.json` (local, ignoré par Git) |
| MLflow | non utilisé (aucun entraînement autorisé) |
