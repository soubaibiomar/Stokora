# Démonstration STOKORA

Soubaibi Omar et Salma Chah · EMSI Casablanca

La démonstration part d’un jeu synthétique. Les mesures FreshRetailNet-LT décrivent des ventes normalisées et des périodes de rupture. Les coûts, le stock physique, les réservations et les contraintes fournisseur de la démonstration sont simulés.

## Parcours de recette

1. Consulter le [rapport de conformité](../reports/audits/STOKORA_FINAL_CAHIER_DES_CHARGES_COMPLIANCE.md) pour identifier les scénarios qualifiés et les preuves conservées. Utiliser des ressources Docker isolées pour chaque nouvel essai.
2. Produire le catalogue des tables d’un instantané synthétique. Depuis la racine, exécuter `python -m pipelines.realdata.table_catalogue --bronze-root <bronze> --gold-root <gold> --dataset <identité-synthétique> --include-silver` dans le runtime Spark. Vérifier la version des entrées, le schéma physique, les responsabilités et le statut de publication.
3. Exécuter `pwsh -NoProfile -File scripts/verify_compliance_airflow.ps1 -EvidenceDirectory <répertoire-vide>`. Avec l’image Grafana qualifiée et Chromium disponible, exécuter `pwsh -NoProfile -File scripts/verify_compliance_grafana.ps1 -AirflowEvidenceDirectory <même-répertoire>`. Observer les MAE, les requêtes FastAPI, l’alerte et la reprise dans Grafana.
4. Dans l’interface de démonstration autorisée, ouvrir **Ruptures et surstocks**, sélectionner un site, lire la justification d’un risque et relever la date, les observations manquantes et les hypothèses. Exporter le CSV depuis la même vue et comparer le périmètre du fichier au filtre.
5. Dans le scénario de réapprovisionnement, saisir 12 unités prévues par jour pendant cinq jours, 15 unités de stock de sécurité et 40 unités disponibles. Avec zéro réception et réservation, le besoin de référence est de 35 unités. Les contraintes de commande et le budget peuvent modifier la recommandation finale.
6. Avec un compte approbateur, modifier la quantité dans une décision de test et saisir un motif. Relire l’historique, puis rejouer la même version pour observer le conflit. Répéter la lecture avec un autre tenant ou un compte dépourvu de l’autorisation de produit.
7. Relire dans MLflow la comparaison chronologique et le modèle candidat associé à cette exécution synthétique. La reproduction de cette démonstration conserve les artefacts de modèle et le jeu d’évaluation externe.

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
