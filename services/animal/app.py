"""Service Animal detect : détecte les animaux présents dans la vidéo avec YOLO11 nano (ONNX Runtime).

Contrat : docs/04-contrat-api.md — Explications : docs/06-vision-energie.md
"""
import logging
import os
import subprocess
import time
from collections import Counter
from pathlib import Path

import numpy as np
import onnxruntime as ort
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from energie import MesureEnergie

app = FastAPI(title="vidp-animal")

# Modèles inclus dans l'image (fichiers /models/<nom>.onnx) :
#   yolo11n = nano récent, DÉFAUT du pipeline (le plus économe et le plus juste des nano, voir
#   docs/06-vision-energie.md) | yolov8n = nano précédent | yolov8s = small, ~3x plus gros
DOSSIER_MODELES = Path(os.getenv("YOLO_DIR", "/models"))
MODELE_DEFAUT = os.getenv("YOLO_MODEL_NAME", "yolo11n")
DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
CONF_MIN = float(os.getenv("CONF_MIN", "0.5"))  # on ignore les détections moins sûres que 50 %
SEUIL_FILE = int(os.getenv("SEUIL_FILE", "3"))  # plus de 3 vidéos en attente -> mode perf
# Un animal n'est retenu que s'il est visible au moins 4 s au total (ou 1/4 de la vidéo si elle est
# très courte) : une vraie bête reste à l'écran, une erreur de YOLO ne dure en général qu'une image.
PRESENCE_MIN_S = float(os.getenv("PRESENCE_MIN_S", "4"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [animal] %(message)s")
log = logging.getLogger("animal")

# Classes « animaux » du jeu de données COCO (les 80 objets que YOLO connaît) : numéro -> nom
COCO_ANIMALS = {14: "bird", 15: "cat", 16: "dog", 17: "horse", 18: "sheep",
                19: "cow", 20: "elephant", 21: "bear", 22: "zebra", 23: "giraffe"}

# GOUVERNEUR D'ÉNERGIE : 3 profils de réglages. fps = images analysées par seconde de vidéo,
# imgsz = taille de l'image donnée à YOLO, threads = cœurs utilisés (0 = tous).
PROFILS = {
    "naif": {"fps": 5.0, "imgsz": 640, "threads": 0},  # référence « avant optimisation »
    "perf": {"fps": 0.5, "imgsz": 640, "threads": 0},  # 1 image / 2 s, tous les cœurs : rapide
    "eco":  {"fps": 0.5, "imgsz": 320, "threads": 1},  # 1 image / 2 s, petite image, 1 cœur : économe
}
VIDEO_EXT = {".mp4", ".mkv", ".mov", ".webm", ".avi"}

# Une session ONNX par nombre de threads, créée une seule fois (charger le modèle coûte cher)
_sessions: dict[tuple[str, int], ort.InferenceSession] = {}


def session(threads: int, modele: str = MODELE_DEFAUT) -> ort.InferenceSession:
    cle = (modele, threads)
    if cle not in _sessions:
        fichier = DOSSIER_MODELES / f"{modele}.onnx"
        if not modele.replace("yolo", "").isalnum() or not fichier.is_file():
            raise HTTPException(400, f"modèle inconnu : {fichier.name}")
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        _sessions[cle] = ort.InferenceSession(str(fichier), options, providers=["CPUExecutionProvider"])
    return _sessions[cle]


@app.on_event("startup")
def charger_modele():
    for p in PROFILS.values():
        session(p["threads"])


def choisir_mode(force: str | None) -> str:
    """Mode demandé > variable ENERGY_MODE > choix automatique selon la file d'attente."""
    for mode in (force, os.getenv("ENERGY_MODE")):
        if mode in PROFILS:
            return mode
    dossier = DATA_DIR / "input"
    en_attente = sum(1 for f in dossier.iterdir() if f.suffix.lower() in VIDEO_EXT) if dossier.is_dir() else 0
    return "perf" if en_attente > SEUIL_FILE else "eco"


def images(video: Path, fps: float, taille: int):
    """Extrait `fps` images par seconde avec ffmpeg, déjà mises au format carré attendu par YOLO
    (réduites puis complétées par des bandes grises : « letterbox »). Donne des tableaux taille x taille x 3."""
    filtre = (f"fps={fps},scale={taille}:{taille}:force_original_aspect_ratio=decrease,"
              f"pad={taille}:{taille}:(ow-iw)/2:(oh-ih)/2:color=0x727272")
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(video), "-vf", filtre,
                             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    octets = taille * taille * 3
    while (brut := proc.stdout.read(octets)) and len(brut) == octets:
        yield np.frombuffer(brut, np.uint8).reshape(taille, taille, 3)
    erreur = proc.stderr.read().decode()
    if proc.wait() != 0:
        raise HTTPException(422, f"vidéo illisible : {erreur.strip()[-300:]}")


def nms(boites: np.ndarray, scores: np.ndarray, seuil: float = 0.45) -> list[int]:
    """Non-Maximum Suppression : quand plusieurs boîtes entourent le même animal, on garde la meilleure."""
    ordre, gardees = scores.argsort()[::-1], []
    while ordre.size:
        i = ordre[0]
        gardees.append(i)
        x1 = np.maximum(boites[i, 0], boites[ordre[1:], 0])
        y1 = np.maximum(boites[i, 1], boites[ordre[1:], 1])
        x2 = np.minimum(boites[i, 2], boites[ordre[1:], 2])
        y2 = np.minimum(boites[i, 3], boites[ordre[1:], 3])
        inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
        aire = lambda b: (b[..., 2] - b[..., 0]) * (b[..., 3] - b[..., 1])  # noqa: E731
        recouvrement = inter / (aire(boites[i]) + aire(boites[ordre[1:]]) - inter + 1e-9)
        ordre = ordre[1:][recouvrement < seuil]
    return gardees


def detecter_image(image: np.ndarray, sess: ort.InferenceSession) -> list[tuple[str, float]]:
    """Renvoie [(nom_animal, confiance), ...] pour une image."""
    x = image.astype(np.float32).transpose(2, 0, 1)[None] / 255.0  # (1, 3, H, W), valeurs 0..1
    sortie = sess.run(None, {sess.get_inputs()[0].name: x})[0][0].T  # (N, 84) : 4 coord. + 80 scores
    classes = sortie[:, 4:].argmax(1)
    confiances = sortie[:, 4:].max(1)
    garde = (confiances >= CONF_MIN) & np.isin(classes, list(COCO_ANIMALS))
    if not garde.any():
        return []
    cx, cy, w, h = sortie[garde, :4].T
    boites = np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], 1)
    classes, confiances = classes[garde], confiances[garde]
    # NMS toutes espèces confondues : si un « chat » et un « chien » entourent la même zone, c'est le même
    # animal vu deux fois par YOLO (confusion fréquente du modèle nano) -> on garde l'étiquette la plus sûre
    gardees = nms(boites, confiances)
    return [(COCO_ANIMALS[int(classes[i])], float(confiances[i])) for i in gardees]


