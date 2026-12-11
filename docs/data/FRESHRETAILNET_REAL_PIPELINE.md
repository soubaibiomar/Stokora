# STOKORA — Pipeline réel FreshRetailNet-LT (EMSI 5e année IADM)

Document technique de référence pour le traitement des données réelles FreshRetailNet-LT dans STOKORA.
Toutes les valeurs citées proviennent d'exécutions réelles dont les preuves sont conservées dans
`docs/evidence/frn-real-data-execution/` (arbre de travail principal). Les tests synthétiques sont signalés comme
tels. L'évaluation externe sur la semaine verrouillée (70 000 lignes) **n'a pas été exécutée**.

Diagrammes éditables : `docs/diagrams/frn_real_execution_flow.mmd`, `docs/diagrams/frn_replay_vs_cdc.mmd`,
`docs/diagrams/rd2_sec01_clearance.mmd`, `docs/diagrams/frn_lifecycle_hierarchy.mmd`.

## 1. Provenance et licence

| Élément | Valeur vérifiée |
|---|---|
| Source | `Dingdong-Inc/FreshRetailNet-LT` (Hugging Face) |
| Révision épinglée | `dcf724623c45d4b0029521297618eff1a95668ec` |
| Licence | CC BY 4.0 (attribution conservée dans l'API et l'interface) |
| Split d'entraînement | 7 869 549 lignes, SHA-256 `e744c537…f1e3`, 2023-06-05 → 2025-07-13 (770 jours) |
| Split d'évaluation | 70 000 lignes, SHA-256 `370ca7f9…6626`, 2025-07-14 → 2025-07-20 — **haché, jamais lu** |
| Séries / magasins / produits / villes | 22 939 / 1 057 / 576 / 18 |
| Unité des ventes | indice normalisé par l'éditeur (coefficient inconnu) — ni quantités physiques, ni chiffre d'affaires |

La source ne contient ni prix, ni coût, ni niveau de stock, ni fournisseur : aucune de ces valeurs n'est
fabriquée. Les capacités monétaires et d'approvisionnement (D01) restent « indisponibles ».

## 2. Runtime sécurisé (RD2-SEC-01)

- Spark 4.2.1, Delta Lake 4.4.1, Jetty 12.1.16 (re-shading vérifié), images `rd2-sec01-d2`.
- Scan Trivy du 2026-12-10 : **0 CRITICAL / 0 HIGH / 5 MEDIUM**, aucune suppression
  (dette suivie : `docs/security/RD2_SEC_01_MEDIUM_DEBT.md`).
- Chaîne d'approvisionnement : 88/88 empreintes SHA-256 et SHA-1 conformes, 84/84 signatures
  cryptographiquement valides ; 32 ancrées sur des fichiers KEYS d'éditeur, 52 sans ancre éditeur disponible
  (limite documentée, aucune ancre inventée).
- Autorisation : décision du propriétaire du 2026-12-10, enregistrée dans
  `contracts/security/runtime_clearance.json`. `require_real_data_runtime_clearance()` mesure le contenu réel du
  conteneur (empreinte v2 : chaque fichier sous `/opt`, la JVM et la bibliothèque standard Python) et compare
  l'empreinte aux deux empreintes approuvées.
  Toute autre image, une image modifiée, une image re-taguée, un enregistrement révoqué, affaibli ou absent
  donne `SECURITY_BLOCKED` (fail-closed, révocable).
- Delta 4.4.1 : la garde de rétention du voyage temporel reste active ; une lecture historique n'est autorisée
  que dans une session isolée, après audit de l'historique (table append-only, journaux complets, fichiers
  présents, aucune action `remove`).

## 3. Architecture Bronze / Silver / Gold

```
Parquet vérifié → [garde runtime] → sélection déterministe → Bronze (append-only, idempotent)
                → Silver (états de vente, censure, cycle de vie, hiérarchie composite) + quarantaine
                → Gold (9 marts réconciliés) → prévisions MLlib → instantané de service → API → interface
```

### 3.1 Charges de travail

Sélection stratifiée déterministe (cycle de vie × bande de rupture × bande de ventes nulles, 29 strates,
rang `xxhash64`, graine 20261210, manifeste et empreinte de sélection enregistrés).

