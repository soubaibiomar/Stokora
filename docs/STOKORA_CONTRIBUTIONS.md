# STOKORA · Fiche de contributions individuelles

EMSI Casablanca · Soubaibi Omar et Salma Chah · 5e année IADM (2026–2027)

Le cahier des charges (`cahier_des_charges_STOKORA_Salma-Chah.pdf`) et le dossier de conception (`dossier_conception_STOKORA_Salma-Chah.pdf`) identifient les deux auteurs. Cette fiche rassemble les faits Git vérifiés et la liste de validation individuelle à compléter et signer par chacun (aucune signature ou attribution individuelle n'est fabriquée).

## Références techniques vérifiées

- Branche canonique : `compliance/cdc-full` / `origin/main` @ `49a8a5d8989f73731d02e8e0f57bd30ed3faa40a` (descendant de `v1.0.0` @ `e9e2f701ab024b336daa20262014e95d4636c89d`).
- Checkout local historique non fusionné : `C:/Users/omar/Documents/STOKORA` (`main` @ `a304005`, conservé sans réécriture d'historique).
- Guide technique Big Data : `docs/guide-comprehension-big-data/tex/main.pdf` (**40 pages**, vérifié via `pypdf`, non suivi par Git).
- Historique Git (`git shortlog -sne --all`) : `128` commits sous `Omar Soubaibi <soubaibiomar7@gmail.com>`, `1` commit sous `soubaibiomar <125706884+soubaibiomar@users.noreply.github.com>`. Aucun co-auteur IA.
- Correctif de clôture (2026-12-20) : projection `reporting.decisions_summary_d01` (`pipelines/reporting/project_to_postgres.py`), vue télémétrique Glass UI (`services/web/src/app/telemetry/page.tsx`), alignement des commentaires Compose (`infra/compose/stokora.yml`, `scripts/stokora.ps1`).

## Tableau d'attribution individuelle (à confirmer par chaque auteur)

| Auteur | Travaux réalisés personnellement | Preuve vérifiable | Date & Signature |
|---|---|---|---|
| Soubaibi Omar | À confirmer par l'auteur (ex. commits Git, pipelines CDC/Spark/Delta, API/Web, rapports d'audit) | Commit, fichier, test ou capture | ☐ Confirmé · Date : ____ · Signature : ____ |
| Salma Chah | À confirmer par l'autrice (ex. cahier des charges, dossier de conception, tests, chapitres du guide, démonstration) | Commit, chapitre, démonstration ou résultat de test | ☐ Confirmé · Date : ____ · Signature : ____ |

## Checklist de signature avant soutenance

- [ ] Omar Soubaibi a relu et complété sa ligne de contributions avec des preuves exactes.
- [ ] Salma Chah a relu et complété sa ligne de contributions avec des preuves exactes.
- [ ] Décision prise sur le suivi Git du guide de 40 pages (`docs/guide-comprehension-big-data/`) et l'archivage de `main` @ `a304005`.
- [ ] Les deux auteurs valident que la soutenance distingue clairement les résultats **synthétiques**, **FreshRetailNet A500 (train-only)** et **M5 préflight (lecture seule)**.
