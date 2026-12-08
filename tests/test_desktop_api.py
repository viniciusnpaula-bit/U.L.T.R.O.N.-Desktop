from urllib.parse import quote
import json
import secrets
import sys
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import desktop_api
import sessao
from desktop_api import create_server
from desktop_runtime import DesktopRuntime


class FakeRuntime:
    def __init__(self):
        self.snapshot = {
            "core_running": True, "api_running": True, "microphone_paused": False,
            "autostart_installed": False, "shutdown_requested": False, "error": None,
        }
        self.events = [{"type": "notification", "message": "online"}]
        self.commands = []
        self.chamadas = []
        self.confirmations = []
        self.pause_requests = []
        self.shutdown_requested = False
        self.pause_result = True
        self.microphones = {"devices": [{"id": None, "name": "Padrão do sistema"},
                                         {"id": "input-1", "name": "Webcam Mic"}],
                            "selected_id": None, "selected_name": "Padrão do sistema",
                            "selected_available": True, "active_name": "Padrão do sistema"}
        self.selected_microphone = None
        self.palco_closed = False
        self.fatos = [{"id": 1, "texto": "gosta de café"},
                      {"id": 2, "texto": "mora em Curitiba"}]
        self.fatos_apagados = []
        self.agenda = [{"numero": 1, "texto": "reunião", "hora_local": "07/11 15:00"}]
        self.agenda_criada = None
        self.agenda_cancelada = None
        self.lembrete_cancelado = None
        self.conversation_cleared = False
        self.personalidade = {
            "perfil": "ultron", "tratamento": "senhor", "jeito": "equilibrado",
            "usuario": {"nome": "", "apelido": "", "idade": "", "genero": "", "sobre": ""},
            "saudacao": True, "tratamentos": {"ultron": "senhor", "jarvis": "senhor"},
        }
        self.personalidade_salva = []
        self.unlock = {"session": {"desbloqueada": False, "metodo": None, "desde": None},
                       "hello": {"disponivel": False, "motivo": "DeviceNotPresent"},
                       "pin_configurado": True, "irreversiveis": ["apagar_arquivo"],
                       "versao": "2.1.0"}
        self.undo = {
            "itens": [{"id": "a" * 12, "operacao": "arquivo.apagar",
                       "resumo": "apagar C:\\tmp\\a.txt", "desfeito": False,
                       "criado": 1.0}],
            "limite": 10,
        }
        self.pins = []
        self.locked = False
        self.skills = {
            "skills": [{"slug": "a", "nome": "A", "descricao": "d", "quando": "q",
                        "estado": "ativo"}],
            "pendentes": [{"slug": "b", "nome": "B", "quando": "q", "corpo": "passo 1"}],
        }
        self.skills_aprovadas = []
        self.skills_descartadas = []

    def get_snapshot(self):
        return self.snapshot

    def conversation_turns(self):
        return [{"role": "user", "text": "oi", "source": "voz", "at": 1.0}]

    def limpar_conversa(self):
        self.conversation_cleared = True
        return 1

    def unlock_info(self):
        return dict(self.unlock)

    def undo_list(self):
        return dict(self.undo)

    def unlock_hello(self):
        return {"unlocked": False, "error": "hello_unavailable"}

    def unlock_pin(self, pin):
        self.pins.append(pin)
        return {"unlocked": False, "error": "pin_invalid"}

    def lock(self):
        self.locked = True
        return {"locked": True}

    def poll_events(self):
        events, self.events = self.events, []
        return events

    def submit_command(self, text):
        self.commands.append(text)
        return "operation-1"

    def set_microphone_paused(self, paused):
        self.pause_requests.append(paused)
        return self.pause_result

    def list_microphones(self):
        return self.microphones

    def select_microphone(self, device_id):
        if device_id is not None and device_id not in {device["id"] for device in self.microphones["devices"]}:
            raise LookupError("unavailable")
        self.selected_microphone = device_id
        return {"selected": device_id}

    def answer_confirmation(self, request_id, approved, pin=None):
        self.confirmations.append((request_id, approved, pin))
        return True

    def request_shutdown(self):
        self.shutdown_requested = True
        self.snapshot["shutdown_requested"] = True

    def fechar_palco(self):
        self.palco_closed = True
        return {"ok": True, "mensagem": "Palco fechado."}

    def fatos_listar(self, busca: str = ""):
        fatos = list(self.fatos)
        if busca:
            termo = str(busca).casefold()
            fatos = [f for f in fatos if termo in f["texto"].casefold()]
        return {"fatos": fatos}

    def fatos_corrigir(self, id, texto):
        self.fatos = [fato for fato in self.fatos if fato["id"] != id]
        self.fatos.append({"id": id, "texto": texto})
        return {"ok": True, "fato": {"id": id, "texto": texto}}

    def fatos_apagar(self, id):
        self.fatos = [fato for fato in self.fatos if fato["id"] != id]
        self.fatos_apagados.append(id)
        return {"ok": True, "apagado": id}

    def lembretes_listar(self):
        return {"lembretes": [], "aviso": "só com o ULTRON aberto"}

    def lembrete_cancelar(self, numero=None, trecho=None):
        self.lembrete_cancelado = (numero, trecho)
        return {"mensagem": "cancelado", "lembretes": []}

    def agenda_listar(self):
        return {"eventos": list(self.agenda), "aviso": "só com o ULTRON aberto"}

    def agenda_criar(self, texto, quando, repetir=""):
        self.agenda_criada = (texto, quando, repetir)
        return {"mensagem": "Evento criado.", "eventos": list(self.agenda)}

    def agenda_cancelar(self, numero=None, trecho=None):
        self.agenda_cancelada = (numero, trecho)
        return {"mensagem": "cancelado", "eventos": []}

    def personalidade_info(self):
        return {
            "atual": dict(self.personalidade),
            "perfis": [{"id": "ultron", "rotulo": "U.L.T.R.O.N.", "tratamento": "senhor"}],
            "jeitos": [{"id": "equilibrado", "rotulo": "Equilibrado", "descricao": "O padrão.", "tom": "direto"}],
        }

    def personalidade_salvar(self, valores):
        self.personalidade_salva.append(dict(valores))
        self.personalidade.update(valores)
        return dict(self.personalidade)

    def personalidade_previa(self):
        return {"instrucao": "Personalidade de teste.", "atual": dict(self.personalidade)}

    def personalidade_restaurar(self):
        self.personalidade_salva.append({"restaurar": True})
        return dict(self.personalidade)

    def skills_listar(self):
        return dict(self.skills)

    def skills_aprovar(self, nome):
        self.skills_aprovadas.append(nome)
        return {"ok": True, "slug": nome}

    def skills_descartar(self, nome):
        self.skills_descartadas.append(nome)
        return {"ok": True}

    def cofre_guardar(self, nome, valor):
        self.chamadas.append(("cofre_guardar", nome))
        return {"itens": [], "precedencia": "cofre → .env"}

    def cofre_remover(self, nome):
        return {"itens": [], "precedencia": "cofre → .env"}

    def cofre_testar(self, nome):
        return {"ok": True, "mensagem": "ok"}


