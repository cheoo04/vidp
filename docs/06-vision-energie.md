# Partie vision et énergie (P3) : réduction, animaux, mesures

| Service | Outil | Entrée | Sortie |
|---|---|---|---|
| `services/downscale` | ffmpeg | `source.mp4` | `downscaled.mp4` en 360p + dimensions/durée/taille avant et après |
| `services/animal` | YOLOv8 nano (ONNX Runtime) | `downscaled.mp4` | liste des animaux : `label`, `count`, `first_seen_s`, `max_confidence` |
| `energie/bench.py` | — | vidéos de `data/bench/` | tableau d'énergie avant/après |

Les deux services respectent [le contrat d'API](04-contrat-api.md). Ils ajoutent seulement un champ
`energy` dans leur réponse (énergie consommée), que l'orchestrateur ignore.

## Fonctionnement

**downscale**
1. lit les dimensions, la durée et la taille de la vidéo avec `ffprobe` ;
2. la réencode en 360 pixels de haut (H.264 + AAC), sans jamais agrandir une vidéo plus petite ;
3. garde le son (Whisper en a besoin) et ajoute `+faststart` pour que la page web la lise tout de suite.

**animal**
1. `ffmpeg` extrait **1 image toutes les 2 s**, déjà mise au format carré attendu par YOLO ;
2. YOLOv8 nano repère les objets ; on garde les 10 animaux de COCO avec une confiance ≥ 0,5 ;
3. la NMS (*Non-Maximum Suppression*) fusionne les boîtes qui entourent le même animal ;
4. `count` = nombre maximal d'individus visibles **en même temps** sur une image.

## Gouverneur d'énergie

Le service `animal` choisit un profil de réglages selon la charge :

| Mode | Images analysées | Taille d'image | Cœurs CPU | Quand |
|---|---|---|---|---|
| `naif` | 5 par seconde | 640 px | tous | référence « avant optimisation » (bench uniquement) |
| `perf` | 1 toutes les 2 s | 640 px | tous | plus de 3 vidéos en attente dans `data/input` |
| `eco` | 1 toutes les 2 s | 320 px | 1 | sinon (cas normal) |

Réglable par variables d'environnement : `ENERGY_MODE` (forcer un mode), `SEUIL_FILE` (défaut 3).
Le gouverneur **CPU** de Linux (`powersave` / `schedutil` / `performance`, voir
[01-comprendre-le-projet.md §3.10](01-comprendre-le-projet.md)) sera comparé en semaine 3,
sur une machine physique.

## Mesure de l'énergie

- **RAPL** (compteur d'énergie intégré au processeur) quand il est lisible : Linux sur une machine physique.
- Sinon (WSL2, VM, Mac) **estimation** : énergie (J) = temps CPU × TDP ÷ nombre de cœurs.
  Le TDP (puissance maximale du processeur) se règle avec `CPU_TDP_W` (défaut 15 W).
  La valeur absolue est approximative, mais la **comparaison avant/après** reste valable.

## Choix techniques

- **Réduire d'abord** : les étapes suivantes traitent environ 4 fois moins de pixels.
- **ONNX Runtime plutôt que PyTorch** : l'image Docker finale ne contient pas PyTorch (~1 Go).
  Le modèle est converti en ONNX pendant la construction de l'image, dans une étape jetée ensuite.
- **Modèle inclus dans l'image** et chargé une seule fois, au démarrage.
- **Les images sont extraites par ffmpeg** directement au bon format : pas d'OpenCV, pas de fichiers temporaires.

## Mesures

> À remplacer par les résultats de `make bench` sur nos 3 vidéos test (chien, chat, oiseau).

Test préliminaire : vidéo de chat de 10 s en 720p, 2 cœurs, méthode estimation, moyenne de 3 passages.

| Scénario | Résolution | Énergie (J) | Durée (s) | Puissance (W) | Images analysées | Animaux |
|---|---|---|---|---|---|---|
| AVANT (naif) | originale | 69,8 | 4,69 | 14,9 | 50 | cat ×1 |
| APRÈS (perf) | 360p | 17,8 | 1,42 | 12,5 | 5 | cat ×1 |
| APRÈS (eco) | 360p | 12,1 | 1,07 | 11,3 | 5 | cat ×1 |

→ **−83 % d'énergie** en mode eco (coût du downscale inclus), avec la même détection.

## Limites connues

- 1 image toutes les 2 s peut rater un animal qui passe très vite.
- En mode eco (320 px), un animal petit ou lointain peut ne pas être détecté.
- Sans RAPL, l'énergie est une estimation.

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
make bench                               # -> energie/resultats.md
```

Tests unitaires (Python 3.12 + ffmpeg, sans modèle YOLO) :

```bash
cd services/downscale                    # ou services/animal
pip install -r requirements.txt pytest
python -m pytest
```
