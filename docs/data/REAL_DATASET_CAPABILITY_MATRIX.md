# Matrice des capacités par source

Légende : PASS / PARTIAL / FAIL / NOT TESTED / BLOCKED / PLANNED / N/A. Pour les capacités métier : Disponible / Partielle / Indisponible.
« Données : oui » signifie que les observations nécessaires existent dans la source vérifiée. Cela ne veut pas dire que l'indicateur est publié dans l'application.

## 1. Capacités élémentaires

| Capacité | FreshRetailNet-LT | RTS Mendeley | Synthétique | M5 (archivé) |
|---|---|---|---|---|
| Ventes quotidiennes | Données : oui, **normalisées** | NOT TESTED | Simulées (unités) | N/A |
| Ventes horaires | Données : oui, normalisées | NOT TESTED | Non | N/A |
| Ruptures observées | Données : oui (statut horaire, 1 = rupture) | NOT TESTED | Simulées | N/A |
| Stock physique (quantité) | **Indisponible** | NOT TESTED (attendu d'après la description, non vérifié) | Simulé | N/A |
| Surstock | **Indisponible** (pas de quantité de stock) | NOT TESTED | Simulé | N/A |
| Prix de vente | Indisponible (la remise est un ratio) | NOT TESTED | Simulé | N/A |
| Coût d'acquisition | Indisponible | NOT TESTED | Simulé | N/A |
| Fournisseurs, délais, réceptions | Indisponible | NOT TESTED | Simulés | N/A |
| Promotions et remises | Données : oui (`activity_flag`, ratio `discount`) | NOT TESTED | Simulées | N/A |
| Jours non ouvrés et fériés | Données : oui (motif observé) | NOT TESTED | Simulés | N/A |
| Météo | Données : oui (observée, pas prévue) | NOT TESTED | Non | N/A |
| Hiérarchie produit | Données : oui (4 niveaux ; 1 anomalie N3) | NOT TESTED | Simulée | N/A |
| Magasin → ville | Données : oui (0 conflit) | NOT TESTED | Simulé | N/A |
| Historique | 770 jours train (2 cycles annuels complets) + 7 jours eval | NOT TESTED | Simulé | N/A |
| Monnaie | **Indisponible** | NOT TESTED | MAD simulés | N/A |

## 2. Questions métier (formulations inchangées)

| Question | FreshRetailNet-LT | Justification | RTS Mendeley | Synthétique |
|---|---|---|---|---|
| **A01** — Produits les plus touchés par les ruptures et surstocks, par site et période | **Partielle** | Ruptures : fréquence, durée, disponibilité, classements produit/site/ville/catégorie et profil horaire sont implémentés (Gold) et vérifiés sur fixture, mais non publiés sur données réelles (BLOCKED). Surstock, rotation et valeur immobilisée : Indisponible (aucune quantité ni valeur) | NOT TESTED | Disponible |
| **A02** — Évolution des ventes selon saisons, jours fériés et événements commerciaux | **Partielle** | Ventes normalisées par jour, semaine et mois, jours non ouvrés, activité et paliers de remise : implémentés (Gold), en association observée et non causale. Chiffre d'affaires en devise : Indisponible | NOT TESTED | Disponible |
| **P01** — Demande à 7 jours par produit | **Partielle** | Baselines évaluées sur l'hôte (validation interne, 2 plis) ; MLlib BLOCKED ; jeu eval éditeur verrouillé. Unité : ventes normalisées | NOT TESTED | Disponible (STEP 07/08 figés) |
| **P02** — Produits à hausse saisonnière significative | **Partielle** | 2 cycles annuels au niveau du jeu ; 6 592 des 10 005 séries du pli B ont la semaine à −364 jours, 4 379 ont aussi −728 jours. Modèles de classification BLOCKED (MLlib). Le seuil de +20 % reste expérimental | NOT TESTED | Disponible |
| **D01** — Réapprovisionnement prioritaire sous budget | **Indisponible** | Ni conversion d'unité, ni stock, ni coût, ni fournisseur. Pas de recommandation d'achat physique. Une simulation séparée et explicitement étiquetée reste possible plus tard (PLANNED, non implémentée) | NOT TESTED (exigerait quantités, coûts, délais vérifiés) | Disponible (MILP HiGHS, scénarios simulés) |

## 3. Indicateurs A01 sur FreshRetailNet-LT : définitions et dénominateurs

| Indicateur | Définition | Dénominateur | Statut |
|---|---|---|---|
| Fréquence de rupture | jours avec ≥ 1 h de rupture sur 06–22 h ÷ jours observés | jours **observés** (jamais les jours manquants) | Implémenté, vérifié sur fixture |
| Durée de rupture | Σ heures de rupture sur 06–22 h | — (heures) | Implémenté |
| Taux de disponibilité (fenêtre métier) | 1 − Σ heures de rupture ÷ (16 × jours observés) | heures de la fenêtre 06:00–22:00 | Implémenté |
| Disponibilité sur 24 h | `stockout_hours_24h` exposé séparément | 24 h | Silver uniquement ; non utilisé en KPI (heures de nuit) |
| Jours entièrement en rupture | 16 h sur 16 | jours observés | Implémenté |
| Profil horaire | part de statut 1 par heure × ville × catégorie N1 | observations horaires | Implémenté (agrégé, non matérialisé) |
| Surstock, rotation, stock immobilisé | — | — | **Indisponible**, avec état explicite |

Valeurs mesurées sur le train complet (profilage hôte) :
- 22,16 % des heures 06–22 h sont en rupture (27 907 944 sur 125 912 784) ;
- 48,20 % des jours ont au moins 1 h de rupture ;
- 5,45 % des jours sont en rupture sur toute la fenêtre.