class DesktopApiTests(unittest.TestCase):
    def setUp(self):
        sessao.desbloquear("pin")
        self.runtime = FakeRuntime()
        self.token = secrets.token_urlsafe(32)
        self.server, self.url = create_server(self.runtime, self.token)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=1)
        sessao.bloquear()

    def call(self, path, method="GET", data=None, raw=None, headers=None, use_token=True):
        payload = raw if raw is not None else (None if data is None else json.dumps(data).encode())
        request_headers = {} if headers is None else dict(headers)
        if use_token:
            request_headers.setdefault("X-ULTRON-Token", self.token)
        if payload is not None:
            request_headers.setdefault("Content-Type", "application/json")
        req = Request(self.url + path, data=payload, headers=request_headers, method=method)
        for tentativa in range(2):
            try:
                with urlopen(req, timeout=2) as response:
                    return response.status, json.loads(response.read().decode())
            except HTTPError as error:
                codigo = error.code
                try:
                    corpo = error.read().decode()
                except OSError:
                    corpo = ""   # o status chegou; o corpo pode morrer no RST
                finally:
                    error.close()
                return codigo, json.loads(corpo) if corpo else {}
            except OSError:
                # O servidor recusa cedo (401/413) e fecha o socket com o corpo
                # ainda chegando; no Windows o RST pode vencer a resposta, e o
                # urllib embrulha isso em URLError. Repetir lê a resposta.
                if tentativa:
                    raise

    def test_server_version_header_matches_official_package_version(self):
        self.assertEqual(
            self.server.RequestHandlerClass.server_version,
            f"ULTRONDesktop/{desktop_api._obter_versao()}",
        )

    def test_health_status_and_events_require_token_and_return_expected_data(self):
        status, health = self.call("/api/v1/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["version"], desktop_api._obter_versao())
        status, snapshot = self.call("/api/v1/status")
        self.assertEqual(status, 200)
        self.assertFalse(snapshot["microphone_paused"])
        status, events = self.call("/api/v1/events")
        self.assertEqual(status, 200)
        self.assertEqual(events["events"], [{"type": "notification", "message": "online"}])

    def test_conversation_route_returns_voice_turns_only_with_token(self):
        status, _ = self.call("/api/v1/conversation", use_token=False)
        self.assertEqual(status, 401)
        status, data = self.call("/api/v1/conversation")
        self.assertEqual(status, 200)
        self.assertEqual(data["turns"][0]["role"], "user")
        self.assertEqual(data["turns"][0]["source"], "voz")

    def test_undo_route_is_read_only_and_requires_token(self):
        status, _ = self.call("/api/v1/undo", use_token=False)
        self.assertEqual(status, 401)

        status, data = self.call("/api/v1/undo")
        self.assertEqual(status, 200)
        self.assertEqual(data["limite"], 10)
        self.assertEqual(data["itens"][0]["operacao"], "arquivo.apagar")
        self.assertNotIn("inversa", data["itens"][0])

        status, _ = self.call("/api/v1/undo", method="POST", data={})
        self.assertEqual(status, 404)

    def test_clear_conversation_route_requires_token_and_empty_body(self):
        status, _ = self.call("/api/v1/conversation/clear", method="POST", data={}, use_token=False)
        self.assertEqual(status, 401)
        self.assertFalse(self.runtime.conversation_cleared)
        status, _ = self.call("/api/v1/conversation/clear", method="POST", data={"all": True})
        self.assertEqual(status, 400)
        self.assertFalse(self.runtime.conversation_cleared)
        status, data = self.call("/api/v1/conversation/clear", method="POST", data={})
        self.assertEqual(status, 200)
        self.assertEqual(data, {"cleared": 1})
        self.assertTrue(self.runtime.conversation_cleared)

    def test_missing_or_wrong_token_is_rejected_without_work(self):
        status, _ = self.call("/api/v1/commands", method="POST", data={"text": "hello"}, use_token=False)
        self.assertEqual(status, 401)
        status, _ = self.call("/api/v1/commands", method="POST", data={"text": "hello"},
                              headers={"X-ULTRON-Token": "wrong"})
        self.assertEqual(status, 401)
        self.assertEqual(self.runtime.commands, [])

    def test_exact_host_validation_rejects_remote_or_mismatched_hosts(self):
        status, _ = self.call("/api/v1/health", headers={"Host": "example.com"})
        self.assertEqual(status, 403)
        status, _ = self.call("/api/v1/health", headers={"Origin": "https://example.com"})
        self.assertEqual(status, 403)

    def test_invalid_content_type_utf8_json_and_oversized_body_are_rejected(self):
        status, _ = self.call("/api/v1/commands", method="POST", raw=b"{}",
                              headers={"Content-Type": "text/plain"})
        self.assertEqual(status, 415)
        status, _ = self.call("/api/v1/commands", method="POST", raw=b"\xff")
        self.assertEqual(status, 400)
        status, _ = self.call("/api/v1/commands", method="POST", raw=b"{" )
        self.assertEqual(status, 400)
        status, _ = self.call("/api/v1/commands", method="POST", raw=b" " * 8193)
        self.assertEqual(status, 413)
        self.assertEqual(self.runtime.commands, [])

    def test_commands_enforce_text_limit_and_queue_valid_text(self):
        status, _ = self.call("/api/v1/commands", method="POST", data={"text": " "})
        self.assertEqual(status, 400)
        status, _ = self.call("/api/v1/commands", method="POST", data={"text": "x" * 4001})
        self.assertEqual(status, 400)
        status, result = self.call("/api/v1/commands", method="POST", data={"text": "hello"})
        self.assertEqual(status, 202)
        self.assertEqual(result["operation_id"], "operation-1")
        self.assertEqual(self.runtime.commands, ["hello"])

    def test_microphone_and_confirmation_payloads_are_validated(self):
        status, _ = self.call("/api/v1/microphone", method="POST", data={"paused": "yes"})
        self.assertEqual(status, 400)
        status, result = self.call("/api/v1/microphone", method="POST", data={"paused": True})
        self.assertEqual(status, 200)
        self.assertEqual(result["paused"], True)
        self.assertEqual(self.runtime.pause_requests, [True])
        status, _ = self.call("/api/v1/confirmations", method="POST",
                              data={"request_id": "r1", "approved": "yes", "pin": "2468"})
        self.assertEqual(status, 400)
        status, erro_pin = self.call("/api/v1/confirmations", method="POST",
                                     data={"request_id": "r1", "approved": True, "pin": "9" * 65})
        self.assertEqual(status, 400)
        self.assertEqual(erro_pin["error"], "invalid_confirmation_payload")
        status, result = self.call("/api/v1/confirmations", method="POST",
                                   data={"request_id": "r1", "approved": True, "pin": "2468"})
        self.assertEqual(status, 200)
        self.assertNotIn("pin", result)
        self.assertEqual(self.runtime.confirmations, [("r1", True, "2468")])

    def test_microphone_devices_are_listed_and_selection_is_validated(self):
        status, result = self.call("/api/v1/microphones")
        self.assertEqual(status, 200)
        self.assertEqual(result, self.runtime.microphones)
        status, result = self.call("/api/v1/microphone/device", method="POST", data={"device_id": None})
        self.assertEqual(status, 200)
        self.assertIsNone(self.runtime.selected_microphone)
        status, result = self.call("/api/v1/microphone/device", method="POST", data={"device_id": "input-1"})
        self.assertEqual(status, 200)
        self.assertEqual(result["selected"], "input-1")
        self.assertEqual(self.runtime.selected_microphone, "input-1")
        status, _ = self.call("/api/v1/microphone/device", method="POST", data={"device_id": 3})
        self.assertEqual(status, 400)
        status, _ = self.call("/api/v1/microphone/device", method="POST", data={"device_id": "disconnected"})
        self.assertEqual(status, 409)

    def test_emergency_stop_and_ordered_shutdown_are_routed(self):
        calls = []
        security = type("Security", (), {"parar_tudo": staticmethod(lambda: calls.append("stop"))})
        with patch.dict(sys.modules, {"seguranca": security}):
            status, _ = self.call("/api/v1/emergency-stop", method="POST", data={})
        self.assertEqual(status, 200)
        self.assertEqual(calls, ["stop"])
        status, result = self.call("/api/v1/shutdown", method="POST", data={})
        self.assertEqual(status, 202)
        self.assertTrue(result["shutdown_requested"])
        self.assertTrue(self.runtime.shutdown_requested)

    def test_palco_close_requires_empty_payload_and_reaches_the_runtime(self):
        status, _ = self.call("/api/v1/palco/fechar", method="POST", data={"x": 1})
        self.assertEqual(status, 400)
        self.assertFalse(self.runtime.palco_closed)
        status, result = self.call("/api/v1/palco/fechar", method="POST", data={})
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])
        self.assertTrue(self.runtime.palco_closed)

    def test_post_only_routes_are_not_reachable_by_get(self):
        for path in ("/api/v1/lembretes/cancelar", "/api/v1/agenda/cancelar",
                     "/api/v1/cofre/remover", "/api/v1/cofre/testar"):
            status, body = self.call(path)
            self.assertEqual(status, 404, path)
            self.assertEqual(body["error"], "not_found")

    def test_agenda_routes_and_lembrete_cancelar(self):
        status, body = self.call("/api/v1/agenda")
        self.assertEqual(status, 200)
        self.assertEqual(body["eventos"], self.runtime.agenda)
        self.assertEqual(self.call("/api/v1/agenda/cancelar", "POST", {})[0], 400)
        self.assertEqual(self.call("/api/v1/agenda/cancelar", "POST", {"numero": 0})[0], 400)
        status, _ = self.call("/api/v1/agenda/cancelar", "POST", {"numero": 1})
        self.assertEqual(status, 200)
        self.assertEqual(self.runtime.agenda_cancelada, (1, None))
        self.assertEqual(self.call("/api/v1/agenda", "POST", {"texto": ""})[0], 400)
        self.assertEqual(self.call("/api/v1/agenda", "POST", {"texto": "x", "quando": " "})[0], 400)
        status, _ = self.call("/api/v1/agenda", "POST",
                              {"texto": "dentista", "quando": "14:30", "repetir": "semanal"})
        self.assertEqual(status, 200)
        self.assertEqual(self.runtime.agenda_criada, ("dentista", "14:30", "semanal"))
        self.assertEqual(self.call("/api/v1/lembretes/cancelar", "POST", {})[0], 400)
        status, _ = self.call("/api/v1/lembretes/cancelar", "POST", {"trecho": "água"})
        self.assertEqual(status, 200)
        self.assertEqual(self.runtime.lembrete_cancelado, (None, "água"))

    def test_cofre_routes_validate_and_persist(self):
        self.assertEqual(self.call("/api/v1/cofre", "POST", {"nome": "gemini"})[0], 400)
        self.assertEqual(self.call("/api/v1/cofre", "POST", {"nome": "gemini", "valor": "x" * 401})[0], 400)
        self.assertEqual(self.call("/api/v1/cofre", "POST", {"nome": "nao_existe", "valor": "x"})[0], 400)
        self.assertEqual(self.call("/api/v1/cofre", "POST", {"nome": "gemini", "valor": 1})[0], 400)
        status, corpo = self.call("/api/v1/cofre", "POST", {"nome": "gemini", "valor": "abc"})
        self.assertEqual(status, 200)
        self.assertNotIn("abc", json.dumps(corpo))
        self.assertEqual(self.runtime.chamadas, [("cofre_guardar", "gemini")])
        self.assertEqual(self.call("/api/v1/cofre/remover", "POST", {"nome": "gemini"})[0], 200)
        self.assertEqual(self.call("/api/v1/cofre/remover", "POST", {"nome": "nao_existe"})[0], 400)
        self.assertEqual(self.call("/api/v1/cofre/testar", "POST", {"nome": "gemini"})[0], 200)
        self.assertEqual(self.call("/api/v1/cofre/testar", "POST", {"nome": "email_senha"})[0], 400)

    def test_get_fatos_busca_filtrada_validada_e_segura(self):
        # 1. Consulta sem filtro
        status, data = self.call("/api/v1/fatos")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["fatos"]), 2)
        self.assertEqual(data["fatos"][0]["id"], 1)
        self.assertEqual(data["fatos"][1]["id"], 2)

        # 2. Consulta com termo existente
        status, data = self.call("/api/v1/fatos?busca=caf%C3%A9")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["fatos"]), 1)
        self.assertEqual(data["fatos"][0]["texto"], "gosta de café")

        status, data = self.call("/api/v1/fatos?busca=Curitiba")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["fatos"]), 1)
        self.assertEqual(data["fatos"][0]["texto"], "mora em Curitiba")

        # Consulta com termo sem resultado
        status, data = self.call("/api/v1/fatos?busca=inexistente")
        self.assertEqual(status, 200)
        self.assertEqual(data["fatos"], [])

        # 3. Consulta vazia (? e ?busca= e ?busca)
        status, data = self.call("/api/v1/fatos?")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["fatos"]), 2)

        status, data = self.call("/api/v1/fatos?busca=")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["fatos"]), 2)

        status, data = self.call("/api/v1/fatos?busca")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["fatos"]), 2)

        status, data = self.call("/api/v1/fatos?busca=%20%20")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["fatos"]), 2)

        # 4. Caracteres especiais (acentos, pontuação, espaços, símbolos)
        status, data = self.call("/api/v1/fatos?busca=%26%20%25%20_%20%3F%20%21")
        self.assertEqual(status, 200)
        self.assertEqual(data["fatos"], [])

        # 5. Parâmetro inválido ou não esperado (rejeitado com 400)
        status, data = self.call("/api/v1/fatos?invalido=1")
        self.assertEqual(status, 400)
        self.assertEqual(data, {"error": "invalid_query"})

        status, data = self.call("/api/v1/fatos?busca=cafe&extra=1")
        self.assertEqual(status, 400)
        self.assertEqual(data, {"error": "invalid_query"})

        # Parâmetro duplicado
        status, data = self.call("/api/v1/fatos?busca=a&busca=b")
        self.assertEqual(status, 400)
        self.assertEqual(data, {"error": "invalid_query"})

        # Parâmetro com tamanho excessivo (> 300 caracteres)
        status, data = self.call("/api/v1/fatos?busca=" + "a" * 301)
        self.assertEqual(status, 400)
        self.assertEqual(data, {"error": "query_too_long"})

        # Caractere nulo
        status, data = self.call("/api/v1/fatos?busca=cafe%00")
        self.assertEqual(status, 400)
        self.assertEqual(data, {"error": "invalid_query"})

        # 6. Tentativa de injeção SQL tratada como texto literal seguro
        status, data = self.call("/api/v1/fatos?busca=" + quote("' OR '1'='1"))
        self.assertEqual(status, 200)
        self.assertEqual(data["fatos"], [])

        status, data = self.call("/api/v1/fatos?busca=" + quote("; DROP TABLE fatos; --"))
        self.assertEqual(status, 200)
        self.assertEqual(data["fatos"], [])

        # 7. Outras rotas GET rejeitam query string com 400
        status, data = self.call("/api/v1/health?foo=bar")
        self.assertEqual(status, 400)
        self.assertEqual(data, {"error": "query_not_supported"})

        status, data = self.call("/api/v1/status?x=1")
        self.assertEqual(status, 400)
        self.assertEqual(data, {"error": "query_not_supported"})

        # POST com query rejeitado com 400
        status, data = self.call("/api/v1/fatos?busca=cafe", method="POST", data={"id": 1})
        self.assertEqual(status, 400)
        self.assertEqual(data, {"error": "query_not_supported"})

    def test_get_fatos_lists_and_post_corrects_or_deletes(self):
        status, data = self.call("/api/v1/fatos")
        self.assertEqual(status, 200)
        self.assertEqual(data["fatos"][0]["id"], 1)

        status, result = self.call("/api/v1/fatos", method="POST",
                                   data={"id": 1, "texto": "gosta de chá"})
        self.assertEqual(status, 200)
        self.assertEqual(result["fato"]["texto"], "gosta de chá")

        status, result = self.call("/api/v1/fatos", method="POST", data={"id": 1})
        self.assertEqual(status, 200)
        self.assertEqual(result["apagado"], 1)
        self.assertEqual(self.runtime.fatos_apagados, [1])

    def test_personalidade_info_and_previa_expose_the_new_panel(self):
        status, data = self.call("/api/v1/personalidade")
        self.assertEqual(status, 200)
        self.assertEqual(data["atual"]["jeito"], "equilibrado")
        self.assertEqual(data["jeitos"][0]["id"], "equilibrado")
        status, data = self.call("/api/v1/personalidade/previa")
        self.assertEqual(status, 200)
        self.assertIn("instrucao", data)

    def test_personalidade_accepts_jeito_usuario_and_saudacao(self):
        status, data = self.call("/api/v1/personalidade", method="POST", data={
            "perfil": "jarvis",
            "jeito": "mordomo",
            "usuario": {"nome": "Pedro", "idade": "32"},
            "saudacao": False,
        })
        self.assertEqual(status, 200)
        self.assertEqual(data["jeito"], "mordomo")
        self.assertFalse(data["saudacao"])
        self.assertEqual(self.runtime.personalidade_salva[-1]["usuario"]["nome"], "Pedro")

    def test_personalidade_rejects_unknown_keys_and_wrong_types(self):
        for corpo in (
            {"perfil": "ultron", "inventado": True},
            {"usuario": "não é objeto"},
            {"saudacao": 1},
            {"jeito": 3},
        ):
            status, erro = self.call("/api/v1/personalidade", method="POST", data=corpo)
            self.assertEqual(status, 400, corpo)
            self.assertEqual(erro["error"], "invalid_personalidade_payload")
        self.assertEqual(self.runtime.personalidade_salva, [])

    def test_personalidade_restaurar_requires_empty_payload(self):
        status, _ = self.call("/api/v1/personalidade/restaurar", method="POST", data={"x": 1})
        self.assertEqual(status, 400)
        status, _ = self.call("/api/v1/personalidade/restaurar", method="POST", data={})
        self.assertEqual(status, 200)
        self.assertEqual(self.runtime.personalidade_salva, [{"restaurar": True}])

    def test_unlock_info_requires_token_and_is_get_only(self):
        status, _ = self.call("/api/v1/unlock", use_token=False)
        self.assertEqual(status, 401)
        status, data = self.call("/api/v1/unlock")
        self.assertEqual(status, 200)
        self.assertFalse(data["session"]["desbloqueada"])
        self.assertIn("irreversiveis", data)
        status, _ = self.call("/api/v1/unlock", method="POST", data={"method": "hello"})
        self.assertEqual(status, 200)

    def test_unlock_payloads_are_strict(self):
        for corpo in ({}, {"method": "face"}, {"method": "hello", "pin": "1"},
                      {"method": "pin"}, {"method": "pin", "pin": ""},
                      {"method": "pin", "pin": "x" * 65},
                      {"method": "pin", "pin": 1234}):
            status, erro = self.call("/api/v1/unlock", method="POST", data=corpo)
            self.assertEqual(status, 400, corpo)
            self.assertEqual(erro["error"], "invalid_unlock_payload")
        self.assertEqual(self.runtime.pins, [])

    def test_unlock_returns_200_with_reason_when_verification_fails(self):
        status, data = self.call("/api/v1/unlock", method="POST", data={"method": "hello"})
        self.assertEqual(status, 200)
        self.assertEqual(data["error"], "hello_unavailable")
        status, data = self.call("/api/v1/unlock", method="POST",
                                 data={"method": "pin", "pin": "2468"})
        self.assertEqual(status, 200)
        self.assertEqual(data["error"], "pin_invalid")
        self.assertEqual(self.runtime.pins, ["2468"])

    def test_lock_requires_empty_payload(self):
        status, _ = self.call("/api/v1/lock", method="POST", data={"x": 1})
        self.assertEqual(status, 400)
        self.assertFalse(self.runtime.locked)
        status, data = self.call("/api/v1/lock", method="POST", data={})
        self.assertEqual(status, 200)
        self.assertEqual(data, {"locked": True})
        self.assertTrue(self.runtime.locked)

    def test_status_carries_the_session_flag(self):
        self.runtime.snapshot["session_desbloqueada"] = True
        status, data = self.call("/api/v1/status")
        self.assertEqual(status, 200)
        self.assertTrue(data["session_desbloqueada"])

    def test_unknown_route_and_internal_errors_are_safe(self):
        status, _ = self.call("/api/v1/unknown")
        self.assertEqual(status, 404)
        self.runtime.get_snapshot = lambda: (_ for _ in ()).throw(RuntimeError("secret traceback"))
        status, error = self.call("/api/v1/status")
        self.assertEqual(status, 500)
        self.assertNotIn("traceback", json.dumps(error).lower())
        self.assertNotIn("secret", json.dumps(error).lower())

    def test_server_rejects_non_loopback_bind_address(self):
        with self.assertRaises(ValueError):
            create_server(self.runtime, self.token, host="0.0.0.0")


    def test_get_skills_devolve_pendentes_com_corpo(self):
        status, corpo = self.call("/api/v1/skills")
        self.assertEqual(status, 200)
        self.assertEqual(corpo["pendentes"][0]["corpo"], "passo 1")

    def test_approve_aceita_nome_e_devolve_ok(self):
        status, corpo = self.call("/api/v1/skills/approve", "POST", {"nome": "b"})
        self.assertEqual(status, 200)
        self.assertTrue(corpo["ok"])
        self.assertEqual(self.runtime.skills_aprovadas, ["b"])

    def test_approve_rejeita_payload_com_campo_extra(self):
        status, _ = self.call("/api/v1/skills/approve", "POST", {"nome": "b", "x": 1})
        self.assertEqual(status, 400)
        self.assertEqual(self.runtime.skills_aprovadas, [])

    def test_approve_devolve_409_quando_ha_colisao(self):
        self.runtime.skills_aprovar = lambda nome: (_ for _ in ()).throw(ValueError("já existe"))
        status, corpo = self.call("/api/v1/skills/approve", "POST", {"nome": "b"})
        self.assertEqual(status, 409)
        self.assertEqual(corpo["error"], "conflict")

    def test_discard(self):
        status, _ = self.call("/api/v1/skills/discard", "POST", {"nome": "b"})
        self.assertEqual(status, 200)
        self.assertEqual(self.runtime.skills_descartadas, ["b"])


