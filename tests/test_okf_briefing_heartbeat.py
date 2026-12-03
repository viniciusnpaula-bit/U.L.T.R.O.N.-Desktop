"""Testes da Etapa 1 (OKF no Obsidian + Briefing) e Etapa 3 (Heartbeats somente-leitura)."""
from __future__ import annotations

import datetime
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class OkfObsidianEBotBriefingTests(unittest.TestCase):
    def test_metadados_okf_e_vencimento_por_duracao_e_data(self):
        import obsidian

        nota_dur = (
            "---\n"
            "updated_at: 2026-10-01\n"
            "verified: true\n"
            "stale_after: 30d\n"
            "sources:\n"
            "  - \"https://docs.python.org\"\n"
            "---\n\n"
            "# Python Config\n\nConteúdo de teste.\n"
        )
        okf_ok = obsidian.metadados_okf(nota_dur, hoje=datetime.date(2026, 10, 15))
        self.assertFalse(okf_ok["vencida"])
        self.assertTrue(okf_ok["verified"])
        self.assertEqual(okf_ok["vence_em"], "2026-10-31")
        self.assertEqual(okf_ok["sources"], ["https://docs.python.org"])

        okf_vencida = obsidian.metadados_okf(nota_dur, hoje=datetime.date(2026, 11, 5))
        self.assertTrue(okf_vencida["vencida"])

        nota_iso = "---\nverified: false\nstale_after: 2026-11-20\nsources: [\"manual\", \"ata\"]\n---\n\n# Nota\n"
        okf_iso = obsidian.metadados_okf(nota_iso, hoje=datetime.date(2026, 11, 21))
        self.assertTrue(okf_iso["vencida"])
        self.assertFalse(okf_iso["verified"])
        self.assertEqual(okf_iso["sources"], ["manual", "ata"])

    def test_buscar_penaliza_vencida_contexto_e_briefing_destacam_okf(self):
        import briefing
        import config
        import obsidian

        antigo_vault = config.OBSIDIAN_VAULT
        antigo_ativo = config.OBSIDIAN_ATIVO
        try:
            with tempfile.TemporaryDirectory() as tmp:
                config.OBSIDIAN_VAULT = tmp
                config.OBSIDIAN_ATIVO = True
                obsidian._cache.clear()
                obsidian._notas_cache.clear()

                obsidian.criar(
                    "Memoria/Antiga",
                    obsidian.formatar_frontmatter_okf(
                        sources=["nota antiga"],
                        verified=True,
                        stale_after="2020-01-01",
                    ) + "# Arquitetura Antiga\n\nUsar protocolo legado de arquitetura.",
                )
                obsidian.criar(
                    "Memoria/Atual",
                    obsidian.formatar_frontmatter_okf(
                        sources=["doc oficial"],
                        verified=True,
                        stale_after="2099-01-01",
                    ) + "# Arquitetura Atual\n\nUsar arquitetura atual v3.",
                )
                obsidian.criar(
                    "Preferencias",
                    obsidian.formatar_frontmatter_okf(
                        verified=False,
                        stale_after="2020-01-01",
                    ) + "# Preferencias\n\nSpotify sempre.",
                )

                achados = obsidian.buscar("arquitetura", limite=5)
                self.assertEqual(achados[0]["nota"], "Memoria/Atual.md")
                self.assertFalse(achados[0]["vencida"])
                self.assertTrue(achados[1]["vencida"])

                ctx = obsidian.contexto("arquitetura", limite=3)
                self.assertIn("nota vencida no OKF", ctx)
                self.assertIn("DESATUALIZADA", ctx)

                # Briefing inclui revisão OKF sem quebrar nada
                with mock.patch("memoria.eventos_do_dia", return_value=[]), \
                     mock.patch("memoria.lembretes_pendentes", return_value=[]):
                    texto_br = briefing.compor(
                        agora=datetime.datetime(2026, 11, 26, 8, 0),
                        executar_ferramenta=lambda *_a: "",
                    )
                self.assertIn("Notas do cofre precisando revisão (OKF):", texto_br)
                self.assertIn("Arquitetura Antiga", texto_br)
        finally:
            config.OBSIDIAN_VAULT = antigo_vault
            config.OBSIDIAN_ATIVO = antigo_ativo
            obsidian._cache.clear()
            obsidian._notas_cache.clear()

    def test_auto_okf_em_memoria_e_preferencias_sem_afetar_notas_comuns(self):
        import config
        import obsidian

        antigo_vault = config.OBSIDIAN_VAULT
        antigo_ativo = config.OBSIDIAN_ATIVO
        try:
            with tempfile.TemporaryDirectory() as tmp:
                config.OBSIDIAN_VAULT = tmp
                config.OBSIDIAN_ATIVO = True
                obsidian._cache.clear()
                obsidian._notas_cache.clear()

                self.assertTrue(obsidian.requer_okf("Memoria/Decisao"))
                self.assertTrue(obsidian.requer_okf("Preferencias"))
                self.assertFalse(obsidian.requer_okf("Projetos/Geral"))

                p_mem = obsidian.criar("Memoria/Decisao", "# Decisão\n\nUsar SQLite local.")
                meta_mem = obsidian.metadados_okf(p_mem.read_text(encoding="utf-8"))
                self.assertEqual(meta_mem["stale_after"], "90d")
                self.assertEqual(meta_mem["sources"], ["ultron"])
                self.assertIs(meta_mem["verified"], False)
                self.assertEqual(meta_mem["estado"], "ativo")

                p_pref = obsidian.criar("Preferencias", "- Tema escuro ativo.")
                self.assertIn("stale_after: 90d", p_pref.read_text(encoding="utf-8"))

                p_comum = obsidian.criar("Projetos/Geral", "# Projeto\n\nSem frontmatter.")
                self.assertFalse(p_comum.read_text(encoding="utf-8").startswith("---"))

                # Ciclo de vida espelhado em skills.py: ativo / obsoleto / arquivado
                self.assertEqual(
                    obsidian.estado_okf({"vencida": True, "vence_em": "2026-11-20"}, hoje=datetime.date(2026, 11, 26)),
                    "obsoleto",
                )
                self.assertEqual(
                    obsidian.estado_okf({"vencida": True, "vence_em": "2026-08-01"}, hoje=datetime.date(2026, 11, 26)),
                    "arquivado",
                )
        finally:
            config.OBSIDIAN_VAULT = antigo_vault
            config.OBSIDIAN_ATIVO = antigo_ativo
            obsidian._cache.clear()
            obsidian._notas_cache.clear()


