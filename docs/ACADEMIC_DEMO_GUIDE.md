# STOKORA — Guide de Démonstration Académique Reproductible (EMSI PFE)

> **Transparence :** Toutes les données affichées proviennent du jeu synthétique `simulator:sim-spec-v1-seasonal_ml-42` (`is_simulated=true`, période `2023-01-01` -> `2025-12-31`, date métier simulée `2025-12-24`).

## Déroulé Pas-à-Pas (Stack Éligible Isolée)
1. **Validation & Démarrage :** Exécuter `.\scripts\stokora.ps1 -Action validate` puis `.\scripts\stokora.ps1 -Action start` (~26 s, projet unique `stokora`).
2. **Vérification de disponibilité :** Vérifier les 3 conteneurs `healthy` (`stokora-postgres`, `stokora-api`, `stokora-web`) via `.\scripts\stokora.ps1 -Action status`.
3. **Provenance & Qualité :** Présenter `manifest.json` (`DATA-01`), les `74/74` empreintes protégées et les `36/36` tests de contrats/CDC.
4. **Connexion Analyste / Approbateur (`http://127.0.0.1:3012/connexion`) :** Utiliser les identifiants éphémères générés hors Git dans `%TEMP%\stokora-step12-demo.env` (ne jamais exposer de secrets dans le dépôt).
5. **Réponse A01 (Ruptures & Surstocks) :** Ouvrir *Vue d'ensemble* et *Gestion des stocks / Ruptures & surstocks* (`/api/v1/inventory/stockouts`, `/overstock`).
6. **Réponse A02 (Saisons & Événements) :** Ouvrir *Analyse des ventes / Saisonnalité* (`/api/v1/sales/seasonality`, `/events`) en soulignant *association observée / calendrier simulé*.
7. **Réponse P01 & P02 (Prévisions MLlib) :** Ouvrir *Prévisions* (`/api/v1/forecasts/weekly`, `/seasonal`) : modèle `mllib_gbt_regressor` (`MAE 3.0578`), horizons complets 7 jours, avertissements de censure de rupture, seuil saisonnier `20%`.
8. **Réponse D01 (Optimisation HiGHS) :** Configurer un budget contraint (`MAD` exact), lancer l'optimisation (`/api/v1/decisions/scenarios` + `/optimize`), inspecter les quantités entières et le statut `pending_human_approval`.
9. **Validation Humaine & Audit :** Démontrer le refus `403` pour un analyste ou un autre tenant (`SIM_B`), approuver ou rejeter en tant qu'approbateur (`200`), montrer le blocage de double approbation (`409`) et consulter le journal d'audit immuable (`/api/v1/decisions/{id}/audit`).
10. **Panne & Reprise Contrôlée :** Exécuter `.\scripts\stokora-demo.ps1 -Action recover` (reprise API en `13.56s`) et `.\scripts\stokora-demo.ps1 -Action backup` (`pg_dump` logique).
11. **Services Optionnels Bloqués Sécurité :** Présenter honnêtement les preuves STEP 11/12A (captures Chrome Grafana/Superset, logs Airflow 9/9, scans Trivy STEP 12A) en expliquant pourquoi Prometheus (`0C/2H`), Grafana (`0C/9H`), Airflow (`6C/460H`) et Superset (`21C/876H`) restent hors démonstration live tant que leurs CVE upstream persistent.
12. **Arrêt Propre :** Exécuter `.\scripts\stokora-demo.ps1 -Action stop`.
