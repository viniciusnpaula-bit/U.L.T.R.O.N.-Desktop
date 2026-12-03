"""Testes da Etapa 4: Git Worktree Adapter e novos comandos Mobile (PC_TEMP, PC_TASKS, PC_DELEGATE_TASK)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class WorktreeAdapterTests(unittest.TestCase):
    def test_criar_verificar_coletar_diff_e_remover_sem_tocar_branch_principal(self):
        import worktree_adapter

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "repo"
            wt_root = base / "wts"
            repo.mkdir()

            subprocess.run(["git", "-C", str(repo), "init"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "ultron@local"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "ULTRON"], check=True, capture_output=True)
            (repo / "app.py").write_text("def soma(a, b):\n    return a + b\n", encoding="utf-8")
            (repo / "test_app.py").write_text(
                "from app import soma\n\ndef test_soma():\n    assert soma(2, 3) == 5\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True)

            branch_antes = subprocess.run(
                ["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"],
                check=True, capture_output=True, text=True,
            ).stdout.strip()

            wt = worktree_adapter.criar_worktree(repo, "task01", dir_base=wt_root)
            wt_dir = Path(wt["worktree"])
            self.assertTrue(wt_dir.is_dir())
            self.assertEqual(wt["branch"], "ultron/dev-task01")

            # Altera somente dentro do worktree
            (wt_dir / "app.py").write_text("def soma(a, b):\n    return a + b\n# editado no worktree\n", encoding="utf-8")
            diff = worktree_adapter.coletar_diff(wt_dir)
            self.assertIn("editado no worktree", diff["diff"])
            self.assertIn("app.py", diff["status_short"])

            verif = worktree_adapter.executar_verificacao(wt_dir, runner="pytest")
            self.assertTrue(verif["ok"])

            # Runner fora da allowlist deve ser bloqueado
            with self.assertRaises(ValueError):
                worktree_adapter.executar_verificacao(wt_dir, runner="bash_arbitrary")

            # Working tree principal intacto
            self.assertNotIn("editado no worktree", (repo / "app.py").read_text(encoding="utf-8"))
            branch_depois = subprocess.run(
                ["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"],
                check=True, capture_output=True, text=True,
            ).stdout.strip()
            self.assertEqual(branch_antes, branch_depois)

            # Remoção limpa worktree e branch efêmera
            self.assertTrue(worktree_adapter.remover_worktree(repo, wt_dir, branch=wt["branch"]))
            self.assertFalse(wt_dir.exists())

    def test_cli_adapters_allowlist_e_modo_dev_aguardando_aprovacao(self):
        import agentes
        import worktree_adapter

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "repo"
            wt_root = base / "wts"
            repo.mkdir()
            subprocess.run(["git", "-C", str(repo), "init"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "ultron@local"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "ULTRON"], check=True, capture_output=True)
            (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
            (repo / "test_app.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True)

            wt = worktree_adapter.criar_worktree(repo, "cli01", dir_base=wt_root)
            wt_dir = Path(wt["worktree"])
            chamadas = []

            def fake_runner(cmd, cwd, timeout):
                chamadas.append((cmd, cwd, timeout))
                return {"returncode": 0, "stdout": "patch sugerido", "stderr": ""}

            for ag_id in ("claude", "codex", "gemini", "opencode", "ollama"):
                res_cli = worktree_adapter.executar_agente_cli(
                    wt_dir, ag_id, "Corrigir bug", modelo="llama3.2", runner_fn=fake_runner,
                )
                self.assertTrue(res_cli["ok"])
                self.assertEqual(res_cli["agente"], ag_id)
            self.assertEqual(Path(chamadas[0][1]), wt_dir.resolve())

            with self.assertRaises(ValueError):
                worktree_adapter.executar_agente_cli(wt_dir, "bash", "rm -rf /", runner_fn=fake_runner)

            worktree_adapter.remover_worktree(repo, wt_dir, branch=wt["branch"])

            # Pipeline dev_worktree completo retorna aguardando_aprovacao sem alterar main
            with mock.patch.object(
                worktree_adapter,
                "executar_agente_cli",
                return_value={"ok": True, "agente": "codex", "disponivel": True, "returncode": 0, "stdout": "ok", "stderr": ""},
            ):
                dev_res = agentes.executar_dev_worktree(
                    "Melhorar validador",
                    repo_path=str(repo),
                    runner="pytest",
                    agente_cli="codex",
                    manter_worktree=False,
                    requer_aprovacao=True,
                )
            self.assertTrue(dev_res["ok"])
            self.assertTrue(dev_res["aguardando_aprovacao"])
            self.assertEqual(dev_res["agente_cli"]["agente"], "codex")


class LedgerEFluxoAssincronoTests(unittest.TestCase):
    def test_ledger_agrupa_e_notifica_apenas_em_aprovacao_ou_conclusao(self):
        import desktop_api
        import desktop_runtime
        import fluxos
        import sessao
        import tarefas_longas

        notificacoes = []

        def fake_exec(perfil_id, objetivo, progresso_cb=None, cancel_event=None, params=None):
            progresso_cb("Passo intermediário", 1, 2)
            if perfil_id == "dev_worktree":
                return {
                    "ok": True,
                    "resumo": "Diff pronto",
                    "relatorio_md": "# Diff",
                    "aguardando_aprovacao": True,
                    "aprovacao_motivo": "Aprovar via PIN antes do merge.",
                    "artefato": {"branch": "ultron/dev-1", "session_token": "segredo_oculto"},
                }
            return {"ok": True, "resumo": "Tudo ok", "relatorio_md": "# Relatório"}

        with tempfile.TemporaryDirectory() as tmp:
            ger = tarefas_longas.GerenciadorTarefas(
                dir_relatorios=Path(tmp),
                executor_perfil=fake_exec,
                notificador=notificacoes.append,
                publicar_palco=lambda *_a: None,
            )
            t1 = ger.iniciar("Auditar módulo", perfil="dev_worktree")
            for _ in range(40):
                atual = ger.obter(t1["id"])
                if atual["status"] == "aguardando_aprovacao":
                    break
                time.sleep(0.02)

            # Progresso intermediário NÃO gera notificação (apenas a entrega para aprovação)
            self.assertEqual(len(notificacoes), 1)
            self.assertIn("aguarda aprovação", notificacoes[0])

            led = ger.ledger()
            self.assertEqual(led["contadores"]["aguardando_aprovacao"], 1)
            self.assertIsNone(t1.get("artefato"))
            art_atual = ger.obter(t1["id"])["artefato"]
            self.assertNotIn("session_token", art_atual)

            resolvido = ger.resolver_aprovacao(t1["id"], True, metodo="pin")
            self.assertEqual(resolvido["status"], "concluida")
            self.assertEqual(ger.ledger()["contadores"]["concluido"], 1)

        # Endpoint /api/v1/tarefas/aprovar exige sessão desbloqueada
        rt = desktop_runtime.DesktopRuntime(start_voice=False)
        token = "t" * 40
        srv, base_url = desktop_api.create_server(rt, token, port=0)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            sessao.bloquear()
            req = Request(
                f"{base_url}/api/v1/tarefas/aprovar",
                data=json.dumps({"id": "a" * 12, "aprovada": True}).encode("utf-8"),
                headers={"X-ULTRON-Token": token, "Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx_http:
                urlopen(req, timeout=5)
            self.assertEqual(ctx_http.exception.code, 403)
        finally:
            srv.shutdown()
            srv.server_close()

        # Despacho assíncrono em fluxos.py
        with mock.patch.object(tarefas_longas, "iniciar", return_value={"id": "deadbeef1234"}) as m_start:
            res_f = fluxos.despachar_assincrono("lote_pdfs", "Organizar Downloads", params={"pasta": "~/Downloads"})
            self.assertEqual(res_f["id"], "deadbeef1234")
            m_start.assert_called_once()
        with self.assertRaises(ValueError):
            fluxos.despachar_assincrono("inexistente")


class MiniAppSandboxTests(unittest.TestCase):
    def test_sandbox_exige_token_e_pc_exec_tool_valida_allowlist(self):
        import mini_app_sandbox
        import mobile_commands

        res = mini_app_sandbox.criar_mini_app(
            {"title": "Resistor Calc", "spec": "Cálculo LED", "ttl_seconds": 120},
            lan_ip="127.0.0.1",
        )
        sid = res["data"]["sandbox_id"]
        try:
            url_ok = res["data"]["url"]
            url_sem_token = url_ok.split("?", 1)[0] + "/"

            with urlopen(url_ok, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("Resistor Calc", resp.read().decode("utf-8"))

            with self.assertRaises(HTTPError) as ctx_403:
                urlopen(url_sem_token, timeout=5)
            self.assertEqual(ctx_403.exception.code, 403)

            disp = mobile_commands.MobileCommandDispatcher()
            with self.assertRaises(mobile_commands.CommandError) as ctx_tool:
                disp.dispatch("phone-1", "PC_EXEC_TOOL", {"tool": "executar_comando", "params": {}})
            self.assertEqual(ctx_tool.exception.status_code, 403)

            ok_mob = disp.dispatch(
                "phone-1",
                "PC_EXEC_TOOL",
                {"tool": "create_mini_app", "params": {"title": "Mobile Mini", "ttl_seconds": 90}},
            )
            self.assertTrue(ok_mob["ok"])
            self.assertEqual(ok_mob["tool"], "create_mini_app")
            self.assertIn("session_token", ok_mob["data"])
            mini_app_sandbox.encerrar_sandbox(ok_mob["data"]["sandbox_id"])
        finally:
            mini_app_sandbox.encerrar_sandbox(sid)


class MobileBridgeTarefasETempTests(unittest.TestCase):
    def setUp(self):
        import seguranca
        seguranca.parada.clear()

    def test_pc_temp_e_delegacao_e_cancelamento_de_tarefas_via_mobile(self):
        import mobile_commands
        import tarefas_longas

        disp = mobile_commands.MobileCommandDispatcher()
        with mock.patch("processos_ops._obter_temperatura_cpu", return_value=57.5):
            r_temp = disp.dispatch("phone-1", "PC_TEMP", {})
        self.assertTrue(r_temp["ok"])
        self.assertEqual(r_temp["cpu_celsius"], 57.5)
        self.assertTrue(r_temp["disponivel"])

        # Delegação de perfil inválido é bloqueada
        with self.assertRaises(mobile_commands.CommandError) as ctx:
            disp.dispatch("phone-1", "PC_DELEGATE_TASK", {"objetivo": "hack", "perfil": "dev_worktree"})
        self.assertEqual(ctx.exception.status_code, 400)

        fake_task = {
            "id": "abcdef123456",
            "perfil": "pesquisador",
            "perfil_nome": "Pesquisa Profunda",
            "objetivo": "Resumo de notícias",
            "status": "executando",
            "etapa": "Planejando",
        }
        with mock.patch.object(tarefas_longas, "iniciar", return_value=fake_task) as m_init, \
             mock.patch.object(tarefas_longas, "listar", return_value=[fake_task]), \
             mock.patch.object(tarefas_longas, "ativas_count", return_value=1), \
             mock.patch.object(tarefas_longas, "cancelar", return_value={**fake_task, "status": "cancelada"}):
            r_del = disp.dispatch("phone-1", "PC_DELEGATE_TASK", {"objetivo": "Resumo de notícias"})
            self.assertTrue(r_del["ok"])
            self.assertEqual(r_del["task"]["id"], "abcdef123456")
            m_init.assert_called_once()

            r_list = disp.dispatch("phone-1", "PC_TASKS", {})
            self.assertEqual(r_list["ativas"], 1)
            self.assertIn("ledger", r_list)
            self.assertEqual(len(r_list["tarefas"]), 1)

            r_cancel = disp.dispatch("phone-1", "PC_TASK_CANCEL", {"id": "abcdef123456"})
            self.assertTrue(r_cancel["ok"])
            self.assertEqual(r_cancel["cancelada"]["status"], "cancelada")

    def test_atalho_modo_dev_roteia_via_ferramentas_executar(self):
        import cerebro

        self.assertEqual(cerebro._acao_rapida("/modo dev corrigir bug X"), "modo_dev:corrigir bug X")
        self.assertEqual(cerebro._acao_rapida("  /MODO   dev  "), "modo_dev:")

        chamadas = []

        def fake_executar(nome, args, _confirmar, origem):
            chamadas.append((nome, args, origem))
            return "Modo Dev iniciado no worktree isolado."

        confirmar = lambda _m, _p: True
        with mock.patch("ferramentas.executar", side_effect=fake_executar), \
             mock.patch("cerebro._chamar", side_effect=AssertionError("Não deveria chamar LLM")):
            resp = cerebro.processar("/modo dev corrigir bug X", confirmar, "desktop")
            resp_vazio = cerebro.processar("/modo dev", confirmar, "desktop")

        self.assertIn("worktree isolado", resp)
        self.assertEqual(chamadas, [("preparar_worktree_dev", {"objetivo": "corrigir bug X"}, "desktop")])
        self.assertIn("/modo dev", resp_vazio)


if __name__ == "__main__":
    unittest.main()
