# STOKORA — Recette du cahier des charges

**Verdict PARTIAL.** F08, F11, F12 et R08 passent en recette locale. F01, F10, R04 et R09 restent partiels. Le parcours Airflow–MLflow–Grafana est synthétique. La preuve FreshRetailNet conservée couvre 500 séries d’entraînement.

Soubaibi Omar et Salma Chah · EMSI Casablanca

## Référentiel et périmètre

La version approuvée contient les exigences F01–F12 obligatoires et F13–F14 souhaitables. La recette reprend R01–R09. La [matrice initiale](../compliance/C01_TRACEABILITY_MATRIX.md) conserve la trace des besoins. Le [rapport précédent](../compliance/CONTINUATION_REPORT.md) regroupe les 40 tests ciblés et leurs limites. Le support pédagogique interne cité dans le cahier n’était pas disponible.

La branche `compliance/cdc-full` part de `e9e2f701ab024b336daa20262014e95d4636c89d`, référence de v1.0.0. Les jalons locaux vérifiés sont `1fade8584b0915cd5b40deed083808915f935e68` pour le catalogue et la télémétrie, `09cca951581d69ad09f284767effcee603c8bb11` pour le DAG et `128a16c2ef0a6a74f39cfff7a0ba9a2f5f8928f0` pour les fonctions et la recette synthétiques. Le dépôt distant, les modèles acceptés et le lot d’évaluation externe ont été préservés.

## Exigences fonctionnelles

| ID | Priorité | Verdict | Trace et preuve |
|---|---|---|---|
| F01 Centralisation | M | PARTIAL | `pipelines/batch/import_business_sim.py`, `import_freshretailnet.py`, catalogue Bronze/Gold synthétique. La consolidation opérationnelle utilise des stocks, coûts et fournisseurs simulés. FreshRetailNet fournit des observations normalisées. |
| F02 Transactions | M | PASS | `infra/docker/service.py`, `pipelines/streaming/consume_cdc.py`. INSERT, UPDATE et DELETE PostgreSQL, huit reçus Kafka et Delta Bronze sur le réseau de recette. |
| F03 Provenance brute | M | PASS | `pipelines/streaming/merge_bronze.py`, `pipelines/gold/publish.py`. Reçus, opérations, identifiants de source et preuve de répétition stable. |
| F04 Qualité | M | PASS | `pipelines/quality/freshretailnet.py`, DAG synthétique. Dates mal formées, doublons et hiérarchies contradictoires testés. Dix contrôles GX et la réconciliation Gold passent sur 177 002 observations réelles d’entraînement. |
| F05 Consolidation | M | PASS | `pipelines/gold/publish.py`. Les révisions historiques donnent 6 → 4 → 6 unités. Les trois identités d’instantané restent stables au rejeu. |
| F06 Prévisions | M | PASS | Preuve antérieure réutilisée, `pipelines/ml/step08`. Évaluation chronologique et références MLflow dans [la qualification STEP 08](RD2_SEC_01_FINAL_REMEDIATION.md). |
| F07 Alertes | M | PASS | `services/api/compliance_kpis.py` et écran Ruptures et surstocks. Le fixture Spark démontre la séparation des jours manquants et les explications. La recette navigateur ouvre l’écran et interroge les alertes authentifiées. |
| F08 Réapprovisionnement | M | PASS | Huit tests ciblés couvrent les 35 unités, la date, les réservations et les avertissements. R06 couvre la modification persistante. |
| F09 Décisions humaines | M | PASS | `services/api/decision_store.py`, migration et écran Décisions. La recette navigateur modifie une décision, vérifie l’état après rechargement et reçoit un conflit HTTP 409 au rejeu. Acceptation et rejet couverts par les preuves conservées. |
| F10 KPI | M | PARTIAL | `services/api/compliance_kpis.py`, `services/api/serving.py`. Durée des ruptures, statistiques de décisions et oracles Spark. Le rapprochement de tous les indicateurs depuis l’écran reste à certifier. |
| F11 Orchestration | M | PASS | Airflow exécute ingestion, qualité, publication, variables, entraînement et comparaison, MLflow et rapport. Deux succès et un échec avec relance bornée. |
| F12 Surveillance | M | PASS | Grafana provisionné et authentifié, mesures de l’API et du DAG, alerte de panne et reprise. |
| F13 CSV | S | PARTIAL | `services/api/compliance_routes.py` et proxy web. Tests de neutralisation et de filtrage passés. Le CSV de recommandations inclut la décision vérifiée. Le téléchargement du CSV des alertes reste hors de la recette navigateur. |
| F14 Autorisations | S | PARTIAL | `services/api/auth.py`, `serving.py`, `forecast_serving.py`, `decision_store.py`. Isolation cache Delta et accès PostgreSQL obtenus. Révocation immédiate des jetons déjà signés et projections analytiques partagées restent à qualifier. |

