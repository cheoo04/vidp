"""Tests de l'orchestrateur, sans Docker ni réseau."""

import json

import httpx
import pytest

import app


@pytest.fixture
def data(tmp_path, monkeypatch):
    """Un dossier data/ vide et temporaire, et une fausse adresse de cloud."""
    for d in ("input", "work", "done", "failed", "pending_upload"):
        (tmp_path / d).mkdir()
    monkeypatch.setattr(app, "DATA_DIR", tmp_path)
    monkeypatch.setattr(app, "CLOUD_URL", "http://cloud")
    return tmp_path


def en_attente(data, job_id):
    """Crée une vidéo qui attend d'être envoyée."""
    d = data / "pending_upload" / job_id
    d.mkdir()
    (d / "downscaled.mp4").write_bytes(b"video")
    (d / "metadata.json").write_text(json.dumps({"job_id": job_id, "filename": job_id + ".mp4"}))

def test_job_id_sans_accents_ni_espaces():
    job_id = app.make_job_id("Été à la plage.mp4")
    assert job_id.endswith("-ete-a-la-plage")     # 1. que devient ce nom ?


def test_job_id_nom_sans_lettres():
    job_id = app.make_job_id("???.mp4")
    assert job_id.endswith("-video")     # 2. que met-on s'il ne reste rien ?


def test_video_refusee_ne_bloque_pas_la_suivante(data):
    en_attente(data, "a-refusee")
    en_attente(data, "b-correcte")

    def faux_cloud(request):
        if request.url.path == "/videos" and b"a-refusee" in request.read():
            return httpx.Response(422)      # le cloud refuse celle-ci
        return httpx.Response(200)          # et accepte tout le reste

    with httpx.Client(transport=httpx.MockTransport(faux_cloud)) as client:
        app.retry_pending_uploads(client)

    assert (data / "failed" / "a-refusee").exists()
    assert (data / "done" / "b-correcte").exists()

def test_cloud_en_panne_la_video_reste_en_attente(data):
    en_attente(data, "a-garder")

    def cloud_en_panne(request):
        raise httpx.ConnectError("cloud éteint")      # 1. quelle erreur réseau ?

    with httpx.Client(transport=httpx.MockTransport(cloud_en_panne)) as client:
        app.retry_pending_uploads(client)

    assert (data / "pending_upload" / "a-garder").exists()

def test_reprise_apres_une_coupure(data):
    # une vidéo restée dans work/, comme après un docker kill
    d = data / "work" / "a-coupee"
    d.mkdir()
    (d / "source.mp4").write_bytes(b"video")
    (d / "metadata.json").write_text(json.dumps(
        {"job_id": "a-coupee", "filename": "vacances.mp4", "timings_ms": {}}))

    def faux_services(request):
        if request.url.host == "downscale":
            (d / "downscaled.mp4").write_bytes(b"petite video")
        return httpx.Response(200, json={
            "duration_ms": 1, "metadata": {}, "outputs": {"video": str(d / "downscaled.mp4")}})

    with httpx.Client(transport=httpx.MockTransport(faux_services)) as client:
        app.resume_jobs(client)                # 1. quelle fonction reprend les vidéos ?

    assert (data / "done" / "a-coupee").exists()                         # 2. la vidéo est arrivée au bon endroit
    assert not (data / "work" / "a-coupee").exists() 