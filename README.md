# md-html2pdf

Serviço HTTP que converte HTML em PDF usando WeasyPrint, com cache e fila
de renderização em Redis.

**Stack:** FastAPI · WeasyPrint · Redis · RQ · Docker Compose

```
cliente ──► api (FastAPI) ──► redis (cache + fila) ◄── worker (RQ)
```

- **api** — recebe os requests; conversão síncrona e gestão de jobs
- **worker** — consome a fila e renderiza os jobs assíncronos
- **redis** — cache de PDFs (por hash do HTML + opções) e backend da fila

---

## Subindo o serviço

```bash
cp .env.example .env    # ajuste as chaves de API
docker compose up --build -d
```

A API sobe em `http://localhost:8000`. Docs interativas (Swagger) em
`http://localhost:8000/docs`.

### Com imagem buildada localmente

Se preferir buildar a imagem antes e subir o compose apontando para ela
(útil em CI ou para versionar a imagem):

```bash
docker build -t md-html2pdf .
docker compose -f docker-compose.image.yml up -d

# ou com outra tag:
docker build -t md-html2pdf:v1 .
IMAGE=md-html2pdf:v1 docker compose -f docker-compose.image.yml up -d
```

**Arquitetura:** `docker build` gera imagem da arquitetura da máquina onde
roda — num Mac Apple Silicon sai `linux/arm64`, que **não roda** em
servidor amd64. Para deploy em Linux amd64, builde com a plataforma
explícita (o Dockerfile é agnóstico; funciona por emulação no Mac):

```bash
docker build --platform linux/amd64 -t md-html2pdf .
```

---

## Autenticação

Todas as rotas (exceto `GET /health`) exigem o header `X-API-Key` com uma
das chaves configuradas em `API_KEYS` (aceita várias, separadas por
vírgula):

```env
API_KEYS=chave-do-n8n,chave-do-time-x
```

---

## Convertendo HTML em PDF

### Síncrono — `POST /convert`

Retorna o PDF direto na resposta. Duas formas de enviar o HTML:

**JSON:**

```bash
curl -s -X POST http://localhost:8000/convert \
  -H "X-API-Key: chave-do-n8n" \
  -H "Content-Type: application/json" \
  -d '{"html": "<h1>Olá</h1>"}' \
  -o saida.pdf
```

**Arquivo `.html` (multipart):**

```bash
curl -s -X POST http://localhost:8000/convert \
  -H "X-API-Key: chave-do-n8n" \
  -F "file=@relatorio.html" \
  -o saida.pdf
```

O header de resposta `X-Cache: HIT|MISS` indica se o PDF veio do cache
(mesmo HTML + mesmas opções = mesmo PDF, sem re-renderizar, por
`CACHE_TTL_SECONDS`).

**Markdown também é aceito**, nos dois endpoints: arquivo `.md`/`.markdown`
(multipart) ou campo `markdown` no JSON (use `html` **ou** `markdown`,
nunca os dois). O serviço converte para HTML com um estilo padrão limpo
(títulos, tabelas, blocos de código) e segue o mesmo fluxo — cache,
`margin` e `single_page` funcionam igual:

```bash
curl -s -X POST http://localhost:8000/convert \
  -H "X-API-Key: chave-do-n8n" \
  -F "file=@documento.md" -F "single_page=true" \
  -o saida.pdf

# JSON
curl -s -X POST http://localhost:8000/convert \
  -H "X-API-Key: chave-do-n8n" \
  -H "Content-Type: application/json" \
  -d '{"markdown": "# Título\n\n- item"}' -o saida.pdf
```

### Assíncrono (fila) — `POST /jobs`

Para documentos pesados ou lote. Mesmos formatos de entrada do
`/convert`; a resposta volta na hora com um `job_id` e o worker renderiza
em background:

```bash
# 1. cria o job
curl -s -X POST http://localhost:8000/jobs \
  -H "X-API-Key: chave-do-n8n" \
  -F "file=@relatorio.html"
# → {"job_id": "71e7…", "status": "queued"}

# 2. consulta o status (queued | started | finished | failed)
curl -s http://localhost:8000/jobs/<job_id> -H "X-API-Key: chave-do-n8n"
# → {"job_id": "71e7…", "status": "finished", "error": null}

# 3. baixa o PDF
curl -s http://localhost:8000/jobs/<job_id>/pdf \
  -H "X-API-Key: chave-do-n8n" -o saida.pdf
```

| Situação | Resposta |
|---|---|
| Job ainda não terminou | `409` no download |
| Job falhou | `status: failed` com a mensagem em `error` |
| `job_id` desconhecido | `404` |
| Resultado expirou (`RESULT_TTL_SECONDS`) | `410` |

---

## Opções de renderização

Funcionam igual nos dois endpoints — no JSON como campos do body, no
multipart como campos de formulário.

### `margin` — margem da página

1 a 4 comprimentos CSS (`"12mm"`, `"10mm 15mm"`, `"1cm 2cm 1cm 2cm"`).
Formato inválido → `422`.