| Charge | Séries | Observations Bronze | Débit d'ingestion | Rejeu |
|---|---:|---:|---:|---|
| A | 500 | 177 002 | 10 807 enr./s | 0 doublon (version Delta inchangée) |
| B | 1 000 | 348 386 | 19 929 enr./s | 0 doublon |
| C (complète) | 22 939 | 7 869 549 | 140 581 enr./s | 0 doublon |

Reprise après interruption : un run Bronze tué pendant l'écriture (2 fichiers Parquet, 0 commit) a été relancé ;
la table finale contient exactement les 177 002 enregistrements attendus (même somme de contrôle), les fichiers
orphelins n'étant référencés par aucun commit.

### 3.2 Silver : données manquantes ≠ ventes nulles

Une date absente n'est **jamais** convertie en vente nulle. Silver distingue :
ventes positives observées, ventes nulles observées, jours en rupture (demande censurée, borne basse),
et les trois catégories de dates manquantes (avant la première observation, internes, après la dernière).

Charge C (complète), rapprochée du profil de référence :

| Grandeur | Valeur |
|---|---:|
| Cellules de la grille séries × jours | 17 663 030 |
| Observées | 7 869 549 |
| Manquantes | 9 793 481 |
| dont internes à la vie de la série | 1 449 312 |
| avant la première / après la dernière observation | 4 003 557 / 4 340 612 |
| Cycle de vie (complète / avec trous / introduite / arrêtée / introduite puis arrêtée) | 2 558 / 1 887 / 5 560 / 5 675 / 7 259 |
| Jours partiellement censurés / entièrement en rupture | 3 363 759 / 429 038 |

Hiérarchie : l'identifiant de niveau 3 `161` apparaît sous deux parents. Les chemins composites
`3/13/37/161` (5 produits) et `3/23/59/161` (3 produits) restent distincts ; aucun produit n'a deux chemins,
donc aucun double comptage.

### 3.3 Gold

Neuf marts (magasins, produits, chemins de catégories, séries, villes, catégories, mois, ventes journalières,
profils de demande) sont réconciliés indépendamment avec Silver (lignes, ventes, jours de rupture) ;
la republication produit des empreintes identiques.

## 4. Prévision à 7 jours (Spark MLlib)