## Technologies et exigences de qualité

| Bloc | Verdict | Justification |
|---|---|---|
| PostgreSQL, Kafka, Debezium, Spark Structured Streaming | PASS | Transaction réelle avec connecteur, topic et consommation `availableNow` en recette isolée. |
| Delta Lake, Spark SQL, Bronze/Silver/Gold | PASS | Publications et lignage Delta observés. Catalogue de 22 tables et vues synthétiques, dont huit Silver. |
| Great Expectations | PASS | GX exécuté dans le DAG sur un résumé borné du manifeste Bronze. Le fixture FreshRetailNet vérifie séparément la porte qualité. |
| Spark MLlib, feature engineering, MLflow | PASS | Qualification historique STEP 08. Aucune nouvelle lecture de l’évaluation externe. |
| Airflow | PASS | Image 0 / 0. Deux parcours de sept tâches et un échec avec relance en mode local `dags test`. |
| Prometheus | PASS | Requêtes observées, disponibilité 1 → 0 → 1 et alerte résolue. Portée limitée au service API isolé. |
| Grafana | PASS | Image Prometheus sans Tempo 0 / 0. Provisioning, authentification, mesures et reprise démontrés. |
| Tableau de bord équivalent BI | PARTIAL | FastAPI et Next.js, écrans d’analyse et de décision. La qualification de l’ensemble du périmètre reste ouverte. |
| Docker Compose, Git, générateur et guide | PASS | Projets de test isolés et commits locaux ciblés. [Guide de démonstration](../../docs/STOKORA_COMPLIANCE_DEMO.md). |
| NiFi, Iceberg et MinIO | NOT APPLICABLE | PostgreSQL/Debezium et Delta Lake satisfont les choix alternatifs pertinents. MinIO demeure hors du besoin. |

Le rejeu conserve les résultats, les erreurs de qualité sont explicites et les recommandations affichent les hypothèses. Les exports et lectures exigent l’autorisation appropriée. Le catalogue publie les schémas physiques Gold et les versions Bronze référencées par le manifeste. Les huit schémas Silver sont dérivés des versions Bronze épinglées. Le catalogue réel et la rétention restent partiels. Aucune certification de conformité à la loi 09-08 ou au RGPD n’est revendiquée. Une analyse spécifique demeure requise avant tout traitement de données personnelles.

| Qualité non fonctionnelle | Verdict | Mesure ou limite |
|---|---|---|
| Rejouabilité, erreurs et cohérence | PASS | Offset zéro sans nouveau commit, calendrier corrigé et refus Airflow propagé. |
| Lisibilité et incertitude | PASS | Le navigateur présente alertes et décision; la formule de réapprovisionnement rend visibles les réservations et avertissements. |
| Identités, rôles et secrets | PARTIAL | Refus de lecture et d’écriture observés, scans Gitleaks des jalons sans finding. Révocation immédiate et projections restantes à vérifier. |
| Provenance et audit | PARTIAL | Provenance CDC, manifeste Bronze→Gold, catalogue et historique humain. Catalogue synthétique Bronze/Silver/Gold démontré. Catalogue réel et provenance par champ restent ouverts. |
| Contraintes de ressources | PARTIAL | Pic cgroup CDC de 1 060 945 920 octets à la première consommation et 1 659 011 072 au rejeu depuis zéro. Pas de campagne de charge complète pour la recette. |
| Déploiement local reproductible | PARTIAL | Compose, profils isolés et scripts de recette vérifiés. Grafana passe la recette isolée. Le scheduler Airflow durable reste à qualifier. |
| Protection des données personnelles | NOT APPLICABLE | Les parcours de recette utilisent des fixtures synthétiques ou des observations anonymisées. Une analyse reste requise avant des entrées personnelles. |

