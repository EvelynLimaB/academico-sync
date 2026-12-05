#!/usr/bin/env python3
"""Coleta as atividades que valem nota na plataforma do curso.

Sem IA. Perfil de navegador persistente: loga uma vez e reaproveita a sessao.
A plataforma bloqueia headless, entao roda sob xvfb-run.

Estado por disciplina vem da classe do selo:
  ...--completed      -> concluida
  ...--deadline-close -> encerrada
Qualquer outro selo (ou ausencia) -> pendente.

Configuracao: ~/.config/academico/academico.conf (ver config.py).
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

import config as cfgmod
from icsutil import uid_tarefa, vtodo_ics

EXTRAI = """() => {
    const g = document.querySelector('#grade-worthy-activities');
    if (!g) return null;
    const tags = [...g.querySelectorAll('[class*="activity-reminder-tag"]')];
    const out = [];
    const vistos = new Set();
    for (const tag of tags) {
        let c = tag.parentElement;
        for (let i = 0; i < 5 && c; i++) {
            if (/Atividades da Parcial/.test(c.innerText || '')) break;
            c = c.parentElement;
        }
        if (!c) continue;

        const cls = String(tag.className);
        let estado;
        if (cls.includes('--completed')) estado = 'concluida';
        else if (cls.includes('deadline-close')) estado = 'encerrada';
        else estado = 'pendente';

        let txt = (c.innerText || '').replace(/\\s+/g, ' ').trim();
        const tt = (tag.innerText || '').trim();
        if (tt) txt = txt.replace(tt, '').trim();
        const nome = txt.split('Atividades da Parcial')[0].trim();
        if (!nome) continue;

        const chave = nome + '|' + estado;
        if (vistos.has(chave)) continue;
        vistos.add(chave);

        out.push({
            disciplina: nome,
            estado: estado,
            atividades: [...c.querySelectorAll('a[href*="/turma/"]')]
                .map(a => ({ nome: (a.innerText || '').trim(), href: a.getAttribute('href') }))
        });
    }
    return out;
}"""


def carrega_conf(caminho):
    conf = cfgmod.carregar(caminho)
    return {
        "curso": cfgmod.texto(conf, "plataforma", "curso"),
        "login_host": cfgmod.texto(conf, "plataforma", "login_host"),
        "env": cfgmod.caminho(conf, "plataforma", "env", "~/.config/academico/env"),
        "perfil": cfgmod.caminho(conf, "plataforma", "perfil", "~/.local/state/academico/browser"),
        "estado": cfgmod.caminho(conf, "plataforma", "estado", "~/.local/state/academico"),
        "site": cfgmod.texto(conf, "plataforma", "site"),
        "base": cfgmod.texto(conf, "caldav", "base"),
        "tarefas": cfgmod.texto(conf, "caldav", "tarefas", "academico/tarefas"),
        "credenciais": cfgmod.caminho(conf, "caldav", "credenciais", "~/.config/academico/cred"),
        "dominio": cfgmod.texto(conf, "caldav", "uid_dominio", "academico.local"),
    }


def load_env(caminho: Path) -> dict:
    dados = {}
    if caminho.exists():
        for linha in caminho.read_text(encoding="utf-8").splitlines():
            if "=" in linha and not linha.strip().startswith("#"):
                chave, valor = linha.split("=", 1)
                dados[chave.strip()] = valor.strip()
    return dados


def esperar_conteudo(pg) -> None:
    pg.wait_for_selector("#grade-worthy-activities", timeout=45000)
    try:
        pg.locator("#grade-worthy-activities").scroll_into_view_if_needed(timeout=10000)
    except Exception:
        pass
    # O selo nasce com classe provisoria (deadline-close) e vira completed depois.
    # Espera a assinatura de classes estabilizar entre duas leituras.
    anterior = None
    for _ in range(60):
        r = pg.evaluate(
            """() => {
            const g = document.querySelector('#grade-worthy-activities');
            if (!g) return { links: 0, sig: '' };
            const tags = [...g.querySelectorAll('[class*="activity-reminder-tag"]')];
            return {
                links: g.querySelectorAll('a[href*="/turma/"]').length,
                sig: tags.map(t => String(t.className).split('--').pop()).join(',')
            };
        }"""
        )
        if r["links"] > 0 and r["sig"] and r["sig"] == anterior:
            pg.wait_for_timeout(800)
            return
        anterior = r["sig"]
        pg.wait_for_timeout(1200)
    raise RuntimeError("conteudo nao estabilizou")


def credenciais(caminho: Path) -> tuple[str, str]:
    with open(caminho, "r", encoding="utf-8") as f:
        for linha in f:
            linha = linha.rstrip("\n")
            if not linha.strip():
                continue
            partes = linha.split("\t")
            if len(partes) < 2:
                partes = linha.split(":", 1)
            if len(partes) < 2:
                continue
            usuario, senha = partes[0].strip(), partes[1].strip()
            if usuario.lower() in ("usuario", "usuário", "user"):
                continue
            if usuario and senha:
                return usuario, senha
    raise RuntimeError("credenciais nao encontradas em " + str(caminho))


def caldav(conf, method: str, url: str, body=None) -> int:
    usuario, senha = credenciais(conf["credenciais"])
    token = base64.b64encode(f"{usuario}:{senha}".encode()).decode()
    headers = {"Authorization": "Basic " + token}
    if body is not None:
        headers["Content-Type"] = "text/calendar; charset=utf-8"
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def sync_tarefas(conf, pendentes: list[dict]) -> None:
    estado_path: Path = conf["estado"] / "tarefas.json"
    estado = {}
    if estado_path.exists():
        try:
            estado = json.loads(estado_path.read_text(encoding="utf-8"))
        except Exception:
            estado = {}

    atuais = {}
    for p in pendentes:
        uid = uid_tarefa(p["disciplina"], conf["dominio"])
        atuais[p["disciplina"]] = uid
        url = "%s/%s/%s.ics" % (conf["base"].rstrip("/"), conf["tarefas"].strip("/"), uid)
        corpo = vtodo_ics(uid, p["disciplina"], p.get("atividades", []), conf["site"])
        print("TAREFA PUT %s %s" % (caldav(conf, "PUT", url, corpo), p["disciplina"]))

    for disciplina, uid in estado.items():
        if disciplina not in atuais:
            url = "%s/%s/%s.ics" % (conf["base"].rstrip("/"), conf["tarefas"].strip("/"), uid)
            print("TAREFA DEL %s %s" % (caldav(conf, "DELETE", url), disciplina))

    estado_path.write_text(json.dumps(atuais, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Coleta atividades da plataforma do curso.")
    p.add_argument("--config", default=None)
    args = p.parse_args(argv)

    conf = carrega_conf(args.config)
    if not conf["curso"] or not conf["login_host"] or not conf["base"]:
        print("configuracao incompleta: curso, login_host e caldav.base sao obrigatorios", file=sys.stderr)
        return 2

    estado_dir: Path = conf["estado"]
    estado_dir.mkdir(parents=True, exist_ok=True)
    conf["perfil"].mkdir(parents=True, exist_ok=True)
    saida = estado_dir / "plataforma.json"

    env = load_env(conf["env"])

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(conf["perfil"]),
            headless=False,
            viewport={"width": 1400, "height": 1000},
            locale="pt-BR",
            timezone_id="America/Sao_Paulo",
        )
        pg = ctx.new_page()
        pg.goto(conf["curso"], timeout=45000)
        pg.wait_for_timeout(3000)

        if conf["login_host"] in pg.url:
            if not env.get("DESC_EMAIL") or not env.get("DESC_PASS"):
                print("LOGIN_NECESSARIO: sem credenciais no env", file=sys.stderr)
                ctx.close()
                return 3
            print("LOGIN: autenticando")
            e = pg.locator("#signin-email")
            e.click()
            e.press_sequentially(env["DESC_EMAIL"], delay=25)
            s = pg.locator("#signin-password")
            s.click()
            s.press_sequentially(env["DESC_PASS"], delay=25)
            pg.locator("#signin-email").click()
            pg.wait_for_timeout(300)
            pg.locator("button[type=submit]").first.click()
            pg.wait_for_timeout(9000)
            if conf["login_host"] in pg.url:
                corpo = pg.inner_text("body").replace("\n", " ")
                print("LOGIN_FALHOU: " + corpo[:160], file=sys.stderr)
                ctx.close()
                return 4
            print("LOGIN: ok")
            pg.goto(conf["curso"], timeout=45000)
            pg.wait_for_timeout(3000)

        try:
            esperar_conteudo(pg)
        except Exception as ex:  # noqa: BLE001
            print("HIDRATACAO: %s" % ex, file=sys.stderr)
            ctx.close()
            return 5

        blocos = pg.evaluate(EXTRAI)
        total_hrefs = sum(len(b["atividades"]) for b in blocos) if blocos else 0
        if not blocos or total_hrefs == 0:
            # nunca gravar um estado sem evidencia: manter o JSON anterior
            print("EXTRAIU_VAZIO: %d blocos, %d atividades" % (len(blocos or []), total_hrefs), file=sys.stderr)
            ctx.close()
            return 6

        pendentes = [b for b in blocos if b["estado"] not in ("concluida", "encerrada")]
        resumo = {
            "coletado_em": datetime.now(timezone.utc).isoformat(),
            "disciplinas": len(blocos),
            "concluidas": sum(1 for b in blocos if b["estado"] == "concluida"),
            "encerradas": sum(1 for b in blocos if b["estado"] == "encerrada"),
            "pendentes": pendentes,
            "todas": blocos,
        }
        saida.write_text(json.dumps(resumo, ensure_ascii=False, indent=2), encoding="utf-8")
        sync_tarefas(conf, pendentes)

        print(
            "COLETADO disciplinas=%d concluidas=%d encerradas=%d pendentes=%d"
            % (resumo["disciplinas"], resumo["concluidas"], resumo["encerradas"], len(pendentes))
        )
        ctx.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