class RuntimeSkillsTests(unittest.TestCase):
    def setUp(self):
        self.runtime = DesktopRuntime.__new__(DesktopRuntime)

    def test_listar_vazio(self):
        with patch("skills.listar", return_value=[]), patch("skills.pendentes", return_value=[]):
            self.assertEqual(self.runtime.skills_listar(), {"skills": [], "pendentes": []})

    def test_aprovar_exige_confirmacao_e_devolve_slug(self):
        with patch("skills.aprovar", return_value="x") as m_apr:
            with self.assertRaises(PermissionError):
                self.runtime.skills_aprovar("x")
            self.assertEqual(m_apr.call_count, 0)

        rt = DesktopRuntime(start_voice=False)
        parar = threading.Event()

        def aprovar_uma():
            while not parar.is_set():
                for ev in rt.poll_events():
                    if ev.get("type") == "confirmation_request":
                        rt.answer_confirmation(
                            ev["request_id"], True, operation_digest=ev.get("operation_digest")
                        )
                        return
                parar.wait(0.01)

        with patch("skills.aprovar", return_value="x"):
            t = threading.Thread(target=aprovar_uma, daemon=True)
            t.start()
            res = rt.skills_aprovar("x")
            t.join(timeout=2)
        parar.set()
        self.assertEqual(res, {"ok": True, "slug": "x"})

    def test_aprovar_colisao_propaga_erro(self):
        rt = DesktopRuntime(start_voice=False)
        parar = threading.Event()

        def aprovar_uma():
            while not parar.is_set():
                for ev in rt.poll_events():
                    if ev.get("type") == "confirmation_request":
                        rt.answer_confirmation(
                            ev["request_id"], True, operation_digest=ev.get("operation_digest")
                        )
                        return
                parar.wait(0.01)

        with patch("skills.aprovar", side_effect=ValueError("já existe")):
            t = threading.Thread(target=aprovar_uma, daemon=True)
            t.start()
            with self.assertRaises(ValueError):
                rt.skills_aprovar("x")
            t.join(timeout=2)
        parar.set()

    def test_skills_http_rotas_rejeitam_nao_autenticado_slug_invalido_e_ciclo_real(self):
        import tempfile
        import skills

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "skills"
            pend = base / ".pendentes"
            with patch.object(skills, "BASE", base), \
                 patch.object(skills, "PENDENTES", pend), \
                 patch.object(skills, "USO", base / ".uso.json"):
                skills.invalidar()
                slug = skills.criar("Abrir Relatorio", "Abre relatorio", "pedir relatorio", "1. Abrir pasta")
                sessao.desbloquear("pin")
                rt = DesktopRuntime(start_voice=False)
                tok = "tok-" + "s" * 40
                server, url = create_server(rt, tok)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    def req_call(path, method="GET", body=None, token=tok):
                        headers = {}
                        if token is not None:
                            headers["X-ULTRON-Token"] = token
                        raw = None if body is None else json.dumps(body).encode()
                        if raw is not None:
                            headers["Content-Type"] = "application/json"
                        r = Request(url + path, data=raw, headers=headers, method=method)
                        try:
                            with urlopen(r, timeout=2) as resp:
                                return resp.status, json.loads(resp.read().decode())
                        except HTTPError as err:
                            data = err.read().decode()
                            err.close()
                            return err.code, json.loads(data) if data else {}

                    # Sem token -> 401
                    self.assertEqual(req_call("/api/v1/skills", token=None)[0], 401)
                    self.assertEqual(req_call("/api/v1/skills/approve", "POST", {"nome": slug}, token=None)[0], 401)

                    stop_resp = threading.Event()
                    modo_aprovacao = {"approved": False}

                    def responder_loop():
                        while not stop_resp.is_set():
                            for ev in rt.poll_events():
                                if ev.get("type") == "confirmation_request":
                                    req_call(
                                        "/api/v1/confirmations",
                                        "POST",
                                        {
                                            "request_id": ev["request_id"],
                                            "approved": modo_aprovacao["approved"],
                                            "operation_digest": ev.get("operation_digest"),
                                        },
                                    )
                            stop_resp.wait(0.01)

                    resp_thread = threading.Thread(target=responder_loop, daemon=True)
                    resp_thread.start()
                    try:
                        # Aprovação negada pelo usuário -> 403 action_denied e skill permanece pendente
                        st_neg, body_neg = req_call("/api/v1/skills/approve", "POST", {"nome": slug})
                        self.assertEqual(st_neg, 403)
                        self.assertEqual(body_neg["error"], "action_denied")
                        self.assertEqual(len(skills.pendentes()), 1)

                        modo_aprovacao["approved"] = True

                        # Traversal e identificador inexistente -> rejeitados
                        self.assertEqual(req_call("/api/v1/skills/approve", "POST", {"nome": "../evil"})[0], 409)
                        self.assertEqual(req_call("/api/v1/skills/discard", "POST", {"nome": "../evil"})[0], 400)
                        self.assertEqual(req_call("/api/v1/skills/approve", "POST", {"nome": "nao-existe"})[0], 409)
                        self.assertEqual(req_call("/api/v1/skills/discard", "POST", {"nome": 123})[0], 400)

                        # Listagem real devolve pendente com corpo e depois aprova
                        st, lista = req_call("/api/v1/skills")
                        self.assertEqual(st, 200)
                        self.assertEqual(len(lista["pendentes"]), 1)
                        self.assertEqual(lista["pendentes"][0]["slug"], slug)
                        st, ok_ap = req_call("/api/v1/skills/approve", "POST", {"nome": slug})
                        self.assertEqual(st, 200)
                        self.assertEqual(ok_ap, {"ok": True, "slug": slug})

                        # Dupla aprovação após já aprovada devolve 409 conflict
                        st, _ = req_call("/api/v1/skills/approve", "POST", {"nome": slug})
                        self.assertEqual(st, 409)

                        # Novo rascunho pode ser descartado
                        slug2 = skills.criar("Rascunho Temporario", "Tmp", "teste", "1. Nada")
                        st, ok_ds = req_call("/api/v1/skills/discard", "POST", {"nome": slug2})
                        self.assertEqual(st, 200)
                        self.assertEqual(ok_ds, {"ok": True})
                        _, final = req_call("/api/v1/skills")
                        self.assertEqual(final["pendentes"], [])
                        self.assertEqual([s["slug"] for s in final["skills"]], [slug])
                    finally:
                        stop_resp.set()
                        resp_thread.join(timeout=1)
                finally:
                    sessao.bloquear()
                    server.shutdown()
                    server.server_close()
                    thread.join(timeout=1)
                    skills.invalidar()


