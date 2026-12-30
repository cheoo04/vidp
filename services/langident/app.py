"""Service LangIdent : détecte la langue parlée dans la vidéo (Whisper « tiny »).

Étapes : extraire l'audio -> garder seulement la parole (VAD) -> demander la langue à Whisper.
Contrat : docs/04-contrat-api.md
"""
import os
import time
from pathlib import Path

import av
import numpy as np
from fastapi import FastAPI, HTTPException
from faster_whisper import WhisperModel, decode_audio
from faster_whisper.vad import collect_chunks, get_speech_timestamps
from pydantic import BaseModel

app = FastAPI(title="vidp-langident")

# Chargé UNE seule fois, au démarrage du service (c'est l'étape lente).
# int8 = poids du modèle sur 8 bits : plus rapide et moins de mémoire sur CPU.
model = WhisperModel(os.getenv("WHISPER_MODEL", "tiny"), device="cpu", compute_type="int8")


class Job(BaseModel):
    job_id: str
    video: str
    language: str | None = None


@app.get("/health")
def health():
    return {"status": "ok"}


def has_audio(src: Path) -> bool:
    with av.open(str(src)) as container:
        return len(container.streams.audio) > 0


def detect(src: Path) -> tuple[str | None, float]:
    """Renvoie (langue, confiance), ou (None, 0.0) si personne ne parle."""
    if not has_audio(src):
        return None, 0.0
    audio = decode_audio(str(src))  # tableau de sons, mono, 16 kHz
    # VAD (Voice Activity Detection) : repère les passages où quelqu'un parle.
    # Sans ça, Whisper inventerait une langue sur de la musique ou du silence.
    speech = get_speech_timestamps(audio)
    if not speech:
        return None, 0.0
    chunks, _ = collect_chunks(audio, speech)
    # detect_language n'utilise que les 30 premières secondes de parole : rapide et économe.
    language, confidence, _ = model.detect_language(np.concatenate(chunks))
    return language, round(float(confidence), 3)


@app.post("/process")
def process(job: Job):
    src = Path(job.video)
    if not src.is_file():
        raise HTTPException(404, f"vidéo introuvable : {src}")
    t0 = time.monotonic()
    try:
        language, confidence = detect(src)
    except av.FFmpegError as e:
        raise HTTPException(422, f"vidéo illisible : {e}")

    return {
        "service": "langident",
        "outputs": {},
        "metadata": {"language": language, "confidence": confidence},
        "duration_ms": int((time.monotonic() - t0) * 1000),
        "stub": False,
    }
