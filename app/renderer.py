"""Renderização HTML → PDF via WeasyPrint.

Único caminho de renderização do serviço: usado tanto pela rota síncrona
(POST /convert) quanto pelo worker da fila (POST /jobs).
"""

import http.client
import ipaddress
import re
import socket
from urllib import request
from urllib.parse import urlparse

from weasyprint import CSS, HTML, URLFetcher

# 1 a 4 comprimentos CSS ("12mm", "10mm 15mm", ...); unidade obrigatória
# exceto para 0. Restringir o formato impede injeção de CSS via parâmetro.
_MARGIN_TOKEN = r"(?:0|\d+(?:\.\d+)?(?:mm|cm|in|pt|px|%))"
_MARGIN_RE = re.compile(rf"^{_MARGIN_TOKEN}(?: {_MARGIN_TOKEN}){{0,3}}$")


def margin_is_valid(margin: str) -> bool:
    return bool(_MARGIN_RE.match(margin))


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


def _validated_ips(host: str) -> list[str]:
    """Resolve o host e exige que TODOS os IPs sejam públicos roteáveis."""
    try:
        ips = _resolve_host(host)
    except OSError as exc:
        raise ExternalAssetBlocked(f"DNS falhou para {host}") from exc
    try:
        if not ips or not all(ipaddress.ip_address(ip).is_global for ip in ips):
            raise ExternalAssetBlocked(f"{host} resolve para IP não público")
    except ValueError as exc:
        raise ExternalAssetBlocked(f"IP inválido para {host}") from exc
    return ips


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """Valida o IP no momento do connect e conecta exatamente nele.

    Fecha a janela de DNS rebinding (TOCTOU): a resolução usada na
    validação é a mesma usada na conexão.
    """

    def connect(self):
        ips = _validated_ips(self.host)
        self.sock = socket.create_connection(
            (ips[0], self.port), self.timeout, self.source_address
        )


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def connect(self):
        if self._tunnel_host:
            raise ExternalAssetBlocked("Proxy/tunnel não suportado")
        ips = _validated_ips(self.host)
        sock = socket.create_connection(
            (ips[0], self.port), self.timeout, self.source_address
        )
        # server_hostname mantém a validação do certificado pelo nome original
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class _PinnedHTTPHandler(request.HTTPHandler):
    handler_order = 400  # antes do HTTPHandler default (500)

    def http_open(self, req):
        return self.do_open(_PinnedHTTPConnection, req)


class _PinnedHTTPSHandler(request.HTTPSHandler):
    handler_order = 400

    def https_open(self, req):
        return self.do_open(_PinnedHTTPSConnection, req, context=self._context)


class PolicyURLFetcher(URLFetcher):
    """URLFetcher que aplica a política de assets antes de buscar.

    Exceções levantadas aqui são capturadas pelo WeasyPrint, que emite um
    aviso e segue renderizando sem o asset.
    """

    def __init__(self, allow_external: bool):
        super().__init__(allowed_protocols=("data", "http", "https"))
        self._allow_external = allow_external
        self.add_handler(_PinnedHTTPHandler())
        self.add_handler(_PinnedHTTPSHandler())

    def fetch(self, url, headers=None):
        if not url.startswith("data:"):
            if not self._allow_external:
                raise ExternalAssetBlocked(f"Asset externo bloqueado: {url}")
            if not _external_url_allowed(url):
                raise ExternalAssetBlocked(f"URL rejeitada pela política: {url}")
        return super().fetch(url, headers)


def _make_url_fetcher(allow_external: bool) -> PolicyURLFetcher:
    return PolicyURLFetcher(allow_external)


def render_pdf(
    html: str, allow_external: bool = False, margin: str | None = None
) -> bytes:
    if margin is not None and not margin_is_valid(margin):
        raise ValueError(f"Margem inválida: {margin!r}")
    stylesheets = None
    if margin:
        stylesheets = [CSS(string=f"@page {{ margin: {margin} }}")]
    return HTML(
        string=html, url_fetcher=_make_url_fetcher(allow_external)
    ).write_pdf(stylesheets=stylesheets)
