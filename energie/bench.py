"""Banc de mesure AVANT / APRÈS pour la partie énergie (P3).

Pour chaque vidéo de data/bench/ et chaque scénario, on appelle les VRAIS services
(downscale et animal) et on relève l'énergie qu'ils ont mesurée. On répète 3 fois et on garde la moyenne.

  AVANT : animal en mode « naif » sur la vidéo ORIGINALE (5 images/s, 640 px, tous les cœurs)
  APRÈS : downscale 360p + animal en mode « perf » ou « eco » sur la vidéo réduite (1 image / 2 s)

Lancement (depuis la racine du dépôt) :  make bench
Résultat : energie/resultats.md (tableau à copier dans docs/06-vision-energie.md) + energie/resultats.csv
"""
import csv
import os
import shutil
import statistics
import sys
import time
from pathlib import Path

import httpx

DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
DOWNSCALE_URL = os.getenv("DOWNSCALE_URL", "http://downscale:8000")
ANIMAL_URL = os.getenv("ANIMAL_URL", "http://animal:8000")
SORTIE = Path(os.getenv("BENCH_OUT", Path(__file__).parent))
REPETITIONS = int(os.getenv("REPETITIONS", "3"))
VIDEO_EXT = {".mp4", ".mkv", ".mov", ".webm", ".avi"}


def appeler(client: httpx.Client, url: str, video: Path, mode: str | None = None) -> dict:
    params = {"mode": mode} if mode else {}
    r = client.post(f"{url}/process", json={"job_id": "bench", "video": str(video)},
                    params=params, timeout=1800)
    r.raise_for_status()
    return r.json()


def attendre_services(client: httpx.Client, delai_max: int = 300):
    """Attend que chaque service réponde à /health (le service animal met quelques secondes à charger YOLO)."""
    for url in (DOWNSCALE_URL, ANIMAL_URL):
        debut = time.monotonic()
        while True:
            try:
                if client.get(f"{url}/health", timeout=5).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if time.monotonic() - debut > delai_max:
                sys.exit(f"{url} ne répond pas après {delai_max} s : vérifiez « docker compose ps »")
            print(f"en attente de {url} ...", flush=True)
            time.sleep(3)


def moyenne(mesures: list[dict], cle: str) -> float:
    return statistics.mean(m[cle] for m in mesures)


def main():
    videos = sorted(f for f in (DATA_DIR / "bench").glob("*") if f.suffix.lower() in VIDEO_EXT)
    if not videos:
        sys.exit("Aucune vidéo : copiez vos 3 vidéos test dans data/bench/")
    lignes = []
    with httpx.Client() as client:
        attendre_services(client)
        # 1er appel pour rien : on ne mesure pas le « réveil » des services
        appeler(client, ANIMAL_URL, videos[0], "eco")
        for video in videos:
            travail = DATA_DIR / "work" / f"bench-{video.stem}"
            travail.mkdir(parents=True, exist_ok=True)
            source = travail / f"source{video.suffix.lower()}"
            shutil.copy(video, source)

            down = [appeler(client, DOWNSCALE_URL, source) for _ in range(REPETITIONS)]
            petite = Path(down[0]["outputs"]["video"])
            e_down = [d["energy"] for d in down]

            for mode, entree, avec_downscale in [("naif", source, False),
                                                  ("perf", petite, True),
                                                  ("eco", petite, True)]:
                res = [appeler(client, ANIMAL_URL, entree, mode) for _ in range(REPETITIONS)]
                e = [r["energy"] for r in res]
                joules = moyenne(e, "joules") + (moyenne(e_down, "joules") if avec_downscale else 0)
                secondes = moyenne(e, "seconds") + (moyenne(e_down, "seconds") if avec_downscale else 0)
                meta = res[0]["metadata"]
                lignes.append({
                    "video": video.name,
                    "scenario": "AVANT (naif)" if mode == "naif" else f"APRÈS ({mode})",
                    "resolution": "originale" if mode == "naif" else "360p",
                    "energie_J": round(joules, 2),
                    "duree_s": round(secondes, 2),
                    "puissance_W": round(joules / secondes, 2) if secondes else 0,
                    "images_analysees": meta["frames_analyzed"],
                    "animaux": ", ".join(f'{a["label"]} x{a["count"]}' for a in meta["animals"]) or "aucun",
                    "methode": e[0]["method"],
                })
                print(lignes[-1], flush=True)
            shutil.rmtree(travail)

    SORTIE.mkdir(parents=True, exist_ok=True)
    with (SORTIE / "resultats.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=lignes[0].keys())
        w.writeheader()
        w.writerows(lignes)
    cles = list(lignes[0])
    tableau = ["| " + " | ".join(cles) + " |", "|" + "---|" * len(cles)]
    tableau += ["| " + " | ".join(str(l[c]) for c in cles) + " |" for l in lignes]
    (SORTIE / "resultats.md").write_text("\n".join(tableau) + "\n")
    print(f"\nTableau écrit dans {SORTIE / 'resultats.md'}")


if __name__ == "__main__":
    main()