## Recette

| ID | Verdict | Preuve |
|---|---|---|
| R01 Historique et nouvelle vente | PASS | `final-cdc-generate.log`, `final-cdc-pipeline.log`, `final-cdc-oracle.log`. Provenance CREATE/UPDATE en Silver et trois unités SIM_A dans Gold pour chacun des trois instantanés. |
| R02 Réinjection | PASS | `final-cdc-replay.log` et `final-cdc-offset-zero.log`. Rejeu depuis un autre checkpoint, huit reçus lus, `committed=false`; l’oracle contrôle les trois versions Gold sans inflation. Périmètre du rejeu Kafka à offsets identiques. |
| R03 Incohérence volontaire | PASS | `continuation-quality-test.log`, révision de calendrier mal formée dans `final-cdc-pipeline.log` et refus de périmètre du DAG dans `final-airflow-dag-retest.log`. |
| R04 KPIs métier | PARTIAL | Oracle Spark, rapports STEP 09 et résultats de recette navigateur dans les preuves locales. |
| R05 Modèles et baseline | PASS | [Qualification chronologique STEP 08](RD2_SEC_01_FINAL_REMEDIATION.md). Preuve conservée. |
| R06 Modification et justification | PASS | Exemple 35 unités, preuves DB et API, modification persistante et refus du rejeu dans le navigateur. |
| R07 Acceptation et rejet historisés | PASS | [Qualification fonctionnelle existante](FINAL_ACCEPTANCE.md) et preuves SQL de la décision. Les tests du nouveau parcours se limitent aux modifications et aux refus. |
| R08 Airflow et Grafana | PASS | MLflow vérifié indépendamment. Grafana affiche les mesures de cette exécution et observe disponibilité 1 → 0 → 1 et alerte déclenchée puis résolue. |
| R09 Isolation des droits | PARTIAL | PostgreSQL, fixtures API, cache Spark et contrôles de recette navigateur. Le périmètre réel et les permissions de toutes les projections restent ouverts. |

## Images et sécurité

Trivy 0.77.0, base du 11 décembre 2026. Les nombres indiquent CRITICAL / HIGH. La réussite du scanner et le verdict de sécurité sont indépendants. Les rapports détaillés restent dans les preuves locales.

