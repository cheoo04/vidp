"""Tests rapides, sans télécharger de modèle : Whisper est remplacé par un faux.

Lancer depuis services/subtitle :  pip install -r requirements.txt pytest && python -m pytest
"""
from types import SimpleNamespace as NS

import faster_whisper
import pytest
from fastapi import HTTPException


class FakeWhisper:
    def __init__(self, *args, **kwargs): ...

    def transcribe(self, path, language=None, **kwargs):
        segments = [NS(start=0.0, end=1.5, text=" Bonjour"), NS(start=1.5, end=2.0, text="  "),
                    NS(start=59.9996, end=61.0, text=" Tom & <Léa>")]
        return iter(segments), NS(language="fr")


faster_whisper.WhisperModel = FakeWhisper  # à faire AVANT d'importer app
import app  # noqa: E402


def test_horaires():
    assert app.ts(12.5) == "00:00:12.500"
    assert app.ts(59.9996) == "00:01:00.000"
    assert app.ts(3661.25) == "01:01:01.250"


def test_sous_titres(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "has_audio", lambda src: True)
    video = tmp_path / "v.mp4"
    video.touch()
    res = app.process(app.Job(job_id="t", video=str(video)))
    assert res["metadata"] == {"format": "vtt", "segments": 2, "language": "fr"}
    assert (tmp_path / "subtitles.vtt").read_text(encoding="utf-8") == (
        "WEBVTT\n\n1\n00:00:00.000 --> 00:00:01.500\nBonjour\n\n"
        "2\n00:01:00.000 --> 00:01:01.000\nTom &amp; &lt;Léa&gt;\n")


def test_video_muette(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "has_audio", lambda src: False)
    video = tmp_path / "v.mp4"
    video.touch()
    res = app.process(app.Job(job_id="t", video=str(video)))
    assert res["metadata"]["segments"] == 0
    assert (tmp_path / "subtitles.vtt").read_text().startswith("WEBVTT")


def test_erreurs(tmp_path):
    with pytest.raises(HTTPException) as e:
        app.process(app.Job(job_id="t", video=str(tmp_path / "absente.mp4")))
    assert e.value.status_code == 404
    (tmp_path / "cassee.mp4").write_bytes(b"pas une video")
    with pytest.raises(HTTPException) as e:
        app.process(app.Job(job_id="t", video=str(tmp_path / "cassee.mp4")))
    assert e.value.status_code == 422
