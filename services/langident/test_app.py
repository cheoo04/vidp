"""Tests rapides, sans télécharger de modèle : Whisper est remplacé par un faux.

Lancer depuis services/langident :  pip install -r requirements.txt pytest && python -m pytest
"""
import av
import faster_whisper
import numpy as np
import pytest
from fastapi import HTTPException


class FakeWhisper:
    def __init__(self, *args, **kwargs): ...

    def detect_language(self, audio):
        return "en", 0.98765, []


faster_whisper.WhisperModel = FakeWhisper  # à faire AVANT d'importer app
import app  # noqa: E402


def silent_wav(path):
    with av.open(str(path), "w") as out:
        stream = out.add_stream("pcm_s16le", rate=16000, layout="mono")
        frame = av.AudioFrame.from_ndarray(np.zeros((1, 32000), np.int16), format="s16", layout="mono")
        frame.sample_rate = 16000
        out.mux(stream.encode(frame))
        out.mux(stream.encode(None))


def run(path):
    return app.process(app.Job(job_id="t", video=str(path)))


def test_personne_ne_parle(tmp_path):
    silent_wav(tmp_path / "v.wav")
    res = run(tmp_path / "v.wav")
    assert res["metadata"] == {"language": None, "confidence": 0.0}
    assert res["stub"] is False


def test_langue_trouvee(tmp_path, monkeypatch):
    silent_wav(tmp_path / "v.wav")
    monkeypatch.setattr(app, "get_speech_timestamps", lambda audio: [{"start": 0, "end": 16000}])
    assert run(tmp_path / "v.wav")["metadata"] == {"language": "en", "confidence": 0.988}


def test_erreurs(tmp_path):
    with pytest.raises(HTTPException) as e:
        run(tmp_path / "absente.mp4")
    assert e.value.status_code == 404
    (tmp_path / "cassee.mp4").write_bytes(b"pas une video")
    with pytest.raises(HTTPException) as e:
        run(tmp_path / "cassee.mp4")
    assert e.value.status_code == 422