| Image | Identité exacte | Résultat |
|---|---|---|
| Airflow officiel slim 3.4.1 | `sha256:905da62be50f8121ff4ee61efd567bf196ac575dd86f5fce487fdb53ef06f4f8` | 3 / 120. Trois CRITICAL et 119 HIGH proviennent de Debian. Le HIGH Python vient de setuptools. Airflow core, providers et binaires Rust ne contribuent pas au total bloquant. |
| Airflow minimal Bookworm | `sha256:cb7b196c2ecb252cbe600813e1768e34bcc94aa82b64211caf79f1ffbdd3e54a` | 2 / 69. Échec au seuil Debian malgré l’installation cohérente. |
| Airflow minimal Ubuntu | `sha256:b66070a8f48653587f43ee53bfb9fa57466c7f0bca811289cc2eb5e6c86a2e94` | 0 / 0. Contraintes officielles, `pip check` et CLI vérifiés. |
| Airflow avec Spark | `sha256:e2ed51a4374f5cab370f1eeb49507c3d7deae4cc6eb53aa647bc0e8c2cfdae70` | 0 / 0. DAG réellement exécuté. |
| Grafana Ubuntu d’origine | `sha256:65d9af843625316b85b9cb89aad4c70f12db7238630a1cc7e66a20fc94205855` | 0 / 4. Deux entrées glibc et deux Tempo. |
| Grafana Ubuntu glibc corrigé | `sha256:07cc67ecebef746ee58f1480f5ed0a3c33e26be87d6bd83480cebf9b2b5b5fe2` | 0 / 2. Les dépendances Tempo restent bloquantes. |
| Grafana Prometheus | `sha256:e9f47461bb35671eb945cbc5eddab69cc1010b666743bc1ccda0d23fa247dbf1` | 0 / 0. Image exacte exécutée, sans Tempo. |
| Spark | `sha256:2b9e13adfe9fb4d80b445d62ae9cacfddce307189d1c5913eb05dbd735d692b7` | 0 / 0. Scan conservé du 10 décembre, clearance revérifiée. |
| API | `sha256:35a7faf44501dfddb338cc5b39a823c1469bc9a09ec049fba2cb3ad126612dc6` | 0 / 0. Scan conservé du 10 décembre, clearance revérifiée. |
| Prometheus 3.13.6 | `sha256:d1216f0e872762b73e7039e6aab3f1f554b1afe7eb2cc2c8ac69bbce757ef0dd` | 0 / 0. Deux binaires inspectés, collecte et reprise vérifiées. |
| PostgreSQL CDC | `sha256:25ab9d9a690aa8c5d2a2d7e026670d459cf597543291ea47f33ede0e96f444fd` | 0 / 0. |
| Kafka CDC corrigé | `sha256:a7a6332fa1459b83603d29dc357921711eca4d75a2e074e90fdb4373989e6997` | 0 / 0 après correctifs Alpine Python et SQLite. |
| Connect CDC corrigé | `sha256:7f797fed08adcd0b4533145f7faf90e2512bb7020a3ac0997234fd06a9a873ca` | 0 / 0 après les mêmes correctifs. |
| Web de recette | `sha256:944b8444e2662f2c0b91cbd7530a161505ba9aaeedde882f4651d2f5d493961e` | 0 / 0. Déployé en boucle locale avec données synthétiques. |

