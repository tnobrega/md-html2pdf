"""API do serviço html2pdf."""

import ipaddress
import re
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Annotated, NamedTuple
from urllib.parse import quote

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from redis import Redis
from rq import Queue
from rq.exceptions import NoSuchJobError
from rq.job import Job

from app import cache
from app import jobs as jobs_mod
from app.md import md_to_html
from app.auth import require_api_key
from app.config import Settings, get_settings
from app.renderer import _resolve_host, margin_is_valid, render_pdf
from app.schemas import JobCreated, JobStatus


class ConvertInput(NamedTuple):
    html: str
    margin: str | None
    single_page: bool
    filename: str | None


def _sanitize_filename(name: str) -> str:
    """Remove caracteres perigosos para um header (path, aspas, CR/LF)."""
    name = re.sub(r'[\\/"\r\n\x00-\x1f]', "", name).strip()
    if not name:
        raise HTTPException(422, "filename inválido")
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    return name


def _content_disposition(filename: str) -> str:
    try:
        filename.encode("latin-1")
        return f'attachment; filename="{filename}"'
    except UnicodeEncodeError:
        # nomes com acentos/unicode usam a forma RFC 5987
        return f"attachment; filename*=UTF-8''{quote(filename)}"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not get_settings().api_key_list:
        raise RuntimeError("API_KEYS vazio — configure ao menos uma chave")
    yield


def check_client_allowed(
    request: Request, settings: Settings = Depends(get_settings)
) -> None:
    """Se ALLOWED_CLIENT está setado, só aceita requests vindos do IP para o
    qual esse nome de container resolve (DNS interno do Docker), além de
    loopback (healthcheck local). A porta na variável é ignorada: a porta de
    origem de uma conexão TCP é efêmera, não dá para filtrar por ela.
    """
    if not settings.allowed_client:
        return
    client_host = request.client.host if request.client else None
    try:
        if client_host and ipaddress.ip_address(client_host).is_loopback:
            return
    except ValueError:
        raise HTTPException(403, "Origem não autorizada")
    allowed_name = settings.allowed_client.rsplit(":", 1)[0]
    try:
        allowed_ips = set(_resolve_host(allowed_name))
    except OSError:
        raise HTTPException(403, "Container permitido não encontrado no DNS")
    if client_host not in allowed_ips:
        raise HTTPException(403, "Origem não autorizada")


app = FastAPI(
    title="html2pdf",
    lifespan=lifespan,
    dependencies=[Depends(check_client_allowed)],
)


@lru_cache
def _redis_for(url: str) -> Redis:
    return Redis.from_url(url)


def get_redis(settings: Settings = Depends(get_settings)) -> Redis:
    return _redis_for(settings.redis_url)


async def get_html_input(
    request: Request, settings: Settings = Depends(get_settings)
) -> ConvertInput:
    """Extrai o conteúdo (HTML ou Markdown) e as opções do request.

    Multipart: campo 'file' (.html ou .md) + 'margin'/'single_page'.
    JSON: exatamente um de 'html' ou 'markdown', + 'margin'/'single_page'.
    Markdown é convertido para HTML com estilo padrão (app/md.py).
    """
    content_type = request.headers.get("content-type", "")
    is_markdown = False
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        upload = form.get("file")
        if upload is None or isinstance(upload, str):
            raise HTTPException(
                422, "Envie o arquivo HTML ou Markdown no campo 'file'"
            )
        data = await upload.read()
        nome = (upload.filename or "").lower()
        is_markdown = nome.endswith((".md", ".markdown")) or (
            upload.content_type in ("text/markdown", "text/x-markdown")
        )
        margin = form.get("margin")
        filename = form.get("filename")
        raw_single = form.get("single_page")
        if raw_single is None or raw_single == "":
            single_page = False
        elif isinstance(raw_single, str) and raw_single.lower() in (
            "true", "1", "false", "0",
        ):
            single_page = raw_single.lower() in ("true", "1")
        else:
            raise HTTPException(422, "single_page deve ser true ou false")
    else:
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(
                422, "Envie JSON {\"html\": \"...\"} ou multipart com campo 'file'"
            )
        if not isinstance(body, dict):
            raise HTTPException(422, "Campo 'html' ou 'markdown' obrigatório")
        html = body.get("html")
        md_text = body.get("markdown")
        if html is not None and md_text is not None:
            raise HTTPException(422, "Envie apenas um: 'html' ou 'markdown'")
        conteudo = md_text if md_text is not None else html
        if not isinstance(conteudo, str) or not conteudo.strip():
            raise HTTPException(422, "Campo 'html' ou 'markdown' obrigatório")
        is_markdown = md_text is not None
        data = conteudo.encode("utf-8")
        margin = body.get("margin")
        filename = body.get("filename")
        single_page = body.get("single_page", False)
        if not isinstance(single_page, bool):
            raise HTTPException(422, "single_page deve ser booleano")

    if margin is not None and (
        not isinstance(margin, str) or not margin_is_valid(margin)
    ):
        raise HTTPException(
            422, 'Margem inválida — use comprimentos CSS, ex: "12mm" ou "10mm 15mm"'
        )
    if len(data) > settings.max_html_bytes:
        raise HTTPException(
            413, f"HTML excede o limite de {settings.max_html_bytes} bytes"
        )
    if filename is not None:
        if not isinstance(filename, str):
            raise HTTPException(422, "filename deve ser string")
        filename = _sanitize_filename(filename)

    texto = data.decode("utf-8", errors="replace")
    if is_markdown:
        texto = md_to_html(texto)
    return ConvertInput(texto, margin, single_page, filename)


