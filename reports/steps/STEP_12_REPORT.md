# STOKORA — STEP 12 Report (Final Integrated Qualification, Security Remediation & Academic Delivery)

- **STEP:** `STEP 12` | **Branch:** `gemini/step12` | **Base Commit:** `ccc6bc644062694fe48e051ff4a1654f3ed14320` (STEP 11 checkpoint commit)
- **Date:** `2026-12-09`
- **Verdicts:** Isolated Functional Core `PASS` | Complete Integrated Qualification `BLOCKED/PARTIAL` | `SEC-01: PARTIAL` | `Supply-chain: FAIL` | `Canonical & Production: BLOCKED`

## 1. Contexte & Correction STEP 11
Avant d'engager STEP 12, l'audit de STEP 11 a été corrigé honnêtement en `PARTIAL` (commit local `ccc6bc6`) : les DAGs Airflow vérifiaient des sorties existantes + marqueurs, les dashboards Superset étaient des coquilles publiées sans widgets graphiques et les 4 images upstream (Prometheus `v3.2.1`, Grafana `11.5.2`, Airflow `2.10.5`, Superset `4.1.1`) portaient des CVE CRITICAL/HIGH bloquantes.

## 2. Remédiation Supply-Chain (STEP 12A)
Les dernières versions stables officielles de décembre 2026 ont été téléchargées et scannées hors ligne via Trivy `0.77.0` (même base `2026-12-07`, zéro dérogation) :
- `prom/prometheus:v3.16.0`: `4C/108H -> 0C/2H` (`1` distinct `CVE-2026-78661`) — reste **BLOQUÉ** (zero-HIGH).
- `grafana/grafana:13.4.0`: `9C/143H -> 0C/9H` (`5` distincts) — reste **BLOQUÉ** (zero-HIGH).
- `apache/airflow:slim-3.4.0-python3.12`: `30C/445H -> 6C/460H` — reste **BLOQUÉ**.
- `apache/superset:6.1.0`: `32C/1896H -> 21C/876H` — reste **BLOQUÉ**.
Conformément aux règles, aucune image bloquée n'a été relancée.

## 3. Qualification Live, Parité STEP 07, Reprise & Sauvegarde (STEP 12C/12D/12E)
- Stack isolée éligible (`infra/compose/step12-demo.yml`, `scripts/stokora-demo.ps1`) : démarrage à froid `32.1s`, `878 MiB` RAM (`postgres 143.2`, `api 654.5`, `web 80.3`).
- `9/9` endpoints A01–P02 `200 OK`, cycle D01 complet (`201`, `403` analyste, `403` cross-tenant, `200` approve, `409` doublon, `200` reject, `2` entrées audit).
- Latences `N=30` : `overview p95=12.64ms`, `forecasts p95=9.37ms`, `optimize p95=732.27ms`.
- Parité gelée STEP 07 sur `stokora-spark:step09-s1` : `783` origines, `16,443` prévisions, Naive `0.86125 / 21.2327%`, Seasonal Naive `0.03000 / 0.7396%`, Moving Avg `0.73806 / 18.1955%`.
- Reprise redémarrage API : `13.56s`. Sauvegarde/restauration PostgreSQL (`pg_dump`/`psql`) : `decisions=32/32`, `audit=34/34` (`165,341 B`).
- `74/74` empreintes protégées intactes, `36/36` unit/CDC, `20/20` DECISION-01, `0` fuite Gitleaks.

## 4. Questions / Réponses Techniques (5 Q/R)
1. **Pourquoi les images Prometheus `v3.16.0` (`0C/2H`) et Grafana `13.4.0` (`0C/9H`) restent-elles bloquées malgré 0 CRITICAL ?**
   La politique de sécurité STOKORA impose zéro CRITICAL **et** zéro HIGH sans dérogation. Même 1 CVE HIGH distincte (`CVE-2026-78661` dans `golang.org/x/net v0.61.0`) maintient le blocage.
