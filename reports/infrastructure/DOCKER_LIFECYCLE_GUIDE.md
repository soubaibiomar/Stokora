# Cycle de vie Docker

Le point d’entrée est scripts/stokora.ps1. Il référence infra/compose/local.yml et utilise le projet stokora-local quel que soit le répertoire courant. Chaque service conserve un nom fixe. Les procédures antérieures dans infra/compose documentent les configurations de qualification historiques.

| Action du script | Commande Compose équivalente après docker compose -p stokora-local -f infra/compose/local.yml |
|---|---|
| build | build |
| up | up -d --wait --wait-timeout 300 |
| status | ps |
| generate | exec -T postgres stokora generate |
| test | exec -T spark stokora test |
| pipeline | exec -T spark stokora pipeline |
| recover | exec -T spark stokora recover |
| forecast | exec -T spark stokora forecast |
| logs | logs --tail 100 |
| stop | stop |
| restart | stop, puis up -d --wait --wait-timeout 300 |

Le pipeline et la prévision utilisent un verrou et un répertoire temporaire par invocation. PostgreSQL publie un indicateur de disponibilité après les migrations. Kafka attend le broker authentifié et configure les topics et ACL. Connect attend une tâche Debezium active avant de laisser démarrer la session Spark. Le mécanisme de santé observe le rôle, et le superviseur termine si son service enfant s’arrête.

L’arrêt standard conserve les conteneurs, les volumes et les images de reprise. Le nettoyage historique utilise les identifiants archivés et une autorisation ciblée. Pour les diagnostics, consulter les logs de tous les services et l’état détaillé de chaque sonde Docker.

## Images dédiées du cycle SEC-01 02

Le fichier Compose du cycle construit quatre cibles du même Dockerfile. Les noms de service, le réseau privé et les chemins des volumes restent identiques. La variable `STOKORA_IMAGE_TAG` permet de distinguer les artefacts de qualification des images locales habituelles. Pour qualifier une version, utilisez un projet isolé avec des noms de conteneurs et de volumes distincts. Vérifiez le plan Compose résolu avant toute exécution.

Depuis la révision r5 du cycle 02, PostgreSQL 16.16 repose sur Debian Trixie (glibc 2.41) et conserve les UID/GID existants. Un cluster créé sous Bookworm exige, avant son adoption, la procédure de [migration de collation et retour arrière](../../docs/runbooks/POSTGRES_TRIXIE_MIGRATION.md). Il fournit l’identité TLS persistante de Connect. Au démarrage, Connect lit ses justificatifs en lecture seule et importe le CA public dans un truststore PKCS12 temporaire. Les paramètres sensibles du worker restent dans un répertoire privé sous `/run`. La configuration des topics internes et des offsets reste dans Kafka. Spark utilise le catalogue SQL en mémoire. Toute prise en charge ultérieure d’un catalogue Hive persistant exige une qualification séparée.

L’adoption sur le projet canonique requiert une décision du propriétaire. Avant une bascule autorisée, relever les ID d’images, l’identité KRaft et le slot et conserver une sauvegarde vérifiée de la base, du broker, des volumes de confiance et des tables et checkpoints. Répéter la restauration sur des copies isolées avec les images précédentes. Pour un retour arrière, employer les images et la configuration antérieures avec le jeu de sauvegardes cohérent si nécessaire. Les volumes fraîchement créés par le cycle 02 ne contiennent pas l’ancien truststore Connect persistant. Le runtime antérieur doit reprendre ses justificatifs d’origine ou une sauvegarde compatible.
