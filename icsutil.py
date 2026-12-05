"""Montagem de iCalendar (VEVENT e VTODO). Funcoes puras, sem rede."""
from __future__ import annotations

import hashlib
from datetime import date, timedelta


def esc(valor: str) -> str:
    return (
        valor.replace("\\", "\\\\")
        .replace(",", "\\,")
        .replace(";", "\\;")
        .replace("\n", "\\n")
    )


def uid_agenda(ini: date, fim: date, titulo: str, dominio: str = "academico.local") -> str:
    chave = "|".join([ini.isoformat(), fim.isoformat(), titulo])
    return "academico-" + hashlib.sha1(chave.encode()).hexdigest()[:16] + "@" + dominio


def uid_tarefa(disciplina: str, dominio: str = "academico.local") -> str:
    return (
        "academico-tarefa-"
        + hashlib.sha1(disciplina.encode()).hexdigest()[:12]
        + "@"
        + dominio
    )


def vevent_ics(uid: str, ini: date, fim: date, titulo: str, hoje: date | None = None) -> bytes:
    hoje = hoje or date.today()
    dtend = (fim + timedelta(days=1)).strftime("%Y%m%d")
    return (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:-//academico-sync//PT//\r\n"
        "BEGIN:VEVENT\r\n"
        f"UID:{uid}\r\n"
        f"DTSTAMP:{hoje.strftime('%Y%m%d')}T000000Z\r\n"
        f"DTSTART;VALUE=DATE:{ini.strftime('%Y%m%d')}\r\n"
        f"DTEND;VALUE=DATE:{dtend}\r\n"
        f"SUMMARY:{esc(titulo)}\r\n"
        "TRANSP:TRANSPARENT\r\n"
        "BEGIN:VALARM\r\n"
        "TRIGGER:-P3D\r\n"
        "ACTION:DISPLAY\r\n"
        f"DESCRIPTION:{esc(titulo)}\r\n"
        "END:VALARM\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    ).encode("utf-8")


def vtodo_ics(
    uid: str,
    disciplina: str,
    atividades: list[dict],
    base_url: str = "",
    hoje: date | None = None,
) -> bytes:
    hoje = hoje or date.today()
    linhas = ["%d atividade(s) pendente(s)." % len(atividades)]
    for a in atividades[:10]:
        linhas.append("%s: %s%s" % (a.get("nome", ""), base_url, a.get("href", "")))
    desc = "\n".join(linhas)
    return (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//academico-sync//PT//\r\n"
        "BEGIN:VTODO\r\n"
        f"UID:{uid}\r\n"
        f"DTSTAMP:{hoje.strftime('%Y%m%d')}T000000Z\r\n"
        f"SUMMARY:{esc('Atividade pendente - ' + disciplina)}\r\n"
        f"DESCRIPTION:{esc(desc)}\r\n"
        "STATUS:NEEDS-ACTION\r\n"
        "END:VTODO\r\nEND:VCALENDAR\r\n"
    ).encode("utf-8")
