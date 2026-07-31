import pytest
from rq import Queue

import app.jobs as jobs_mod
from app.main import app, get_queue
from tests.conftest import AUTH

PDF_MAGIC = b"%PDF-"


@pytest.fixture
def sync_queue(client, redis_client, monkeypatch):
    """Fila que executa o job imediatamente no processo (sem worker)."""
    monkeypatch.setattr(jobs_mod, "_get_redis", lambda: redis_client)
    queue = Queue(jobs_mod.QUEUE_NAME, connection=redis_client, is_async=False)
    app.dependency_overrides[get_queue] = lambda: queue
    return queue


@pytest.fixture
def async_queue(client, redis_client):
    """Fila real (job fica queued — nenhum worker rodando nos testes)."""
    queue = Queue(jobs_mod.QUEUE_NAME, connection=redis_client, is_async=True)
    app.dependency_overrides[get_queue] = lambda: queue
    return queue


def test_fluxo_completo_de_job(client, sync_queue):
    resp = client.post("/jobs", json={"html": "<h1>job</h1>"}, headers=AUTH)
    assert resp.status_code == 202
    job_id = resp.json()["job_id"]

    status = client.get(f"/jobs/{job_id}", headers=AUTH)
    assert status.status_code == 200
    assert status.json()["status"] == "finished"

    pdf = client.get(f"/jobs/{job_id}/pdf", headers=AUTH)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content[:5] == PDF_MAGIC


def test_job_upload_de_arquivo(client, sync_queue):
    resp = client.post(
        "/jobs",
        files={"file": ("p.html", b"<h1>arquivo</h1>", "text/html")},
        headers=AUTH,
    )
    assert resp.status_code == 202


def test_job_desconhecido_404(client, sync_queue):
    assert client.get("/jobs/nao-existe", headers=AUTH).status_code == 404
    assert client.get("/jobs/nao-existe/pdf", headers=AUTH).status_code == 404


def test_pdf_de_job_pendente_409(client, async_queue):
    resp = client.post("/jobs", json={"html": "<h1>fila</h1>"}, headers=AUTH)
    job_id = resp.json()["job_id"]

    status = client.get(f"/jobs/{job_id}", headers=AUTH)
    assert status.json()["status"] == "queued"

    pdf = client.get(f"/jobs/{job_id}/pdf", headers=AUTH)
    assert pdf.status_code == 409


def test_job_com_falha_reporta_failed(client, sync_queue, monkeypatch):
    def explode(html, allow_external=False):
        raise ValueError("html impossível")

    monkeypatch.setattr(jobs_mod, "render_pdf", explode)
    resp = client.post("/jobs", json={"html": "<h1>x</h1>"}, headers=AUTH)
    assert resp.status_code == 202
    job_id = resp.json()["job_id"]

    status = client.get(f"/jobs/{job_id}", headers=AUTH)
    assert status.json()["status"] == "failed"

    pdf = client.get(f"/jobs/{job_id}/pdf", headers=AUTH)
    assert pdf.status_code == 409


def test_jobs_exigem_api_key(client, sync_queue):
    assert client.post("/jobs", json={"html": "<h1>x</h1>"}).status_code == 401
    assert client.get("/jobs/qualquer").status_code == 401


def test_worker_usa_cache_e_nao_rerenderiza(client, sync_queue, monkeypatch):
    client.post("/jobs", json={"html": "<h1>cacheado</h1>"}, headers=AUTH)

    chamadas = []

    def nao_deveria_renderizar(html, allow_external=False):
        chamadas.append(html)
        return b"%PDF-novo"

    monkeypatch.setattr(jobs_mod, "render_pdf", nao_deveria_renderizar)
    resp = client.post("/jobs", json={"html": "<h1>cacheado</h1>"}, headers=AUTH)
    job_id = resp.json()["job_id"]

    assert client.get(f"/jobs/{job_id}", headers=AUTH).json()["status"] == "finished"
    assert chamadas == []  # veio do cache, render não foi chamado


def test_job_com_margin(client, sync_queue):
    resp = client.post(
        "/jobs", json={"html": "<h1>job margem</h1>", "margin": "10mm"}, headers=AUTH
    )
    assert resp.status_code == 202
    job_id = resp.json()["job_id"]
    assert client.get(f"/jobs/{job_id}", headers=AUTH).json()["status"] == "finished"
    pdf = client.get(f"/jobs/{job_id}/pdf", headers=AUTH)
    assert pdf.content[:5] == PDF_MAGIC


def test_job_single_page(client, sync_queue):
    html = "<h1>t</h1>" + "<p>x</p>" * 100
    resp = client.post(
        "/jobs", json={"html": html, "single_page": True}, headers=AUTH
    )
    assert resp.status_code == 202
    job_id = resp.json()["job_id"]
    assert client.get(f"/jobs/{job_id}", headers=AUTH).json()["status"] == "finished"
    pdf = client.get(f"/jobs/{job_id}/pdf", headers=AUTH).content
    from io import BytesIO

    from pypdf import PdfReader

    assert len(PdfReader(BytesIO(pdf)).pages) == 1


def test_job_com_markdown(client, sync_queue):
    resp = client.post("/jobs", json={"markdown": "# Job MD"}, headers=AUTH)
    assert resp.status_code == 202
    job_id = resp.json()["job_id"]
    assert client.get(f"/jobs/{job_id}", headers=AUTH).json()["status"] == "finished"
    assert client.get(f"/jobs/{job_id}/pdf", headers=AUTH).content[:5] == PDF_MAGIC


def test_job_com_filename(client, sync_queue):
    resp = client.post(
        "/jobs",
        json={"html": "<h1>x</h1>", "filename": "meu-relatorio.pdf"},
        headers=AUTH,
    )
    job_id = resp.json()["job_id"]
    pdf = client.get(f"/jobs/{job_id}/pdf", headers=AUTH)
    assert (
        pdf.headers["content-disposition"]
        == 'attachment; filename="meu-relatorio.pdf"'
    )
