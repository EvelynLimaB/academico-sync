"""Configuracao externa do academico-sync.

Le um INI (padrao: ~/.config/academico/academico.conf). Nada de URL, IP ou
credencial no codigo.

Exemplo de academico.conf:

  [csv]
  url = https://docs.google.com/spreadsheets/.../pub?output=csv
  ano_letivo_inicio = 2026
  mes_virada = 9

  [caldav]
  base = http://127.0.0.1:5232
  agenda = eve/agenda
  tarefas = eve/tarefas
  credenciais = ~/.config/academico/cred
  uid_dominio = academico.local

  [plataforma]
  curso = https://exemplo.edu.br/curso/
  login_host = accounts.exemplo.edu.br
  env = ~/.config/academico/env
  perfil = ~/.local/state/academico/browser
  estado = ~/.local/state/academico
  site = https://aulas.exemplo.edu.br
"""
from __future__ import annotations

import configparser
import os
from pathlib import Path

PADRAO = "~/.config/academico/academico.conf"


def carregar(caminho: str | None = None) -> configparser.ConfigParser:
    conf = configparser.ConfigParser()
    alvo = Path(os.path.expanduser(caminho or PADRAO))
    conf.read(str(alvo), encoding="utf-8")
    return conf


def texto(conf: configparser.ConfigParser, secao: str, chave: str, padrao: str = "") -> str:
    return conf.get(secao, chave, fallback=padrao).strip()


def caminho(conf: configparser.ConfigParser, secao: str, chave: str, padrao: str) -> Path:
    valor = conf.get(secao, chave, fallback=padrao)
    return Path(os.path.expanduser(valor))


def inteiro(conf: configparser.ConfigParser, secao: str, chave: str, padrao: int) -> int:
    try:
        return conf.getint(secao, chave, fallback=padrao)
    except ValueError:
        return padrao
