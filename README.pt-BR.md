# deprecation-watch

🇺🇸 [Read in English (README.md)](README.md)

**Monitor diário e determinístico de deprecations de provedores de LLM.** Ele lê as fontes
oficiais de deprecation da OpenAI, Anthropic (Claude), Google Gemini e xAI (Grok), cruza com o mapa
dos seus projetos e avisa **qual projeto vai quebrar e em quantos dias**. Não usa LLM e não gasta
nenhum token.

## Começo rápido: Fork → editar `projects.yaml` → ativar o Actions (cerca de 1 minuto)

1. Faça um **fork** deste repositório.
2. Crie um `projects.yaml` no seu fork. Copie o `projects.example.yaml` e liste o que cada projeto
   chama:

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
nenhum secret extra. O workflow commita só o `state/seen.json`, que evita alerta repetido.

## Como é um alerta

```
deprecation-watch · window_entered

OpenAI model `gpt-4.1-mini` shuts down on 2027-01-14 (44 days).
Recommended replacement: `gpt-6-luna`.
Source: https://developers.openai.com/api/docs/deprecations.md

Projects at risk:
- Billing API (`billing-api`) — breaks in 44 days
- Docs assistant (`docs-assistant`) — breaks in 44 days
```

**Tipos de evento:**

- `new_deprecation`;
- `window_entered`: uma vez por janela (60/30/14/7 dias, por padrão);
- `shutdown_date_changed`;
- `overdue`: a data de desligamento já passou;
- `watched_item_missing`: só a partir de um catálogo oficial saudável;
- `source_health_warning`.

Se o mesmo modelo é usado por dois projetos, chega **um** alerta listando os dois. Projeto que não
usa o item nunca aparece.

**Severidade:**

| Severidade | Quando |
|---|---|
| critical | vencido, 7 dias ou menos, ou item sumido |
| warning | 30 dias ou menos |
| info | janela de 60 dias, ou deprecated ainda sem data |

**Códigos de saída da CLI:**

| Código | Significado |
|---|---|
| `0` | nada de novo |
| `10` | há alertas |
| `20` | alguma fonte oficial está doente (falha o job) |

## Provedores e fontes oficiais

| Provedor | Fontes oficiais | Observações |
|---|---|---|
| OpenAI | `deprecations.md`, spec OpenAPI (`deprecated: true`), `changelog.md`, `/v1/models` opcional | O `/v1/models` traz `shutdown_date`, só para modelos |
| Anthropic | `model-deprecations.md`, `/v1/models` opcional | "Not sooner than" **não** é data de desligamento |
| Google Gemini | `deprecations.md` + `changelog.md` do AI Studio, lista de modelos opcional | As datas são as *mais cedo possíveis*. Rerrote automático vira `rerouted` (o slug continua resolvendo, mas o modelo, o preço ou o comportamento mudam) |
| xAI | `release-notes.md`, `llms.txt` → guias de migração, `/v1/models` opcional | **A xAI não tem página dedicada de deprecations** (deu 404 em 01/12/2026). Por isso o parse é conservador, e qualquer quebra de layout gera aviso de saúde |

As URLs exatas e as limitações estão em [docs/SOURCES.md](docs/SOURCES.md).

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

## Rodar localmente ou num servidor (EC2, VPS)

O caminho padrão da comunidade é o GitHub Actions, que não precisa de servidor. Para rodar na sua
máquina ou num servidor:

```bash
python -m venv .venv
source .venv/bin/activate   # no Windows: .venv\Scripts\activate
pip install -e .
cp projects.example.yaml projects.yaml
deprecation-watch validate --config projects.yaml
deprecation-watch check --config projects.yaml --dry-run
```

**Outros comandos:**

```bash
deprecation-watch providers                      # adapters e as fontes que cada um usa
deprecation-watch check --as-of 2026-12-01 --format json --dry-run
```

O `--dry-run` só imprime o relatório. Ele não abre Issue, não chama webhook e não grava estado.

**cron** (todo dia às 11:00):

```cron
0 11 * * * cd /opt/deprecation-watch && .venv/bin/deprecation-watch check --config projects.yaml >> watch.log 2>&1
```

**systemd timer:**

```ini
# /etc/systemd/system/deprecation-watch.service
[Service]
Type=oneshot
WorkingDirectory=/opt/deprecation-watch
EnvironmentFile=-/opt/deprecation-watch/.env
ExecStart=/opt/deprecation-watch/.venv/bin/deprecation-watch check --config projects.yaml
SuccessExitStatus=10

# /etc/systemd/system/deprecation-watch.timer
[Timer]
OnCalendar=*-*-* 11:00:00
Persistent=true
[Install]
WantedBy=timers.target
```

## Contribuir com um provedor novo

Um provedor novo é um arquivo, uma linha no registro, uma fixture offline e um teste. O core não
muda. Veja o [CONTRIBUTING.md](CONTRIBUTING.md). Nunca adicione uma fonte que você não verificou.

## Licença

[MIT](LICENSE)
