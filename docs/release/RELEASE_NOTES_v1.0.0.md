# STOKORA v1.0.0 — notes de version (proposées)

Projet académique EMSI 5e année IADM. Version de clôture : périmètre fonctionnel figé. STOKORA est un prototype vérifié
sur données réelles (FreshRetailNet-LT) avec des décisions d'approvisionnement **simulées** ; ce n'est pas une plateforme
certifiée pour la production. Rapports de référence : `reports/audits/STOKORA_RELEASE_CLOSURE.md`,
`STOKORA_FINAL_RELEASE_QUALIFICATION.md`, `STOKORA_FULL_SCALE_QUALIFICATION.md`.

## Données réelles et traitement batch

- FreshRetailNet-LT (révision épinglée `dcf72462…`, licence CC BY 4.0, attribution affichée dans l'API et l'interface).
- Chaîne Bronze / Silver / Gold sur Spark et Delta Lake : 7 869 549 observations d'entraînement, 22 939 séries ; Bronze
  à 140 581 enregistrements/s, Silver/Gold en 290 s. Données manquantes distinguées des ventes nulles ; indice de ventes
  normalisé, sans conversion en quantités ni en montants.

## Rejeu historique (streaming)

- Rejeu Kafka (SASL_SSL, ACL refusant tout par défaut) de 15 739 098 événements uniques ; 2 000 000 de doublons
  absorbés ; 0 écart de réconciliation avec Silver ; reprise après arrêt du consommateur et panne du broker.
- Déduplication par recherche limitée aux partitions de dates du lot : 5 à 7 Mo lus par lot au lieu de 931 Mo à taille
  de table comparable ; ≈ 6 000 événements/s mesurés.
- Identité immuable des événements : dates non canoniques ou impossibles et révision étrangère rejetées (correctif de
  clôture) ; ordre garanti et contrôlé par série (0 violation).

## Stockage Delta

- Compactage ciblé par partitions (`OPTIMIZE` natif, sans `VACUUM`) : 4 234 → 770 fichiers actifs sur copie complète,
  lignes identiques ; lectures historiques 2 à 2,3 fois plus rapides ; pas de gain significatif de débit du consommateur.
- Procédure opérationnelle `replay_maintenance maintain` (verrou, vérification, rapport) :
  `docs/data/REPLAY_DELTA_MAINTENANCE.md`. Non appliquée à la table de rejeu acceptée (décision du propriétaire).

## Prévision et MLflow

- Forêt aléatoire Spark MLlib, horizon 7 jours, modèle final réentraîné et journalisé dans MLflow
  (run `16a7342b5e614c38ba52cbc463d6a5f8`). Deux versions de prévision conservées : v1 émise (modèle non persisté) et v2
  reproductible.
- Évaluation externe exécutée **une seule fois** sur le split protégé (paquet figé `f0a9ab89…`) : 70 000 observations,
  10 000 séries, couverture 1,0. Forêt aléatoire v2 : MAE 0,5646, RMSE 0,9034, WAPE 0,3093, MASE 0,9590 ; meilleure que
  les références naïve, saisonnière naïve et moyenne 28 j en MAE, WAPE et MASE ; la moyenne 28 j garde un meilleur RMSE
  (0,8899) et un meilleur WAPE aux horizons 1 à 5. Aucun critère d'acceptation n'était prédéfini : pas de verdict
  d'acceptation du modèle. 48,9 % des lignes sont censurées par rupture (métriques non censurées publiées à part).

## Application

- API FastAPI (authentification, portée tenant/site/jeu de données, capacités servies seulement si validées), BFF Next.js
  16 et interface française V2/V3 : tableau de bord, ventes, stocks, prévisions, page FreshRetailNet-LT, sélection de jeu
  de données, scénarios de réapprovisionnement, validation et audit des décisions.
- Décisions : approbation/rejet persistés, double approbation et courses refusées (409), accès inter-tenant refusé,
  panne de PostgreSQL → 503 puis reprise automatique (pool de connexions). Les coûts, stocks, délais et budgets sont des
  hypothèses de scénario signalées comme simulées ; aucune commande fournisseur n'est transmise.

## Sécurité

- Images qualifiées à 0 CRITICAL / 0 HIGH (Trivy, sans suppression) : web `final-r2`, API et Spark `rd2-sec01-d2`,
  PostgreSQL, Kafka et Connect `sec01-cycle05-f1`.
- Content-Security-Policy bloquante à nonce par requête (sans `unsafe-eval` ni `strict-dynamic`), en-têtes de sécurité,
  cookies de session, CSRF, liste d'autorisation du proxy BFF. Exception documentée : `style-src-attr 'unsafe-inline'`.
- Lanceur : les tâches ponctuelles (`refresh-reporting`) s'exécutent uniquement sur l'image API qualifiée, désignée par
  son identifiant exact ; toute autre image est refusée (code 2).
- Runtime lié à un commit propre (manifeste de source), conteneurs non-root, en lecture seule, sans capacités, réseau de
  données interne sans sortie.

## Limites opérationnelles connues

- Déploiement qualifié en local (HTTP sur 127.0.0.1) ; TLS, HSTS et proxy inverse à mettre en place et valider pour tout
  déploiement distant (`docs/DEPLOYMENT_RUNBOOK.md` §9).
- Profils Airflow, Superset, Prometheus et Grafana bloqués par la politique de vulnérabilités.
- Comptes de démonstration synthétiques générés localement ; pas de fournisseur d'identité.
- Injection d'événements invalides et de collisions qualifiée sur les charges A et B, pas sur tout le rejeu complet.
