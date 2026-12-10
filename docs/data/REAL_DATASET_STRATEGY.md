# Stratégie des jeux de données réels — V2

Mise à jour : 2026-12-09. Ce document remplace la stratégie « M5 comme source réelle principale ». Le cahier des charges approuvé reste la référence historique, inchangée. Sa clause « M5 ou équivalent » autorise ce remplacement, à condition de documenter les capacités et limites du nouveau jeu : c'est l'objet de ce document, du [dictionnaire](FRESHRETAILNET_LT_DICTIONARY.md) et de la [matrice de capacités](REAL_DATASET_CAPABILITY_MATRIX.md).

## 1. Identités indépendantes

| Identité | Rôle | Statut au 2026-12-09 |
|---|---|---|
| `freshretailnet_lt` | **Source réelle historique principale** : ventes normalisées, ruptures horaires observées, promotions, jours non ouvrés, météo | PROFILÉE : acquisition, licence et profilage PASS ; Bronze/Silver/Gold réels BLOCKED (sécurité runtime) |
| `rts_mendeley` | Source réelle complémentaire, indépendante : stocks physiques et ventes, si les champs existent | DOWNLOAD_BLOCKED : HTTP 403 lors de la tentative officielle précédente, aucun fichier déposé manuellement |
| `synthetic_demo` | Tests automatisés, oracles mathématiques, scénarios de défaillance, simulations fournisseurs/achats, démonstration reproductible | ACTIVE : seule source sélectionnable |
| `m5` | — | **ARCHIVED / RIGHTS_BLOCKED / NOT SELECTABLE** |

Le registre exécutable est [`contracts/datasets/registry.json`](../../contracts/datasets/registry.json). Une source n'est sélectionnable que si les sept portails requis sont à PASS : acquisition, licence, profilage, Bronze, Silver, publication Gold et runtime de sécurité. Voir `pipelines/adapters/dataset_registry.py`. M5 n'est jamais sélectionnable, même si son registre était modifié (test `test_m5_archived_and_hidden`).

## 2. M5 archivé

- Retiré de la feuille de route active. Aucune nouvelle démarche d'autorisation Kaggle.
- Conservés sans modification :
  - fichiers M5 déjà téléchargés ;
  - manifestes de provenance historiques et `data/manifests/m5-fixture.json` ;
  - importeurs `pipelines/adapters/m5.py` et `pipelines/batch/import_m5.py` ;
  - preuves de tests historiques.
- `require_real_m5_clearance()` lève toujours `RIGHTS_BLOCKED` (test de non-régression `test_m5_rights_gate_unchanged`). Aucun fichier M5 n'a été supprimé.

## 3. Règles de non-mélange

- Ne jamais joindre `freshretailnet_lt` et `rts_mendeley` sur les identifiants produit ou magasin. Ce sont deux enseignes distinctes et anonymisées.
- Chaque ligne porte `dataset_identity`, `is_simulated` et une unité explicite. Les ventes FreshRetailNet-LT portent `sales_unit = normalized_sales_index`.
- Pas de résultat financier ou d'optimisation multi-source. D01 n'utilise jamais FreshRetailNet-LT comme quantité d'achat.
- Les données synthétiques ne servent jamais à compléter silencieusement une donnée réelle manquante.

## 4. Usage prévu par source

**FreshRetailNet-LT :**
- analytique des ventes réelles (normalisées) ;
- ruptures et disponibilité horaires observées ;
- événements commerciaux, en association observée ;
- prévision à 7 jours ;
- recherche sur la censure par rupture.

**RTS Mendeley** (si acquis et si les champs sont vérifiés) :
- stocks physiques observés ;
- surstock selon une politique de couverture documentée ;
- prévision ;
- scénarios de réapprovisionnement en unités compatibles.

**Synthétique :**
- tests et oracles ;
- injection de défauts ;
- fournisseurs, délais et coûts simulés (`is_simulated=true`) ;
- démonstration de D01.

## 5. Portail de sécurité des données réelles

Le runtime Spark/API (`stokora-spark:step09-s1` / `stokora-api:ui-redesign-s1`) affiche 0 CRITICAL et 24 HIGH, soit 16 CVE distinctes dans les JAR embarqués :
- Jackson core et databind ;
- Guava (`spark-network-common`) ;
- Jetty http et security (`spark-core`) ;
- JLine (`hadoop-client-runtime`).

Son autorisation couvre le développement synthétique isolé uniquement. L'arrivée de données publiques réelles n'étend pas cette autorisation. Aucune exception n'a été accordée. En conséquence :
- `pipelines/batch/import_freshretailnet.py --source …` lève `SECURITY_BLOCKED` (`require_real_data_runtime_clearance()`) ;
- l'adaptateur Spark a été vérifié **uniquement** sur fixtures synthétiques, dans l'image Spark existante, sans réseau ;
- le profilage et les baselines réels ont été exécutés sur l'hôte, avec DuckDB et un environnement Python isolé. C'est une analyse, pas un entraînement MLlib.

Réévaluation de la remédiation (2026-12-09) :
- les notes de version de Spark 4.2.0 annoncent Jackson 2.21.2 ;
- les versions corrigées exigées par le scan sont 2.21.4 (CVE-2026-68494, -54512, -54513) et 2.21.7 (CVE-2026-89425, -89407, -91776, -91777) ;
- aucune version de maintenance 4.0.x/4.1.x de décembre 2026 n'a été trouvée.

Aucune preuve nouvelle ne justifie donc un nouveau cycle de remédiation ni une substitution de JAR non supportée. Le blocage reste en place.

## 6. Stratégie d'intégration (sans plateforme parallèle)

L'architecture Lambda/Medallion existante est réutilisée :
- **Bronze** : Delta, valeurs originales et provenance ;
- **Silver** : contrôles par code de motif, avec quarantaine ;
- **Gold** : marts agrégés ;
- **service** : FastAPI et Next.js.

DuckDB n'est qu'un outil de profilage hôte, sans service et sans stockage persistant partagé. L'expansion horaire complète (188 869 176 positions en train) n'est jamais matérialisée. Les marts horaires sont agrégés directement par `posexplode` et `groupBy`.

## 7. Étapes de qualification progressives

| Étape | Charge | Statut |
|---|---|---|
| 1 | Échantillon déterministe (fixture synthétique) | PASS (Spark, 5/5) |
| 2 | 500 séries | BLOCKED (sécurité runtime) |
| 3 | 1 000 séries | BLOCKED |
| 4 | Magasins complets | BLOCKED |
| 5 | Population large | BLOCKED |
| 6 | Jeu complet | Profilage hôte PASS (DuckDB, 33 s) ; Spark BLOCKED |

Les étapes 2 à 6 utilisent l'échantillonnage déterministe `pmod(xxhash64(store_id, product_id), N) < k` déjà implémenté dans `bronze_frame`.
