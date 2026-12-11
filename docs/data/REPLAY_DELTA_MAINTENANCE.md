# Maintenance Delta de la table de rejeu (`replay_events`) — procédure opérationnelle

Module : `pipelines/realdata/replay_maintenance.py` (action `maintain`). Diagramme : `docs/diagrams/frn_replay_compaction.mmd`.
Qualification : `reports/audits/STOKORA_FINAL_RELEASE_QUALIFICATION.md` §8–11 et `reports/audits/STOKORA_RELEASE_CLOSURE.md`.

## 1. Pourquoi et quand

Le consommateur v2 ajoute un fichier par partition de date touchée et par micro-lot. Sur le rejeu complet, cela donne
4 234 fichiers actifs (médiane 327 Ko) dans 770 partitions. Le compactage divise ce nombre par 5,5 et accélère les lectures
historiques larges (×2 à ×2,3) ; il n'améliore pas significativement le débit du consommateur.

- **Éligibilité** : une partition `business_date` est candidate dès qu'elle contient au moins `--min-files` fichiers
  actifs (défaut 2), mesurés dans l'instantané Delta (pas dans le répertoire, qui contient aussi des fichiers obsolètes).
- **Déclenchement** : manuel ou planifié (par exemple après une campagne de rejeu ou chaque nuit), **jamais après chaque
  micro-lot**. Un passage sans candidat ne fait aucun commit.
- **Sélection** : les dates les plus anciennes d'abord, par lots de `--partitions-per-commit` (défaut 100) ; `--max-partitions`
  borne un passage.

## 2. Commande

```bash
python -m pipelines.realdata.replay_maintenance plan     --table <out>/replay_events --min-files 2
python -m pipelines.realdata.replay_maintenance maintain --table <out>/replay_events --min-files 2 --partitions-per-commit 100
```

Exécution dans l'image Spark qualifiée (clearance runtime, rôle `spark`, source d'un commit propre), comme le consommateur.
Harnais d'exemple sur une copie jetable : `docs/evidence/release-closure/harness/maintain_real.sh` (refuse la table acceptée).

## 3. Garanties

| Sujet | Comportement |
|---|---|
| Lecteurs concurrents | Isolation par instantané Delta : un lecteur voit une version complète, avant ou après chaque commit (qualifié : 4 lectures pendant le compactage, empreinte identique). |
| Écrivain concurrent (consommateur) | Autorisé : `OPTIMIZE` (dataChange=false) n'entre pas en conflit avec les ajouts aveugles (qualifié sur Kafka réel et en test). |
| Verrou | `<out>/_maintenance.lock` (flock noyau, libéré à la mort du processus) : un second `maintain` est refusé (`MaintenanceRunning`). Le verrou du consommateur n'est pas pris. |
| Panne en cours | Chaque lot de partitions est un commit atomique : une panne laisse la table à la dernière version validée ; relancer `maintain` reprend les partitions encore fragmentées. |
| Journal / point de contrôle | Les actions `SetTransaction` (txnAppId/txnVersion) ne sont jamais écrites par `OPTIMIZE` ; `maintain` vérifie qu'aucune n'a disparu ni reculé. Le point de contrôle Kafka du consommateur n'est pas touché. |
| Doublons / collisions | Le partitionnement par date et les identifiants ne changent pas : la recherche du consommateur reste élaguée par partition ; doublons et collisions restent détectés après compactage (`test_replay_compaction`, `test_replay_identity`). |
| Vérification | Comparaison de la version d'avant à celle d'après : aucune ligne perdue ou modifiée, lignes supplémentaires = ajouts concurrents uniquement, aucun identifiant en double ; sinon statut FAIL et code de sortie non nul. |
| Observabilité | Rapport JSON atomique `<out>/_maintenance/<horodatage>.json` : versions, fichiers avant/après, commits, durée, vérification, état des transactions ; ligne `MAINTENANCE_RESULT` avec l'empreinte du rapport. |

## 4. Rétention et retour arrière

- **Aucun `VACUUM`** : les fichiers remplacés restent sur disque (le rejeu complet passe de 4 241 à 5 012 fichiers
  physiques) et la version d'avant reste lisible par voyage dans le temps. Tout `VACUUM` exige une autorisation séparée,
  une durée de rétention vérifiée (≥ `delta.deletedFileRetentionDuration`, 7 jours par défaut) et l'absence de lecteur
  ou de consommateur sur une ancienne version.
- **Retour arrière des données** : sans objet (le compactage ne modifie aucune ligne).
- **Retour arrière de la disposition** : `RESTORE TABLE delta.\`<out>/replay_events\` TO VERSION AS OF <before_version>`,
  uniquement consommateur arrêté et si aucun ajout n'a été validé après `before_version` (sinon ces ajouts seraient
  retirés). À éviter : la version compactée est équivalente.

## 5. Adoption sur la table acceptée (préparée, non exécutée)

La table acceptée `/work/replay/Cfull` n'a pas été modifiée. Procédure vérifiée sur deux copies complètes
(`Cfull_cmp` via `compact` + `verify`, `Cfull_ctl` via `maintain` : 4 234 → 770 fichiers, 8 commits, 150 s de compactage,
15 739 098 lignes identiques, somme d'empreintes `3872090757437518640663` inchangée, statut PASS) :

1. Vérifier l'espace disque (≈ +1,35 Go, les anciens fichiers restant présents).
2. `plan` pour connaître le nombre de partitions candidates.
3. `maintain` (consommateur arrêté ou actif).
4. Contrôler le rapport (`status = PASS`), puis lancer la réconciliation du rejeu (`kafka_replay reconcile`).
5. Conserver le rapport avec les preuves de l'étape.

Décision du propriétaire : appliquer ou non cette procédure à la table acceptée.
