# STOKORA — Runbook de déploiement (v1.0.0)

Projet Compose unique `stokora` (`infra/compose/stokora.yml`), piloté par `scripts/stokora.ps1`. Déploiement qualifié :
poste local, HTTP sur 127.0.0.1. Tout déploiement distant exige une autorisation séparée et la section 9.

## 1. Images (identifiants exacts)

| Service | Image | Identifiant | Statut sécurité |
|---|---|---|---|
| `web` | `stokora-web:current` | `sha256:b9ce048b42d9e819e03d5377d981af766b1e6034283524c76c8113622f949383` | 0 C / 0 H |
| `api` | `stokora-api:current` (= `rd2-sec01-d2`) | `sha256:35a7faf44501dfddb338cc5b39a823c1469bc9a09ec049fba2cb3ad126612dc6` | 0 C / 0 H |
| `postgres` | `stokora-postgres:16` (= `sec01-cycle05-f1`) | `sha256:25ab9d9a690aa8c5d2a2d7e026670d459cf597543291ea47f33ede0e96f444fd` | 0 C / 0 H |
| `spark` (profil) | `stokora-spark:rd2-sec01-d2` | `sha256:2b9e13adfe9fb4d80b445d62ae9cacfddce307189d1c5913eb05dbd735d692b7` | 0 C / 0 H |
| `kafka` (pile CDC séparée, §4) | `stokora-kafka:compliance-alpine` | `sha256:a7a6332fa1459b83603d29dc357921711eca4d75a2e074e90fdb4373989e6997` | 0 C / 0 H |
| `connect` (pile CDC séparée, §4) | `stokora-connect:compliance-alpine` | `sha256:7f797fed08adcd0b4533145f7faf90e2512bb7020a3ac0997234fd06a9a873ca` | 0 C / 0 H |

Vérification : `docker image inspect <image> --format '{{.Id}}'` doit rendre exactement ces valeurs. L'API exécute le
code de **ce checkout** monté en lecture seule sur `/app` : déployer depuis le commit de version, arbre propre.

## 2. Configuration

Fichier d'environnement éphémère, hors Git (`%TEMP%\stokora-step12-demo.env` par défaut), créé par le lanceur :

| Variable | Rôle |
|---|---|
| `STOKORA_DEMO_DB_ADMIN_PW` | mot de passe de `stokora_admin` (initialisation du volume, sauvegarde) |
| `STOKORA_DEMO_DB_API_PW` | mot de passe de `stokora_api_user` |
| `STOKORA_DEMO_DB_REPORTING_WRITER_PW` | mot de passe de `stokora_reporting_writer` |
| `STOKORA_DEMO_DB_SUPERSET_A_PW`, `STOKORA_DEMO_DB_SUPERSET_B_PW` | mots de passe des rôles de lecture `superset_sim_a_ro` et `superset_sim_b_ro` |
| `STOKORA_DEMO_JWT_SECRET` | secret de signature des jetons (≥ 32 caractères) |
| `STOKORA_DEMO_USERS_JSON` | comptes de démonstration synthétiques (2 tenants, rôles analyste et approbateur). Le champ `products` contient les références autorisées. `["*"]` donne accès à toutes les références dans les autres limites du compte. Une liste vide ou absente donne zéro accès produit. |
| `STOKORA_DEMO_DATA_DIR` | données Gold/prévisions synthétiques (lecture seule) |
| `STOKORA_FRN_SERVING_HOST_DIR` | instantanés publiés FreshRetailNet-LT (lecture seule, obligatoire) |
| `STOKORA_POLICY_DIR` | répertoire hors Git contenant `current.json`, la politique d'accès relue par l'API (lecture seule, obligatoire) |
| `STOKORA_COOKIE_SECURE` | `true` par défaut. Définir `false` seulement pour une session HTTP locale dont le navigateur refuse les cookies `Secure` |
| `STOKORA_API_WARMUP_TIMEOUT_S` | durée maximale du préchauffage de l'API, 90 s par défaut. `0` le désactive |

Les cinq mots de passe PostgreSQL sont distincts et comptent au moins 16 caractères. `validate` refuse le démarrage sinon.

Ne jamais versionner ni journaliser ce fichier. Attention : les mots de passe PostgreSQL sont fixés à l'initialisation du
volume `stokora_app_pgdata` ; supprimer le fichier d'environnement en conservant le volume rend la base inaccessible.
Pour une rotation, changer les mots de passe dans PostgreSQL puis dans le fichier.

