# Contrat des scènes préparées (acquisition → traitement)

Le recalage et la segmentation utilisent les scènes produites par l'acquisition.
Ce document fixe ce qu'ils attendent. Le respecter rend l'intégration automatique.

## 1. Ce que l'acquisition dépose, pour chaque scène préparée

```
data/interim/<scene_id>/
├── reflectance.tif     GeoTIFF float32 (B, H, W), réflectance en fraction (0–1), nodata −9999
├── quality.tif         optionnel : EMIT cloud_probability (float) ou Sentinel-2 SCL (uint8)
└── manifest.json       métadonnées, validées par le schéma ci-dessous
```

- **Schéma officiel** : [`contracts/scene_product.schema.json`](contracts/scene_product.schema.json)
  (JSON Schema 2020-12, généré depuis `backend/app/schemas/scene.py`).
- **Exemple réel** (EMIT, Khouribga) : [`contracts/example_manifest_emit.json`](contracts/example_manifest_emit.json).
- Chemins **relatifs au dossier `data/`**, séparateur `/`. `checksum_sha256` est celui de `reflectance.tif`.

## 2. Règles de préparation

| Point | Hyperspectral (EMIT / PRISMA / EnMAP) | Sentinel-2 L2A |
|---|---|---|
| `kind` | `hsi` | `msi` |
| Géométrie | **grille native, sans rééchantillonnage** (le recalage fait une seule interpolation) | grille 10 m UTM ; bandes 20 m répliquées 2×2 au plus proche |
| Bandes | toutes, avec `wavelength_nm`, `fwhm_nm`, `good` (bandes vapeur d'eau `good=false`) | `B02 B03 B04 B08 B05 B06 B07 B8A B11 B12`, ρ = (DN + BOA_ADD_OFFSET) / 10000 |
| Découpage | emprise du ROI + marge ≈ 0,01° | même ROI, bornes calées sur 10 m |
| Qualité | `cloud_probability` dans `quality.tif` | SCL dans `quality.tif` |

## 3. Routes

- **`GET /api/data/scenes`** (`backend/app/api/data/scenes.py`) renvoie la liste des manifestes lus dans
  `data/interim/*/manifest.json` (réponse = `SceneProduct[]`).
- Le traitement n'appelle **aucune autre** route `/api/data/*`.

## 4. Vérifier sa production avant de l'intégrer

```powershell
cd backend
.venv\Scripts\python.exe -m pytest -q -m realdata tests/unit/test_contracts.py   # valide chaque manifest de data/interim
```
Le script `backend/scripts/make_fixtures.py` est une implémentation de référence de ce contrat,
à partir des fichiers EMIT `.nc` et Sentinel-2 `.SAFE`.

## 5. Évolution du contrat
Toute modification de `SceneProduct` se décide à deux. Ensuite on lance
`backend/scripts/export_contracts.py`. Le test `test_published_contract_is_up_to_date` échoue tant
que `docs/contracts/` n'est pas régénéré.
