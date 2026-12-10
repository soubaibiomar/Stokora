# Contrat canonique de données

- Vente quotidienne M5 : `source_dataset, store_id, product_id, business_date`. Pour les flux d'organisation, partitionner et contrôler tout accès par `tenant_id, site_id` en plus des clés source.
- Événement canonique : `source_dataset, event_id` dans son périmètre d'organisation/site. Conserver opération, identifiant de ligne et ordre source pour CDC, topic/partition/offset et horodatage UTC. Un update remplace ou corrige, un delete annule, un snapshot est traité explicitement.
- Bronze conserve source, hash/offset, version et date d'import. Silver contrôle types, unités, clés et dédoublonnage via Great Expectations, enregistre les rejets en quarantaine. Gold publie agrégats nets, calcul/version/fraîcheur, avec test de rejeu. Checkpoint distinct par requête.
- Le stockage réel et chaque ligne synthétique ont une provenance distincte. Les interfaces de décision exposent `forecast_run_id`, unités, données utilisées, statut et version de ligne. Les KPI nécessitant des coûts ou balances absents restent indisponibles.

## Dictionnaire des faits historiques

| Champ | Type et sens |
|---|---|
| source_dataset | `m5` ou `m5_fixture`, inclus dans la clé. |
| store_id, product_id | Identifiants locaux issus de store_id et item_id. |
| business_date | Date ISO issue de la clé calendrier d_N. |
| quantity, unit | Entier non négatif en unités `each`, champ CSV vide si valeur absente. |
| sell_price, currency | Décimal en texte préservé, USD, prix par magasin/produit/semaine. Vide si indisponible. |
| is_simulated, source_release | Marqueur de fixture et fichier source sans extension. |

Consulter [le dictionnaire transactionnel](events/README.md) pour les événements et la simulation.

## FreshRetailNet-LT (`freshretailnet_lt`, 2026-12-09)

- Clé : `dataset_identity, source_split, store_id, product_id, business_date` ; `observation_key = sha256(identité|split|store|product|dt)`.
- Bronze conserve les 19 colonnes source inchangées + `source_revision, source_split, source_file, source_sha256, schema_version, ingestion_run_id, ingested_at, is_simulated, sales_unit`.
- Silver rejette en quarantaine avec codes : `NULL_REQUIRED, INVALID_DATE, NEGATIVE_SALES, HOURLY_LENGTH, STATUS_DOMAIN, DAILY_HOURLY_MISMATCH (> 1e-6), STOCKOUT_COUNT_MISMATCH (indices 6–21, 1 = rupture), DISCOUNT_RANGE ((0,1]), FLAG_DOMAIN, WEATHER_RANGE, DUPLICATE_KEY`. Contrôles d'ensemble rapportés : magasin → ville unique, chemin hiérarchique produit unique, aucun chevauchement train/eval.
- Une date absente reste absente ; zéro observé, zéro censuré, observation manquante et ligne invalide restent distincts (`sales_state`, `censoring_class`).
- Unité : `normalized_sales_index` ; aucun montant. Dictionnaire : `docs/data/FRESHRETAILNET_LT_DICTIONARY.md`.

## Contrat du sélecteur de source

Le registre `contracts/datasets/registry.json` est la seule source de vérité. Une source est sélectionnable si et seulement si les portails `acquisition, license, profiling, bronze, silver, gold_publication, security_runtime` sont à `PASS` ; M5 ne l'est jamais. Le catalogue web (`services/web/src/lib/data-sources.ts`) est vérifié par `node scripts/ui/check_data_sources_sync.mjs`. Lorsqu'une deuxième source deviendra sélectionnable, le changement de source devra : réinitialiser les filtres incompatibles, invalider les caches, charger le snapshot et le modèle propres à la source, désactiver les métriques non supportées (état explicatif, jamais un zéro) et refuser tout résultat financier ou d'optimisation multi-source.