class HeartbeatSomenteLeituraTests(unittest.TestCase):
    def test_heartbeat_filtra_ruido_e_so_emite_anomalias_com_cooldown(self):
        import agendador
        import config

        # Sem anomalias -> zero alertas (silêncio)
        sem_anomalias = agendador.executar_heartbeat(
            agora=1000.0,
            checagens={
                "obsidian_vencidas": lambda: [],
                "telemetria_resumo": lambda: {"totais": {"rate_limits": 0}},
                "tarefas_listar": lambda: [],
                "cpu_temp": lambda: 52.0,
            },
        )
        self.assertEqual(sem_anomalias, [])

        # Com anomalias -> alertas precisos
        com_anomalias = agendador.executar_heartbeat(
            agora=2000.0,
            checagens={
                "obsidian_vencidas": lambda: [{"titulo": "Preferencias", "nota": "Preferencias.md"}],
                "telemetria_resumo": lambda: {"totais": {"rate_limits": 4}},
                "tarefas_listar": lambda: [{"id": "abc123def456", "status": "erro", "concluido_em": 1900.0}],
                "cpu_temp": lambda: 89.5,
            },
        )
        chaves = {a["chave"] for a in com_anomalias}
        self.assertIn("obsidian_okf_vencidas", chaves)
        self.assertIn("ia_rate_limit", chaves)
        self.assertIn("subagente_erro_abc123def456", chaves)
        self.assertIn("cpu_temperatura_alta", chaves)

        # No Agendador.tick(), heartbeat respeita intervalo e cooldown
        antigo_hb = config.HEARTBEAT_ATIVO
        antigo_int = config.HEARTBEAT_INTERVALO_MIN
        config.HEARTBEAT_ATIVO = True
        config.HEARTBEAT_INTERVALO_MIN = 5
        try:
            avisos = []
            ag = agendador.Agendador(notificar=avisos.append, agora=lambda: 5000.0)
            with mock.patch("agendador.executar_heartbeat", return_value=[{"chave": "x", "mensagem": "Alerta único"}]):
                with mock.patch("memoria.lembretes_vencidos_detalhado", return_value=[]), \
                     mock.patch("memoria.eventos_vencidos_detalhado", return_value=[]), \
                     mock.patch("briefing.devido", return_value=False):
                    ag.tick(agora=5000.0)  # inicializa janela
                    ag.tick(agora=5400.0)  # passou intervalo (300s) -> emite 1x
                    ag.tick(agora=5800.0)  # passou intervalo, mas dentro do cooldown de 6h -> não repete
            self.assertEqual(avisos, ["Alerta único"])
        finally:
            config.HEARTBEAT_ATIVO = antigo_hb
            config.HEARTBEAT_INTERVALO_MIN = antigo_int

    def test_heartbeat_inventario_ci_e_guardrail_somente_leitura(self):
        import agendador
        import config
        import ferramentas
        import obsidian
        import seguranca

        antigo_vault = config.OBSIDIAN_VAULT
        antigo_ativo = config.OBSIDIAN_ATIVO
        try:
            with tempfile.TemporaryDirectory() as tmp:
                config.OBSIDIAN_VAULT = tmp
                config.OBSIDIAN_ATIVO = True
                obsidian._cache.clear()
                obsidian._notas_cache.clear()

                obsidian.criar(
                    "Inventario/CertificadoTLS",
                    "---\nvalidade: 2026-11-28\n---\n\n# Certificado TLS\n",
                )
                obsidian.criar(
                    "Inventario/DominioLongo",
                    "---\nvalidade: 2027-06-01\n---\n\n# Domínio\n",
                )

                venc_inv = agendador._checar_inventario_vencimentos(datetime.date(2026, 11, 26))
                self.assertEqual(len(venc_inv), 1)
                self.assertEqual(venc_inv[0]["nota"], "Inventario/CertificadoTLS.md")

                falhas_ci = agendador._checar_ci_github(
                    "viniciusnpaula-bit/U.L.T.R.O.N.-Desktop",
                    fetch_fn=lambda _u, _h: {
                        "workflow_runs": [
                            {"id": 991, "name": "CI", "head_branch": "main", "conclusion": "failure", "html_url": "https://github.com/x/y"},
                            {"id": 990, "name": "CI", "head_branch": "main", "conclusion": "success", "html_url": "https://github.com/x/y"},
                        ]
                    },
                )
                self.assertEqual(len(falhas_ci), 1)
                self.assertEqual(falhas_ci[0]["id"], "991")

                alertas = agendador.executar_heartbeat(
                    agora=3000.0,
                    checagens={
                        "obsidian_vencidas": lambda: [],
                        "telemetria_resumo": lambda: {"totais": {"rate_limits": 0}},
                        "tarefas_listar": lambda: [],
                        "cpu_temp": lambda: 50.0,
                        "inventario_vencimentos": lambda: venc_inv,
                        "ci_falhas": lambda: falhas_ci,
                    },
                )
                chaves = {a["chave"] for a in alertas}
                self.assertEqual(chaves, {"inventario_vencimentos", "ci_falha_991"})

                # Guardrail: origem heartbeat bloqueia qualquer ação destrutiva/mutante mesmo com confirmador True
                cls_mut = seguranca.Classificacao(seguranca.MEDIO, "arquivo.mover", True)
                dec, motivo = seguranca.autorizar(cls_mut, "mover_arquivo", origem="heartbeat")
                self.assertEqual(dec, seguranca.DENY)
                self.assertEqual(motivo, "heartbeat_readonly_blocked")

                cls_ok = seguranca.Classificacao(seguranca.BAIXO, "obsidian.okf", True)
                dec_ok, _ = seguranca.autorizar(cls_ok, "obsidian_okf_status", origem="heartbeat")
                self.assertEqual(dec_ok, seguranca.ALLOW)

                negada = ferramentas.executar(
                    "obsidian_criar",
                    {"nota": "TesteHB", "conteudo": "x"},
                    lambda *_a: True,
                    origem="heartbeat",
                )
                self.assertIn("AÇÃO NEGADA", negada)
        finally:
            config.OBSIDIAN_VAULT = antigo_vault
            config.OBSIDIAN_ATIVO = antigo_ativo
            obsidian._cache.clear()
            obsidian._notas_cache.clear()


if __name__ == "__main__":
    unittest.main()