def get_allow_external(
    x_allow_external: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> bool:
    """Externos só quando liberados no ambiente E pedidos no request."""
    return settings.allow_external_assets and (
        (x_allow_external or "").strip().lower() == "true"
    )


@app.get("/health")
def health(redis: Redis = Depends(get_redis)) -> dict:
    try:
        redis.ping()
    except Exception:
        raise HTTPException(503, "Redis indisponível")
    return {"status": "ok"}


@app.post("/convert", dependencies=[Depends(require_api_key)])
def convert(
    payload: ConvertInput = Depends(get_html_input),
    allow_external: bool = Depends(get_allow_external),
    settings: Settings = Depends(get_settings),
    redis: Redis = Depends(get_redis),
) -> Response:
    html, margin, single_page, filename = payload

    def _headers(cache_status: str) -> dict:
        headers = {"X-Cache": cache_status}
        if filename:
            headers["Content-Disposition"] = _content_disposition(filename)
        return headers

    cached = cache.get_pdf(redis, html, allow_external, margin, single_page)
    if cached is not None:
        return Response(
            cached, media_type="application/pdf", headers=_headers("HIT")
        )

    try:
        pdf = render_pdf(html, allow_external, margin, single_page)
    except Exception as exc:
        raise HTTPException(500, f"Falha na renderização: {exc}")

    cache.store_pdf(
        redis,
        html,
        allow_external,
        pdf,
        settings.cache_ttl_seconds,
        margin,
        single_page,
    )
    return Response(pdf, media_type="application/pdf", headers=_headers("MISS"))


def get_queue(redis: Redis = Depends(get_redis)) -> Queue:
    return Queue(jobs_mod.QUEUE_NAME, connection=redis)


_STATUS_MAP = {
    "queued": "queued",
    "deferred": "queued",
    "scheduled": "queued",
    "started": "started",
    "finished": "finished",
    "failed": "failed",
    "stopped": "failed",
    "canceled": "failed",
}


def _fetch_job(job_id: str, redis: Redis) -> Job:
    try:
        return Job.fetch(job_id, connection=redis)
    except NoSuchJobError:
        raise HTTPException(404, "Job não encontrado")


def _job_error(job: Job) -> str | None:
    try:
        result = job.latest_result()
    except Exception:
        return None
    if result is not None and result.type == result.Type.FAILED:
        return result.exc_string
    return None


@app.post(
    "/jobs",
    status_code=202,
    dependencies=[Depends(require_api_key)],
    response_model=JobCreated,
)
def create_job(
    payload: ConvertInput = Depends(get_html_input),
    allow_external: bool = Depends(get_allow_external),
    settings: Settings = Depends(get_settings),
    queue: Queue = Depends(get_queue),
) -> JobCreated:
    job = queue.enqueue(
        jobs_mod.render_job,
        payload.html,
        allow_external,
        payload.margin,
        payload.single_page,
        job_timeout=settings.job_timeout_seconds,
        result_ttl=settings.result_ttl_seconds,
        failure_ttl=settings.result_ttl_seconds,
        meta={"filename": payload.filename},
    )
    status = _STATUS_MAP.get(job.get_status(), "queued")
    return JobCreated(job_id=job.id, status=status)


@app.get(
    "/jobs/{job_id}",
    dependencies=[Depends(require_api_key)],
    response_model=JobStatus,
)
def job_status(job_id: str, redis: Redis = Depends(get_redis)) -> JobStatus:
    job = _fetch_job(job_id, redis)
    status = _STATUS_MAP.get(job.get_status(), "queued")
    return JobStatus(job_id=job_id, status=status, error=_job_error(job))


@app.get("/jobs/{job_id}/pdf", dependencies=[Depends(require_api_key)])
def job_pdf(job_id: str, redis: Redis = Depends(get_redis)) -> Response:
    job = _fetch_job(job_id, redis)
    status = _STATUS_MAP.get(job.get_status(), "queued")
    if status != "finished":
        raise HTTPException(409, f"Job ainda não concluído (status: {status})")
    pdf = job.return_value()
    if not isinstance(pdf, bytes):
        raise HTTPException(410, "Resultado do job expirou")
    headers = {}
    filename = (job.meta or {}).get("filename")
    if filename:
        headers["Content-Disposition"] = _content_disposition(filename)
    return Response(pdf, media_type="application/pdf", headers=headers)