def analyser(video: Path, profil: dict, modele: str = MODELE_DEFAUT) -> tuple[dict, list]:
    """Renvoie (metadata, détail) ; détail = liste, image par image, des animaux vus (avant filtre)."""
    sess, fps = session(profil["threads"], modele), profil["fps"]
    detail: list[list[str]] = []
    vus: dict[str, dict] = {}  # par animal : images où il est vu, nb d'individus, confiance, 1re apparition
    n = 0
    for n, image in enumerate(images(video, fps, profil["imgsz"]), start=1):
        seconde = round((n - 1) / fps, 1)
        par_animal: dict[str, list[float]] = {}
        for nom, conf in detecter_image(image, sess):
            par_animal.setdefault(nom, []).append(conf)
        detail.append(sorted(par_animal))
        for nom, confs in par_animal.items():
            log.info("%s t=%5.1fs %s x%d (confiance max %.2f)", video.parent.name, seconde, nom,
                     len(confs), max(confs))
            a = vus.setdefault(nom, {"images": 0, "individus": [], "max_conf": 0.0, "debut": seconde})
            a["images"] += 1
            a["individus"].append(len(confs))
            a["max_conf"] = max(a["max_conf"], *confs)

    duree_video = n / fps
    seuil_s = min(PRESENCE_MIN_S, duree_video / 4)
    animaux = []
    for nom, a in vus.items():
        presence_s = a["images"] / fps
        if presence_s < seuil_s:
            log.info("%s : %s ignoré (visible %.1f s < %.1f s)", video.parent.name, nom, presence_s, seuil_s)
            continue
        # nombre d'individus le plus fréquent (en cas d'égalité, le plus petit)
        compte = min(Counter(a["individus"]).most_common(), key=lambda c: (-c[1], c[0]))[0]
        animaux.append({"label": nom, "count": compte, "first_seen_s": a["debut"],
                        "max_confidence": round(a["max_conf"], 2)})
    animaux.sort(key=lambda a: -a["max_confidence"])
    return {"animals": animaux, "frames_analyzed": n}, detail


class Job(BaseModel):
    job_id: str
    video: str
    language: str | None = None


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/process")
def process(job: Job, mode: str | None = None, modele: str | None = None):
    # `mode` (naif / perf / eco) et `modele` (yolov8n / yolo11n / yolov8s) sont optionnels : l'orchestrateur ne les envoie pas,
    # les scripts de energie/ oui
    src = Path(job.video)
    if not src.is_file():
        raise HTTPException(404, f"vidéo introuvable : {src}")
    t0 = time.monotonic()
    mode = choisir_mode(mode)
    with MesureEnergie() as mesure:
        metadata, detail = analyser(src, PROFILS[mode], modele or MODELE_DEFAUT)
    return {
        "service": "animal",
        "outputs": {},
        "metadata": metadata,
        "duration_ms": int((time.monotonic() - t0) * 1000),
        "stub": False,
        # champs en plus, ignorés par l'orchestrateur, lus par energie/bench*.py
        "energy": {"mode": mode, "model": modele or MODELE_DEFAUT, **mesure.resultat()},
        "detail": detail,
    }
