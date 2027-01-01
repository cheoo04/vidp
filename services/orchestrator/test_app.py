"Tests de l'orchestrateur, sans Docker ni réseau"

import json

import httpx
import pytest

import app


@pytest.fixture
def data(tmp_path, monkeypatch):
    for d in ("input", "work", "done", "failed", "pending_upload"):
        (tmp_path / d).mkdir()
    monkeypatch.setattr(app, "DATA_DIR", tmp_path)
    monkeypatch.setattr(app, "CLOUD_URL", "http://cloud")
    return tmp_path


def en_attente(data, job_id):
    d = data / "pending_upload" / job_id
    d.mkdir()
    (d / "downscaled.mp4").write_bytes(b"video")
    (d / "metadata.json").write_text(json.dumps({"job_id": job_id, "filename": job_id + ".mp4"}))

def test_job_id_sans_accents_ni_espaces():
    job_id = app.make_job_id("Été à la plage.mp4")
    assert job_id.endswith("-ete-a-la-plage")


def test_job_id_nom_sans_lettres():
    job_id = app.make_job_id("???.mp4")
    assert job_id.endswith("-video")


def test_video_refusee_ne_bloque_pas_la_suivante(data):
    en_attente(data, "a-refusee")
    en_attente(data, "b-correcte")

    def faux_cloud(request):
        if request.url.path == "/videos" and b"a-refusee" in request.read():
            return httpx.Response(422)
        return httpx.Response(200)

    with httpx.Client(transport=httpx.MockTransport(faux_cloud)) as client:
        app.retry_pending_uploads(client)

    assert (data / "failed" / "a-refusee").exists()
    assert (data / "done" / "b-correcte").exists()

def test_cloud_en_panne_la_video_reste_en_attente(data):
    en_attente(data, "a-garder")

    def cloud_en_panne(request):
        raise httpx.ConnectError("cloud éteint")

    with httpx.Client(transport=httpx.MockTransport(cloud_en_panne)) as client:
        app.retry_pending_uploads(client)

    assert (data / "pending_upload" / "a-garder").exists()

def test_reprise_apres_une_coupure(data):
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
        app.resume_jobs(client)

    assert (data / "done" / "a-coupee").exists()
    assert not (data / "work" / "a-coupee").exists() 

def test_cloud_eteint_on_abandonne_vite(data):
    en_attente(data, "a-envoyer")
    delais = []

    def faux_cloud(request):
        delais.append(request.extensions["timeout"]["connect"])
        return httpx.Response(200)

    with httpx.Client(transport=httpx.MockTransport(faux_cloud)) as client:
        app.retry_pending_uploads(client)

    assert delais == [5]