Les droits SQL sont eux aussi posés à l'initialisation. Un volume créé avant la restriction du manifeste de reporting laisse
les rôles Superset lire les totaux de tous les tenants. Appliquer une fois, avec `stokora_admin`, dans `stokora_reporting` :

```sql
REVOKE SELECT ON reporting.reporting_snapshot_manifest FROM superset_sim_a_ro, superset_sim_b_ro;
```

## 3. Démarrage et ordre des dépendances

```powershell
.\scripts\stokora.ps1 -Action validate
.\scripts\stokora.ps1 -Action start
```

Ordre imposé par Compose (`depends_on: service_healthy`) : `postgres` (`pg_isready`) → `api` (`/health/ready`) → `web`
(`/connexion`). Le lanceur affiche `[READY]` seulement quand les trois sont sains et que
`http://127.0.0.1:3012/connexion` répond 200. Réseaux : `stokora-net` interne (aucune sortie, PostgreSQL et API non
publiés), `stokora-edge` pour le seul port web `127.0.0.1:3012`.

Au démarrage, l'API exécute une fois les requêtes du tableau de bord et des prévisions. `/health/ready` répond 503 avec
`snapshot: warming` pendant ce temps. Le web démarre donc après le premier chargement Spark.

## 4. Kafka, CDC et Spark

- **CDC de démonstration** : pile séparée, `infra/compose/local.yml` avec la surcouche `infra/compose/compliance-cdc.yml` :

  ```powershell
  docker compose -p stokora-compliance-cdc -f infra/compose/local.yml -f infra/compose/compliance-cdc.yml up -d --no-build --wait
  python scripts/ops/cdc_health.py --project stokora-compliance-cdc --kafka
  ```

  Le contrôle est en lecture seule ; états `HEALTHY_*` attendus. Voir `docs/cdc-streaming.md`.
- **Rejeu historique réel** : broker isolé SASL_SSL, identités séparées, ACL refusant tout par défaut, aucun port
  publié ; lancé par les harnais qualifiés (`docs/data/FRESHRETAILNET_REAL_PIPELINE.md` §5).
- **Tâches Spark sur données réelles** : image désignée par son identifiant exact, `--network none`, `--read-only`,
  `--cap-drop ALL`, source montée en lecture seule et manifeste de source émis par
  `python scripts/security/check_runtime_clearance.py --role spark --source-manifest <fichier> <id>` ; sans manifeste
  valide, la barrière de données réelles refuse l'exécution.

## 4 bis. Projection de reporting

`.\scripts\stokora.ps1 -Action refresh-reporting` projette Gold et prévisions synthétiques vers `stokora_reporting`
(réconciliation `all_match` affichée). Le lanceur vérifie que `stokora-api:rd2-sec01-d2` a exactement l'identifiant
qualifié avant d'exécuter, puis lance par identifiant, non-root, en lecture seule, sans capacités, code de ce checkout
monté en lecture seule. Image absente ou différente : `[SECURITY BLOCK]`, code 2, rien n'est exécuté.

## 5. Authentification

Comptes synthétiques lus dans `STOKORA_DEMO_USERS_JSON` (générés aléatoirement par le lanceur). Consultation locale :

```powershell
(Get-Content "$env:TEMP\stokora-step12-demo.env" | Select-String '^STOKORA_DEMO_USERS_JSON=').Line.Substring(24) | ConvertFrom-Json | Format-Table username, tenant_id, roles, password
```

Session par cookie, durée 3 600 s, jeton CSRF sur les mutations. Aucun fournisseur d'identité externe.

## 6. Persistance, sauvegarde et restauration

- Volume nommé `stokora_app_pgdata` (décisions, audit, reporting), conservé par `stop`, `restart` et `cleanup`.
- Sauvegarde logique : `.\scripts\stokora.ps1 -Action backup` (`pg_dump` de `stokora_step09` vers
  `%TEMP%\stokora_step09_backup.sql`, UTF-8 sans BOM sous PowerShell 5.1 et 7).
- Copie de volume avant toute intervention :
  `docker run --rm -v stokora_app_pgdata:/from:ro -v <copie>:/to stokora-postgres:sec01-cycle05-f1 sh -c 'cp -a /from/. /to/'`
  (pile arrêtée).