Ubuntu corrige `CVE-2026-136270` dans `libc-bin` et `libc6` en version `2.39-0ubuntu8.13`. Les versions installées étaient `2.39-0ubuntu8.12`. Le plugin Tempo embarque `v1.5.1-0.20260910130453-bcfe9f230c1d`. Les correctifs de `CVE-2026-21728` sont disponibles dans Tempo 2.8.4, 2.9.2 et 2.10.2. Tempo 2.10.3 corrige également `CVE-2026-28377`. Tempo est autonome depuis Grafana 13.2. STOKORA utilise uniquement Prometheus. Le Dockerfile épingle Grafana Ubuntu 13.4.0 et glibc corrigée, retire le répertoire Tempo et recopie le système final dans une couche sans ce plugin. Les images avec Tempo restent au-dessus du seuil. Les versions du plugin autonome nécessiteraient une qualification distincte. Les règles du scanner sont inchangées. [Catalogue Grafana](https://grafana.com/grafana/plugins/tempo/) · [Documentation Tempo](https://grafana.com/docs/grafana/latest/datasources/tempo/) · [Versions du plugin](https://github.com/grafana/grafana-tempo-datasource/releases) [Ubuntu USN-9730-1](https://ubuntu.com/security/notices/USN-9730-1) · [Grafana Tempo 21728](https://github.com/grafana/grafana/issues/134857) · [Grafana Tempo 28377](https://github.com/grafana/grafana/issues/134858)

## Exécutions et livrables

- `scripts/verify_compliance_monitoring.ps1` a observé deux erreurs HTTP et trois échantillons de durée. L’alerte de panne s’est déclenchée et s’est résolue après relance. Premier essai corrigé après identification d’une sonde héritée.
- `scripts/verify_compliance_airflow.ps1` reprend le fixture du journal `final-airflow-dag-retest.log`. Deux exécutions réussies, identifiant Gold identique, `written=false` au rejeu. Une exécution a rejeté l’espace de travail, tenté une relance et bloqué les tâches en aval. Le premier essai a publié les données, puis l’option de rendu a échoué faute de Graphviz. La recette a été reprise sans cette option.
- `tests/integration/lambda/check_table_catalogue.py` a associé le véritable manifeste d’un Gold synthétique à 14 tables et rejeté une identité réelle. Les vues Spark ont été construites avec les fonctions de production.
- La commande `stokora generate` dans PostgreSQL a inséré des événements, puis exécuté un UPDATE et un DELETE. `stokora pipeline` dans Spark a transformé les huit reçus en sept mutations et un tombstone. `python -m pipelines.streaming.consume_cdc --once --replay` a relu les huit reçus depuis offset zéro sans commit. Les preuves sont conservées hors Git.
- La commande `node scripts/ui/compliance_acceptance.mjs <browser.env>` a effectué la modification, relu la décision après rechargement, vérifié HTTP 409 au rejeu, puis vérifié le CSV, la page de risque, trois points de terminaison et les refus de lecture et de modification. `final-browser-verified.log` contient les résultats. Le montage de cette API contenait uniquement le code et le fixture synthétique STEP 09.
- Rapport Markdown, dossier PDF de 20 pages, guide de démonstration avec Mermaid et [source des 11 diapositives](../../docs/STOKORA_COMPLIANCE_SLIDES.tex) livrés. Les PDF sont conservés dans le dossier académique des preuves locales. La [fiche de contributions](../../docs/STOKORA_CONTRIBUTIONS.md) attend les attributions et les signatures des auteurs. Le guide privé conserve les extraits v1.0.0 et documente les ajouts de recette.
- Le gate a généré les manifestes Spark/API, 74 fichiers au commit `04c75fa857ca54f5032ab29739caeb667efae06c`, SHA de contenu préfixé `59d023651d59179e`. Le premier essai a identifié l’absence du module Python Delta dans l’image. Le remplacement par la commande SQL de lecture de l’historique a passé un test Delta ciblé, avant régénération des manifestes.
- Le job réel a monté seulement le sous-répertoire Bronze A500 en lecture seule et validé chaque ajout du journal comme partition `train`. Le job Spark isolé a conservé **177 002 lignes**, zéro quarantaine, zéro clé perdue et dix contrôles GX PASS. Les neuf agrégats Gold se réconcilient. Publication mesurée à **85,271 s**, sans rejeu Gold dans ce passage. Les sorties sont restées dans le stockage temporaire, avec un montage limité aux observations d’entraînement. `final-frn-train-only-retest.log`
- Les images candidates n’ont pas été promues. La qualification finale reste suspendue tant que les critères obligatoires restent ouverts.

## Clôture ciblée Airflow et Grafana

Les nouvelles preuves `blockers-*` se trouvent dans `docs/evidence/compliance-cdc/` du dépôt d’origine.

| Commande ou contrôle | Verdict | Résultat observé |
|---|---|---|
| `pwsh -NoProfile -File scripts/verify_compliance_airflow.ps1 -EvidenceDirectory <répertoire-vide>` | PASS | Exit 0. Deux exécutions en 126,834 s et 72,197 s. Même instantané Gold `5f6f519c…`, rejeu `written=false`. Espace interdit, une seule relance, échec attendu avant toute tâche aval. `blockers-airflow.log` |
| `/usr/bin/python3 tests/integration/ml/check_airflow_mlflow.py` dans l’image Airflow/Spark isolée | PASS | Exit 0. Run `593ff1f2261e4eedabe9f1cf5288e72f` FINISHED, paramètres, métriques et comparaison JSON relus, modèle Spark de 64 fichiers rechargé. Résultats montés en lecture seule. `blockers-mlflow-final.log` |
| `pwsh -NoProfile -File scripts/verify_compliance_grafana.ps1 -AirflowEvidenceDirectory <sorties-Airflow>` | PASS | Exit 0. Deux refus HTTP 401, sept panneaux, MAE visibles. Deux erreurs HTTP, trois mesures de durée, disponibilité 1 → 0 → 1 et alerte déclenchée puis résolue. `blockers-grafana-final.log`, `blockers-ml/grafana-dashboard.png` |
| `python -m pipelines.realdata.table_catalogue --include-silver --bronze-root <bronze> --gold-root <gold> --dataset simulator:sim-spec-v1-ci_small-42` | PASS | Sept Bronze, huit Silver, sept Gold. `blockers-catalogue.log`, `blockers-catalogue.json` |
| `python -m unittest discover -s tests/decision -p test_f08_order_timing.py -v` | PASS | Huit tests, 0,031 s. `blockers-f08.log` |
| `docker build -f infra/docker/grafana-compliance.Dockerfile --progress plain -t stokora-grafana:compliance-prometheus <contexte-isolé>`, puis Trivy sur l’ID exact | PASS | Build et scan exit 0. Zéro CRITICAL et HIGH. `blockers-grafana-build.log`, `blockers-grafana.json` |
| `python3 scripts/security/check_runtime_clearance.py --role <rôle> --source-manifest <sortie> <image>`, puis `require_clearance` dans chaque image | PASS | Spark/API APPROVED, 74 fichiers au commit `5a1658017284`, SHA de contenu préfixé `8dc952ec786406af`. `blockers-source-clearance.log`, `blockers-runtime-{spark,api}.log` |
| Gitleaks `stdin --redact --no-banner` sur le diff binaire indexé | PASS | Aucun secret détecté. `blockers-gitleaks-implementation.log` |
| `python -m unittest discover -s tests/api -p test_compliance_scope.py -v` et `python -m unittest discover -s tests/api -p test_compliance_kpis_spark.py -v` | PASS ciblé | Six tests passent. Le test avec base de décisions isolée est NOT RUN dans ce passage. Cache Delta et refus d’un produit hors périmètre, lacunes de données et épisodes de rupture vérifiés. `blockers-kpis-access-retest.log` |
| `docker run --rm --network none --read-only --cap-drop ALL --entrypoint sh <image-Grafana> -ec 'test ! -e /usr/share/grafana/data/plugins-bundled/tempo; dpkg-query -W libc-bin libc6'` | PASS | Exit 0. Tempo absent et glibc `2.39-0ubuntu8.13`. `blockers-grafana-filesystem.log` |

Le fixture fournit 2 808 observations d’entraînement, 1 809 de validation et 2 318 de test interne. Les dates cibles d’un bloc précèdent les origines du bloc suivant. Le dernier entraînement a pris 18,783 s avec des limites de 2 vCPU et 3 000 Mio. MAE de validation MLlib **6,733019**, baseline historique 28 jours **4,037732**. La baseline gagne. Aucun montage de recette ne donne accès au modèle accepté ou à l’évaluation externe.

Les premiers essais navigateur vérifiaient le proxy Prometheus et les titres mais échouaient sur les valeurs sous la zone visible. Une fenêtre agrandie a permis de vérifier les valeurs rendues. L’arrêt contrôlé concerne uniquement l’API de recette. Grafana lit le rapport Airflow atomique via l’API et Prometheus. Grafana écoute en boucle locale et l’API et Prometheus restent internes.

**Écarts ouverts.** F01 requiert une preuve exhaustive de provenance par champ. F10 et R04 requièrent la réconciliation complète des indicateurs de l’interface métier. R09 et F14 gardent des limites sur les projections et la révocation des jetons. Scheduler durable, charge et rétention restent à qualifier. Les attributions individuelles et signatures attendent la confirmation de Soubaibi Omar et Salma Chah. Les images restent locales et isolées. L’historique v1.0.0 est préservé.
