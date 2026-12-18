# Rapport de contrôle qualité

Contrôles du **18 décembre 2026** sur la branche `feat/c1-recherche-composite`. Poste de test : Windows 11, AMD Ryzen 7 7735HS (16 cœurs logiques), 32 Go de
mémoire, Docker Desktop, sans carte graphique utilisée.

**PASS** : exécuté avec succès. **FAIL** : exécuté, résultat incorrect. **BLOCKED** : non exécuté,
raison indiquée. Un contrôle n’est noté PASS que s’il a réellement été exécuté.

## Bilan

| Contrôle | Résultat |
|---|---|
| Tests du moteur et de l’API (`pytest`) | **PASS** : 237 réussis, 1 ignoré (carte graphique) |
| Mêmes tests dans une copie neuve, installée avec les commandes du README | **PASS** : 233 réussis, 2 ignorés (carte graphique, scènes locales absentes) |
| Parcours dans le navigateur (`npm run test:e2e`) | **PASS** : 13 sur 13 |
| Contrôles complémentaires dans le navigateur | **PASS** : 19 sur 19 après correction |
| Refus des requêtes incorrectes par l’API | **PASS** : 55 requêtes, aucune erreur interne (voir la remarque 1) |
| Style et types : `ruff`, `oxlint`, `tsc` | **PASS** |
| Installation neuve : `uv pip install`, `npm ci`, `npm run build` | **PASS** ; `npm ci` : 0 vulnérabilité signalée |
| Images Docker : construction et état des 5 services, depuis un clone neuf sans fichier `.env` | **PASS** |
| Accès à `localhost:8080` et `localhost:8000` depuis Windows | **FAIL** sur ce poste (voir la remarque 2) |
| Liens et ancres des fichiers Markdown du projet | **PASS** |

Les parcours ont été exécutés sur une pile Docker séparée, avec les scènes réelles préparées de
Khouribga et de Benguerir. Le navigateur tournait dans un conteneur relié au réseau de
l’application, à cause de la remarque 2.

## Fonctionnalités testées

| Fonction | Ce qui a été vérifié | Résultat |
|---|---|---|
| Navigation | Quatre onglets, carte, journal des traitements, raccourcis clavier | PASS |
| Affichage | 1920×1080, 1280×720, 1024×768, 768×1024 et 390×844 : pas de débordement, console et réseau sans erreur | PASS |
| Panneau latéral | Redimensionnement à la souris et au clavier, largeur mémorisée | PASS |
| Choix de la zone | Site, polygone, contour qui se recoupe refusé | PASS |
| Recherche d’images | Catalogues réels, paires proposées, composite Sentinel-2 | PASS |
| Formulaire de recherche | Dates inversées et absence de capteur refusées | PASS |
| Acquisition Sentinel-2 | Téléchargement réel, aperçu, suppression | PASS |
| Acquisition EMIT | Téléchargement complet de la scène du 19/08/2022 (985 Mo) et préparation, avec le jeton de `.env.demo` | PASS : 50 s |
| Recalage | Scènes réelles, rapport d’erreur, comparateur avant / après | PASS |
| Choix des images à recaler | Les deux images proposées concernent le même site | PASS après correction |
| Fusion hybride | Khouribga, cube téléchargeable | PASS |
| Fusion CNMF | Khouribga, 6 min 15 s | PASS après correction |
| Fusion MHFU-former | Benguerir, 1 min 50 s | PASS |
| Fusion bilinéaire | Khouribga, 46 s | PASS |
| EMIT seul | Préparation du cube et démélange | PASS |
| Annulation | Un traitement en cours ; confirmation avant d’annuler tout | PASS |
| Graines | Import CSV, ligne invalide signalée, export | PASS |
| Segmentation | Croissance de région, Random Walker, SVM, tableau de comparaison | PASS |
| Exports | GeoJSON, GeoPackage, Shapefile, GeoTIFF, CSV, JSON | PASS : fichiers servis et non vides ; non ouverts dans QGIS |
| Inspecteur spectral | Courbes EMIT et Sentinel-2 au clic | PASS |
| Validation de terrain | Plan de points, import d’une fiche remplie **fictive**, calcul de la précision | PASS |
| Rapport géologique | Génération, lecture, dossier ZIP | PASS ; l’impression en PDF n’a pas été testée |
| Démélange | Spectres, cartes, tableau et fichiers téléchargeables | PASS |
| API en panne | Message d’erreur visible | PASS |
| Calcul sur carte graphique | — | BLOCKED : CuPy non installé |

