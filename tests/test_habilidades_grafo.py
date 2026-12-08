import http.client
import json
import re
import secrets
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cerebro
import desktop_api
import desktop_runtime
import ferramentas
import habilidades_grafo


class HabilidadesGrafoTests(unittest.TestCase):
    def test_extrai_todas_as_124_ferramentas_e_12_dominios_reais(self):
        graph = habilidades_grafo.build_skills_graph()
        meta = graph["meta"]
        schemas = ferramentas.schemas()
        schema_names = {s["function"]["name"] for s in schemas}

        tool_nodes = {n["id"]: n for n in graph["nodes"] if n["kind"] == "tool"}
        domain_nodes = {n["domain"]: n for n in graph["nodes"] if n["kind"] == "domain"}

        self.assertEqual(set(tool_nodes.keys()), schema_names)
        self.assertEqual(meta["totalTools"], len(schema_names))
        self.assertGreaterEqual(meta["totalTools"], 124)
        self.assertEqual(set(domain_nodes.keys()), set(ferramentas.DOMINIOS_FERRAMENTAS.keys()))
        self.assertEqual(meta["totalDomains"], 12)

        diretas = set(cerebro._FERRAMENTAS_CONFIRMACAO_DIRETA)
        for name in diretas:
            self.assertTrue(tool_nodes[name]["directTurn"], f"{name} deveria marcar directTurn=True")
        self.assertEqual(meta["directTurnCount"], len(diretas))

        for fp_name in habilidades_grafo.FAST_PATH_EXEMPLOS:
            self.assertTrue(tool_nodes[fp_name]["fastPath"], f"{fp_name} deveria marcar fastPath=True")
            self.assertTrue(tool_nodes[fp_name]["fastPathExamples"])
        self.assertEqual(meta["fastPathCount"], len(habilidades_grafo.FAST_PATH_EXEMPLOS))

        # Verifica presença de descrições, parâmetros e gatilhos reais
        self.assertTrue(all(n["description"] for n in tool_nodes.values()))
        self.assertTrue(any(len(n["params"]) > 0 for n in tool_nodes.values()))
        self.assertTrue(any(len(n["triggers"]) > 0 for n in tool_nodes.values()))

    def test_conexoes_cruzadas_e_sinergias_validas(self):
        graph = habilidades_grafo.build_skills_graph()
        node_ids = {n["id"] for n in graph["nodes"]}
        synergy_pairs = {
            frozenset((e["source"], e["target"]))
            for e in graph["edges"]
            if e["kind"] in {"cross_domain", "synergy"}
        }
        for e in graph["edges"]:
            self.assertIn(e["source"], node_ids)
            self.assertIn(e["target"], node_ids)

        obrigatorios = [
            ("abrir_programa", "ajustar_volume_app"),
            ("ver_tela", "clicar_em_texto"),
            ("obsidian_buscar", "lembrar_fato"),
            ("celular_controlar", "mostrar_na_interface"),
        ]
        for a, b in obrigatorios:
            self.assertIn(frozenset((a, b)), synergy_pairs)

    def test_html_standalone_csp_seguranca_sigilo_e_gravacao(self):
        graph = habilidades_grafo.build_skills_graph()
        html = habilidades_grafo.render_standalone_html(graph)

        self.assertIn("connect-src 'none'", html)
        self.assertIn("devicePixelRatio", html)
        self.assertIn("cancelAnimationFrame", html)
        self.assertIn("createElementNS", html)
        self.assertFalse(re.search(r"\.innerHTML\s*=|\.outerHTML\s*=|\beval\s*\(", html))
        self.assertIsNone(re.search(r"\b(?:edith|emerald)\b", html, re.IGNORECASE))

        m = re.search(
            r'<script type="application/json" id="skillsGraphData">(.*?)</script>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(m)
        embedded = json.loads(m.group(1).replace("<\\/", "</"))
        self.assertEqual(embedded["meta"]["totalTools"], graph["meta"]["totalTools"])

        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir) / "grafo.html"
            habilidades_grafo.write_standalone_html(out)
            self.assertTrue(out.is_file())
            self.assertGreater(out.stat().st_size, 15000)

    def test_endpoint_get_api_v1_skills_graph(self):
        import sessao
        sessao.desbloquear("pin")
        self.addCleanup(sessao.bloquear)
        rt = object.__new__(desktop_runtime.DesktopRuntime)
        token = secrets.token_hex(24)
        server, url = desktop_api.create_server(rt, token, host="127.0.0.1", port=0)
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            host_port = url.replace("http://", "")
            conn = http.client.HTTPConnection(host_port, timeout=5)
            conn.request("GET", "/api/v1/skills/graph", headers={"Host": host_port, "X-ULTRON-Token": token})
            resp = conn.getresponse()
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertGreaterEqual(data["meta"]["totalTools"], 124)
            self.assertEqual(data["meta"]["totalDomains"], 12)
            conn.close()
        finally:
            server.shutdown()
            server.server_close()
            th.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
