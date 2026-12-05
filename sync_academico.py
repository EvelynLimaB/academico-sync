#!/usr/bin/env python3
"""Sincroniza o calendario academico publico (CSV) com o CalDAV.

Sem login, sem IA: le uma planilha publicada e faz upsert de eventos de prazo
(all-day) na colecao configurada.

Uso:
  sync_academico.py --dry-run
  sync_academico.py
  sync_academico.py --config ~/meu.conf --incluir-provas
"""
from __future__ import annotations

import argparse
import base64
import csv
import io
import re
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import config as cfgmod
from icsutil import uid_agenda, vevent_ics

MESES = {
    "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6,
    "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11,
    "dezembro": 12,
}

REGRAS = [
    "data limite para entrega",
    "aplicacao das provas",
    "aplicacao da prova",
    "inicio da rematricula",
    "ultimo dia letivo",
    "revisao de notas",
]

TITULOS = {
    "aplicacao das provas": "Provas regulares",
    "aplicacao da prova": "Prova",
    "inicio da rematricula": "Inicio da rematricula",
    "ultimo dia letivo": "Ultimo dia letivo",
    "revisao de notas": "Revisao de notas",
}


def norm(texto: str) -> str:
    s = (texto or "").lower()
    s = s.replace("á", "a").replace("à", "a").replace("ã", "a").replace("â", "a")
    s = s.replace("é", "e").replace("ê", "e").replace("í", "i").replace("ó", "o")
    s = s.replace("ô", "o").replace("õ", "o").replace("ú", "u").replace("ç", "c")
    return re.sub(r"\s+", " ", s).strip()


def ano_de(mes: int, ano_inicio: int, mes_virada: int) -> int:
    """Planilha cobre dois anos: meses antes da virada sao do ano seguinte."""
    return ano_inicio if mes >= mes_virada else ano_inicio + 1


def parse_periodo(texto: str, ano_inicio: int, mes_virada: int):
    t = norm(texto)
    achados = [
        (int(d), MESES[m])
        for d, m in re.findall(r"(\d{1,2})\s*(?:de\s+)?(" + "|".join(MESES) + r")", t)
    ]
    if not achados:
        return None
    # "06 a 09 de abril": o primeiro dia perde o mes
    lead = re.match(r"\s*(\d{1,2})\s+a\s+\d{1,2}", t)
    if lead and len(achados) == 1:
        achados.insert(0, (int(lead.group(1)), achados[0][1]))

    ini_dia, ini_mes = achados[0]
    fim_dia, fim_mes = achados[-1]

    # Ano explicito no texto vence a regra da virada de ano.
    anos = re.findall(r"\b(20\d{2})\b", t)
    if len(anos) >= 2:
        ano_ini, ano_fim = int(anos[0]), int(anos[1])
    elif len(anos) == 1:
        ano_ini = ano_fim = int(anos[0])
    else:
        ano_ini = ano_de(ini_mes, ano_inicio, mes_virada)
        ano_fim = ano_de(fim_mes, ano_inicio, mes_virada)

    try:
        ini = date(ano_ini, ini_mes, ini_dia)
        fim = date(ano_fim, fim_mes, fim_dia)
    except ValueError:
        return None
    if fim < ini:
        return None
    return ini, fim


def candidatos(csv_text: str, ano_inicio: int, mes_virada: int):
    reader = csv.reader(io.StringIO(csv_text))
    vistos = set()
    for row in reader:
        if len(row) < 3:
            continue
        data_txt = None
        for celula in row[:2]:
            if re.search(r"\d{1,2}.*(" + "|".join(MESES) + r")", norm(celula)):
                data_txt = celula
                break
        if not data_txt:
            continue

        resto = " ".join(row[2:])
        if len(norm(resto)) > len(norm(row[1])):
            full = norm(resto)
        else:
            full = norm(" ".join(row[1:]))

        alvo = next((r for r in REGRAS if r in full), None)
        if not alvo:
            continue

        periodo = parse_periodo(data_txt, ano_inicio, mes_virada)
        if not periodo:
            continue
        ini, fim = periodo

        if alvo == "data limite para entrega":
            titulo = "Entrega do PEX" if "pex" in full else "Entrega de atividades"
        else:
            titulo = TITULOS[alvo]

        chave = (ini.isoformat(), fim.isoformat(), titulo)
        if chave in vistos:
            continue
        vistos.add(chave)
        yield ini, fim, titulo


def fetch_csv(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "academico-sync/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def credenciais(caminho: Path) -> tuple[str, str]:
    """Le usuario<TAB>senha (ou usuario:senha) ignorando o cabecalho."""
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


def put(base: str, colecao: str, cred: Path, uid: str, corpo: bytes) -> int:
    usuario, senha = credenciais(cred)
    token = base64.b64encode(f"{usuario}:{senha}".encode()).decode()
    url = "%s/%s/%s.ics" % (base.rstrip("/"), colecao.strip("/"), uid)
    req = urllib.request.Request(
        url,
        data=corpo,
        method="PUT",
        headers={
            "Authorization": "Basic " + token,
            "Content-Type": "text/calendar; charset=utf-8",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Sincroniza o calendario academico com o CalDAV.")
    p.add_argument("--config", default=None)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--incluir-provas", action="store_true")
    p.add_argument("--janela-dias", type=int, default=120)
    args = p.parse_args(argv)

    conf = cfgmod.carregar(args.config)
    url = cfgmod.texto(conf, "csv", "url")
    ano_inicio = cfgmod.inteiro(conf, "csv", "ano_letivo_inicio", date.today().year)
    mes_virada = cfgmod.inteiro(conf, "csv", "mes_virada", 9)

    base = cfgmod.texto(conf, "caldav", "base")
    agenda = cfgmod.texto(conf, "caldav", "agenda", "academico/agenda")
    dominio = cfgmod.texto(conf, "caldav", "uid_dominio", "academico.local")
    cred = cfgmod.caminho(conf, "caldav", "credenciais", "~/.config/academico/cred")

    if not url or not base:
        print("configuracao incompleta: [csv] url e [caldav] base sao obrigatorios", file=sys.stderr)
        return 2

    hoje = date.today()
    limite = hoje + timedelta(days=args.janela_dias)
    itens = [
        x
        for x in candidatos(fetch_csv(url), ano_inicio, mes_virada)
        if hoje <= x[1] <= limite
        and (args.incluir_provas or not x[2].startswith(("Prova", "Provas")))
    ]

    if not itens:
        print("nada futuro encontrado")
        return 0

    print(f"{'INICIO':<12} {'FIM':<12} TITULO")
    for ini, fim, titulo in itens:
        print(f"{ini.isoformat():<12} {fim.isoformat():<12} {titulo}")

    if args.dry_run:
        print(f"\n[dry-run] {len(itens)} evento(s) seriam gravados em {base}/{agenda}")
        return 0

    ok = 0
    for ini, fim, titulo in itens:
        uid = uid_agenda(ini, fim, titulo, dominio)
        try:
            status = put(base, agenda, cred, uid, vevent_ics(uid, ini, fim, titulo))
            ok += 1
            print(f"[{status}] {titulo} ({ini})")
        except Exception as e:  # noqa: BLE001
            print(f"[ERRO] {titulo} ({ini}): {e}", file=sys.stderr)

    print(f"gravados {ok}/{len(itens)}")
    return 0 if ok == len(itens) else 1


if __name__ == "__main__":
    sys.exit(main())