## Défauts trouvés et corrigés

| Défaut | Correction |
|---|---|
| L’onglet Recalage proposait par défaut une image EMIT de Khouribga avec une image Sentinel-2 de Benguerir, sans nommer les sites | Choix d’un vrai couple, mise à jour quand l’image EMIT change, nom du site en tête. Nouveau test automatique |
| La fusion CNMF était très lente dans Docker : arrêtée après 10 min, à 8 blocs sur 18 | Calcul par petits groupes de pixels : l’étape mesurée passe de 4,7 s à 0,4 s par essai, avec un écart inférieur à 2 × 10⁻⁶. Nouveau test automatique |
| Une erreur 404 apparaissait dans la console à chaque nouvelle segmentation | La validation enregistrée n’est demandée que si elle existe |
| Le premier chargement de la page transférait 6,1 Mo de code | Les graphiques sont chargés à la demande : 1,4 Mo au départ |
| L’interface annonçait CNMF en « ≈ 3 min » et MHFU-former « pas encore évalué » | Durée et description corrigées selon les mesures |
| Rapport géologique : sommaire numéroté deux fois et phrases en anglais | Numérotation simple, phrases traduites |
| Quatre erreurs `ruff` | Corrigées |

## Nettoyage

- Les douze fiches de travail internes de `docs/tickets/` sont retirées ; elles restent dans l’historique Git.
- Le PDF du cahier des charges est retiré du dépôt ; ses exigences sont résumées dans `docs/CONTEXT.md`.
- Les anciens intitulés numérotés sont remplacés par le nom des fonctions : acquisition, recalage,
  annotation, démélange.
- Les captures du README ont été refaites dans l’application ; aucune n’est retouchée.
- Aucune donnée, aucun modèle et aucune expérience n’ont été supprimés.

## Remarques et limites

1. **Recherche sur une très grande zone.** L’API accepte une zone couvrant tout le Maroc. Ce n’est
   pas contraire à sa description, mais la recherche peut être longue.
2. **Ports Docker inaccessibles depuis Windows sur ce poste.** Les services fonctionnent, mais rien
   ne répond sur `localhost:8080`. Un simple serveur nginx échoue de la même façon : l’application
   n’est donc pas en cause. Le réglage `networkingMode=mirrored` du fichier `.wslconfig` est la cause
   la plus probable ; cela n’a pas été confirmé, car ce réglage personnel n’a pas été modifié.
3. **Pas de validation géologique.** Ces contrôles portent sur le logiciel. Les graines et les
   fiches de terrain utilisées sont des données de démonstration.
4. **Résultats sensibles à la méthode.** Avec les mêmes 18 graines, la surface compatible avec le
   phosphate vaut 700,5 ha (Random Walker), 169,6 ha (SVM) ou 32,3 ha (croissance de région).
5. **Parcours de démonstration vidéo.** `frontend/tests/demo/tour.spec.ts` n’a pas été lancé ; il
   attend une interface compilée en mode développement.
6. **Taille du graphique.** Le module des graphiques pèse 4,6 Mo et déclenche un avertissement à la
   compilation, sans effet sur le fonctionnement.

## Refaire les contrôles

Les commandes sont dans la section [Développement et tests](README.md#développement-et-tests) du README.
