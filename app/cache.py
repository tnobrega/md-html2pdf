"""Cache de PDFs renderizados no Redis, indexado por hash do HTML."""

import hashlib

from redis import Redis


def cache_key(html: str, allow_external: bool) -> str:
    digest = hashlib.sha256(html.encode("utf-8")).hexdigest()
    return f"pdf:{digest}:{int(allow_external)}"


def get_pdf(redis: Redis, html: str, allow_external: bool) -> bytes | None:
    return redis.get(cache_key(html, allow_external))


def store_pdf(
    redis: Redis, html: str, allow_external: bool, pdf: bytes, ttl: int
) -> None:
    redis.set(cache_key(html, allow_external), pdf, ex=ttl)
