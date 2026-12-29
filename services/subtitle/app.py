"""Service Subtitle : génère les sous-titres (WebVTT) de la vidéo (Whisper « base »).

Étapes : transcrire l'audio en segments (début, fin, texte) -> les écrire au format .vtt.
Contrat : docs/04-contrat-api.md
"""
import os
import time
from pathlib import Path

import av
from fastapi import FastAPI, HTTPException
from faster_whisper import WhisperModel
from pydantic import BaseModel

app = FastAPI(title="vidp-subtitle")

# Chargé UNE seule fois, au démarrage du service (c'est l'étape lente).
# int8 = poids du modèle sur 8 bits : plus rapide et moins de mémoire sur CPU.
model = WhisperModel(os.getenv("WHISPER_MODEL", "base"), device="cpu", compute_type="int8")


class Job(BaseModel):
    job_id: str
    video: str
    language: str | None = None


@app.get("/health")
def health():
    return {"status": "ok"}


def ts(seconds: float) -> str:
    """12.5 -> '00:00:12.500' (format horaire WebVTT)."""
    ms = round(seconds * 1000)  # on arrondit d'abord, sinon 59.9996 donnerait « 60.000 »
    s, ms = divmod(ms, 1000)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def to_vtt(segments: list[tuple[float, float, str]]) -> str:
    lines = ["WEBVTT", ""]
    for i, (start, end, text) in enumerate(segments, 1):
        # & < > ont un sens spécial en WebVTT : il faut les échapper
        text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        lines += [str(i), f"{ts(start)} --> {ts(end)}", text, ""]
    return "\n".join(lines)


def has_audio(src: Path) -> bool:
    with av.open(str(src)) as container:
        return len(container.streams.audio) > 0


def transcribe(src: Path, language: str | None) -> tuple[list[tuple[float, float, str]], str | None]:
    """Renvoie (segments, langue). Liste vide si personne ne parle."""
    if not has_audio(src):
        return [], language
    # vad_filter saute les silences et la musique (moins de calcul, moins de texte inventé).
    # condition_on_previous_text=False évite que Whisper répète la même phrase en boucle.
    result, info = model.transcribe(str(src), language=language, vad_filter=True,
                                    condition_on_previous_text=False)
    # « result » est un générateur : la transcription se fait vraiment pendant cette boucle.
    segments = [(s.start, s.end, s.text.strip()) for s in result if s.text.strip()]
    # Si langident n'a rien trouvé, on donne la langue vue par Whisper, sauf si personne ne parle.
    return segments, language or (info.language if segments else None)


@app.post("/process")
def process(job: Job):
    src = Path(job.video)
    if not src.is_file():
        raise HTTPException(404, f"vidéo introuvable : {src}")
    t0 = time.monotonic()
    try:
        segments, language = transcribe(src, job.language)
    except av.FFmpegError as e:
        raise HTTPException(422, f"vidéo illisible : {e}")

    dst = src.parent / "subtitles.vtt"
    dst.write_text(to_vtt(segments), encoding="utf-8")

    return {
        "service": "subtitle",
        "outputs": {"subtitles": str(dst)},
        "metadata": {"format": "vtt", "segments": len(segments), "language": language},
        "duration_ms": int((time.monotonic() - t0) * 1000),
        "stub": False,
    }