class Etapa3HttpRoutesTests(unittest.TestCase):
    def test_mobile_firewall_e_tarefas_aprovar_com_confirmacao_2threads_e_reason(self):
        import mobile_pairing
        import tarefas_longas

        sessao.desbloquear("pin")
        self.addCleanup(sessao.bloquear)
        rt = DesktopRuntime(start_voice=False)
        tok = "tok-" + "e" * 40
        server, url = create_server(rt, tok)
        srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
        srv_thread.start()
        try:
            def req_call(path, body=None):
                headers = {"X-ULTRON-Token": tok, "Content-Type": "application/json"}
                raw = json.dumps(body).encode("utf-8") if body is not None else b"{}"
                r = Request(url + path, data=raw, headers=headers, method="POST")
                try:
                    with urlopen(r, timeout=3) as resp:
                        return resp.status, json.loads(resp.read().decode("utf-8"))
                except HTTPError as err:
                    data = err.read().decode("utf-8")
                    err.close()
                    return err.code, json.loads(data) if data else {}

            # Payload não vazio é rejeitado antes de chegar ao runtime
            st_bad, body_bad = req_call("/api/v1/mobile/firewall", {"extra": True})
            self.assertEqual(st_bad, 400)
            self.assertEqual(body_bad["error"], "empty_payload_required")

            stop_resp = threading.Event()
            decisao = {"approved": False}

            def responder_loop():
                while not stop_resp.is_set():
                    for ev in rt.poll_events():
                        if ev.get("type") == "confirmation_request":
                            req_call(
                                "/api/v1/confirmations",
                                {
                                    "request_id": ev["request_id"],
                                    "approved": decisao["approved"],
                                    "operation_digest": ev.get("operation_digest"),
                                },
                            )
                    stop_resp.wait(0.01)

            resp_t = threading.Thread(target=responder_loop, daemon=True)
            resp_t.start()
            try:
                with patch.object(
                    mobile_pairing,
                    "garantir_firewall_windows",
                    return_value={"configured": True, "port": 8765},
                ) as m_fw:
                    st_den, body_den = req_call("/api/v1/mobile/firewall", {})
                    self.assertEqual(st_den, 403)
                    self.assertEqual(body_den["error"], "action_denied")
                    self.assertEqual(body_den["reason"], "user_cancelled")
                    self.assertEqual(m_fw.call_count, 0)

                    decisao["approved"] = True
                    st_ok, body_ok = req_call("/api/v1/mobile/firewall", {})
                    self.assertEqual(st_ok, 200)
                    self.assertTrue(body_ok["ok"])
                    self.assertEqual(m_fw.call_count, 1)

                decisao["approved"] = False
                with patch.object(
                    tarefas_longas,
                    "resolver_aprovacao",
                    return_value={"id": "abcdef123456", "status": "concluida"},
                ) as m_res, patch.object(tarefas_longas, "listar", return_value=[]), \
                     patch.object(tarefas_longas, "ativas_count", return_value=0), \
                     patch.object(tarefas_longas, "pendentes_aprovacao_count", return_value=0), \
                     patch.object(tarefas_longas, "ledger", return_value={}):
                    st_t_den, body_t_den = req_call(
                        "/api/v1/tarefas/aprovar",
                        {"id": "abcdef123456", "aprovada": True},
                    )
                    self.assertEqual(st_t_den, 403)
                    self.assertEqual(body_t_den["error"], "action_denied")
                    self.assertEqual(body_t_den["reason"], "user_cancelled")
                    self.assertEqual(m_res.call_count, 0)

                    decisao["approved"] = True
                    st_t_ok, body_t_ok = req_call(
                        "/api/v1/tarefas/aprovar",
                        {"id": "abcdef123456", "aprovada": True},
                    )
                    self.assertEqual(st_t_ok, 200)
                    self.assertEqual(body_t_ok["tarefa"]["id"], "abcdef123456")
                    self.assertEqual(m_res.call_count, 1)
            finally:
                stop_resp.set()
                resp_t.join(timeout=1)
        finally:
            sessao.bloquear()
            server.shutdown()
            server.server_close()
            srv_thread.join(timeout=1)


if __name__ == "__main__":
    unittest.main()