- Restauration d'un dump (après accord, sur base vide) :
  définir `$env:PGPASSWORD`, puis
  `cmd /c "docker exec -i -e PGPASSWORD stokora-postgres /usr/pgsql-16/bin/psql -v ON_ERROR_STOP=1 -h /tmp -U stokora_admin -d stokora_step09 < <dump>.sql"`.
  Éviter `Get-Content | docker exec`, qui réencode les caractères accentués sous PowerShell 5.1.
- Tables Delta : jamais de `VACUUM` sans autorisation ; compactage selon `docs/data/REPLAY_DELTA_MAINTENANCE.md`
  (adoption sur la table de rejeu acceptée : §5 de ce document, non exécutée).

## 7. Vérification de santé et observabilité

| Contrôle | Attendu |
|---|---|
| `docker compose -p stokora ps` | trois services `healthy` |
| `curl -I http://127.0.0.1:3012/connexion` | 200, `content-security-policy` avec nonce, `x-frame-options: DENY`, `x-content-type-options: nosniff` |
| `curl -i http://127.0.0.1:3012/api/auth/session` (sans cookie) | 401 avec `content-security-policy: default-src 'none'…` |
| API (interne) `/health/live`, `/health/ready`, `/metrics` | via `docker exec stokora-api python -c "…urlopen('http://127.0.0.1:8000/health/ready')…"` |
| Journaux | `.\scripts\stokora.ps1 -Action logs` (aucun secret journalisé) |

Les profils historiques Prometheus, Grafana, Airflow et Superset restent refusés par `stokora.ps1`. Prometheus et Grafana
qualifiés s'exécutent dans des surcouches isolées, vérifiées par `scripts/verify_compliance_monitoring.ps1` et
`scripts/verify_compliance_grafana.ps1`.

## 8. Retour arrière

| Élément | Retour arrière |
|---|---|
| web | `stokora-web:final-r2` (`sha256:97c17038…`, interface antérieure), puis `final-r1` (`sha256:161b4602…`, sans CSP ni correctif des filtres), puis `real-data-v1` |
| api | revenir au commit précédent du checkout monté ; image de secours `stokora-api:ui-redesign-s1` (24 HIGH, sans le correctif de pool : urgence uniquement) |
| compose | revenir à la version précédente du fichier (`git revert` du commit `fix(deploy)`) |
| code | `git revert` des commits concernés puis redémarrage |
| données | restauration du dump ou de la copie de volume (§6) |
| stockage Delta | `RESTORE` vers la version d'avant compactage, consommateur arrêté (aucun `VACUUM` exécuté) |

Après modification : `.\scripts\stokora.ps1 -Action restart`, puis refaire le §7.

## 9. Déploiement HTTPS (préparé, non qualifié)

1. Proxy inverse (nginx, Caddy ou Traefik) seul exposé sur 443 ; le conteneur web reste lié à 127.0.0.1 ou à un réseau
   privé ; PostgreSQL, API, Kafka, Spark et MLflow ne sont jamais publiés.
2. Terminaison TLS au proxy (certificat valide, TLS 1.2 minimum), redirection 80 → 443.
3. Laisser `STOKORA_COOKIE_SECURE` à `true`, sa valeur par défaut (cookies `Secure`).
4. Conserver la CSP émise par l'application : le proxy ne doit ni la supprimer ni la remplacer ; ajouter
   `upgrade-insecure-requests` seulement une fois tout le trafic en HTTPS.
5. HSTS au proxy **après** validation complète du HTTPS : commencer par `max-age=300`, puis augmenter
   (`max-age=31536000`) ; `includeSubDomains` et `preload` seulement si tous les sous-domaines sont en HTTPS.
6. Exemple nginx (à adapter) :

```nginx
server {
  listen 443 ssl;
  server_name stokora.example;
  ssl_certificate     /etc/ssl/stokora/fullchain.pem;
  ssl_certificate_key /etc/ssl/stokora/privkey.pem;
  # add_header Strict-Transport-Security "max-age=300" always;   # activer après validation du HTTPS
  location / {
    proxy_pass http://127.0.0.1:3012;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto https;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
  }
}
```

7. Refaire la recette navigateur (CSP, authentification, décisions) sur l'URL HTTPS avant ouverture.
