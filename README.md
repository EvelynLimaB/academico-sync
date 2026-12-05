# academico-sync

Dois scripts para levar a vida academica ao CalDAV, sem IA e sem senha no codigo.

| Script | Fonte | Destino |
|---|---|---|
| `sync_academico.py` | planilha publica da instituicao (CSV) | eventos all-day de prazo em `<usuario>/agenda` |
| `coleta_plataforma.py` | plataforma do curso (Playwright, sessao persistente) | `plataforma.json`, `tarefas.json` e VTODOs em `<usuario>/tarefas` |

## Instalacao

```bash
git clone https://github.com/EvelynLimaB/academico-sync
cd academico-sync
python3 -m venv .venv && .venv/bin/pip install playwright
.venv/bin/playwright install chromium
```

O coletor precisa de display virtual (a plataforma bloqueia headless):

```bash
sudo apt install xvfb
xvfb-run -a .venv/bin/python coleta_plataforma.py
```

## Configuracao

```bash
mkdir -p ~/.config/academico
cp academico.conf.example ~/.config/academico/academico.conf
chmod 600 ~/.config/academico/academico.conf
```

Credenciais ficam **fora** do repositorio:

```bash
printf '%s\t%s\n' 'usuario' 'senha' > ~/.config/academico/cred
chmod 600 ~/.config/academico/cred

printf 'DESC_EMAIL=%s\nDESC_PASS=%s\n' 'email' 'senha' > ~/.config/academico/env
chmod 600 ~/.config/academico/env
```

## Uso

```bash
python3 sync_academico.py --dry-run      # so mostra
python3 sync_academico.py                # grava
python3 sync_academico.py --incluir-provas
xvfb-run -a python3 coleta_plataforma.py
```

Codigos de saida do coletor: `3` sem credenciais, `4` login falhou, `5` conteudo
nao hidratou, `6` extracao vazia (estado anterior e preservado — nunca se grava
"zero atividades" por falha de leitura).

## systemd (exemplo)

```ini
# ~/.config/systemd/user/academico-sync.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 %h/academico-sync/sync_academico.py
```

```ini
# ~/.config/systemd/user/academico-sync.timer
[Timer]
OnCalendar=*-*-* 07:00
Persistent=true
[Install]
WantedBy=timers.target
```

```bash
systemctl --user enable --now academico-sync.timer
```

## Testes

```bash
python -m unittest discover -s tests -v
```

Cobrem as funcoes puras: normalizacao de texto, virada de ano, intervalo de
datas ("06 a 09 de abril"), extracao de regras do CSV, UID estavel e montagem
de VEVENT/VTODO.

## Avisos

- Automatizar login em plataforma de terceiros pode contrariar os termos de uso
  do fornecedor. Use por sua conta e risco, com a sua propria conta.
- O coletor depende do DOM da plataforma; mudanca de layout quebra a extracao —
  e o script falha alto (codigo 5 ou 6) em vez de gravar dado inventado.
- Nada de credencial neste repositorio. Se voce encontrar uma, e vazamento:
  abra uma issue.

MIT, sem vinculo com qualquer instituicao.
