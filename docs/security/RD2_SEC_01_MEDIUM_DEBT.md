# RD2-SEC-01 — Dette de sécurité MEDIUM du runtime `rd2-sec01-d2`

Source : scan Trivy 0.77.0 du 2026-12-10 (DB vulnérabilités `b07b07e7…`, Java DB `d565aada…`), identique pour
`stokora-spark:rd2-sec01-d2` (`sha256:2b9e13ad…`) et `stokora-api:rd2-sec01-d2` (`sha256:35a7faf4…`).
Aucune suppression. Aucun CRITICAL ni HIGH. Les constats ci-dessous sont des **risques à surveiller**, non des
vulnérabilités exploitées.

| CVE | Paquet | Installé | Corrigé | Emplacement | Pertinence runtime | Exposition | Remédiation disponible | Traitement prévu |
|---|---|---|---|---|---|---|---|---|
| CVE-2025-48924 | commons-lang:commons-lang | 2.6 | aucune version 2.x | `/opt/spark/jars/commons-lang-2.6.jar` (dépendance Spark/Hadoop) | Récursion non bornée dans `ClassUtils.getClass` sur une entrée longue ; STOKORA ne passe aucune entrée externe à cette API | Aucune : conteneurs `--network none` pour le traitement réel, entrées = Parquet local vérifié par SHA-256 | Aucune pour 2.x ; la branche `commons-lang3` 3.18+ est corrigée mais Spark charge encore la 2.6 | Accepté comme dette suivie ; retrait dès qu'une version Spark/Hadoop ne dépend plus de 2.6 |
| CVE-2026-45205 | org.apache.commons:commons-configuration2 | 2.10.1 | 2.15.0 | ombré dans `hadoop-client-runtime-3.5.0.jar` | Déni de service par récursion lors du chargement d'une configuration malveillante ; les configurations Hadoop sont fournies par l'image, jamais par un utilisateur | Aucune entrée de configuration externe | Uniquement via une nouvelle version `hadoop-client-runtime` ou un re-shading | Surveiller Hadoop 3.5.x ; re-shading jugé non proportionné (MEDIUM, non atteignable) |
| CVE-2026-49844 | org.apache.logging.log4j:log4j-api | 2.25.4 | 2.25.5, 2.26.1 | `/opt/spark/jars/log4j-api-2.25.4.jar` | Sortie JSON malformée avec certaines mises en page ; STOKORA n'utilise pas le layout JSON de Log4j | Journaux locaux uniquement | Oui : mise à niveau compatible du couple log4j-api/log4j-core | **Planifié** au prochain cycle d'image (nouvel ID, re-scan et requalification obligatoires) ; non appliqué maintenant pour ne pas invalider l'image qualifiée |
| CVE-2026-57914 | org.apache.kerby:kerby-asn1 | 2.0.3 | 2.1.2 | ombré dans `hadoop-client-runtime-3.5.0.jar` | Déni de service ASN.1 imbriqué (Kerberos) ; Kerberos n'est pas activé | Aucune : pas de KDC, pas de SPNEGO | Uniquement via Hadoop | Surveiller Hadoop ; dette suivie |
| CVE-2026-6860 | io.vertx:vertx-core | 4.5.26 | 4.5.27, 5.0.12 | `/opt/spark/jars/vertx-core-4.5.26.jar` (client Kubernetes fabric8) | Déni de service par handshake TLS SNI générique côté serveur ; le gestionnaire Kubernetes n'est pas utilisé (mode `local[*]`) | Aucun serveur Vert.x démarré | Oui : 4.5.27 (même ligne) | **Planifié** avec la mise à niveau log4j au prochain cycle d'image |

Politique inchangée : l'apparition d'un CRITICAL ou d'un HIGH dans un nouveau scan déclenche immédiatement la
révocation (`revoked: true` dans `contracts/security/runtime_clearance.json`) et le blocage fail-closed.