```bash
-F "margin=12mm"            # multipart
-d '{"html": "...", "margin": "12mm 0"}'   # JSON (12mm em cima/embaixo, 0 dos lados)
```

**Precedência da margem:**

1. Parâmetro `margin` da API — ganha de tudo
2. `@page { margin: ... }` declarado no CSS do próprio HTML
3. Padrão do serviço: **sem margem** (o fundo do documento vai até a
   borda do papel; não existe "moldura branca" por padrão)

> Dica: para margem *pintada* com a cor do fundo (sem faixa branca),
> declare no template: `@page { margin: 12mm 0; background-color: <sua cor> }`.
> O WeasyPrint só pinta a área de margem com o background do `@page`.

### `single_page` — página única contínua

`true` gera o PDF inteiro em **uma página só, sem quebras** (largura A4,
altura do tamanho do conteúdo). Bom para relatórios lidos em tela.

```bash
-F "single_page=true"
-d '{"html": "...", "single_page": true}'
```

Internamente renderiza duas vezes (mede a altura, depois gera no tamanho
exato) — custa ~2x o tempo de render, por isso é opt-in. Combina com
`margin`.

### `filename` — nome do arquivo no download

Faz a resposta incluir `Content-Disposition: attachment; filename="..."`,
que define o nome do arquivo quando o PDF é baixado por navegador ou
ferramenta que respeite o header. `.pdf` é acrescentado se faltar;
caracteres de path e aspas são removidos. Sem o campo, o header não é
enviado.

```bash
-F "filename=Evidencia_Controle25.pdf"
-d '{"html": "...", "filename": "Evidencia_Controle25.pdf"}'
```

No fluxo assíncrono, o nome informado no `POST /jobs` é aplicado no
download em `GET /jobs/{id}/pdf`.

---

## Imagens e CSS externos (segurança)

Por padrão o serviço **não acessa a rede** durante a renderização: só
renderiza o que está embutido no HTML (CSS inline, imagens em `data:`
URI). `<img src="http://...">` vira um espaço em branco.

Para liberar busca de assets em URLs http/https são necessárias **as
duas** coisas:

1. `ALLOW_EXTERNAL_ASSETS=true` no ambiente do serviço; **e**
2. header `X-Allow-External: true` no request.

Mesmo liberado, valem as proteções anti-SSRF: só `http`/`https`, só hosts
que resolvem para IP público (validação no momento da conexão, imune a
DNS rebinding) e redirects re-validados. IPs privados, loopback e
metadata de cloud são sempre bloqueados.

---

## Restringindo o acesso a um container

Se a API roda na mesma rede Docker de outros containers e só um deles
deve consumi-la:

```env
ALLOWED_CLIENT=meu-app:4567
```

Só requests vindos do IP do container `meu-app` (resolvido no DNS do
Docker) são aceitos — além de loopback, para o healthcheck. A porta na
variável é ignorada no filtro (a porta de origem TCP é efêmera); o
container precisa estar na mesma rede Docker da API. Vazio = sem
restrição.

---

## Variáveis de ambiente

| Variável | Default | Descrição |
|---|---|---|
| `API_KEYS` | — (obrigatória) | Chaves aceitas, separadas por vírgula |
| `REDIS_URL` | `redis://localhost:6379/0` | Conexão Redis (no compose: `redis://redis:6379/0`) |
| `CACHE_TTL_SECONDS` | `3600` | Vida do PDF no cache |
| `ALLOW_EXTERNAL_ASSETS` | `false` | Habilita a liberação de assets externos por header |
| `MAX_HTML_BYTES` | `10485760` (10MB) | Tamanho máximo do HTML (→ `413`) |
| `JOB_TIMEOUT_SECONDS` | `120` | Timeout de renderização de um job |
| `RESULT_TTL_SECONDS` | `3600` | Vida do resultado de um job |
| `ALLOWED_CLIENT` | vazio | Restringe a origem a um container (`nome[:porta]`) |

---

## Erros comuns

| Código | Causa |
|---|---|
| `401` | `X-API-Key` ausente ou inválida |
| `403` | Origem não autorizada (`ALLOWED_CLIENT` ativo) |
| `413` | HTML maior que `MAX_HTML_BYTES` |
| `422` | Sem HTML no request, `margin` ou `single_page` inválidos |
| `500` | Falha de renderização (detalhe no corpo) |

---

## Desenvolvimento

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
# macOS: brew install pango   (dependência nativa do WeasyPrint)
.venv/bin/python -m pytest    # 73 testes
```

Rodar a API local sem Docker (precisa de um Redis em localhost):

```bash
API_KEYS=dev .venv/bin/uvicorn app.main:app --reload
API_KEYS=dev .venv/bin/python worker.py   # worker, em outro terminal
```

Estrutura:

```
app/
├── main.py      # rotas FastAPI
├── config.py    # settings via env vars
├── auth.py      # validação X-API-Key
├── renderer.py  # WeasyPrint + política de segurança de assets
├── cache.py     # cache Redis por hash
├── jobs.py      # job de renderização (roda no worker)
└── schemas.py   # modelos de resposta
worker.py        # entrypoint do worker RQ
```
