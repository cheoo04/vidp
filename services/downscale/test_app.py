"""Tests rapides (il faut ffmpeg sur la machine).

Lancer depuis services/downscale :  pip install -r requirements.txt pytest && python -m pytest
"""
import subprocess

import pytest
from fastapi import HTTPException

import app


def fausse_video(path, taille="1280x720", son=True):
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={taille}:rate=25"]
    if son:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=440"]
    cmd += ["-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True)


def run(path):
    return app.process(app.Job(job_id="t", video=str(path)))


def test_reduit_en_360p(tmp_path):
    fausse_video(tmp_path / "source.mp4")
    res = run(tmp_path / "source.mp4")
    assert res["stub"] is False
    assert res["metadata"]["original"]["height"] == 720
    assert res["metadata"]["downscaled"]["height"] == 360
    assert res["metadata"]["downscaled"]["width"] == 640
    assert (tmp_path / "downscaled.mp4").is_file()


def test_video_verticale_sans_son(tmp_path):
    fausse_video(tmp_path / "source.mp4", taille="720x1280", son=False)
    res = run(tmp_path / "source.mp4")
    assert res["metadata"]["downscaled"]["height"] == 360
    assert res["metadata"]["downscaled"]["width"] % 2 == 0  # H.264 exige une largeur paire


def test_ne_grandit_pas_une_petite_video(tmp_path):
    fausse_video(tmp_path / "source.mp4", taille="320x240")
    assert run(tmp_path / "source.mp4")["metadata"]["downscaled"]["height"] == 240


def test_fichier_illisible(tmp_path):
    (tmp_path / "source.mp4").write_text("pas une vidéo")
    with pytest.raises(HTTPException) as e:
        run(tmp_path / "source.mp4")
    assert e.value.status_code == 422
