# C5 — Apprendre les minéraux des bassins phosphatés sur nos propres images EMIT

*Demande de la cliente (2 décembre 2026) : entraîner les classifieurs sur des données « lourdes »
et utiles au phosphate, c'est-à-dire sur les minéraux qui accompagnent les couches phosphatées.*

## 1. En bref

- **Étiquettes** : le produit minéral de la NASA pour EMIT (**EMIT L2B Minéraux**, EMITL2BMIN v002,
  algorithme Tetracorder), téléchargé pour nos deux scènes, **Khouribga (19/08/2022)** et
  **Youssoufia (16/08/2023)**, et regroupé en **6 familles** présentes dans une série phosphatée :
  carbonates, Mg-OH (chlorite, talc), argiles et micas Al-OH, sulfates d'Al (alunite), silice
  (calcédoine = silex), oxydes de fer. On ne garde que les identifications avec un creux d'au
  moins 2 % : **152 921 pixels étiquetés à Khouribga et 164 320 à Youssoufia**.
- **Dans un même bassin** (validation par blocs de 900 m, jamais de pixel de test voisin d'un
  pixel d'apprentissage), le **SVM** sépare les 6 familles avec une exactitude équilibrée de
  **50 % avec 10 pixels par famille, 61 % avec 30, 70 % avec 100 et 75–77 % avec 1000** (hasard :
  17 %). Il est devant Random Forest et XGBoost à toutes les tailles (de 6 à 15 points), comme sur
  les jeux publics (C4).
- **La règle de l'inspecteur spectral** (position du creux principal → famille, sans apprentissage)
  trouve la bonne *famille de creux* pour 94 % (Khouribga) et 84 % (Youssoufia) des pixels, mais
  elle **ne peut pas séparer** les carbonates de la chlorite et du talc (même zone 2300–2350 nm) et
  elle range la **silice parmi les argiles** (creux large vers 2200–2260 nm).
- **D'un bassin à l'autre**, sur le spectre brut, ça ne marche pas : 43–46 % d'exactitude
  équilibrée (SVM). En ne gardant que la forme des creux SWIR, on monte à 54–58 % (Random Forest,
  meilleur que le SVM dans ce cas) : voir § 4.

## 2. Données

| | Khouribga | Youssoufia |
|---|---|---|
| Granule EMIT L2B | `EMIT_L2B_MIN_002_20220819T140214` | `EMIT_L2B_MIN_002_20230816T145151` |
| Cube de réflectance (application) | `emit_20220819T140214_khouribga-center` | `emit_20230816T145151_youssoufia` |
| Carbonates | 41 130 | 98 599 |
| Mg-OH : chlorite, talc, épidote | 97 245 | 15 464 |
| Argiles et micas Al-OH | 2 962 | 1 240 |
| Sulfates d'Al (alunite) | 8 697 | 39 029 |
| Silice (calcédoine, opale) | 729 | 9 653 |
| Oxydes de fer | 2 158 | 335 |

- `fetch.py` télécharge les deux granules (43 Mio chacun) et vérifie **taille et SHA-512**
  d'après les métadonnées publiques de la NASA (CMR) ; un premier téléchargement avait la bonne
  taille mais un contenu corrompu, d'où cette vérification.
- `l2b.py` remet la carte NASA (géométrie du capteur) sur la grille de nos cubes avec la table
  de géolocalisation fournie (GLT), plus proche voisin.
- On utilise le **groupe 2** du produit (creux vers 2 µm, minéraux du SWIR) ; les oxydes de fer
  viennent des rares pixels où le groupe 2 désigne un oxyde.
- Familles : préfixes des noms Tetracorder (`run_indicators.py::FAMILIES`).

![Familles NASA](results/fig_familles_nasa.png)

## 3. Résultats dans un même bassin

Protocole : 5 plis par blocs de 16 × 16 pixels (≈ 900 m), tampon de 2 pixels ; dans chaque pli,
on tire 10 à 1000 pixels d'apprentissage par famille, et 4000 pixels de test (répartis par
famille). Exactitude **équilibrée** (moyenne des rappels par famille) pour que les familles rares
(silice, argiles) comptent autant que les carbonates. SVM : noyau RBF, C et γ choisis par
validation interne par groupes (même code que C4, `classification/run_classifiers.py`).

| Pixels / famille | SVM Khouribga | SVM Youssoufia | RF (K / Y) | XGBoost (K / Y) |
|---|---|---|---|---|
| 10 | 50 % | 48 % | 42 / 42 % | 41 / 43 % |
| 30 | 62 % | 60 % | 53 / 50 % | 53 / 50 % |
| 100 | 69 % | 70 % | 59 / 55 % | 60 / 58 % |
| 300 | 73 % | 74 % | 63 / 60 % | 65 / 63 % |
| 1000 | 75 % | 77 % | 67 / 63 % | 68 / 66 % |