2. **Comment la démonstration académique reste-t-elle reproductible sans lancer les images bloquées ?**
   `infra/compose/step12-demo.yml` isole strictement le cœur éligible (`postgres`, `api`, `web`) pour la démonstration live, tandis que les services optionnels bloqués sont documentés séparément avec leurs preuves historiques STEP 11/12A.
3. **Quelle preuve concrète valide la reprise après sinistre locale ?**
   Un `pg_dump` logique (`165,341 B`) restauré dans une base jetable `stokora_step09_restore_check` a reproduit exactement `32/32` décisions et `34/34` lignes d'audit, et le redémarrage de `stokora-step12-api` a restauré `/health/ready 200` en `13.56s`.
4. **Pourquoi la conformité visuelle reste-t-elle `NOT VERIFIED` ?**
   Les 5 maquettes externes de référence (Inventa, Lavender, Master Minds, Orbix, Maglo) ne sont pas présentes dans le dépôt pour une comparaison côte-à-côte.
5. **Le dépôt canonique `stokora-local` ou les volumes historiques ont-ils été modifiés ?**
   Non : tous les tests ont utilisé le projet jetable `stokora-step12-demo` (`down -v`), et les `74/74` sommes SHA-256 des volumes Bronze et Stream protégés sont inchangées.

## 5. Gate Final
- **Verdict STEP 12 (Qualification Isolée + Livraison Académique EMSI) :** `PASS` (cœur éligible + documentation + 16 diagrammes `.mmd`), `BLOCKED` pour canonique/production et stack complète incluant Airflow/Superset/Prometheus/Grafana.
- **Action suivante :** Revue propriétaire avant tout commit local de `gemini/step12` (aucun commit ni push effectué).

---

## Addendum — STEP 12 Final Correction (`2026-12-09`)
- **Correction authentification démo :** Ajout de `STOKORA_DEMO_AUTH_ENABLED: "true"`, correction de `STOKORA_API_INTERNAL_URL: http://demo-api:8000` dans `infra/compose/step12-demo.yml`, alignement des champs `sites`/`datasets` dans `scripts/stokora-demo.ps1`, ajout de `Test-AuthConfig` (fail-closed) et du blocage explicite des profils sécurité-bloqués (`airflow`, `prometheus`, etc., vérifiés par 2 contrôles négatifs).
- **Qualification navigateur Chrome authentifiée (PASS) :** `401` identifiants invalides, redirection `/connexion`, login `analyst_a` (`200`) & `approver_a` (`200`), `6/6` routes BFF (`200`), CSRF `x-stokora-csrf` (`403` sans jeton), D01 `201/201`, refus analyste (`403`), approbation (`200`), rejet navigateur (`200`), conflits stale/doublon/budget partagé (`409`), audit (`200`), refus cross-tenant `SIM_B -> SIM_A` (`403`), logout + redirection, **13 captures d'écran authentifiées**, `6` viewports (`360, 390, 768, 1024, 1440, 1920` px, `0` overflow), `prefers-reduced-motion` vérifié (`0` éléments bloqués, `0` animations en cours), reprise API `11.2s`.
- **Attribution métriques P02 corrigée :** `p02_logistic_classifier` (`F1 0.8312`, `PR-AUC 0.8725`), `p02_rf_classifier` (`F1 0.8101`, `PR-AUC 0.9139`), `p02_rf_regressor` (`MAE 1.3356`).
- **Parité STEP 07 (4 tables bit-à-bit) :** `features (783)`, `forecasts (16,443)`, `labels (783)`, `coverage (16,443)` vérifiées `fresh_vs_archived_data_bit_for_bit=True` contre le volume archivé `ce12a62d…` dont les 4 sommes SHA-256 complètes correspondent exactement au contrat.
- **Diagrammes Mermaid :** `18/18` fichiers `.mmd` validés (`0` erreur de syntaxe).
