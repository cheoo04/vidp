"""Service Downscale : réduit la vidéo en 360p pour alléger les étapes suivantes.

Contrat : docs/04-contrat-api.md — Explications : docs/06-vision-energie.md
"""
import json
import os
import subprocess
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from energie import MesureEnergie

app = FastAPI(title="vidp-downscale")

HAUTEUR = int(os.getenv("DOWNSCALE_HEIGHT", "360"))
PRESET = os.getenv("DOWNSCALE_PRESET", "veryfast")  # vitesse d'encodage : plus rapide = moins d'énergie
CRF = os.getenv("DOWNSCALE_CRF", "28")              # qualité : 18 = très bonne, 28 = correcte et légère


class Job(BaseModel):
    job_id: str
    video: str
    language: str | None = None


def infos(video: Path) -> dict:
    """Largeur, hauteur, durée et taille d'une vidéo, lues avec ffprobe."""
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:format=duration",
         "-of", "json", str(video)],
        capture_output=True, text=True)
    if r.returncode != 0:
        raise HTTPException(422, f"vidéo illisible : {r.stderr.strip()[-300:]}")
    data = json.loads(r.stdout)
    if not data.get("streams"):
        raise HTTPException(422, "le fichier ne contient pas de piste vidéo")
    flux = data["streams"][0]
    return {"width": flux["width"], "height": flux["height"],
            "duration_s": round(float(data["format"].get("duration", 0)), 2),
            "size_bytes": video.stat().st_size}


def reduire(src: Path, dst: Path) -> None:
    commande = [
        "ffmpeg", "-v", "error", "-y", "-i", str(src),
        # hauteur 360 (sans jamais agrandir une vidéo plus petite), largeur calculée et paire
        "-vf", f"scale=-2:'min({HAUTEUR},ih)'",
        "-c:v", "libx264", "-preset", PRESET, "-crf", CRF,
        "-pix_fmt", "yuv420p",       # format de couleurs lisible par tous les navigateurs
        "-c:a", "aac", "-b:a", "96k",  # on garde le son : P2 (Whisper) en a besoin
        "-movflags", "+faststart",   # la page web peut commencer la lecture avant la fin du téléchargement
        str(dst),
    ]
    r = subprocess.run(commande, capture_output=True, text=True)
    if r.returncode != 0:
        raise HTTPException(422, f"ffmpeg a échoué : {r.stderr.strip()[-300:]}")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/process")
def process(job: Job):
    src = Path(job.video)
    if not src.is_file():
        raise HTTPException(404, f"vidéo introuvable : {src}")
    t0 = time.monotonic()
    dst = src.parent / "downscaled.mp4"

    original = infos(src)
    with MesureEnergie() as mesure:
        reduire(src, dst)
    reduite = infos(dst)

    return {
        "service": "downscale",
        "outputs": {"video": str(dst)},
        "metadata": {"original": original, "downscaled": reduite},
        "duration_ms": int((time.monotonic() - t0) * 1000),
        "stub": False,
        "energy": mesure.resultat(),  # champ en plus, ignoré par l'orchestrateur, lu par energie/bench.py
    }
