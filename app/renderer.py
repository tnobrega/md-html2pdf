"""Renderização HTML → PDF via WeasyPrint.

Único caminho de renderização do serviço: usado tanto pela rota síncrona
(POST /convert) quanto pelo worker da fila (POST /jobs).
"""

import ipaddress
import socket
from urllib.parse import urlparse

from weasyprint import HTML, URLFetcher


class ExternalAssetBlocked(Exception):
    """URL de asset rejeitada pela política de segurança."""


def _resolve_host(host: str) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, None)]


def _external_url_allowed(url: str) -> bool:
    """Política anti-SSRF: só http/https e somente hosts que resolvem
    exclusivamente para IPs públicos roteáveis. Qualquer dúvida (DNS
    falhou, IP inválido, lista vazia) → nega (fail-closed).
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    try:
        ips = _resolve_host(parsed.hostname)
        return bool(ips) and all(
            ipaddress.ip_address(ip).is_global for ip in ips
        )
    except (OSError, ValueError):
        return False


class PolicyURLFetcher(URLFetcher):
    """URLFetcher que aplica a política de assets antes de buscar.

    Exceções levantadas aqui são capturadas pelo WeasyPrint, que emite um
    aviso e segue renderizando sem o asset.
    """

    def __init__(self, allow_external: bool):
        super().__init__(allowed_protocols=("data", "http", "https"))
        self._allow_external = allow_external

    def fetch(self, url, headers=None):
        if not url.startswith("data:"):
            if not self._allow_external:
                raise ExternalAssetBlocked(f"Asset externo bloqueado: {url}")
            if not _external_url_allowed(url):
                raise ExternalAssetBlocked(f"URL rejeitada pela política: {url}")
        return super().fetch(url, headers)


def _make_url_fetcher(allow_external: bool) -> PolicyURLFetcher:
    return PolicyURLFetcher(allow_external)


def render_pdf(html: str, allow_external: bool = False) -> bytes:
    return HTML(
        string=html, url_fetcher=_make_url_fetcher(allow_external)
    ).write_pdf()
