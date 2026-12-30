"""Tests rapides, sans modèle YOLO : le réseau de neurones est remplacé par un faux.

Lancer depuis services/animal :  pip install -r requirements.txt pytest && python -m pytest
(il faut ffmpeg sur la machine)
"""
import subprocess

import numpy as np

import app


class FauxYolo:
    """Imite la sortie de YOLOv8 : (1, 84, N) = 4 coordonnées + 80 scores par boîte candidate."""

    def __init__(self, boites):
        self.boites = boites  # [(classe, confiance, cx, cy, w, h), ...]

    def get_inputs(self):
        return [type("Entree", (), {"name": "images"})()]

    def run(self, _, entrees):
        sortie = np.zeros((1, 84, len(self.boites)), np.float32)
        for i, (classe, conf, cx, cy, w, h) in enumerate(self.boites):
            sortie[0, :4, i] = [cx, cy, w, h]
            sortie[0, 4 + classe, i] = conf
        return [sortie]


def test_deux_chiens_et_un_doublon():
    image = np.zeros((320, 320, 3), np.uint8)
    yolo = FauxYolo([
        (16, 0.9, 50, 50, 40, 40),    # chien 1
        (16, 0.8, 52, 51, 40, 40),    # même chien, boîte presque identique -> supprimée par NMS
        (16, 0.7, 200, 200, 40, 40),  # chien 2
        (0, 0.99, 100, 100, 40, 40),  # une personne : pas un animal -> ignorée
        (15, 0.3, 150, 150, 40, 40),  # chat trop peu sûr (< 0.5) -> ignoré
    ])
    trouves = app.detecter_image(image, yolo)
    assert [nom for nom, _ in trouves] == ["dog", "dog"]
    assert sorted(round(conf, 2) for _, conf in trouves) == [0.7, 0.9]


def test_choix_du_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "DATA_DIR", tmp_path)
    monkeypatch.delenv("ENERGY_MODE", raising=False)
    (tmp_path / "input").mkdir()
    assert app.choisir_mode(None) == "eco"           # file vide -> économe
    for i in range(5):
        (tmp_path / "input" / f"v{i}.mp4").touch()
    assert app.choisir_mode(None) == "perf"          # 5 vidéos en attente -> rapide
    assert app.choisir_mode("naif") == "naif"        # mode demandé explicitement
    monkeypatch.setenv("ENERGY_MODE", "eco")
    assert app.choisir_mode(None) == "eco"           # mode forcé par variable d'environnement


def test_extraction_1_image_toutes_les_2_s(tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25",
                    "-t", "10", "-pix_fmt", "yuv420p", str(video)], check=True)
    images = list(app.images(video, fps=0.5, taille=320))
    assert len(images) == 5
    assert images[0].shape == (320, 320, 3)
