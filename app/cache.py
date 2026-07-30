"""Cache de PDFs renderizados no Redis, indexado por hash do HTML."""

import hashlib

from redis import Redis


def cache_key(html: str, allow_external: bool, margin: str | None = None) -> str:
    digest = hashlib.sha256(html.encode("utf-8")).hexdigest()
    return f"pdf:{digest}:{int(allow_external)}:{margin or ''}"


def get_pdf(
    redis: Redis, html: str, allow_external: bool, margin: str | None = None
) -> bytes | None:
    return redis.get(cache_key(html, allow_external, margin))


def store_pdf(
    redis: Redis,
    html: str,
    allow_external: bool,
    pdf: bytes,
    ttl: int,
    margin: str | None = None,
) -> None:
    redis.set(cache_key(html, allow_external, margin), pdf, ex=ttl)
