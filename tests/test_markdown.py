from app.md import md_to_html
from tests.conftest import AUTH


def test_md_vira_html_estilizado():
    html = md_to_html("# Título\n\nParágrafo **forte**.")
    assert "<h1>Título</h1>" in html
    assert "<strong>forte</strong>" in html
    assert "<style>" in html  # view com estilo padrão embutido


def test_md_suporta_tabela_e_codigo():
    texto = "| a | b |\n|---|---|\n| 1 | 2 |\n\n```python\nx = 1\n```\n"
    html = md_to_html(texto)
    assert "<table>" in html
    assert "<code" in html


def test_convert_json_markdown(client):
    resp = client.post(
        "/convert", json={"markdown": "# Olá\n\ntexto"}, headers=AUTH
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.content[:5] == b"%PDF-"


def test_convert_upload_arquivo_md(client):
    resp = client.post(
        "/convert",
        files={"file": ("doc.md", b"# Relatorio\n\n- item 1\n- item 2", "text/markdown")},
        headers=AUTH,
    )
    assert resp.status_code == 200
    assert resp.content[:5] == b"%PDF-"


def test_html_e_markdown_juntos_422(client):
    resp = client.post(
        "/convert",
        json={"html": "<h1>a</h1>", "markdown": "# b"},
        headers=AUTH,
    )
    assert resp.status_code == 422


