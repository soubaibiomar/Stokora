# FreshRetailNet-LT — Provenance

> Attribution (CC BY 4.0) : *FreshRetailNet-LT*, Dingdong Inc., <https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-LT>, révision `dcf724623c45d4b0029521297618eff1a95668ec`, licence [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Modifications STOKORA : validation, typage et agrégation. Les ventes restent les valeurs normalisées par l'éditeur.

## 1. Identité de la source

| Élément | Valeur | Origine de l'information |
|---|---|---|
| Identité STOKORA | `freshretailnet_lt` | registre `contracts/datasets/registry.json` |
| Jeu Hugging Face | `Dingdong-Inc/FreshRetailNet-LT` | API Hub |
| Éditeur | Dingdong Inc. (organisation Hugging Face `Dingdong-Inc`) | fiche du jeu |
| Révision épinglée | `dcf724623c45d4b0029521297618eff1a95668ec` | `HfApi.dataset_info`, résolue le 2026-12-09T22:11:41Z |
| Dernière modification de la révision | 2026-10-09T08:04:36Z | API Hub |
| Version déclarée | « 1.0 (02/02/2026) » | fiche du jeu (déclaration éditeur) |
| Licence | CC BY 4.0 (`license: cc-by-4.0`) | en-tête de la fiche et `card_data` du Hub |
| Accès | public, non restreint (`gated: false`) | API Hub |
| Code de référence éditeur | <https://github.com/Dingdong-Inc/frn-baseline> (Apache-2.0, selon l'en-tête du dépôt) | lecture du dépôt public |

## 2. Acquisition

Méthode officielle, exécutée dans un environnement isolé (`tools/real_data`, uv 0.12.23, CPython 3.13.15, `uv.lock` avec empreintes) :

```python
from datasets import load_dataset
ds = load_dataset("Dingdong-Inc/FreshRetailNet-LT", revision="dcf724623c45d4b0029521297618eff1a95668ec")
```

- `HF_HOME` pointé sous `data/external/freshretailnet_lt/raw/hf_home` : le cache Hub et le cache Arrow restent locaux et ignorés par Git.
- Versions : `datasets 5.2.0`, `huggingface_hub 2.6.0`, `pyarrow 26.0.1`, `duckdb 2.0.1` (profilage).
- Sécurité des dépendances : Trivy 0.77.0 hors ligne (base du 2026-12-07) sur `uv.lock` : 0 CRITICAL, 0 HIGH, 0 MEDIUM (`docs/evidence/real-data-v2/security/trivy_uvlock_real_data.txt` du répertoire de preuves).
- Début : 2026-12-09T22:11:56Z. Fin : 2026-12-09T22:15:06Z. Durée `load_dataset` : 190,05 s (téléchargement et génération Arrow).
- Aucune restriction d'accès contournée. Aucun jeton utilisé.

## 3. Fichiers

| Split | Fichier source | Octets | SHA-256 local | SHA-256 LFS du Hub | Lignes Parquet |
|---|---|---|---|---|---|
| train | `data/train.parquet` | 315 398 578 | `e744c537ed16a8254c50f8456de7c5614866d4d8b6787e3cc3b67be02ea2f1e3` | identique | 7 869 549 (7 870 row groups) |
| eval | `data/eval.parquet` | 2 009 424 | `370ca7f995d2a059744e1659eb681e60db694bec2f80a84252426afdd2b6d626` | identique | 70 000 (70 row groups) |
| — | `README.md` (fiche) | 4 788 | `16c61ec6b799684316b394fac9a2d112de6dcf057402bc54a4cd67d72a402481` | non LFS | — |

**Somme de contrôle.** Dingdong Inc. ne publie aucune somme de contrôle. Le SHA-256 local a été calculé après téléchargement. Il a été comparé à l'empreinte d'objet LFS que le Hub Hugging Face expose pour la révision épinglée. Il s'agit d'une métadonnée du Hub, pas d'une vérification fournie par l'éditeur.

URL résolues : `https://huggingface.co/datasets/Dingdong-Inc/FreshRetailNet-LT/resolve/dcf724623c45d4b0029521297618eff1a95668ec/data/{train,eval}.parquet`.

## 4. Stockage local

```
data/external/freshretailnet_lt/
  raw/hf_home/hub/…/snapshots/<révision>/data/*.parquet   (cache Hub, octets originaux, 317 412 985 o)
  raw/hf_home/datasets/…                                  (cache Arrow généré par datasets, 3 391 352 711 o)
  parquet/train/train.parquet, parquet/eval/eval.parquet  (liens physiques NTFS vers les blobs : aucun octet dupliqué)
  metadata/dataset_card_README.md                         (lien physique vers la fiche)
  manifests/freshretailnet_lt_manifest.json               (manifeste de provenance)
  profiling/profile_v1.json, profile_v1_extra.json, baseline_censoring_v1.json
```

- `.gitignore` (`/data/*`) exclut tout le répertoire. `git check-ignore` : vérifié.
- Le cache Arrow (3,39 Go) vient de la méthode officielle `load_dataset`. STOKORA ne l'utilise pas : le profilage lit les Parquet originaux. Sa suppression libérerait 3,39 Go. C'est une décision du propriétaire, car c'est une opération destructrice.
- Les splits officiels `train` et `eval` sont conservés tels quels.

## 5. Historique des transformations

| Étape | Action | Effet sur les octets source |
|---|---|---|
| 1 | Téléchargement `load_dataset` à révision épinglée | aucun (fichiers originaux) |
| 2 | Liens physiques vers `parquet/<split>/` | aucun |
| 3 | Profilage DuckDB en lecture seule | aucun |
| 4 | Bronze/Silver/Gold Spark | **non exécuté sur données réelles** (portail de sécurité) |

## 6. Reproduire

```powershell
cd tools/real_data
uv sync --frozen
$env:HF_HOME = "<racine>\data\external\freshretailnet_lt\raw\hf_home"
uv run python -I scripts/resolve_revision.py
uv run python -I scripts/acquire_frn.py dcf724623c45d4b0029521297618eff1a95668ec <racine>\data\external\freshretailnet_lt
uv run python -I scripts/build_manifest.py <racine>\data\external\freshretailnet_lt <hub_revision.json> <acquisition.json>
uv run python -I scripts/profile_frn.py <racine>\data\external\freshretailnet_lt <sortie.json>
```

Les preuves brutes (`hub_revision.json`, `acquisition.json`, journaux) sont dans le répertoire de preuves du projet d'origine, `docs/evidence/real-data-v2/`.