Protocole (contrat d'évaluation) : fenêtre d'historique 28 jours, horizon 7 jours, origines de validation
2025-06-29 (pli A, sélection) et 2025-07-06 (pli B, confirmation). Les variables à l'origine C n'utilisent que
les lignes datées ≤ C ; les jours en rupture sont exclus des étiquettes d'entraînement (demande censurée).
Références déterministes : naïf (J-1), naïf saisonnier (J-7), moyenne mobile 28 jours. Modèles : GBT et forêt
aléatoire à paramètres fixés à l'avance (aucun réglage). Sélection par WAPE du pli A uniquement.

Charge complète C (10 262 séries évaluées au pli A, 10 005 au pli B ; une série n'est évaluée que si ses
7 jours cibles sont observés) :

| Pli | Méthode | MAE | RMSE | WAPE | MASE |
|---|---|---:|---:|---:|---:|
| A | Moyenne mobile 28 j (meilleure référence) | 0,6709 | 0,9937 | 0,3901 | 1,2120 |
| A | GBT | 0,6236 | 1,0129 | 0,3625 | 1,0646 |
| A | Forêt aléatoire (retenue) | 0,6151 | 0,9715 | 0,3576 | 1,0590 |
| B | Moyenne mobile 28 j | 0,6616 | 0,9645 | 0,3666 | 1,1658 |
| B | GBT | 0,6212 | 1,0148 | 0,3442 | 1,0382 |
| B | Forêt aléatoire | 0,6075 | 0,9574 | 0,3366 | 1,0275 |

Lecture honnête : la forêt aléatoire améliore le WAPE d'environ 8,3 % (pli A) et 8,2 % (pli B) par rapport à la
meilleure référence ; le **GBT a un RMSE moins bon que la référence** sur les deux plis ; pour les séries
« complètes », l'écart de WAPE est marginal (0,2953 contre 0,2979 au pli B).

MLflow (magasin de fichiers privé) : 30 runs (3 charges × 2 plis × 5 méthodes) avec révision, empreintes source,
manifeste de charge, graines, commit source, identifiants d'images et empreinte runtime ; chaque run est relu et
comparé aux valeurs journalisées.

## 5. Rejeu historique Kafka et CDC réel (architecture Lambda)

Voir `docs/diagrams/frn_replay_vs_cdc.mmd`. La couche batch (Bronze/Silver/Gold) et la couche vitesse coexistent.
Deux chemins distincts alimentent la couche vitesse :

- **CDC réel** : PostgreSQL (WAL logique) → Debezium (Kafka Connect, mTLS) → Kafka SASL_SSL → Spark Structured
  Streaming. Il porte des transactions **synthétiques** ; requalifié de bout en bout sur le runtime d2 le 2026-12-10.
- **Rejeu historique** : chaque observation Silver FreshRetailNet-LT est réémise en deux événements
  `historical_observation` v1 (vente journalière, disponibilité horaire), opération `r`, identifiant SHA-256
  déterministe. Ce n'est **pas** un CDC : aucune commande, réception, prix, montant ou stock n'est produit.

Consommateur : Structured Streaming, `maxOffsetsPerTrigger` = 40 000 (contre-pression), point de contrôle durable,
validation de chaque enregistrement (codes de quarantaine), déduplication intra-lot, rejet des collisions
d'identifiant, `MERGE` insert-only sur `event_id` exécuté sur la session du micro-lot.

Incident et correction : la première exécution (2026-12-10) s'arrêtait au deuxième micro-lot, le module Python
`delta` n'étant pas présent dans l'image qualifiée ; la correction remplace l'API Python par un `MERGE` SQL, sans
modifier l'image. Un test multi-lots (fixture synthétique) reproduit l'échec puis valide la correction.

| Charge | Événements attendus (2 × lignes Silver) | Validés | Scénarios | Statut |
|---|---:|---:|---|---|
| A | 354 004 | 354 004 | 3 publications (708 008 doublons absorbés), 6 rejets en quarantaine, collision réelle rejetée, arrêt du consommateur (reprise 278 s), panne du broker (reprise 120 s), décalage 0, 0 écart avec Silver | PASS |
| B | 696 772 | 696 772 | arrêt du consommateur (reprise 320 s), décalage 0, 0 écart | PASS |
| C | 15 739 098 | 15 739 098 | consommateur v2 : 17 739 098 enregistrements (publication complète + 2 000 000 doublons), arrêt du consommateur et panne du broker repris, décalage 0, 0 clé manquante ou en trop, 0 écart de valeur ; 6 702 év./s | PASS (2026-12-11) |

Première qualification (2026-12-11 matin) : rejeu borné A et B ; le rejeu complet C a été qualifié après l'optimisation décrite en 5.1. L'injection d'invalides et de collisions a été qualifiée sur A/B et n'a pas été répétée à pleine volumétrie.

### 5.1 Optimisation de la déduplication (consommateur v2, 2026-12-11)

Diagramme : `docs/diagrams/frn_replay_consumer_v2.mmd`. Mesure avant correction (gestionnaire figé, 40 lots de 40 000
événements réels) : chaque micro-lot relisait la table des événements au moins cinq fois ; les octets Delta lus par lot
passaient de 28 Mo à 931 Mo quand la table atteignait 1,6 million de lignes (coût linéaire en la taille de la table).

Principe retenu : l'identifiant d'un événement hache sa date métier ; un doublon ou une collision se trouve donc toujours
dans la même partition de date que l'original. La table est partitionnée par `business_date` et la recherche de chaque lot
est restreinte aux dates qu'il contient (élagage de partitions vérifié dans le plan d'exécution). Résultat mesuré sur les
mêmes lots : 5 à 7 Mo lus par lot, indépendamment de la taille de la table ; 6 175 événements/s avec des lots de
200 000 événements. Insertion par ajout Delta idempotent ; un lot rejoué après panne n'ajoute rien.

Requalification avec v2 : A (3 publications, 1 062 018 enregistrements) → 354 004 événements uniques, 708 008 doublons
absorbés, 6 rejets, collision rejetée ; B → 696 772 ; arrêt du consommateur et panne du broker repris ; aucun écart avec Silver.

## 6. Service des données et interface

