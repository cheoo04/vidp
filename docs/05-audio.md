# Partie audio (P2) : langue et sous-titres

Deux services du pipeline local, basés sur **Whisper** (modèle de reconnaissance vocale) via
[faster-whisper](https://github.com/SYSTRAN/faster-whisper), une version rapide sur CPU.

| Service | Modèle | Entrée | Sortie |
|---|---|---|---|
| `services/langident` | `tiny` | la vidéo | la langue et un score de confiance |
| `services/subtitle` | `base` | la vidéo + la langue trouvée | `subtitles.vtt` (WebVTT) |

## Fonctionnement

**langident**
1. extrait l'audio de la vidéo ;
2. repère les passages où quelqu'un parle (VAD, *Voice Activity Detection*) ;
3. demande la langue à Whisper sur les 30 premières secondes de parole au maximum.

**subtitle**
1. saute les silences avec le même principe (VAD) ;
2. transcrit la parole en segments (début, fin, texte), en utilisant la langue donnée par `langident` ;
3. écrit ces segments au format WebVTT, celui que lit la balise HTML `<track>`.

Si personne ne parle ou si la vidéo n'a pas de son, `language` vaut `null` et le fichier de
sous-titres est vide. Une vidéo illisible renvoie une erreur HTTP 422 avec un message.

## Choix techniques

- **Petits modèles** : `tiny` suffit pour reconnaître une langue ; `base` est un compromis entre
  qualité du texte et temps de calcul.
- **Calcul en `int8`** (poids sur 8 bits) : moins de mémoire et plus rapide sur CPU.
- **Modèle inclus dans l'image Docker** : téléchargé à la construction, donc pas besoin d'internet
  au démarrage, ce qui compte pour la démo.
- **Modèle chargé une seule fois**, au démarrage du service, et non à chaque vidéo.
- **Versions figées** dans `requirements.txt` : faster-whisper 1.2.1 plante avec les versions
  récentes de `av` (constaté avec la 19).

## Mesures

PC portable, CPU seul, WSL2 avec 3,5 Go de mémoire. Une mesure par vidéo, relevée dans `metadata.json`.

| Vidéo | Parole | Langue trouvée | Confiance | `langident` | `subtitle` |
|---|---|---|---|---|---|
| Français | ~11 s | `fr` ✅ | 0,923 | 1,6 s | 2,9 s |
| Anglais | 11 s | `en` ✅ | 0,969 | 1,8 s | 3,0 s |
| Allemand | 29 s | `de` ✅ | 0,991 | 1,0 s | 3,1 s |

Qualité des sous-titres : texte exact en anglais, compréhensible avec quelques mots mal reconnus
en français et en allemand.

## Limites connues

- `base` se trompe sur certains mots. Un modèle plus gros (`small`) serait plus précis, mais plus
  lent et plus gourmand en mémoire.
- Un sous-titre peut rester longtemps à l'écran (jusqu'à 18 s dans nos tests) quand la phrase est longue.

## Tester

```bash
docker compose up --build -d
cp ma_video.mp4 data/input/           # avec sudo si « Permission denied »
docker compose logs -f orchestrator   # attendre « terminé »
cat data/done/*/subtitles.vtt
```

Tests unitaires, sans télécharger de modèle (Python 3.12) :

```bash
cd services/langident                 # ou services/subtitle
pip install -r requirements.txt pytest
python -m pytest
```
