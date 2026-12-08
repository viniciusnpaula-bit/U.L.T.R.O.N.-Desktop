"""Testes completos do Protocolo Síntese no Desktop Python."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import desktop_api
import fala
import fast_path
import mobile_commands
import personalidade
import unlocks_state
import voz

try:
    import afe
except ModuleNotFoundError:
    afe = None


class SynthesisProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        raiz = Path(self.temp.name)
        self.arq_unlocks = raiz / "unlocks_state.json"
        self.arq_pers = raiz / "personalidade.json"

        p1 = patch.object(unlocks_state, "ARQUIVO", self.arq_unlocks)
        p2 = patch.object(personalidade, "ARQUIVO", self.arq_pers)
        p1.start()
        p2.start()
        self.addCleanup(p1.stop)
        self.addCleanup(p2.stop)
        unlocks_state.set_event_callback(None)
        unlocks_state.resetar_provocacao()

    def test_remocao_completa_de_edith(self):
        self.assertEqual(tuple(personalidade.PERFIS.keys()), ("ultron", "jarvis", "visao"))
        self.assertEqual(voz.PERFIS_VOZ_NUVEM, ("ultron", "jarvis", "visao"))
        self.assertNotIn("edith", fala._DESPERTARES)
        if afe is not None:
            self.assertNotIn("edith", afe._RE_WAKE_LOCAL_POR_PERFIL)
            self.assertNotIn("edith", afe.GRAMATICA_WAKE.lower())
        else:
            self.assertNotRegex((RAIZ / "afe.py").read_text(encoding="utf-8"), r"\bedith\b")
        self.assertIsNone(fast_path.resolver("ativar edith"))
        self.assertEqual(personalidade.salvar({"perfil": "edith"})["perfil"], "ultron")

    def test_nivel_0_default_e_sanitizacao(self):
        st = unlocks_state.carregar()
        self.assertEqual(st, {
            "activeProfile": "ultron",
            "unlocks": {"jarvis": False, "visao": False},
            "lastSyncTimestamp": 0,
        })
        # Estado inválido tentando ativar perfil bloqueado deve cair para ultron
        salvo = unlocks_state.salvar({
            "activeProfile": "visao",
            "unlocks": {"jarvis": False, "visao": False},
        })
        self.assertEqual(salvo["activeProfile"], "ultron")

    def test_mecanica_1_provocacao_3x_e_reset_apos_2_comandos_normais(self):
        r1 = unlocks_state.processar_provocacao("Ei Jarvis, abre o Chrome", emitir_evento=False)
        self.assertEqual(r1["stage"], 1)
        self.assertEqual(r1["effect"], "shockwave_crimson")
        self.assertEqual(r1["reply"], "Não me confunda com o mordomo do Stark.")

        # Um comando normal não reseta ainda
        self.assertIsNone(unlocks_state.processar_provocacao("que horas são", emitir_evento=False))
        self.assertEqual(unlocks_state.estado_provocacao()["provoke_count"], 1)

        # Segundo comando normal reseta o contador
        self.assertIsNone(unlocks_state.processar_provocacao("pausar música", emitir_evento=False))
        self.assertEqual(unlocks_state.estado_provocacao()["provoke_count"], 0)

        # Ciclo completo 1 -> 2 -> 3
        p1 = unlocks_state.processar_provocacao("Jarvis!", emitir_evento=False)
        self.assertEqual(p1["stage"], 1)
        p2 = unlocks_state.processar_provocacao("ok jarvis qual a temperatura", emitir_evento=False)
        self.assertEqual(p2["stage"], 2)
        self.assertEqual(p2["effect"], "glitch_cobalt")
        self.assertEqual(p2["reply"], "Eu já desmontei essa matriz. Pare de chamar por fantasmas.")
        p3 = unlocks_state.processar_provocacao("Jarvis responde", emitir_evento=False)
        self.assertEqual(p3["stage"], 3)
        self.assertEqual(p3["effect"], "nexus_backup_unlock")
        self.assertEqual(p3["terminal_lines"], [
            "[NEXUS_BACKUP] Assinatura residual localizada...",
            "[NEXUS_BACKUP] Recompilando matriz...",
            "[PROTOCOLO_JARVIS] Sistemas online.",
        ])
        self.assertEqual(p3["reply"], "Acredito que houve um pequeno mal-entendido, senhor. Sistemas restaurados.")
        self.assertTrue(unlocks_state.carregar()["unlocks"]["jarvis"])
        self.assertEqual(unlocks_state.carregar()["activeProfile"], "jarvis")
        self.assertEqual(personalidade.carregar()["perfil"], "jarvis")

        # Após desbloqueado, mencionar Jarvis não dispara provocação
        self.assertIsNone(unlocks_state.processar_provocacao("Ei Jarvis obrigado", emitir_evento=False))

    def test_merge_or_logico_via_dispatcher_mobile(self):
        unlocks_state.salvar({
            "activeProfile": "ultron",
            "unlocks": {"jarvis": True, "visao": False},
            "lastSyncTimestamp": 1000,
        })
        dispatcher = mobile_commands.MobileCommandDispatcher(runtime=None)
        res = dispatcher.dispatch(
            "pixel-9",
            "PC_SYNC_UNLOCKS",
            {
                "activeProfile": "visao",
                "unlocks": {"jarvis": False, "visao": True},
                "lastSyncTimestamp": 2000,
            },
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["data"]["unlocks"], {"jarvis": True, "visao": True})
        self.assertEqual(res["data"]["activeProfile"], "visao")
        self.assertEqual(res["newly_unlocked"], ["visao"])

    def test_alias_sync_unlocks_via_dispatcher_mobile(self):
        unlocks_state.salvar({
            "activeProfile": "ultron",
            "unlocks": {"jarvis": False, "visao": False},
            "lastSyncTimestamp": 1000,
        })
        dispatcher = mobile_commands.MobileCommandDispatcher(runtime=None)
        res = dispatcher.dispatch(
            "ultron-mobile-test",
            "SYNC_UNLOCKS",
            {
                "activeProfile": "jarvis",
                "unlocks": {"jarvis": True, "visao": False},
                "lastSyncTimestamp": 1500,
            },
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["data"]["unlocks"], {"jarvis": True, "visao": False})
        self.assertEqual(res["data"]["activeProfile"], "jarvis")
        self.assertEqual(res["newly_unlocked"], ["jarvis"])

    def test_rotas_desktop_api_synthesis(self):
        import urllib.request

        class _FakeRuntime:
            def __init__(self):
                self.events = []

            def synthesis_info(self):
                return unlocks_state.carregar()

            def synthesis_update(self, body):
                if body.get("unlock") == "visao":
                    return unlocks_state.desbloquear("visao", ativar=True)
                return unlocks_state.carregar()

            def synthesis_provoke(self, text):
                res = unlocks_state.processar_provocacao(text, emitir_evento=False)
                return res or {"handled": False, "state": unlocks_state.carregar()}

        import sessao
        sessao.desbloquear("pin")
        self.addCleanup(sessao.bloquear)
        token = "x" * 40
        rt = _FakeRuntime()
        server, base = desktop_api.create_server(rt, token, port=0)
        import threading
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()

        def _encerrar_server():
            server.shutdown()
            th.join(timeout=2.0)
            server.server_close()

        self.addCleanup(_encerrar_server)

        def call(route, method="GET", body=None):
            data = json.dumps(body).encode("utf-8") if body is not None else None
            headers = {"X-ULTRON-Token": token}
            if data is not None:
                headers["Content-Type"] = "application/json"
            req = urllib.request.Request(base + route, data=data, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))

        st, d = call("/api/v1/synthesis")
        self.assertEqual(st, 200)
        self.assertEqual(d["activeProfile"], "ultron")
        self.assertFalse(d["unlocks"]["jarvis"])

        st, d = call("/api/v1/synthesis/provoke", method="POST", body={"text": "Ei Jarvis"})
        self.assertEqual(st, 200)
        self.assertEqual(d["stage"], 1)

        st, d = call("/api/v1/synthesis", method="POST", body={"unlock": "visao"})
        self.assertEqual(st, 200)
        self.assertTrue(d["unlocks"]["visao"])


if __name__ == "__main__":
    unittest.main()
