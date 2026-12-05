import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from icsutil import esc, uid_agenda, uid_tarefa, vevent_ics, vtodo_ics  # noqa: E402
from sync_academico import ano_de, candidatos, norm, parse_periodo  # noqa: E402


class TestNorm(unittest.TestCase):
    def test_remove_acento_e_espaco(self):
        self.assertEqual(norm("Aplicação   das Provas"), "aplicacao das provas")


class TestAno(unittest.TestCase):
    def test_virada_em_setembro(self):
        self.assertEqual(ano_de(10, 2026, 9), 2026)
        self.assertEqual(ano_de(3, 2026, 9), 2027)


class TestPeriodo(unittest.TestCase):
    def test_intervalo_com_dia_solto(self):
        ini, fim = parse_periodo("06 a 09 de abril de 2026", 2026, 9)
        self.assertEqual(ini, date(2026, 4, 6))
        self.assertEqual(fim, date(2026, 4, 9))

    def test_dia_unico(self):
        ini, fim = parse_periodo("12 de marco de 2027", 2026, 9)
        self.assertEqual(ini, date(2027, 3, 12))
        self.assertEqual(fim, date(2027, 3, 12))

    def test_sem_data_devolve_none(self):
        self.assertIsNone(parse_periodo("sem data nenhuma", 2026, 9))


class TestCandidatos(unittest.TestCase):
    CSV = (
        "Data,Descricao,\n"
        "06 a 09 de abril de 2026,Data limite para entrega do PEX,\n"
        "10 de maio de 2026,Aplicacao das provas,\n"
        "11 de maio de 2026,Reuniao de colegiado,\n"
    )

    def test_extrai_apenas_regras_conhecidas(self):
        itens = list(candidatos(self.CSV, 2026, 9))
        titulos = [t for _, _, t in itens]
        self.assertIn("Entrega do PEX", titulos)
        self.assertIn("Provas regulares", titulos)
        self.assertNotIn("Reuniao de colegiado", titulos)

    def test_deduplica(self):
        csv_text = self.CSV + "06 a 09 de abril de 2026,Data limite para entrega do PEX,\n"
        itens = list(candidatos(csv_text, 2026, 9))
        self.assertEqual(len(itens), 2)


class TestIcs(unittest.TestCase):
    def test_uid_estavel(self):
        a = uid_agenda(date(2026, 4, 6), date(2026, 4, 9), "Entrega do PEX")
        b = uid_agenda(date(2026, 4, 6), date(2026, 4, 9), "Entrega do PEX")
        c = uid_agenda(date(2026, 4, 6), date(2026, 4, 9), "Outro")
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertTrue(a.endswith("@academico.local"))

    def test_vevent_termina_no_dia_seguinte(self):
        uid = uid_agenda(date(2026, 4, 6), date(2026, 4, 9), "Entrega do PEX")
        texto = vevent_ics(uid, date(2026, 4, 6), date(2026, 4, 9), "Entrega do PEX").decode()
        self.assertIn("DTSTART;VALUE=DATE:20260406", texto)
        self.assertIn("DTEND;VALUE=DATE:20260410", texto)
        self.assertIn("SUMMARY:Entrega do PEX", texto)

    def test_escapa_virgula(self):
        self.assertEqual(esc("a, b; c"), "a\\, b\\; c")

    def test_vtodo_lista_atividades(self):
        uid = uid_tarefa("Calculo")
        texto = vtodo_ics(
            uid, "Calculo", [{"nome": "Lista 1", "href": "/turma/1"}], "https://exemplo"
        ).decode()
        self.assertIn("SUMMARY:Atividade pendente - Calculo", texto)
        self.assertIn("Lista 1: https://exemplo/turma/1", texto)


if __name__ == "__main__":
    unittest.main()
