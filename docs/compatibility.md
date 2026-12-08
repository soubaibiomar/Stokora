# Inventaire de compatibilité

Revue documentaire du 16 novembre 2026. Versions candidates, sans verrou de déploiement. La disponibilité des artefacts, la distribution effectivement embarquée et les tests croisés restent à vérifier.

| Bloc | Candidat et compatibilité documentaire | Qualification minimale avant pin |
|---|---|---|
| Spark SQL, Structured Streaming, MLlib | Spark 4.0.x, JDK 17 ou 21, Scala 2.13, Python ≥3.9. Choix de travail JDK 21 / Python 3.11. Le JDK 25 hôte est hors de la liste documentée de Spark 4.0.1. [Apache Spark](https://spark.apache.org/docs/4.0.1/) | Compter un DataFrame PySpark et exécuter une petite tâche MLlib sur l'image cible. |
| Delta | Delta 4.0.1 avec Spark 4.0.x, artefact Scala 2.13. [Delta Lake](https://docs.delta.io/releases/) | Écrire, relire et rejouer un MERGE fixture sur volume local. |
| Kafka | Kafka 4.1.x KRaft, JDK 21 pris en charge. Note SEC-01 Cycle 03 : le rôle Kafka 4.3.2 tourne sur le JRE Temurin 17, car JDK 21 ralentissait le démarrage des JVM CLI de provisionnement (PERF-02) ; Connect reste sur JDK 21. Adaptateur Spark aligné sur la version Spark et le suffixe Scala. [Kafka](https://kafka.apache.org/41/operations/java-version/) | Tester accès broker et lecture Spark avec offsets conservés. |
| PostgreSQL & Debezium | PostgreSQL 16, pgoutput, Connect Kafka 4.1.x, Debezium 3.8.x candidat, JDK 21 satisfait le minimum connecteur 17. [Debezium](https://debezium.io/releases/) | Qualifier l'artefact Connect exact, vérifier snapshot et insert/update/delete, reconnexion et rôle CDC minimal. |
| Airflow | Airflow 3.4.x, Python 3.11 avec contraintes de la version et PostgreSQL 16. Image communautaire Debian Bookworm documentée. [Airflow](https://airflow.apache.org/docs/apache-airflow/stable/installation/prerequisites.html) | Démarrer métadonnées et exécuter une tâche isolée. |
| Superset | 6.1.x / Python 3.11, prévoir driver PostgreSQL et image BI séparée. [Superset](https://superset.apache.org/admin-docs/6.1.0/installation/pypi/) | Démarrer instance, vérifier rôle et mart en lecture. |
| MLflow | Serveur MLflow 3.x et client Python 3.11, tester la sérialisation du flavor Spark et les dépendances Scala si utilisées. [Serveur](https://mlflow.org/docs/latest/genai/getting-started/connect-environment/) · [Flavor Spark](https://mlflow.org/docs/latest/api_reference/python_api/mlflow.spark.html) | Journaliser, relire puis charger un modèle MLlib approuvé. |
| Great Expectations | GX Core 1.x, Python 3.11 dans la plage publiée. [GX](https://docs.greatexpectations.io/docs/core/set_up_a_gx_environment/install_gx/) | Tester une validation Spark valide et une ligne mise en quarantaine. |
| OS conteneurs | Linux amd64 sous Docker Desktop/WSL2, Debian Bookworm candidat pour bases propres. Les images fournisseurs gardent leur base supportée. | Vérifier architecture, `/etc/os-release`, version du runtime et volume Linux par image. |

Avant activation, choisir patchs supportés, vérifier le registre et l'architecture, tester les couples, scanner les images, verrouiller par digest et conserver les contraintes Python et la SBOM. Les versions Windows relevées se trouvent dans la preuve d'inventaire. Les tests de cette matrice sont NON TESTÉS.

## Qualification core au STEP 03

PostgreSQL 16.16 (Debian 12), Apache Kafka 4.1.2 (Alpine 3.23) et Debezium 3.4.3.Final (Fedora 41) ont été exercés ensemble en Linux amd64. Les digests sont fixés dans `config/.env.example` et `infra/compose/core.yml`. L'inventaire (archive de qualification locale) et le smoke (archive de qualification locale) documentent le sous-ensemble testé. La qualification CDC ne couvre pas les autres composants ni un scan complet des images.

## Qualification batch STEP 04

Spark 4.0.0, Scala 2.13.16, Java 17.0.16, Python 3.13.5 et Delta 4.0.1 ont été exercés ensemble sur Linux amd64. L'image est fixée par digest et les deux JAR Maven par SHA-256. La ligne Spark/Delta de la matrice est qualifiée pour le batch local. Streaming Kafka et MLlib restent à qualifier. Preuves (archive de qualification locale)

## Runtime Spark candidat UBI 10 (SEC-01 Cycle 05, non adopté)

Cible `spark-ubi-runtime` (`stokora-spark:sec01-cycle05-*`). Même charge Spark 4.0.5 / Scala 2.13 / Delta 4.0.1 / Hadoop 3.4.3 / Parquet 1.15.2 / clients Kafka 3.9.2 (Spark) et 4.3.2 (outil d'offsets) que `spark-runtime`. Seuls l'OS, le JVM et l'interpréteur changent :

| Élément | `spark-runtime` (qualifié, Debian 13) | `spark-ubi-runtime` (candidat) | Source et support |
|---|---|---|---|
| OS | Debian 13.8 (`python:3.13.18-slim-trixie`) | Red Hat UBI 10.3 minimal, épinglé par digest | UBI redistribuable selon le contrat de licence UBI ; avis de sécurité Red Hat (CSAF/OVAL) couverts par Trivy |
| JVM | Temurin 17 copié de l'image `spark` (sans métadonnées de paquet, non analysé par Trivy) | Red Hat build of OpenJDK 21 (`java-21-openjdk-headless`, RPM) | Spark 4.0 documente Java 17 et 21. UBI 10 ne fournit pas Java 17 |
| Python | CPython 3.13.18 | CPython 3.12 de la distribution (`python3`) | UBI 10 ne fournit que 3.12 (défaut) et 3.14 ; aucun RPM 3.13. PySpark 4.0 accepte 3.9+ |
| Roues GX | `spark-gx.lock` (cp313) | `spark-gx-py312.lock` : mêmes 38 versions, empreintes cp312 ; 29 roues identiques au verrou cp313 (28 pures et `cryptography` abi3), 9 roues cp312 vérifiées contre l’API JSON PyPI | Installation `--only-binary --require-hashes` |
| Bibliothèques natives | glibc Debian 2.41 | glibc 2.39 (RHEL 10) | snappy-java, zstd-jni et lz4-java embarquent des natifs glibc ; aller-retour Parquet snappy PASS |
| Paquets de build | apt fail-closed | `dnf-fail-closed.sh` (gpgcheck, HTTPS, aucune mise à jour en attente) | — |

Écart de contrat : le test de rôle exige CPython 3.13 par défaut. Le candidat ne passe qu'avec `STOKORA_Q_EXPECTED_PYTHON=3.12` explicite ; sans cette variable il échoue (comportement voulu). L'adoption suppose donc une décision du propriétaire sur Python 3.12 et Java 21. MLlib (STEP 08) n'a pas été exercé sur ce runtime.
