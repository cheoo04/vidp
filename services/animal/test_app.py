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


def test_chat_pris_pour_un_chien_au_meme_endroit():
    image = np.zeros((320, 320, 3), np.uint8)
    yolo = FauxYolo([(15, 0.8, 100, 100, 60, 60),   # chat
                     (16, 0.6, 103, 98, 60, 60)])   # « chien » au même endroit -> même animal
    assert [nom for nom, _ in app.detecter_image(image, yolo)] == ["cat"]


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


def test_filtre_fausses_detections_et_comptage(monkeypatch):
    # 10 images (1 toutes les 2 s = 20 s de vidéo). Le chat est là partout, souvent seul ;
    # un « chien » n'apparaît que sur 1 image (erreur de YOLO) ; une fois le chat est compté 2 fois.
    script = [[("cat", 0.9)]] * 4 + [[("cat", 0.8), ("cat", 0.6)]] + [[("cat", 0.7), ("dog", 0.55)]] \
        + [[("cat", 0.9)]] * 4
    monkeypatch.setattr(app, "session", lambda threads, modele="yolo11n": None)
    monkeypatch.setattr(app, "images", lambda video, fps, taille: iter(range(len(script))))
    monkeypatch.setattr(app, "detecter_image", lambda image, sess: script[image])
    res, detail = app.analyser(app.Path("/x/job/v.mp4"), app.PROFILS["eco"])
    assert detail[5] == ["cat", "dog"] and len(detail) == 10
    assert res["frames_analyzed"] == 10
    assert res["animals"] == [{"label": "cat", "count": 1, "first_seen_s": 0.0, "max_confidence": 0.9}]


def test_lecture_rapl_et_retour_a_zero(tmp_path, monkeypatch):
    import energie
    (tmp_path / "energy_uj").write_text("1000000")
    (tmp_path / "max_energy_range_uj").write_text("262143328850")
    monkeypatch.setattr(energie, "EMPLACEMENTS_RAPL", [tmp_path])
    with energie.MesureEnergie() as m:
        (tmp_path / "energy_uj").write_text("6000000")
    assert m.resultat()["method"] == "rapl" and m.resultat()["joules"] == 5.0
    (tmp_path / "energy_uj").write_text("262143000000")
    with energie.MesureEnergie() as m:
        (tmp_path / "energy_uj").write_text("1500000")
    assert abs(m.resultat()["joules"] - 1.82885) < 0.001  # (262143328850 - 262143000000 + 1500000) µJ
