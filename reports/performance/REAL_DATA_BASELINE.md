# Référence de performance — intégration des données réelles (FreshRetailNet-LT)

Protocole : chaque mesure est **un essai unique** (n = 1) sur le poste de développement (Windows 11, Docker Desktop), sans charge concurrente contrôlée. Aucun percentile ni intervalle n'est rapporté, car la taille d'échantillon ne le permet pas. Les durées sont des horloges murales (`date +%s` ou `time.perf_counter`). Aucune mesure Spark n'existe sur données réelles (BLOCKED).

## 1. Mesures réalisées

| Mesure | Charge | Environnement | Résultat | Statut |
|---|---|---|---|---|
| Acquisition `load_dataset` (téléchargement + génération Arrow) | 317 Mo Parquet, 7 939 549 lignes | hôte, datasets 5.2.0 | 190,05 s | PASS (n = 1) |
| Génération Arrow (sous-étape mesurée par `datasets`) | 7 869 549 lignes train | hôte | ≈ 5,7 s (barre de progression) | indicatif |
| Empreinte disque, Parquet originaux | 2 fichiers | NTFS | 317 412 985 o (hub) ; `parquet/` en liens physiques : 0 o supplémentaire | PASS |
| Empreinte disque, cache Arrow | — | NTFS | 3 391 352 711 o | mesuré ; non utilisé par STOKORA |
| Profilage complet passe 1 (cardinalités, nuls, doublons, couverture, tableaux horaires, rapprochements, domaines, hiérarchie) | train + eval complets | DuckDB 2.0.1, 4 threads, 4 Go | 33 s mur | PASS |
| Plus long contrôle unitaire de la passe 1 | désimbrication de 188,9 M positions horaires (rapprochement des ruptures) | idem | 2,89 s | PASS |
| Débit de lecture Parquet (rapprochement des ruptures, train) | 7 869 549 lignes × 2 tableaux de 24 | idem | ≈ 2,7 M lignes/s (7 869 549 / 2,888 s) | indicatif |
| Profilage passe 2 | train + eval | idem | < 30 s (non chronométré isolément) | NOT TESTED (durée exacte) |
| Baselines (2 plis, 8 baselines) + pseudo-rupture + éligibilité P02 | ≈ 20 000 séries-plis, 124 703 jours | DuckDB, 6 Go | 16 s de bout en bout | PASS |
| Régression Spark de l'adaptateur (fixture synthétique) | 108 lignes, 2 ingestions Bronze, Silver, 8 marts Gold | `stokora-spark:step09-s1`, 2 CPU, 2 Go, sans réseau | 40,4 s (dont démarrage JVM ×2) | PASS ; **aucune mesure de débit** à cette taille |
| Build image web | Next.js 16 | Docker | 16 s (couches dépendances en cache) | PASS |
| Suite fonctionnelle navigateur | 30 contrôles | Chrome headless | 20 s | PASS |

## 2. Non mesuré (et pourquoi)

| Mesure demandée | Statut | Raison |
|---|---|---|
| Ingestion Bronze, validation Silver, publication Gold réelles | BLOCKED | portail de sécurité du runtime |
| Génération de caractéristiques, entraînement, inférence MLlib | BLOCKED | idem |
| Débit du rejeu CDC historique | BLOCKED | runtime non autorisé ; rejeu non implémenté (PLANNED) |
| Latence des requêtes API sur données réelles | N/A | aucune donnée réelle servie |
| Paliers 500 / 1 000 séries / magasins complets / grande population | BLOCKED | dépendent de Spark |
| Performance frontend (LCP, INP, CLS) après ajout du sélecteur | NOT TESTED | le sélecteur est un panneau statique, sans requête réseau ; pas de nouvelle mesure Web Vitals faite |

## 3. Constats d'ingénierie

- Expansion horaire complète : 188 869 176 positions en train, soit 24 par ligne sur 100 % des lignes. Elle n'est jamais matérialisée. Les marts horaires s'agrègent directement (`posexplode` → `groupBy` ville × catégorie × heure).
- Aucune collecte vers le driver dans `import_freshretailnet.py`. Seules exceptions : un `collect()` borné, au plus 11 lignes (un par code de motif), et des `count()`.
- Partitionnement : Bronze et Silver par `source_split` (2 valeurs). `year_month` est calculé en Silver (26 valeurs en train) pour un partitionnement futur. Aucun partitionnement par magasin ou produit, à cause de la cardinalité : 1 057 magasins et 22 939 séries.
- Asymétrie de données (skew) : de 3 à 316 magasins par ville ; une jointure par ville est donc déséquilibrée. Les marts ville sont de simples agrégats et ne joignent rien.
- La réutilisation de la session Spark dans un même processus est conservée (une session par exécution) ; aucune initialisation répétée par split.