![Courbe d'apprentissage](results/fig_courbe_apprentissage.png)

**Lecture.** Le nombre de pixels compte beaucoup : passer de 30 à 100 pixels par famille fait
gagner 8 à 10 points. Pour une carte des 6 familles, il faut donc **au moins une centaine de
pixels par famille et par site**, ce qui correspond à la demande de terrain déjà faite (50 à 100
points par type de roche).

## 4. D'un bassin à l'autre

`run_transfer.py` : apprentissage sur tout un bassin (≤ 1000 pixels par famille), test sur l'autre
(≤ 4000 pixels par famille, tirés au hasard), 6 familles. Trois entrées comparées, sur exactement
les mêmes pixels :

- **brut** : la réflectance sur toutes les bonnes bandes (comme au § 3) ;
- **forme** : chaque spectre divisé par sa moyenne (enlève la luminosité) ;
- **creux SWIR** : spectre 2000–2450 nm, continuum retiré (ne garde que la forme des creux).

Exactitude équilibrée (hasard : 17 %) :

| Appris sur → testé sur | Entrée | SVM | Random Forest | XGBoost |
|---|---|---|---|---|
| Khouribga → Youssoufia | brut | 46 % | 41 % | 42 % |
| | forme | 43 % | 41 % | 41 % |
| | **creux SWIR** | 54 % | **58 %** | 57 % |
| Youssoufia → Khouribga | brut | 43 % | 36 % | 44 % |
| | forme | 42 % | 40 % | 44 % |
| | **creux SWIR** | 43 % | **54 %** | **54 %** |

**Lecture.**
- Retirer la luminosité seule (« forme ») ne sert à rien : ce n'est pas l'éclairement qui change
  d'un bassin à l'autre.
- Ne garder que la forme des creux SWIR fait gagner **11 à 18 points** avec Random Forest et
  XGBoost, dans les deux sens. Le modèle apprend alors ce que le géologue lit (position et forme des
  creux), qui se transpose mieux qu'un spectre complet.
- **Le SVM en profite moins** (+8 points dans un sens, rien dans l'autre) : ici, le Random Forest
  fait mieux que le SVM. C'est l'inverse de ce qu'on mesure dans un même bassin (§ 3). Pour un
  modèle appris sur un bassin et appliqué à un autre, le Random Forest sur les creux SWIR est donc
  le meilleur choix mesuré.
- 54–58 % reste loin des 70–77 % obtenus dans un même bassin : **quelques points de terrain par
  site restent nécessaires**.

Résultats : `results/transfer_results.csv`, journal `transfer.log`.

## 5. Contrôle indépendant du démélange (M5)

`compare_unmixing.py` : démélange de l'application sur Youssoufia (EMIT seul, 8 membres purs),
et pour chaque membre, les familles NASA là où il domine (proportion ≥ 0,5).

| Membre | Creux | Part de la zone | NASA là où il domine |
|---|---|---|---|
| EM2 | 2326 nm | 21 % | **carbonates 74 %**, chlorite/talc 21 % |
| EM4 | (faible) 2341 nm | 15 % | **carbonates 59 %**, chlorite/talc 25 % |
| EM5 | 2312 nm | 12 % | **chlorite/talc 64 %**, oxydes de fer 19 % |
| EM3 | 2193 nm | 16 % | **silice 77 %**, alunite 19 % |
| EM6 | 2208 nm | 10 % | **alunite 57 %**, argiles 21 %, silice 16 % |
| EM1 | aucun net | 24 % | mélange (alunite 47 %, carbonates 28 %) |

Les membres purs correspondent bien aux familles de la NASA. Un écart utile : EM3 (2193 nm) était
classé « Al-OH, argiles » par notre lecture par position, alors que la NASA y voit de la
calcédoine (silex). Résultats : `results/unmixing_vs_nasa_youssoufia.csv`.

![Membres purs et abondances](results/fig_membres_abondances_youssoufia.png)

## 6. Limites

- **Les étiquettes ne sont pas une vérité terrain.** Tetracorder compare chaque pixel à une
  bibliothèque de référence et peut se tromper, en particulier entre carbonates et chlorite/talc
  qui ont des creux voisins : la forte proportion de « chlorite » à Khouribga est à vérifier sur
  le terrain. Les exactitudes ci-dessus mesurent l'accord avec la NASA, pas avec la roche.
- **La francolite** (apatite carbonatée, le minéral du phosphate) n'est pas dans le produit NASA :
  on apprend les minéraux qui l'accompagnent, pas le phosphate lui-même.
- Deux scènes, une date chacune ; pixels de 60 m.

## 7. Reproduire

Depuis `lab/` :

```bash
.venv/Scripts/python.exe indicators/fetch.py               # 2 × 43 Mio, jeton Earthdata (.env)
.venv/Scripts/python.exe indicators/run_indicators.py      # ~1 h (SVM avec réglage interne)
.venv/Scripts/python.exe indicators/run_transfer.py        # ~10 min
.venv/Scripts/python.exe indicators/compare_unmixing.py <id du job de démélange>
```
