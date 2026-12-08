"""Suíte exaustiva P0.3: reconciliação das 57 rotas, anti-forja e confirmação real em 2 threads."""
from __future__ import annotations

import ast
import json
import logging
import re
import secrets
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cofre
import config
import desktop_api
import desktop_autostart
import desktop_runtime
import mobile_bridge
import mobile_pairing
import palco
import seguranca
import sessao
import skills
import tarefas_longas


class _ListLogHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(self.format(record))


class HttpCentralAuthorizationTests(unittest.TestCase):
    def setUp(self) -> None:
        sessao.bloquear()
        self.addCleanup(sessao.bloquear)

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

        self.orig_state = (
            config.PIN,
            getattr(config, "PIN_HASH", ""),
            config.ARQUIVO_ONBOARDING,
            config.ARQUIVO_COFRE,
            config.ARQUIVO_MOBILE_PAIRING,
            desktop_runtime.ARQUIVO_SESSAO,
            seguranca.ARQUIVO_PERMISSOES,
            cofre.ARQUIVO_CHAVE,
        )
        config.PIN = ""
        config.PIN_HASH = ""
        config.ARQUIVO_ONBOARDING = self.root / "onboarding.json"
        config.ARQUIVO_COFRE = self.root / "cofre.dpapi"
        config.ARQUIVO_MOBILE_PAIRING = self.root / "mobile_pairing.json"
        desktop_runtime.ARQUIVO_SESSAO = self.root / "sessao.json"
        cofre.ARQUIVO_CHAVE = self.root / ".cofre.chave"
        self.addCleanup(self._restore_state)

        self.log_handler = _ListLogHandler()
        self.log_handler.setFormatter(logging.Formatter("%(message)s"))
        for logger_name in ("ultron.seguranca", "ultron"):
            lg = logging.getLogger(logger_name)
            lg.addHandler(self.log_handler)
            self.addCleanup(lg.removeHandler, self.log_handler)

    def _restore_state(self) -> None:
        (
            config.PIN,
            config.PIN_HASH,
            config.ARQUIVO_ONBOARDING,
            config.ARQUIVO_COFRE,
            config.ARQUIVO_MOBILE_PAIRING,
            desktop_runtime.ARQUIVO_SESSAO,
            seguranca.ARQUIVO_PERMISSOES,
            cofre.ARQUIVO_CHAVE,
        ) = self.orig_state
        while seguranca._AUTH_CTX.get() is not None:
            seguranca._AUTH_CTX.set(None)

    def _start_http(self, rt: desktop_runtime.DesktopRuntime):
        tok = secrets.token_urlsafe(32)
        server, url = desktop_api.create_server(rt, tok, host="127.0.0.1", port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def call(method: str, path: str, body: dict | None = None, token: str | None = tok):
            headers = {}
            if token is not None:
                headers["X-ULTRON-Token"] = token
            raw = None
            if body is not None:
                headers["Content-Type"] = "application/json"
                raw = json.dumps(body).encode("utf-8")
            req = Request(f"{url}{path}", data=raw, headers=headers, method=method)
            try:
                with urlopen(req, timeout=5) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except HTTPError as err:
                text = err.read().decode("utf-8")
                err.close()
                return err.code, json.loads(text) if text else {}

        return call

    def _start_responder(self, rt: desktop_runtime.DesktopRuntime, call, decisao: dict):
        stop_ev = threading.Event()
        capturados: list[dict] = []

        def loop():
            while not stop_ev.is_set():
                for ev in rt.poll_events():
                    if ev.get("type") == "confirmation_request":
                        capturados.append(dict(ev))
                        call(
                            "POST",
                            "/api/v1/confirmations",
                            {
                                "request_id": ev["request_id"],
                                "approved": bool(decisao["approved"]),
                                "pin": decisao.get("pin"),
                                "operation_digest": ev.get("operation_digest"),
                            },
                        )
                stop_ev.wait(0.01)

        th = threading.Thread(target=loop, daemon=True)
        th.start()

        def stop():
            stop_ev.set()
            th.join(timeout=2)

        self.addCleanup(stop)
        return capturados

    def test_01_reconciliacao_formal_57_rotas_desktop_api(self):
        src = (ROOT / "desktop_api.py").read_text(encoding="utf-8")
        post_src = src.split("def do_POST(self):", 1)[1].split("def _method_not_allowed", 1)[0]
        post_routes = set(re.findall(r'path == _PREFIX \+ "([^"]+)"', post_src))

        cat_a_migradas = {
            "autostart", "cofre", "cofre/remover", "skills/approve", "skills/discard",
            "update/apply", "update/launch", "update/rollback",
            "mobile/pairing/rotate", "mobile/pairing/revoke", "mobile/firewall",
            "mobile/md_sync", "mobile/island", "audio/mixer", "system/keep-awake",
            "bloco1", "bloco2",
            "tarefas/aprovar", "tarefas/cancelar",
            "onboarding/provider", "onboarding/pin", "onboarding/complete",
            "onboarding/reopen", "onboarding/test-ai", "cofre/testar",
            "fatos", "agenda", "agenda/cancelar", "lembretes/cancelar",
            "voz", "voz/restaurar", "voz/testar", "microfone/testar",
            "microphone", "microphone/device",
            "personalidade", "personalidade/restaurar",
            "synthesis", "synthesis/provoke",
            "conversation/clear", "palco/fechar", "island/visibility",
            "mobile/telemetry/subscribe",
        }
        cat_b_pre_protegidas = {"bloco1/executar", "bloco2/executar", "island/shelf", "media/control"}
        cat_c_despacho = {"commands", "fluxos/executar"}
        cat_d_controle = {"unlock", "lock", "confirmations", "emergency-stop", "shutdown"}
        cat_e_post_readonly = {"fluxos", "lembretes"}
        cat_e_get_refatorada = {"GET mobile/pairing/qr"}

        self.assertEqual(len(cat_a_migradas), 43)
        self.assertEqual(len(cat_b_pre_protegidas), 4)
        self.assertEqual(len(cat_c_despacho), 2)
        self.assertEqual(len(cat_d_controle), 5)
        self.assertEqual(len(cat_e_post_readonly | cat_e_get_refatorada), 3)

        grupos_post = [cat_a_migradas, cat_b_pre_protegidas, cat_c_despacho, cat_d_controle, cat_e_post_readonly]
        for i in range(len(grupos_post)):
            for j in range(i + 1, len(grupos_post)):
                self.assertEqual(grupos_post[i] & grupos_post[j], set())

        self.assertEqual(set().union(*grupos_post), post_routes)
        self.assertIn('elif path == _PREFIX + "mobile/pairing/qr":', src)
        self.assertEqual(
            sum(len(g) for g in grupos_post) + len(cat_e_get_refatorada),
            57,
        )

        # Verifica estruturalmente que processar_shelf_drop executa todo o despacho dentro do with autorizar_escopo(...)
        rt_tree = ast.parse((ROOT / "desktop_runtime.py").read_text(encoding="utf-8"))
        rt_cls = next(
            n for n in rt_tree.body if isinstance(n, ast.ClassDef) and n.name == "DesktopRuntime"
        )
        shelf_fn = next(
            n for n in rt_cls.body if isinstance(n, ast.FunctionDef) and n.name == "processar_shelf_drop"
        )
        idx_with = next(
            i
            for i, stmt in enumerate(shelf_fn.body)
            if isinstance(stmt, ast.With)
            and any(
                isinstance(item.context_expr, ast.Call)
                and isinstance(item.context_expr.func, ast.Attribute)
                and item.context_expr.func.attr == "autorizar_escopo"
                for item in stmt.items
            )
        )
        self.assertEqual(idx_with, len(shelf_fn.body) - 1)

    def test_02_todas_rotas_alto_negacao_sem_efeito_e_aprovacao_real_2_threads(self):
        rt = desktop_runtime.DesktopRuntime(start_voice=False)
        rt.onboarding_complete(diagnostic_mode=True, skipped_steps=[])
        sessao.desbloquear("pin")
        call = self._start_http(rt)
        decisao = {"approved": False, "pin": None}
        self._start_responder(rt, call, decisao)

        contadores = {
            "autostart": 0, "cofre_guardar": 0, "cofre_remover": 0,
            "skills_aprovar": 0, "update_apply": 0,
            "mobile_rotate": 0, "mobile_revoke": 0, "mobile_firewall": 0,
            "tarefa_aprovar": 0,
        }

        class FakeUpdater:
            def __init__(self):
                self._job = None

            def apply(self, *, restart_after: bool = False):
                contadores["update_apply"] += 1
                self._job = {"status": "pronto", "needs_restart": True}
                return dict(self._job)

        rt._updater = FakeUpdater()

        def count_call(key, ret):
            def _fn(*_args, **_kwargs):
                contadores[key] += 1
                return ret
            return _fn

        casos = [
            ("POST", "/api/v1/autostart", {"enabled": True}, 200, "autostart"),
            ("POST", "/api/v1/cofre", {"nome": "gemini", "valor": "AIzaKeyAltoTeste12345"}, 200, "cofre_guardar"),
            ("POST", "/api/v1/cofre/remover", {"nome": "gemini"}, 200, "cofre_remover"),
            ("POST", "/api/v1/skills/approve", {"nome": "rotina-teste"}, 200, "skills_aprovar"),
            ("POST", "/api/v1/update/apply", {"restart_after": False}, 202, "update_apply"),
            ("POST", "/api/v1/mobile/pairing/rotate", {}, 200, "mobile_rotate"),
            ("POST", "/api/v1/mobile/pairing/revoke", {}, 200, "mobile_revoke"),
            ("POST", "/api/v1/mobile/firewall", {}, 200, "mobile_firewall"),
            ("POST", "/api/v1/tarefas/aprovar", {"id": "abcdef123456", "aprovada": True}, 200, "tarefa_aprovar"),
            ("POST", "/api/v1/onboarding/provider", {"provider": "groq", "api_key": "gsk_PosOnboarding123456"}, 200, "cofre_guardar"),
        ]

        with patch.object(desktop_autostart, "install", side_effect=count_call("autostart", None)), \
             patch.object(desktop_autostart, "is_installed", return_value=True), \
             patch.object(cofre, "guardar", side_effect=count_call("cofre_guardar", None)), \
             patch.object(cofre, "remover", side_effect=count_call("cofre_remover", True)), \
             patch.object(cofre, "status", return_value={"gemini": True}), \
             patch.object(skills, "aprovar", side_effect=count_call("skills_aprovar", "rotina-teste")), \
             patch.object(mobile_pairing, "criar_ou_rotacionar", side_effect=count_call("mobile_rotate", {"device_id": "d1", "shared_secret": "s" * 32, "pairing_uri": "ultron://pair?x=1", "qr_data_uri": "data:image/svg+xml;base64,QQ=="})), \
             patch.object(mobile_pairing, "revogar", side_effect=count_call("mobile_revoke", {"configured": False, "revoked": True})), \
             patch.object(mobile_pairing, "status_firewall_windows", return_value={"supported": True, "configured": True}), \
             patch.object(mobile_pairing, "garantir_firewall_windows", side_effect=count_call("mobile_firewall", {"configured": True, "port": 8765})), \
             patch.object(rt, "ensure_mobile_server_running", return_value=False), \
             patch.object(tarefas_longas, "resolver_aprovacao", side_effect=count_call("tarefa_aprovar", {"id": "abcdef123456", "status": "concluida"})), \
             patch.object(tarefas_longas, "listar", return_value=[]), \
             patch.object(tarefas_longas, "ativas_count", return_value=0), \
             patch.object(tarefas_longas, "pendentes_aprovacao_count", return_value=0), \
             patch.object(tarefas_longas, "ledger", return_value={}):
            # 1) Negação -> todas retornam 403 action_denied / user_cancelled com zero efeitos
            decisao["approved"] = False
            for method, path, body, _ok_st, _key in casos:
                st, data = call(method, path, body)
                self.assertEqual(st, 403, f"{path} deveria retornar 403 ao negar (veio {st}: {data})")
                self.assertEqual(data.get("error"), "action_denied", path)
                self.assertEqual(data.get("reason"), "user_cancelled", path)
            self.assertEqual(contadores, {k: 0 for k in contadores})

            # 2) Aprovação real com operation_digest -> todas executam
            decisao["approved"] = True
            for method, path, body, ok_st, key in casos:
                antes = contadores[key]
                st, _data = call(method, path, body)
                self.assertEqual(st, ok_st, path)
                self.assertEqual(contadores[key], antes + 1, path)

        logs_joined = "\n".join(self.log_handler.records)
        self.assertIn("[SECURITY]", logs_joined)

    def test_03_rotas_critico_exigem_pin_pbkdf2_lockout_hmac_e_update_isolado(self):
        config.PIN_HASH = seguranca.gerar_pin_hash("741852")
        rt = desktop_runtime.DesktopRuntime(start_voice=False)
        rt.onboarding_complete(diagnostic_mode=True, skipped_steps=[])
        sessao.desbloquear("pin")
        call = self._start_http(rt)
        decisao = {"approved": True, "pin": None}
        self._start_responder(rt, call, decisao)

        chamadas = {"launch": 0, "rollback": 0, "shutdown": 0, "apply": 0}

        class FakeUpdater:
            def __init__(self):
                self._job = None

            def apply(self, *, restart_after: bool = False):
                chamadas["apply"] += 1
                self._job = {"status": "pronto", "needs_restart": True}
                return dict(self._job)

            def launch_apply(self):
                chamadas["launch"] += 1
                return True

            def rollback(self):
                chamadas["rollback"] += 1
                return True

        rt._updater = FakeUpdater()
        rt.request_shutdown = lambda: chamadas.__setitem__("shutdown", chamadas["shutdown"] + 1)

        # update/apply com restart_after=True duas vezes nunca chama launch_apply nem request_shutdown
        st_a1, _ = call("POST", "/api/v1/update/apply", {"restart_after": True})
        st_a2, _ = call("POST", "/api/v1/update/apply", {"restart_after": True})
        self.assertEqual((st_a1, st_a2), (202, 202))
        self.assertEqual(chamadas["launch"], 0)
        self.assertEqual(chamadas["shutdown"], 0)

        # 5 erros de PIN nas rotas CRITICO ativam lockout HMAC compartilhado
        decisao["pin"] = "000000"
        for rota in ("/api/v1/update/launch", "/api/v1/update/rollback", "/api/v1/update/launch", "/api/v1/update/rollback", "/api/v1/update/launch"):
            st, _ = call("POST", rota, {})
            self.assertEqual(st, 403)
        self.assertEqual(chamadas["launch"], 0)
        self.assertEqual(chamadas["rollback"], 0)

        # 6a tentativa mesmo com PIN correto falha por lockout HMAC
        decisao["pin"] = "741852"
        st_lock, _ = call("POST", "/api/v1/update/launch", {})
        self.assertEqual(st_lock, 403)
        self.assertEqual(chamadas["launch"], 0)

        # Limpa sessao.json e testa aprovação CRITICO com PIN válido em todas as 3 rotas CRITICO
        desktop_runtime.ARQUIVO_SESSAO.unlink(missing_ok=True)
        desktop_runtime.ARQUIVO_SESSAO.with_name("sessao.json.sig").unlink(missing_ok=True)

        self.assertEqual(call("POST", "/api/v1/update/launch", {})[0], 200)
        self.assertEqual(chamadas["launch"], 1)
        self.assertEqual(chamadas["shutdown"], 1)

        self.assertEqual(call("POST", "/api/v1/update/rollback", {})[0], 200)
        self.assertEqual(chamadas["rollback"], 1)

        with patch.object(cofre, "guardar_pin_hash") as m_pin:
            self.assertEqual(call("POST", "/api/v1/onboarding/pin", {"pin": "852963"})[0], 403)
            self.assertEqual(m_pin.call_count, 0)
            st_pin_ok, _ = call("POST", "/api/v1/onboarding/pin", {"pin": "852963", "current_pin": "741852"})
            self.assertEqual(st_pin_ok, 200)
            self.assertEqual(m_pin.call_count, 1)

    def test_04_get_mobile_pairing_qr_puro_readonly(self):
        rt = desktop_runtime.DesktopRuntime(start_voice=False)
        sessao.desbloquear("pin")
        call = self._start_http(rt)
        with patch.object(mobile_pairing, "criar_ou_rotacionar") as m_rot, \
             patch.object(mobile_pairing, "garantir_firewall_windows") as m_fw, \
             patch.object(rt, "ensure_mobile_server_running") as m_srv:
            st, body = call("GET", "/api/v1/mobile/pairing/qr")
        self.assertEqual(st, 200)
        self.assertFalse(body["configured"])
        self.assertFalse(body["paired"])
        self.assertFalse(body["mobile_server_running"])
        self.assertEqual(m_rot.call_count, 0)
        self.assertEqual(m_fw.call_count, 0)
        self.assertEqual(m_srv.call_count, 0)

    def test_05_acoes_medio_revisadas_governaveis_por_permissoes_e_bloqueadas_a_subagentes(self):
        rt = desktop_runtime.DesktopRuntime(start_voice=False)
        rt._registrar_conversa("user", "mensagem preservada", "desktop", emitir=False)
        sessao.desbloquear("pin")
        call = self._start_http(rt)

        # Padrão: allowlist MEDIO permite conversa/clear com auditoria
        st_ok, d_ok = call("POST", "/api/v1/conversation/clear", {})
        self.assertEqual(st_ok, 200)
        self.assertEqual(d_ok["cleared"], 1)

        # Subagente e heartbeat são bloqueados nessas 3 ações MEDIO
        for acao in ("conversa.limpar", "mobile.island.push", "microphone.select"):
            cls = seguranca.classificar_acao_runtime(acao)
            self.assertEqual(cls.risco, seguranca.MEDIO)
            self.assertEqual(seguranca.autorizar(cls, acao, "subagente")[0], seguranca.DENY)
            self.assertEqual(seguranca.autorizar(cls, acao, "heartbeat")[0], seguranca.DENY)

        # Política restritiva confirmacao.medio = "sempre" exige confirmação e preserva estado ao negar
        perm_cfg = json.loads((ROOT / "permissoes.json").read_text(encoding="utf-8"))
        perm_cfg["confirmacao"]["medio"] = "sempre"
        perm_path = self.root / "permissoes_sempre.json"
        perm_path.write_text(json.dumps(perm_cfg), encoding="utf-8")
        seguranca.ARQUIVO_PERMISSOES = perm_path

        rt._registrar_conversa("user", "nao apagar se negar", "desktop", emitir=False)
        decisao = {"approved": False, "pin": None}
        self._start_responder(rt, call, decisao)

        fake_bridge = unittest.mock.MagicMock()
        with patch.object(mobile_bridge, "get_bridge", return_value=fake_bridge), \
             patch.object(rt, "_audio_inputs", return_value=(unittest.mock.MagicMock(), [])):
            st_c, b_c = call("POST", "/api/v1/conversation/clear", {})
            self.assertEqual(st_c, 403)
            self.assertEqual(b_c["reason"], "user_cancelled")
            self.assertEqual(len(rt.conversation_turns()), 1)

            st_i, b_i = call("POST", "/api/v1/mobile/island", {"mode": "info", "title": "t"})
            self.assertEqual(st_i, 403)
            self.assertEqual(b_i["reason"], "user_cancelled")
            self.assertEqual(fake_bridge.push_mobile_island.call_count, 0)

            st_m, b_m = call("POST", "/api/v1/microphone/device", {"device_id": "mic-1"})
            self.assertEqual(st_m, 403)
            self.assertEqual(b_m["reason"], "user_cancelled")

    def test_06_chamadas_python_diretas_anti_forja_e_escopo_sistema(self):
        rt_sem_canal = desktop_runtime.DesktopRuntime.__new__(desktop_runtime.DesktopRuntime)
        sessao.desbloquear("pin")

        with patch.object(desktop_autostart, "install") as m_as, \
             patch.object(cofre, "guardar") as m_cg, \
             patch.object(cofre, "remover") as m_cr, \
             patch.object(skills, "aprovar") as m_sk, \
             patch.object(mobile_pairing, "criar_ou_rotacionar") as m_mr, \
             patch.object(mobile_pairing, "revogar") as m_mv, \
             patch.object(mobile_pairing, "garantir_firewall_windows") as m_fw, \
             patch.object(tarefas_longas, "resolver_aprovacao") as m_ta:
            rt_sem_canal._updater = unittest.mock.MagicMock()
            chamadas_diretas = [
                lambda: rt_sem_canal.set_autostart(True),
                lambda: rt_sem_canal.cofre_guardar("gemini", "segredo"),
                lambda: rt_sem_canal.cofre_remover("gemini"),
                lambda: rt_sem_canal.skills_aprovar("x"),
                lambda: rt_sem_canal.update_and_restart(),
                lambda: rt_sem_canal.launch_update(),
                lambda: rt_sem_canal.rollback_update(),
                lambda: rt_sem_canal.mobile_pairing_rotate(),
                lambda: rt_sem_canal.mobile_pairing_revoke(),
                lambda: rt_sem_canal.mobile_firewall_configurar(),
                lambda: rt_sem_canal.tarefa_aprovar("abcdef123456", True),
            ]
            for fn in chamadas_diretas:
                with self.assertRaises(seguranca.AcaoNegadaError):
                    fn()
            for m in (m_as, m_cg, m_cr, m_sk, m_mr, m_mv, m_fw, m_ta):
                self.assertEqual(m.call_count, 0)
            self.assertEqual(rt_sem_canal._updater.launch_apply.call_count, 0)
            self.assertEqual(rt_sem_canal._updater.rollback.call_count, 0)

        # AuthContext forjado é negado pelo portão central
        forjado = seguranca.AuthContext(
            kind="derived",
            root_action="forjado",
            root_risk=seguranca.CRITICO,
            allowed_derived=frozenset({"cofre.guardar"}),
            session_epoch="",
            origem="desktop",
            _seal=b"X" * 16,
        )
        tok = seguranca._AUTH_CTX.set(forjado)
        try:
            with self.assertRaises(seguranca.AcaoNegadaError) as cm:
                rt_sem_canal.cofre_guardar("gemini", "segredo")
            self.assertEqual(cm.exception.motivo, "invalid_auth_context_seal")
        finally:
            seguranca._AUTH_CTX.reset(tok)

        # Escopo de monitoramento não permite mutações
        with seguranca.escopo_sistema("monitoring_readonly"):
            with self.assertRaises(seguranca.AcaoNegadaError) as cm_con:
                rt_sem_canal.limpar_conversa()
            self.assertEqual(cm_con.exception.motivo, "system_scope_operation_not_allowed")
            with patch.object(palco, "fechar") as m_palco:
                with self.assertRaises(seguranca.AcaoNegadaError) as cm_palco:
                    rt_sem_canal.fechar_palco()
                self.assertEqual(cm_palco.exception.motivo, "system_scope_operation_not_allowed")
                self.assertEqual(m_palco.call_count, 0)

    def test_07_confirmacao_digest_replay_lock_em_voo_e_zero_vazamento_segredos(self):
        sentinela_cofre = "AIzaSentinelaUltraSecreta987654"
        sentinela_onb = "gsk_SentinelaOnboarding123456"
        sentinela_pin_atual = "918273"
        sentinela_pin_novo = "645312"

        config.PIN_HASH = seguranca.gerar_pin_hash(sentinela_pin_atual)
        rt = desktop_runtime.DesktopRuntime(start_voice=False)
        sessao.desbloquear("pin")
        call = self._start_http(rt)

        # Em voo: cofre_guardar aguarda confirmação enquanto outro cliente tenta digest errado / lock
        resultado_cofre = {}

        def fazer_cofre():
            resultado_cofre["res"] = call("POST", "/api/v1/cofre", {"nome": "gemini", "valor": sentinela_cofre})

        with patch.object(cofre, "guardar"):
            th = threading.Thread(target=fazer_cofre, daemon=True)
            th.start()

            ev_conf = None
            for _ in range(100):
                for ev in rt.poll_events():
                    if ev.get("type") == "confirmation_request":
                        ev_conf = ev
                        break
                if ev_conf is not None:
                    break
                threading.Event().wait(0.01)
            self.assertIsNotNone(ev_conf)

            # Sem operation_digest ou com digest errado -> 404 sem consumir o pedido
            self.assertEqual(call("POST", "/api/v1/confirmations", {"request_id": ev_conf["request_id"], "approved": True})[0], 404)
            self.assertEqual(
                call("POST", "/api/v1/confirmations", {"request_id": ev_conf["request_id"], "approved": True, "operation_digest": "0" * 64})[0],
                404,
            )

            # Lock da sessão cancela a pendência em voo e impede replay posterior
            self.assertEqual(call("POST", "/api/v1/lock", {})[0], 200)
            th.join(timeout=3)
            self.assertEqual(resultado_cofre["res"][0], 403)
            self.assertEqual(rt._pending, {})
            self.assertEqual(
                call(
                    "POST",
                    "/api/v1/confirmations",
                    {"request_id": ev_conf["request_id"], "approved": True, "operation_digest": ev_conf.get("operation_digest")},
                )[0],
                404,
            )

        # Sem vazar segredos em onboarding/provider nem onboarding/pin
        rt.onboarding_complete(diagnostic_mode=True, skipped_steps=[])
        sessao.desbloquear("pin")
        decisao = {"approved": False, "pin": sentinela_pin_atual}
        eventos_capturados = self._start_responder(rt, call, decisao)

        with patch.object(cofre, "guardar"), patch.object(cofre, "guardar_pin_hash"):
            st1, b1 = call("POST", "/api/v1/onboarding/provider", {"provider": "groq", "api_key": sentinela_onb})
            st2, b2 = call("POST", "/api/v1/onboarding/pin", {"pin": sentinela_pin_novo, "current_pin": "000000"})
            decisao["approved"] = True
            st3, b3 = call("POST", "/api/v1/onboarding/pin", {"pin": sentinela_pin_novo, "current_pin": sentinela_pin_atual})

        self.assertEqual((st1, st2, st3), (403, 403, 200))
        tudo_serializado = "\n".join([
            *self.log_handler.records,
            json.dumps(eventos_capturados),
            json.dumps(resultado_cofre),
            json.dumps([b1, b2, b3]),
        ])
        for segredo in (sentinela_cofre, sentinela_onb, sentinela_pin_atual, sentinela_pin_novo):
            self.assertNotIn(segredo, tudo_serializado)


if __name__ == "__main__":
    unittest.main()
