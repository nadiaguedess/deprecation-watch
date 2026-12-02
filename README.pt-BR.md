![deprecation-watch](assets/banner.png)

# deprecation-watch

🇺🇸 [Read in English (README.md)](README.md)

[![Daily check](https://github.com/nadiaguedess/deprecation-watch/actions/workflows/deprecation-watch.yml/badge.svg)](https://github.com/nadiaguedess/deprecation-watch/actions/workflows/deprecation-watch.yml) [![Tests](https://github.com/nadiaguedess/deprecation-watch/actions/workflows/tests.yml/badge.svg)](https://github.com/nadiaguedess/deprecation-watch/actions/workflows/tests.yml) ![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab) ![4 providers](https://img.shields.io/badge/providers-4-2ea44f) ![Zero LLM](https://img.shields.io/badge/runtime-zero%20LLM%20%C2%B7%20zero%20tokens-5b5bd6) ![EN + PT-BR](https://img.shields.io/badge/docs-EN%20%2B%20PT--BR-0f766e) ![License: MIT](https://img.shields.io/badge/License-MIT-yellow)

Um **monitor diário e determinístico de deprecations de provedores de LLM.** Ele lê as fontes
oficiais de deprecation da OpenAI, Anthropic (Claude), Google Gemini e xAI (Grok), cruza com o mapa
dos seus projetos e avisa **qual projeto vai quebrar e em quantos dias**.

Não usa LLM e não gasta nenhum token. As únicas dependências de runtime são `httpx` e `pyyaml`.

**Para quem é:** quem entrega software em cima de APIs de LLM e não quer descobrir o desligamento de
um modelo só quando a produção quebra.

**No primeiro dia dá para:** fazer um fork, listar no `projects.yaml` o que cada projeto seu chama,
ativar o GitHub Actions e receber uma Issue do GitHub assim que algo que você usa for marcado como
deprecated.

---

## Começo rápido: Fork → editar `projects.yaml` → ativar o Actions (cerca de 1 minuto)

1. Faça um **fork** deste repositório.
2. Crie um `projects.yaml` no seu fork. Copie o [`projects.example.yaml`](projects.example.yaml) e
   liste o que cada projeto chama:

   ```yaml
   window_days: [60, 30, 14, 7]
   projects:
     - id: billing-api
       name: Billing API
       owner: platform-team
       providers:
         openai:
           models: [gpt-4.1-mini]
           endpoints: [/v1/responses]
         anthropic:
           models: [claude-sonnet-4-6]
     - id: support-bot
       name: Support bot
       providers:
         anthropic:
           models: [claude-haiku-4-5-20251001]
   ```

   O `projects.yaml` fica no `.gitignore` deste repositório de origem, para que nenhum mapa real
   pare aqui. No **seu fork**, rode `git add -f projects.yaml` para commitá-lo e deixar o workflow
   usar o arquivo. Se não houver `projects.yaml`, o workflow usa o `projects.example.yaml`.
3. Abra a aba **Actions** do fork e ative os workflows. O job roda todo dia às 11:00 UTC. Também
   dá para disparar à mão em **Run workflow**, inclusive como dry run.

Os alertas chegam como **Issues do GitHub** no seu fork, usando o `GITHUB_TOKEN` padrão, sem
nenhum secret extra. O workflow ([`deprecation-watch.yml`](.github/workflows/deprecation-watch.yml))
commita só o `state/seen.json`, que evita alerta repetido.

---

## Como é um alerta

Saída real de `deprecation-watch check --config projects.example.yaml --dry-run`, capturada em
02/12/2026 contra as páginas oficiais ao vivo (o texto do alerta é em inglês):

```
deprecation-watch · new_deprecation

Google Gemini model `gemini-3.1-flash-lite` shuts down on 2027-05-07 (156 days).
Recommended replacement: `gemini-3.5-flash-lite`.
Note: earliest possible date (the source says the final date may be later).
Source: https://aistudio.google.com/docs/deprecations.md

Projects at risk:
- Billing API (`billing-api`) — breaks in 156 days
- Docs assistant (`docs-assistant`) — breaks in 156 days
```

Quando o job diário não é um dry run, esse mesmo evento vira uma Issue do GitHub:

**Título:**

```
[deprecation-watch] Google Gemini `gemini-3.1-flash-lite` shuts down in 156 days
```

**Labels:** `deprecation-watch` · `provider:google` · `severity:info` · `project:billing-api` · `project:docs-assistant`

| Project | Owner | Days left | Replacement | Official source |
|---|---|---|---|---|
| Billing API (`billing-api`) | platform-team | 156 | `gemini-3.5-flash-lite` | https://aistudio.google.com/docs/deprecations.md |
| Docs assistant (`docs-assistant`) | — | 156 | `gemini-3.5-flash-lite` | https://aistudio.google.com/docs/deprecations.md |

_Opened by deprecation-watch (deterministic, no LLM)._

O título, as labels, a tabela de projetos e a linha de rodapé seguem o notifier real de Issues.
`severity:info` está correto neste caso: 156 dias ainda está fora da janela de warning de 30 dias.
Os marcadores HTML ocultos usados na deduplicação foram omitidos neste preview.

**Tipos de evento:** `new_deprecation` · `window_entered` (uma vez por janela: 60/30/14/7 dias, por
padrão) · `shutdown_date_changed` · `overdue` (a data de desligamento já passou) ·
`watched_item_missing` (só a partir de um catálogo oficial saudável) · `source_health_warning`.

Se o mesmo modelo é usado por dois projetos, chega **um** alerta listando os dois. Projeto que não
usa o item nunca aparece.

**Severidade:**

| Severidade | Quando |
|---|---|
| critical | vencido, 7 dias ou menos, ou item sumido |
| warning | 30 dias ou menos |
| info | janela de 60 dias, uma deprecation mais nova, ou deprecated ainda sem data |

**Códigos de saída da CLI:**

| Código | Significado |
|---|---|
| `0` | nada de novo |
| `10` | há alertas |
| `20` | alguma fonte oficial está doente (falha o job) |

---

## Como está organizado

O caminho diário é um pipeline curto: as páginas oficiais são lidas, os achados são cruzados com o
seu `projects.yaml`, alertas já vistos são pulados, e uma Issue do GitHub é aberta (um webhook
opcional também pode disparar).

```mermaid
flowchart LR
  A[Fontes oficiais] --> B[Adapters]
  B --> C[Findings]
  D[projects.yaml] --> E[Engine]
  C --> E
  F[state/seen.json] --> E
  E --> G[GitHub Issue]
  E --> H[Webhook opcional]
```

```
src/deprecation_watch/
  providers/   um adapter por provedor: openai, anthropic, google, xai (+ registro)
  notifiers/   github_issue, webhook, console
  engine.py    cruza os achados com o projects.yaml, deduplica e monta os eventos
  state.py     state/seen.json (o que já foi avisado)
tests/         suíte offline: fixtures + HTTP mockado, sem rede real
docs/SOURCES.md   URLs oficiais exatas e limitações conhecidas
docs/self-host.md   cron e systemd, se você rodar no seu próprio servidor
.github/workflows/deprecation-watch.yml   o job diário
.github/workflows/tests.yml               pytest em todo push e PR (Python 3.11 e 3.12)
projects.example.yaml   copie para projects.yaml
```

A ferramenta foi pensada para crescer: cada provedor é um único arquivo. Veja
[Contribuir com um provedor novo](#contribuir-com-um-provedor-novo).

---

## Provedores e fontes oficiais

| Provedor | Fontes oficiais | Observações |
|---|---|---|
| OpenAI | `deprecations.md`, spec OpenAPI (`deprecated: true`), `changelog.md`, `/v1/models` opcional | O `/v1/models` traz `shutdown_date`, só para modelos |
| Anthropic | `model-deprecations.md`, `/v1/models` opcional | "Not sooner than" **não** é data de desligamento |
| Google Gemini | `deprecations.md` + `changelog.md` do AI Studio, lista de modelos opcional | As datas são as *mais cedo possíveis*. Rerrote automático vira `rerouted` (o slug continua resolvendo, mas o modelo, o preço ou o comportamento mudam) |
| xAI | `release-notes.md`, `llms.txt` → guias de migração, `/v1/models` opcional | **A xAI não tem página dedicada de deprecations** (deu 404 em 01/12/2026). Por isso o parse é conservador, e qualquer quebra de layout gera aviso de saúde |

As URLs exatas e as limitações estão em [docs/SOURCES.md](docs/SOURCES.md).

---

## Configuração opcional

Tudo aqui é opcional. Cadastre como **secrets do repositório** no seu fork, ou como variáveis de
ambiente quando rodar localmente. Sem elas, o job lê só as páginas públicas.

| Variável | Efeito |
|---|---|
| `OPENAI_API_KEY` | lê `/v1/models` (`shutdown_date`, presença) |
| `ANTHROPIC_API_KEY` | lê `/v1/models` (`lifecycle`, `retires_at`) |
| `GEMINI_API_KEY` ou `GOOGLE_API_KEY` | lê a lista de modelos (só presença) |
| `XAI_API_KEY` | lê `/v1/models` (só presença) |
| `WEBHOOK_URL` (alias `ALERT_WEBHOOK_URL`) | faz POST de um JSON padrão. URLs do Discord e do Slack são detectadas sozinhas; `WEBHOOK_PRESET=generic\|discord\|slack\|n8n` força o formato. Pontes de n8n e WhatsApp recebem o JSON limpo |
| `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` | manda o texto do alerta no Telegram |

O webhook e o Telegram precisam de `alerts.webhook: true` no `projects.yaml`.
Veja o [`.env.example`](.env.example) para rodar localmente.

---

## Rodar localmente

O caminho padrão da comunidade é o GitHub Actions, que não precisa de servidor. Para rodar na sua
máquina (Python 3.11+):

```bash
python -m venv .venv
source .venv/bin/activate   # no Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp projects.example.yaml projects.yaml
deprecation-watch validate --config projects.yaml
deprecation-watch check --config projects.yaml --dry-run
pytest -q
```

**Outros comandos:**

```bash
deprecation-watch providers                      # adapters e as fontes que cada um usa
deprecation-watch check --as-of 2026-12-01 --format json --dry-run
```

O `--dry-run` só imprime o relatório. Ele não abre Issue, não chama webhook e não grava estado.

Para rodar todo dia num servidor (cron ou systemd), veja [docs/self-host.md](docs/self-host.md).

---

## Contribuir com um provedor novo

Um provedor novo é um arquivo, uma linha no registro, uma fixture offline e um teste. O core não
muda. Veja o [CONTRIBUTING.md](CONTRIBUTING.md). Nunca adicione uma fonte que você não verificou.

Regras da casa: nenhum segredo, nenhum dado pessoal, nenhum caminho local, e a suíte de testes
continua 100% offline (`pytest`). O GitHub Actions roda a mesma suíte no Python 3.11 e 3.12.

---

## Testou? Conta pra gente

- ⭐ **Deixe uma Star** se o monitor te livrou de um desligamento surpresa. Isso ajuda mais gente a
  achar o repositório.
- 🧩 **Peça ou contribua com um provedor** (Mistral, DeepSeek, Cohere…) abrindo uma
  [Issue de provedor novo](https://github.com/nadiaguedess/deprecation-watch/issues/new?template=new-provider.md).
- 🛠️ **A doc oficial mudou de layout?** Abra uma
  [Issue de parser quebrado](https://github.com/nadiaguedess/deprecation-watch/issues/new?template=parser-broken.md).

---

## Licença e créditos

[MIT](LICENSE). Use, adapte e redistribua.

Projeto independente: não é afiliado, endossado nem patrocinado por OpenAI, Anthropic, Google ou xAI.

---

<sub>Feito por Nádia · [X](https://x.com/nadiagueds) · [Instagram](https://www.instagram.com/nadiaguedess/)</sub>
