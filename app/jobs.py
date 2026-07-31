"""Renderização assíncrona via fila RQ.

`render_job` roda no processo do worker (worker.py). Antes de renderizar,
consulta o cache compartilhado — um HTML já convertido termina o job sem
novo render, e o resultado de um job também alimenta o cache do /convert.
"""

from redis import Redis

from app.cache import get_pdf, store_pdf
from app.config import get_settings
from app.renderer import render_pdf

QUEUE_NAME = "html2pdf"


def _get_redis() -> Redis:
    return Redis.from_url(get_settings().redis_url)


def render_job(
    html: str,
    allow_external: bool = False,
    margin: str | None = None,
    single_page: bool = False,
) -> bytes:
    settings = get_settings()
    redis = _get_redis()

    cached = get_pdf(redis, html, allow_external, margin, single_page)
    if cached is not None:
        return cached

    pdf = render_pdf(html, allow_external, margin, single_page)
    store_pdf(
        redis,
        html,
        allow_external,
        pdf,
        settings.cache_ttl_seconds,
        margin,
        single_page,
    )
    return pdf
