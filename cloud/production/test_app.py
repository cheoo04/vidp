"""Tests rapides, sans Docker : S3 et DynamoDB sont simulés en mémoire par moto.

Lancer depuis cloud/production :
  pip install -r requirements.txt pytest httpx "moto[s3,dynamodb]" && python -m pytest
"""
import json
import os

# À faire AVANT d'importer app : fausses clés, et pas d'endpoint pour que moto intercepte tout.
os.environ.update(AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test",
                  AWS_DEFAULT_REGION="us-east-1", S3_ENDPOINT="", DYNAMODB_ENDPOINT="")

import pytest  # noqa: E402
from botocore.exceptions import EndpointConnectionError  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from moto import mock_aws  # noqa: E402

import app  # noqa: E402

VIDEO = bytes(range(256)) * 10
META = {"job_id": "j1", "filename": "été.mp4", "language": {"language": "fr", "confidence": 0.97}}


@pytest.fixture
def client():
    with mock_aws(), TestClient(app.app) as c:
        yield c


def upload(client, meta=META, subtitles=b"WEBVTT\n"):
    files = {"video": ("video.mp4", VIDEO, "video/mp4")}
    if subtitles:
        files["subtitles"] = ("subtitles.vtt", subtitles, "text/vtt")
    return client.post("/videos", data={"metadata": json.dumps(meta)}, files=files)


def status(client, status, step=None, job_id="j1"):
    return client.post(f"/jobs/{job_id}/status", json={"filename": "été.mp4", "status": status, "step": step})


def test_parcours_complet(client):
    assert client.get("/videos").json() == []
    assert status(client, "processing", "subtitle").json() == {"job_id": "j1", "status": "processing"}
    [v] = client.get("/videos").json()
    assert (v["filename"], v["status"], v["step"], v["metadata"]) == ("été.mp4", "processing", "subtitle", None)

    assert upload(client).json() == {"job_id": "j1", "status": "done"}
    [v] = client.get("/videos").json()
    assert set(v) == {"job_id", "filename", "status", "step", "metadata", "updated_at"}
    assert (v["status"], v["step"], v["metadata"]) == ("done", None, META)

    r = client.get("/videos/j1/video")
    assert (r.status_code, r.content, r.headers["content-type"]) == (200, VIDEO, "video/mp4")
    r = client.get("/videos/j1/subtitles")
    assert r.content == b"WEBVTT\n" and r.headers["content-type"].startswith("text/vtt")


def test_avancer_dans_la_video(client):
    upload(client)
    r = client.get("/videos/j1/video", headers={"Range": "bytes=100-199"})
    assert (r.status_code, r.content) == (206, VIDEO[100:200])
    assert r.headers["content-range"] == f"bytes 100-199/{len(VIDEO)}"
    assert client.get("/videos/j1/video", headers={"Range": "bytes=999999-"}).status_code == 416


def test_renvoi_sans_doublon(client):
    upload(client)
    assert upload(client).status_code == 200
    assert len(client.get("/videos").json()) == 1


def test_statut_en_retard_n_ecrase_pas_done(client):
    upload(client)
    assert status(client, "failed").json()["status"] == "done"
    [v] = client.get("/videos").json()
    assert (v["status"], v["metadata"]) == ("done", META)


def test_relance_apres_echec(client):
    status(client, "failed")
    upload(client)
    assert client.get("/videos").json()[0]["status"] == "done"


def test_plus_recent_en_premier(client):
    for job_id in ("a", "b", "c"):
        status(client, "processing", job_id=job_id)
    status(client, "failed", job_id="a")
    videos = client.get("/videos").json()
    assert videos[0]["job_id"] == "a" and len(videos) == 3


def test_liste_de_plus_d_1_mo(client):
    for i in range(6):
        upload(client, META | {"job_id": f"j{i}", "gros": "x" * 300_000}, subtitles=None)
    assert len(client.get("/videos").json()) == 6


def test_introuvable(client):
    upload(client, subtitles=None)
    assert client.get("/videos/j1/subtitles").status_code == 404
    assert client.get("/videos/inconnu/video").status_code == 404


@pytest.mark.parametrize("metadata", ["pas du json", "[]", "{}", '{"job_id": "../x"}'])
def test_metadata_invalide(client, metadata):
    r = client.post("/videos", data={"metadata": metadata}, files={"video": ("v.mp4", VIDEO)})
    assert r.status_code == 422
    assert client.get("/videos").json() == []


def test_statut_invalide(client):
    assert status(client, "done").status_code == 422


def test_panne_s3_pas_annoncee_done(client, monkeypatch):
    def panne(*args, **kwargs):
        raise EndpointConnectionError(endpoint_url="http://s3")
    monkeypatch.setattr(app.s3, "upload_fileobj", panne)
    r = upload(client)
    assert r.status_code == 503 and "stockage" in r.json()["detail"]
    assert client.get("/videos").json() == []


def test_reponses_signees(client, monkeypatch):
    """X-Served-By est présent partout : succès, fichier, 404, 422 et 503."""
    upload(client)
    reponses = [client.get("/health"), client.get("/videos"), client.get("/videos/j1/video"),
                client.get("/videos/inconnu/video"), status(client, "done")]

    def panne(*args, **kwargs):
        raise EndpointConnectionError(endpoint_url="http://dynamodb")
    monkeypatch.setattr(app.table, "scan", panne)
    reponses.append(client.get("/videos"))
    assert [r.status_code for r in reponses] == [200, 200, 200, 404, 422, 503]
    assert all(r.headers["x-served-by"] == app.HOSTNAME for r in reponses)


def test_redemarrage(client):
    """Les données survivent, et l'initialisation accepte un bucket et une table déjà créés."""
    upload(client)
    app.init_storage()
    assert len(client.get("/videos").json()) == 1