- **Instantané de service** : JSON borné construit uniquement depuis les tables Gold publiées et le rapport de
  prévision (C : 970 Ko, SHA-256 `0c4f6076…`), publié atomiquement (fichier adressé par contenu puis remplacement
  atomique du manifeste). L'API ne lance pas Spark pour ces lectures.
- **API** `/api/v1/frn/{overview,sales/daily,rankings,forecasts}` : principal authentifié, portée de jeu de données,
  chaque capacité servie seulement si le registre la déclare PASS ; hachage, motif de nom et version vérifiés
  (instantané absent, corrompu, incompatible ou clearance révoquée → 503). 42/42 tests.
- **Interface** : page française `/donnees-reelles`, accessible depuis la navigation et depuis le menu des sources
  (uniquement si le serveur confirme la disponibilité). Recette navigateur sur pile intégrée réelle : 31/31
  (bureau 1440, tablette 768, mobile 390, clavier, mouvement réduit, états d'erreur) et 36/36 pour le menu.

## 7. Mesures de performance

| Étape | Mesure réelle |
|---|---|
| Bronze C | 140 581 enregistrements/s |
| Silver/Gold C | 290 s (publication), 320 s (republication identique) |
| Prévisions C | 386 s, dont 47,5 s (GBT) et 37,2 s (forêt aléatoire) d'ajustement au pli A |
| Rejeu | publication 9 982 – 17 813 év./s ; consommation 2 189 – 2 833 év./s |
| Export de l'instantané | 46 – 48 s |

## 8. Sécurité opérationnelle

- Empreinte runtime v2 (2026-12-11) : la v1 ne hachait que les métadonnées `RECORD` des paquets Python ; un fichier
  `.py` modifié restait autorisé (démontré). La v2 hache le contenu réel de chaque fichier sous `/opt`, de la JVM et
  de la bibliothèque standard Python ; le fichier modifié est désormais bloqué.
- Broker de rejeu isolé : SASL_SSL, identités producteur/consommateur séparées, ACL refusant tout par défaut,
  réseau interne sans port publié, secrets générés à l'exécution et jamais journalisés.

## 8bis. Reproductibilité du modèle et évaluation finale

- Le modèle réentraîné qui a émis la prévision de la semaine verrouillée le 2026-12-10 n'avait pas été persisté. Un
  réentraînement contrôlé (configuration figée, graine 42) est désormais journalisé dans MLflow avec la somme de contrôle
  de son artefact. Deux réentraînements indépendants donnent des prédictions identiques ; elles diffèrent légèrement de la
  prévision émise (écart absolu moyen 0,070 pour une moyenne de 1,84 ; corrélation 0,981), cause la plus cohérente :
  l'échantillonnage bootstrap de la forêt aléatoire dépend du partitionnement de l'entrée. Les deux versions sont conservées.
- Le paquet d'évaluation finale est figé (prévisions, références, code, contrat, empreintes). Son exécution sur le split
  verrouillé est refusée tant que le propriétaire ne l'a pas autorisée pour ce paquet exact ; le split n'a pas été ouvert.

## 8ter. Autorisation du runtime : rôle, configuration et source

Le traitement réel exige le rôle `spark`, une configuration d'exécution approuvée (racine en lecture seule, aucun
privilège supplémentaire, aucune capacité, utilisateur non root) et un code source identique au manifeste d'un commit
propre, rehaché dans le conteneur. Une image dont le contenu équivaut à un autre rôle, un fichier source modifié ou une
configuration plus permissive sont refusés.

## 9. Limites

- Indice de ventes normalisé : aucune conversion en quantités ou en montants.
- Prévisions évaluées sur deux plis internes ; l'évaluation externe (semaine verrouillée) reste à exécuter selon
  le protocole contrôlé.
- Les jours en rupture sous-estiment la demande ; les métriques sont aussi publiées sur les cibles non censurées.
- 52 artefacts signés sans ancre de clé publiée par l'éditeur (vérification limitée à la signature et au hachage).
- Rejeu complet C non qualifié ; le modèle réentraîné pour la semaine verrouillée n'est pas journalisé comme artefact.
- Le code applicatif monté (`/src`) est lié à chaque exécution par son commit, mais n'entre pas dans l'empreinte du runtime.
