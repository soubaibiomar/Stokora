# Censure par rupture : analyse sur FreshRetailNet-LT

Statut : **analyse hôte mesurée** (DuckDB). Ce n'est pas un modèle MLlib. Le jeu eval éditeur n'a pas été lu. Protocole et plis : voir [REAL_DATA_MODEL_EVALUATION.md](REAL_DATA_MODEL_EVALUATION.md).

## 1. Trois cibles distinctes

| Cible | Définition | Observable ? |
|---|---|---|
| Ventes observées | `sale_amount` normalisé | oui |
| Demande non contrainte estimée | ventes reconstruites sur les heures en rupture, par un modèle | estimation uniquement |
| Demande latente réelle | ce qui aurait été vendu sans rupture | **non** ; jamais présentée comme vérité terrain |

Les jours sans aucune heure de rupture sur 06–22 h (`uncensored`) servent de cible de référence. Sur ces jours, les ventes observées valent la demande dans la fenêtre disponible.

## 2. Ampleur de la censure (train complet)

| Mesure | Valeur |
|---|---|
| Heures 06–22 h en rupture | 22,16 % (27 907 944 / 125 912 784) |
| Jours avec ≥ 1 h de rupture | 48,20 % |
| Jours entièrement en rupture (16 h) | 5,45 % (429 038) |
| Ventes nulles sans rupture (zéro observé) | 50 438 jours |
| Ventes nulles avec rupture (zéro censuré) | 379 695 jours |

La fiche éditeur annonce « environ 20 % » de ruptures. La mesure locale de 22,16 % des heures de la fenêtre est cohérente, mais elle repose sur la définition STOKORA, pas sur celle de l'éditeur.

## 3. Expérience contrôlée de pseudo-rupture (reconstitution de demande)

- **Population** : jours entièrement disponibles (24 statuts à 0), ventes > 0, à partir du 2025-06-02. Cela donne 124 703 jours sur 10 625 séries. La vérité terrain est la vente observée du jour, connue.
- **Masquage** : rupture simulée à partir d'une heure de coupure c ∈ {10, …, 20}, tirée de façon déterministe par `hash(store, product, dt)`. Seules les ventes des heures < c restent observées.
- **Profils** : part cumulée des ventes avant l'heure c, ajustée sur les jours entièrement disponibles **antérieurs** au 2025-06-02. Le profil est d'abord celui de la série (≥ 14 jours, ce qui couvre 109 103 jours), sinon celui de la catégorie N1.

| Méthode | MAE | WAPE | Biais relatif |
|---|---|---|---|
| Ventes censurées brutes (aucune correction) | 0,6407 | 0,3511 | −35,1 % |
| Mise à l'échelle uniforme par heure de fenêtre | 0,5331 | 0,2922 | +17,7 % |
| Profil horaire de catégorie | 0,3922 | 0,2150 | +4,8 % |
| **Profil horaire de série, sinon catégorie** | **0,3753** | **0,2057** | **+3,3 %** |

Par heure de coupure, profil de série contre brut (WAPE) :

| c | 10 | 12 | 14 | 16 | 18 | 20 |
|---|---|---|---|---|---|---|
| brut | 0,687 | 0,518 | 0,425 | 0,289 | 0,143 | 0,069 |
| profil | 0,433 | 0,299 | 0,232 | 0,162 | 0,091 | 0,056 |

Résultat mesuré : la reconstitution par profil horaire réduit l'erreur de reconstitution journalière de 41 % en WAPE (0,351 → 0,206) dans ce cadre contrôlé. Limites :
- les pseudo-ruptures sont des coupures « fin de journée » sur des jours sans rupture réelle ;
- les vraies ruptures peuvent être corrélées à une demande atypique ;
- la vérité terrain reste une vente observée, pas une demande latente.

## 4. Effet sur la prévision (validation, cibles non censurées)

| Variante d'historique (28 j) | WAPE, cibles 0 h | Biais relatif |
|---|---|---|
| MA28 brute | 0,3186 | −15,0 % |
| **MA28 sur jours disponibles uniquement** | **0,2942** | −7,8 % |
| MA28 sur ventes reconstituées (profil de catégorie, jours avec ≥ 20 % de disponibilité attendue) | 0,3462 | +15,8 % |
| MA7 brute (référence) | 0,2882 | −10,9 % |
| MA7 reconstituée | 0,3339 | +15,7 % |

Selon l'exposition historique à la rupture (cibles non censurées) :

| Historique censuré | MA28 brute | MA28 jours disponibles |
|---|---|---|
| < 20 % des jours | 0,3998 | 0,4001 |
| 20–50 % | 0,2986 | 0,2902 |
| ≥ 50 % | 0,3280 | **0,2936** |

Conclusions mesurées :
1. **Écarter les jours censurés de l'historique** améliore MA28 sur cibles non censurées : WAPE −7,7 % relatif. Le gain se concentre sur les séries très exposées (≥ 50 % de jours censurés : 0,328 → 0,294). Il est nul pour les séries peu exposées.
2. **Appliquer naïvement la reconstitution horaire à tout l'historique surestime** la demande d'environ 16 % et **dégrade** la prévision des ventes non censurées. Les deux causes possibles ne sont pas encore départagées :
   - profil de catégorie plutôt que profil de série ;
   - heures de nuit incluses dans la part disponible.

   Aucune amélioration n'est revendiquée pour cette variante.
3. La meilleure baseline globale reste MA7 brute. Une version « MA7 jours disponibles » et une reconstitution par profil de série n'ont pas encore été évaluées : ce sont les prochaines expériences, PLANNED.
4. Contre le modèle synthétique (MAE 2,9181 non censuré, 10,5988 censuré) : la dégradation se retrouve aussi sur données réelles. La WAPE MA7 passe de 0,288 (0 h) à 0,497 (8–15 h). Aucune comparaison directe de MAE n'est possible, car les échelles diffèrent.

## 5. Suite (quand le runtime sera autorisé)

1. Rejouer ces expériences en Spark sur les mêmes plis ; la parité DuckDB/Spark sera un critère d'acceptation.
2. Ajouter aux modèles MLlib (LR, RF, GBT) les caractéristiques d'exposition historique :
   - part de jours censurés ;
   - heures de rupture moyennes ;
   - MA sur jours disponibles.
3. Rapporter les erreurs par classe de censure, puis évaluer une seule fois sur l'eval éditeur, sur les lignes `stock_hour6_22_cnt == 0` (protocole de l'éditeur) **et** sur toutes les lignes.
