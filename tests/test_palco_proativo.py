import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cerebro
import ferramentas
import memoria
import palco
import seguranca


class _FakeResp:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


class PalcoProativoTests(unittest.TestCase):
    def setUp(self):
        palco.fechar()
        palco.eventos()

    def tearDown(self):
        palco.fechar()
        palco.eventos()

    def test_palco_mostrar_clima_e_painel_sanitizam_e_emitem_evento(self):
        res_clima = palco.mostrar("clima", {
            "cidade": "São Paulo\x00",
            "dia_foco": 1,
            "atual": {"temp": 22.4, "sensacao": 23.1, "umidade": 68, "vento": 12.3, "condicao": "nublado", "codigo_wmo": 3},
            "horas": [
                {"hora": "09h", "dia_idx": 0, "temp": 20.1, "chuva_prob": 10},
                {"hora": "15h", "dia_idx": 1, "temp": 26.8, "chuva_prob": 45},
            ],
            "dias": [
                {"rotulo": "Hoje", "min": 16, "max": 24, "chuva_prob": 20, "codigo_wmo": 2},
                {"rotulo": "Amanhã", "min": 17, "max": 27, "chuva_prob": 45, "codigo_wmo": 61},
            ],
        })
        self.assertTrue(res_clima["ok"])
        self.assertEqual(palco.estado()["tipo"], "clima")
        self.assertEqual(palco.estado()["cidade"], "São Paulo")
        self.assertEqual(palco.estado()["dia_foco"], 1)

        res_painel = palco.mostrar("painel", json.dumps({
            "titulo": "Ranking comparativo",
            "badge": "rank",
            "metricas": [{"rotulo": "Melhor", "valor": "98%", "destaque": True}],
            "grafico": {
                "tipo": "barra",
                "titulo": "Pontuação",
                "unidade": "pts",
                "series": [{"rotulo": "A", "valor": 98}, {"rotulo": "B", "valor": 84}],
            },
            "itens": [{"titulo": "Item 1", "detalhe": "Detalhe", "tempo": "10:00"}],
        }))
        self.assertTrue(res_painel["ok"])
        self.assertEqual(palco.estado()["tipo"], "painel")
        self.assertEqual(palco.estado()["badge"], "RANK")
        self.assertEqual(len(palco.estado()["grafico"]["series"]), 2)
        evs = palco.eventos()
        self.assertGreaterEqual(len(evs), 2)
        self.assertEqual(evs[-1]["palco"]["tipo"], "painel")

    def test_clima_projeta_no_palco_com_amanha_e_degrada_sem_hourly(self):
        geo = {"results": [{"name": "São Paulo", "admin1": "São Paulo", "country": "Brasil", "latitude": -23.55, "longitude": -46.63}]}
        forecast = {
            "current": {
                "temperature_2m": 21.5, "apparent_temperature": 21.0,
                "relative_humidity_2m": 64, "weather_code": 2, "wind_speed_10m": 11.2, "is_day": 1,
            },
            "hourly": {
                "time": [f"2026-12-07T{h:02d}:00" for h in range(24)] + [f"2026-12-08T{h:02d}:00" for h in range(24)],
                "temperature_2m": [17.0 + (h % 12) for h in range(48)],
                "precipitation_probability": [10 if h < 24 else 65 for h in range(48)],
                "weather_code": [2] * 24 + [61] * 24,
            },
            "daily": {
                "time": ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"],
                "temperature_2m_min": [16.0, 17.0, 15.5, 16.2, 18.0],
                "temperature_2m_max": [25.0, 27.5, 24.0, 26.0, 28.0],
                "precipitation_probability_max": [20, 70, 35, 15, 10],
                "weather_code": [2, 61, 3, 1, 0],
            },
        }
        with patch("ferramentas.requests.get", side_effect=[_FakeResp(geo), _FakeResp(forecast)]):
            out = ferramentas.executar("clima", {"cidade": "São Paulo", "foco_dia": "amanha"}, None, "teste")

        self.assertIn("São Paulo: agora 21.5°C", out)
        self.assertIn("amanhã: mín 17.0°C, máx 27.5°C", out)
        st = palco.estado()
        self.assertIsNotNone(st)
        self.assertEqual(st["tipo"], "clima")
        self.assertEqual(st["dia_foco"], 1)
        self.assertEqual(len(st["horas"]), 48)
        self.assertEqual(len(st["dias"]), 5)
        self.assertEqual(st["dias"][1]["rotulo"], "Amanhã")

        # Degradação graciosa quando hourly não vem (ex: mocks antigos)
        forecast_sem_hourly = {
            "current": forecast["current"],
            "daily": {
                "temperature_2m_min": [16.0, 17.0, 18.0],
                "temperature_2m_max": [24.0, 25.0, 26.0],
                "precipitation_probability_max": [10, 20, 30],
            },
        }
        with patch("ferramentas.requests.get", side_effect=[_FakeResp(geo), _FakeResp(forecast_sem_hourly)]):
            out2 = ferramentas.executar("clima", {"cidade": "São Paulo"}, None, "teste")
        self.assertIn("São Paulo: agora 21.5°C", out2)
        self.assertEqual(palco.estado()["tipo"], "clima")
        self.assertEqual(palco.estado()["horas"], [])

    def test_info_sistema_listar_agenda_e_mostrar_painel_proativo(self):
        out_sys = ferramentas.executar("info_sistema", {}, None, "teste")
        self.assertIn("CPU", out_sys)
        st_sys = palco.estado()
        self.assertEqual(st_sys["tipo"], "painel")
        self.assertEqual(st_sys["badge"], "SISTEMA")
        self.assertEqual(st_sys["grafico"]["tipo"], "progresso")

        with patch.object(memoria, "eventos_numerados", return_value=[{"numero": 1, "hora_local": "14:00", "texto": "Reunião técnica"}]):
            out_ag = ferramentas.executar("listar_agenda", {}, None, "teste")
        self.assertIn("Reunião técnica", out_ag)
        self.assertEqual(palco.estado()["tipo"], "painel")
        self.assertEqual(palco.estado()["badge"], "AGENDA")

        cls = ferramentas._cls_palco("painel", json.dumps({"metricas": [{"rotulo": "A", "valor": "1"}]}))
        self.assertEqual(cls.risco, seguranca.BAIXO)
        self.assertTrue(cls.na_allowlist)

        res = ferramentas.executar(
            "mostrar_na_interface",
            {
                "tipo": "painel",
                "titulo": "Resumo",
                "alvo": json.dumps({"metricas": [{"rotulo": "Item", "valor": "42"}]}),
            },
            None,
            "teste",
        )
        self.assertIn("exibido no palco", res)
        self.assertEqual(palco.estado()["tipo"], "painel")

        sp_clima = cerebro._regras_condicionais_sistema(["web_info"])
        self.assertIn("já projetam gráficos e cartões visuais no palco automaticamente", sp_clima)


if __name__ == "__main__":
    unittest.main()
