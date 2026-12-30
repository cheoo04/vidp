# Partie vision et énergie (P3) : réduction, animaux, mesures

| Service | Outil | Entrée | Sortie |
|---|---|---|---|
| `services/downscale` | ffmpeg | `source.mp4` | `downscaled.mp4` en 360p + dimensions/durée/taille avant et après |
| `services/animal` | YOLO11 nano (ONNX Runtime) | `downscaled.mp4` | liste des animaux : `label`, `count`, `first_seen_s`, `max_confidence` |
| `energie/bench.py` | — | vidéos de `data/bench/` | tableau d'énergie avant/après |
| `energie/bench_modeles.py` | — | vidéos de `data/bench/` | comparaison de 3 modèles YOLO |

Les deux services respectent [le contrat d'API](04-contrat-api.md). Ils ajoutent seulement un champ
`energy` dans leur réponse (énergie consommée), que l'orchestrateur ignore.

## Fonctionnement

**downscale**
1. lit les dimensions, la durée et la taille de la vidéo avec `ffprobe` ;
2. la réencode en 360 pixels de haut (H.264 + AAC), sans jamais agrandir une vidéo plus petite ;
3. garde le son (Whisper en a besoin) et ajoute `+faststart` pour que la page web la lise tout de suite.

**animal**
1. `ffmpeg` extrait **1 image toutes les 2 s**, déjà mise au format carré attendu par YOLO ;
2. YOLO11 nano repère les objets ; on garde les 10 animaux de COCO avec une confiance ≥ 0,5 ;
3. la NMS (*Non-Maximum Suppression*) fusionne les boîtes qui entourent le même animal, toutes espèces
   confondues : si un « chat » et un « chien » désignent la même zone, on garde l'étiquette la plus sûre ;
4. un animal n'est retenu que s'il est visible **au moins 4 s au total** (ou un quart de la vidéo si elle
   est très courte) : une erreur de YOLO ne dure en général qu'une image ;
5. `count` = nombre d'individus visibles en même temps **le plus fréquent** sur les images où il apparaît.

Chaque détection est écrite dans le journal du service : `docker compose logs animal`.

## Gouverneur d'énergie

Le service `animal` choisit un profil de réglages selon la charge :

| Mode | Images analysées | Taille d'image | Cœurs CPU | Quand |
|---|---|---|---|---|
| `naif` | 5 par seconde | 640 px | tous | référence « avant optimisation » (bench uniquement) |
| `perf` | 1 toutes les 2 s | 640 px | tous | plus de 3 vidéos en attente dans `data/input` |
| `eco` | 1 toutes les 2 s | 320 px | 1 | sinon (cas normal) |

Réglable par variables d'environnement : `ENERGY_MODE` (forcer un mode), `SEUIL_FILE` (défaut 3).
Le gouverneur **CPU** de Linux (`powersave` / `schedutil` / `performance`, voir
[01-comprendre-le-projet.md §3.10](01-comprendre-le-projet.md)) sera comparé en semaine 3.

## Mesure de l'énergie

- **RAPL** (compteur d'énergie intégré au processeur Intel/AMD) sur Linux, machine physique.
  Docker cache ce compteur aux containers : `make bench` le détecte et le rend visible en lecture seule
  grâce à `energie/rapl.yml`. RAPL mesure **tout le processeur** (y compris ce qui tourne à côté) :
  il faut lancer le bench sur une machine au repos.
- Sinon (WSL2, VM, Mac) **estimation** : énergie (J) = temps CPU × TDP ÷ nombre de cœurs.
  Le TDP (puissance maximale du processeur) se règle avec `CPU_TDP_W` (défaut 15 W).
  La valeur absolue est approximative, mais la **comparaison avant/après** reste valable.

## Choix techniques

- **Réduire d'abord** : les étapes suivantes traitent environ 4 fois moins de pixels.
- **YOLO11 nano** : choisi après comparaison avec YOLOv8 nano et YOLOv8 small (voir plus bas).
- **ONNX Runtime plutôt que PyTorch** : l'image Docker finale ne contient pas PyTorch (~1 Go).
  Le modèle est converti en ONNX pendant la construction de l'image, dans une étape jetée ensuite.
- **Modèle inclus dans l'image** et chargé une seule fois, au démarrage.
- **Les images sont extraites par ffmpeg** directement au bon format : pas d'OpenCV, pas de fichiers temporaires.

## Mesures

PC portable Intel Core i5-8250U (4 cœurs, TDP 15 W), Ubuntu, Docker, **mesure RAPL réelle**.
Moyenne de 3 passages. « APRÈS » inclut le coût du downscale. Résultats bruts : `energie/resultats.md`.
Mesures faites avec YOLOv8 nano ; YOLO11 nano, adopté ensuite, consomme encore 7 à 12 % de moins.

| Vidéo | Durée | AVANT (naif) | APRÈS (perf) | APRÈS (eco) | Gain eco |
|---|---|---|---|---|---|
| chien | 21 s | 166 J · 9,3 s | 54 J · 2,9 s | 43 J · 2,4 s | **−74 %** |
| chat | 50 s | 381 J · 21,1 s | 129 J · 6,4 s | 100 J · 4,9 s | **−74 %** |
| oiseau | 45 s | 367 J · 21,1 s | 137 J · 7,4 s | 115 J · 6,1 s | **−69 %** |

La puissance moyenne change peu (18 à 20 W) : l'économie vient surtout de la **durée**, divisée par 3 à 4,
car il y a 10 fois moins d'images à analyser, et des images plus petites.

**Qualité de la détection** (mode eco, celui du pipeline) :

| Vidéo | Réalité | Détecté | |
|---|---|---|---|
| chien | 1 chien | dog ×1 | ✅ |
| oiseau | 1 oiseau | bird ×1 | ✅ |
| chat | 1 chat | cat ×1 + dog ×1 | ⚠️ le chat est aussi pris pour un chien |

Avant le filtre de présence (4 s), on obtenait aussi un ours, un oiseau et un chat imaginaires,
et l'oiseau était compté deux fois.

## Comparaison de modèles : YOLOv8n, YOLO11n, YOLOv8s

Question : un autre modèle détecte-t-il mieux, et à quel coût en énergie ?

| Modèle | Rôle | Précision officielle (mAP COCO) | Paramètres | Calculs par image |
|---|---|---|---|---|
| YOLOv8n | nano, notre 1er choix | 37,3 | 3,2 M | 8,7 GFLOPs |
| YOLO11n | nano de génération suivante | 39,5 | 2,6 M | 6,5 GFLOPs |
| YOLOv8s | small, 3x plus gros | 44,9 | 11,2 M | 28,6 GFLOPs |

Chiffres d'Ultralytics ([comparatif officiel](https://docs.ultralytics.com/compare/yolov8-vs-yolo11/)).
**mAP** = note de précision sur le jeu de test COCO ; **paramètres** = taille du modèle ;
**FLOPs** = nombre de calculs pour une image, ce qui consomme l'énergie.

**Nos mesures** (`make bench-modeles`, RAPL, 3 vidéos, détection seule, moyenne de 3 passages).
« Bon animal » = % d'images où l'animal attendu est trouvé ; « erreur » = % d'images où une autre
espèce est annoncée ; « vidéos ✅ » = résultat final exact. Détail par vidéo : `energie/modeles.md`.

| Mode | Modèle | Énergie (vs YOLOv8n) | Bon animal | Erreur | Vidéos ✅ |
|---|---|---|---|---|---|
| eco | YOLOv8n | ×1,00 | 68 % | 19 % | 2/3 |
| eco | **YOLO11n** | **×0,93** | **73 %** | **13 %** | 2/3 |
| eco | YOLOv8s | ×2,02 | 84 % | 13 % | 2/3 |
| perf | YOLOv8n | ×1,00 | 56 % | 3 % | 2/3 |
| perf | YOLO11n | ×0,88 | 56 % | 13 % | 2/3 |
| perf | YOLOv8s | ×2,19 | 80 % | 16 % | 2/3 |

Ce qu'on en retient :

- **YOLO11n remplace YOLOv8n dans le pipeline** : en mode eco il consomme 7 % de moins, trouve le bon
  animal plus souvent (73 % contre 68 %) et se trompe moins (13 % contre 19 %).
- **YOLOv8s double la consommation sans changer le résultat final** : il voit l'animal sur plus
  d'images (84 %), mais les trois vidéos donnent la même réponse qu'avec un nano. Il ne vaut le coût que
  si l'on a besoin de repérer un animal visible très peu de temps.
- **Aucun des trois ne corrige la confusion chat/chien** sur `chat.mp4` (40 à 48 % d'images en erreur
  pour tous) : cette vidéo est ambiguë pour tous les modèles entraînés sur COCO, gros ou petit.
- **Le mode eco (320 px) ne détecte pas moins bien que le mode perf (640 px)** sur nos vidéos, où les
  animaux sont en gros plan, et il coûte 2 à 3 fois moins d'énergie.

Limite de l'expérience : 3 vidéos seulement ; à confirmer sur davantage d'exemples.

## Limites connues

- **Confusion chat/chien** : dans `chat.mp4`, le chat entier est vu comme un chien sur une dizaine
  d'images (confiance jusqu'à 0,93). Aucun filtre ne peut le corriger, et le modèle plus gros (YOLOv8s)
  fait la même erreur pour 2 fois plus d'énergie (voir la comparaison de modèles).
- 1 image toutes les 2 s peut rater un animal visible moins de 4 s.
- En mode eco (320 px), un animal petit ou lointain peut ne pas être détecté.
- Sans RAPL (WSL2, VM), l'énergie est une estimation.

## Tester

```bash
docker compose up --build -d
cp ma_video.mp4 data/input/
docker compose logs -f orchestrator      # attendre « terminé »
cat data/done/*/metadata.json            # parties "video" et "animals"
```

Mesures avant/après :

```bash
cp chien.mp4 chat.mp4 oiseau.mp4 data/bench/
make bench                               # -> energie/resultats.md (RAPL utilisé automatiquement s'il existe)
make bench-modeles                       # -> energie/modeles.md (yolov8n / yolo11n / yolov8s)
```

Tests unitaires (Python 3.12 + ffmpeg, sans modèle YOLO) :

```bash
cd services/downscale                    # ou services/animal
pip install -r requirements.txt pytest
python -m pytest
```
