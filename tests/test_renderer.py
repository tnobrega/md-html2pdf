import pytest

from app.renderer import ExternalAssetBlocked, _make_url_fetcher, render_pdf

# PNG 1x1 transparente, para testar data: URIs
PNG_DATA_URI = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    "YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def test_render_pdf_retorna_bytes_de_pdf():
    pdf = render_pdf("<h1>Olá mundo</h1>")
    assert pdf[:5] == b"%PDF-"


def test_render_com_imagem_data_uri():
    pdf = render_pdf(f'<img src="{PNG_DATA_URI}">')
    assert pdf[:5] == b"%PDF-"


def test_render_com_img_externa_bloqueada_nao_quebra():
    # WeasyPrint loga aviso e segue sem a imagem — o PDF sai mesmo assim
    pdf = render_pdf('<img src="http://example.com/x.png">')
    assert pdf[:5] == b"%PDF-"


def test_fetcher_default_bloqueia_http():
    fetcher = _make_url_fetcher(allow_external=False)
    with pytest.raises(ExternalAssetBlocked):
        fetcher("http://example.com/style.css")


def test_fetcher_default_permite_data_uri():
    fetcher = _make_url_fetcher(allow_external=False)
    result = fetcher(PNG_DATA_URI)
    assert result.headers.get_content_type() == "image/png"


# --- Invariantes da política com allow_external=True ---
# Mesmo com externos liberados, estes destinos NUNCA podem passar.


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/interno.png",
        "http://169.254.169.254/latest/meta-data/",  # metadata de cloud
        "http://192.168.1.1/roteador.css",
        "http://10.0.0.5/privado.png",
    ],
)
def test_ips_privados_bloqueados_mesmo_com_externo_liberado(url):
    fetcher = _make_url_fetcher(allow_external=True)
    with pytest.raises(ExternalAssetBlocked):
        fetcher(url)


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/arquivo.css",
    ],
)
def test_esquemas_nao_http_bloqueados_mesmo_com_externo_liberado(url):
    fetcher = _make_url_fetcher(allow_external=True)
    with pytest.raises(ExternalAssetBlocked):
        fetcher(url)


def test_dns_rebinding_bloqueado_no_connect(monkeypatch):
    """TOCTOU: DNS responde IP público na validação e IP privado na conexão.

    A validação no momento do connect (conexão pinada) precisa barrar.
    """
    import app.renderer as renderer_mod

    respostas = iter([["93.184.216.34"], ["127.0.0.1"]])
    monkeypatch.setattr(
        renderer_mod, "_resolve_host", lambda host: next(respostas)
    )
    fetcher = _make_url_fetcher(allow_external=True)
    with pytest.raises(ExternalAssetBlocked):
        fetcher("http://rebind.exemplo.com/x.png")


def test_redirect_para_destino_proibido_e_bloqueado(monkeypatch):
    """Um host permitido não pode redirecionar para um destino proibido."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    import app.renderer as renderer_mod

    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            if self.path == "/redir":
                self.send_response(302)
                self.send_header(
                    "Location",
                    f"http://alvo.test:{self.server.server_port}/secret",
                )
                self.end_headers()
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"nunca deveria chegar aqui")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_port

    def fake_validated_ips(host):
        if host == "primeiro.test":
            return ["127.0.0.1"]
        raise ExternalAssetBlocked(host)

    monkeypatch.setattr(
        renderer_mod,
        "_external_url_allowed",
        lambda url: "primeiro.test" in url,
    )
    monkeypatch.setattr(renderer_mod, "_validated_ips", fake_validated_ips)

    try:
        fetcher = _make_url_fetcher(allow_external=True)
        with pytest.raises(ExternalAssetBlocked):
            fetcher(f"http://primeiro.test:{port}/redir")
        assert hits == ["/redir"]  # /secret nunca foi buscado
    finally:
        server.shutdown()


def test_host_publico_permitido_quando_liberado(monkeypatch):
    import app.renderer as renderer_mod

    # Evita rede no teste: resolve "cdn.exemplo.com" para um IP público fake
    monkeypatch.setattr(
        renderer_mod, "_resolve_host", lambda host: ["93.184.216.34"]
    )
    assert renderer_mod._external_url_allowed("https://cdn.exemplo.com/logo.png")


def test_render_pdf_aceita_margin():
    pdf = render_pdf("<h1>margem</h1>", margin="12mm")
    assert pdf[:5] == b"%PDF-"


@pytest.mark.parametrize("valido", ["12mm", "0", "1.5cm", "10mm 15mm", "1in 2in 1in 2in"])
def test_margin_valida(valido):
    from app.renderer import margin_is_valid

    assert margin_is_valid(valido)


@pytest.mark.parametrize(
    "invalido",
    ["12mm; } body { display: none", "url(http://x)", "abc", "12 mm", ""],
)
def test_margin_invalida(invalido):
    from app.renderer import margin_is_valid

    assert not margin_is_valid(invalido)


def _n_paginas(pdf: bytes) -> int:
    from io import BytesIO

    from pypdf import PdfReader

    return len(PdfReader(BytesIO(pdf)).pages)


def test_single_page_gera_pagina_unica():
    html = "<h1>título</h1>" + "<p>parágrafo de teste</p>" * 300
    assert _n_paginas(render_pdf(html)) > 1  # em A4 normal quebra em várias
    assert _n_paginas(render_pdf(html, single_page=True)) == 1


def test_single_page_com_margin():
    html = "<h1>t</h1>" + "<p>x</p>" * 300
    pdf = render_pdf(html, margin="12mm 0", single_page=True)
    assert pdf[:5] == b"%PDF-"
    assert _n_paginas(pdf) == 1


def test_single_page_vence_page_do_documento():
    # documento com @page próprio (size/margin) não pode impedir a página única
    html = (
        "<style>@page { size: A4; margin: 12mm 0 }</style>"
        "<h1>t</h1>" + "<p>x</p>" * 300
    )
    assert _n_paginas(render_pdf(html, single_page=True)) == 1


def test_margin_da_api_vence_margin_do_documento():
    html = "<style>@page { margin: 40mm }</style><h1>t</h1>"
    pdf = render_pdf(html, margin="0", single_page=True)
    assert pdf[:5] == b"%PDF-"


def test_default_do_servico_e_sem_margem():
    from weasyprint import HTML

    from app.renderer import _page_stylesheets

    doc = HTML(string="<p>x</p>").render(stylesheets=_page_stylesheets(None))
    box = doc.pages[0]._page_box
    assert box.margin_top == 0 and box.margin_bottom == 0


def test_documento_pode_declarar_margem_propria():
    from weasyprint import HTML

    from app.renderer import _page_stylesheets

    html = "<style>@page { margin: 30px }</style><p>x</p>"
    doc = HTML(string=html).render(stylesheets=_page_stylesheets(None))
    assert doc.pages[0]._page_box.margin_top == 30


def test_margin_da_api_vence_documento_e_default():
    from weasyprint import HTML

    from app.renderer import _page_stylesheets

    html = "<style>@page { margin: 30px }</style><p>x</p>"
    doc = HTML(string=html).render(stylesheets=_page_stylesheets("0"))
    assert doc.pages[0]._page_box.margin_top == 0
