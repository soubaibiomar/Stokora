# Démonstration STOKORA

Soubaibi Omar et Salma Chah · EMSI Casablanca

La démonstration part d’un jeu synthétique. Les mesures FreshRetailNet-LT décrivent des ventes normalisées et des périodes de rupture. Les coûts, le stock physique, les réservations et les contraintes fournisseur de la démonstration sont simulés.

## Parcours de recette

1. Consulter le [rapport de conformité](../reports/audits/STOKORA_FINAL_CAHIER_DES_CHARGES_COMPLIANCE.md) pour identifier les scénarios qualifiés et les preuves conservées. Utiliser des ressources Docker isolées pour chaque nouvel essai.
2. Produire le catalogue d’un instantané synthétique avec `python -m pipelines.realdata.table_catalogue --bronze-root <bronze> --gold-root <gold> --dataset <identité-synthétique> --include-silver` dans le runtime Spark. La route authentifiée `/api/v1/datasets/capabilities` expose les origines et unités des champs pour les jeux autorisés.
3. Exécuter `pwsh -NoProfile -File scripts/verify_compliance_airflow.ps1 -EvidenceDirectory <répertoire-vide>`. Avec l’image Grafana qualifiée et Chromium disponible, exécuter `pwsh -NoProfile -File scripts/verify_compliance_grafana.ps1 -AirflowEvidenceDirectory <même-répertoire>`. Observer les MAE, les requêtes FastAPI, l’alerte et la reprise dans Grafana.
4. Dans l’interface de démonstration autorisée, ouvrir **Ruptures et surstocks**, sélectionner un site, lire la justification d’un risque et relever la date, les observations manquantes et les hypothèses. Exporter le CSV depuis la même vue et comparer le périmètre du fichier au filtre.
5. Dans le scénario de réapprovisionnement, saisir 12 unités prévues par jour pendant cinq jours, 15 unités de stock de sécurité et 40 unités disponibles. Avec zéro réception et réservation, le besoin de référence est de 35 unités. Les contraintes de commande et le budget peuvent modifier la recommandation finale.
6. Avec un compte approbateur, modifier la quantité dans une décision de test et saisir un motif. Relire l’historique, puis rejouer la même version pour observer le conflit. Répéter la lecture avec un autre tenant ou un compte dépourvu de l’autorisation de produit.
7. Relire dans MLflow la comparaison chronologique et le modèle candidat associé à cette exécution synthétique. La reproduction de cette démonstration conserve les artefacts de modèle et le jeu d’évaluation externe.
8. Rapprocher disponibilité, rotation, stock au coût, couverture et jours de rupture avec l’oracle inventaire. Dans Prévisions, comparer les ventes observées et les prévisions J+1 à J+7 sur les sites et produits autorisés. La référence reprend les ventes sept jours avant chaque cible. Les agrégats historiques sans tenant restent privés.

### Profil de recette avec révocation

La politique d’accès fait partie de `infra/compose/stokora.yml`. `./scripts/stokora.ps1 -Action validate` crée au besoin le fichier d’environnement et `current.json` hors Git, puis `-Action start` lance `stokora-web:current`. Choisir le répertoire avec `-PolicyDir` à la première exécution, ou STOKORA_POLICY_DIR dans le fichier d’environnement. Pour une session HTTP locale, définir `$env:STOKORA_COOKIE_SECURE = "false"` avant le lancement si le navigateur refuse les cookies `Secure`. Dans current.json, indexer les droits par tenant puis identifiant de connexion. Chaque fiche contient enabled (booléen), revoked_through (secondes Unix, initialement 0) et les listes roles, sites, products, datasets du compte, sans mot de passe. Réserver les écritures à l’administrateur.

Lors de chaque retrait ou réduction, remplacer atomiquement le fichier en avançant revoked_through à la seconde courante et en modifiant les droits ou en mettant enabled à false. Conserver ce seuil à la restauration, synchroniser les droits du compte puis se reconnecter après cette seconde. L’API relit la politique et refuse les jetons émis avant ce seuil. Tester exclusivement avec des comptes et un répertoire jetables.

## Chaîne et preuves

```mermaid
flowchart LR
    CSV[Historique autorisé] --> B[(Delta Bronze)]
    PG[PostgreSQL] --> DZ[Debezium]
    DZ --> K[Kafka]
    K --> ST[Spark Structured Streaming]
    ST --> B
    B --> Q[Contrôles qualité et quarantaine]
    Q --> S[Silver réconciliée]
    S --> G[(Delta Gold)]
    G --> BI[FastAPI et tableau de bord]
    G --> AF[Airflow]
    AF --> ML[Spark MLlib et MLflow]
    AF --> P[Prometheus via API]
    ML --> BI
    BI --> D[Décision humaine auditée]
    BI --> P[Prometheus]
    P --> F[Grafana]
```

Les étapes de parcours décrivent les observations à relever. Leur état de recette individuel figure dans le rapport. L’amélioration réelle des coûts ou des ventes requiert un pilote sur données d’entreprise.
