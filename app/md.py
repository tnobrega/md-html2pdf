"""Conversão Markdown → HTML com estilo padrão embutido.

O HTML gerado segue o mesmo caminho de renderização de um HTML enviado
diretamente — cache, margens e single_page funcionam igual.
"""

import markdown

_EXTENSIONS = ["tables", "fenced_code", "sane_lists"]

_TEMPLATE = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<style>
  body { font-family: -apple-system, 'Segoe UI', Arial, sans-serif;
         color: #24292f; line-height: 1.6; margin: 40px; font-size: 11pt; }
  h1, h2 { border-bottom: 1px solid #d0d7de; padding-bottom: 6px; }
  h1 { font-size: 20pt; } h2 { font-size: 15pt; } h3 { font-size: 12pt; }
  code { background: #f6f8fa; padding: 2px 5px; border-radius: 4px;
         font-family: 'SF Mono', Menlo, Consolas, monospace; font-size: 9.5pt; }
  pre { background: #f6f8fa; padding: 14px; border-radius: 6px;
        border: 1px solid #d0d7de; white-space: pre-wrap; word-wrap: break-word; }
  pre code { background: none; padding: 0; }
  table { border-collapse: collapse; width: 100%; margin: 14px 0; }
  th, td { border: 1px solid #d0d7de; padding: 6px 12px; text-align: left; }
  th { background: #f6f8fa; }
  tr:nth-child(even) td { background: #fbfcfd; }
  blockquote { border-left: 4px solid #d0d7de; margin-left: 0;
               padding-left: 14px; color: #57606a; }
  a { color: #0969da; text-decoration: none; }
  img { max-width: 100%; }
  hr { border: none; border-top: 1px solid #d0d7de; margin: 22px 0; }
</style>
</head>
<body>
__CONTENT__
</body>
</html>
"""


def md_to_html(text: str) -> str:
    content = markdown.markdown(text, extensions=_EXTENSIONS)
    return _TEMPLATE.replace("__CONTENT__", content)
