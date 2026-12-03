import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cerebro


class ErroHTTP(Exception):
    """Erro com o mesmo formato que o SDK expõe: status_code + headers."""

    def __init__(self, status, retry_after=None, texto=None):
        super().__init__(texto or f"HTTP {status}")
        self.status_code = status
        self.response = types.SimpleNamespace(
            headers={} if retry_after is None else {"retry-after": str(retry_after)})


class BackoffTests(unittest.TestCase):
    def setUp(self):
        cerebro.esquecer_clientes()

    def _config(self, **valores):
        padroes = {
            "IA_TENTATIVAS": 4,
            "IA_BACKOFF_BASE": 1.0,
            "IA_BACKOFF_TETO": 16.0,
            "IA_BACKOFF_JITTER": 0.0,
            "IA_TEMPO_MAX_PROVEDOR": 45.0,
            "IA_TEMPO_MAX_TOTAL": 60.0,
        }
        padroes.update(valores)
        return patch.multiple(cerebro.config, **padroes)

    def test_429_repete_com_espera_exponencial(self):
        chamadas, esperas = [], []

        def tentar():
            chamadas.append(1)
            if len(chamadas) < 3:
                raise ErroHTTP(429)
            return "ok"

        with self._config(), \
                patch.object(cerebro.time, "sleep", esperas.append), \
                patch.object(cerebro.random, "uniform", return_value=0.0):
            self.assertEqual(cerebro._com_backoff("groq", tentar), "ok")

        self.assertEqual(len(chamadas), 3)
        self.assertEqual(esperas, [1.0, 2.0])

    def test_erro_permanente_nao_repete_nem_dorme(self):
        chamadas = []

        def tentar():
            chamadas.append(1)
            raise ErroHTTP(401)

        with self._config(), patch.object(cerebro.time, "sleep") as dormir:
            with self.assertRaises(ErroHTTP):
                cerebro._com_backoff("groq", tentar)

        self.assertEqual(len(chamadas), 1)
        self.assertEqual(dormir.call_count, 0)

    def test_teto_limita_a_espera(self):
        with self._config():
            self.assertEqual(cerebro._espera(10), 16.0)

    def test_retry_after_tem_prioridade_e_respeita_o_teto(self):
        with self._config():
            self.assertEqual(cerebro._espera(0, retry_after=0.25), 0.25)
            self.assertEqual(cerebro._espera(0, retry_after=99), 16.0)

    def test_jitter_adiciona_ate_o_percentual_configurado(self):
        with self._config(IA_BACKOFF_JITTER=0.5), \
                patch.object(cerebro.random, "uniform", return_value=0.5):
            self.assertEqual(cerebro._espera(0), 1.5)

    def test_orcamento_de_tempo_interrompe_as_tentativas(self):
        chamadas = []

        def tentar():
            chamadas.append(1)
            raise ErroHTTP(429)

        with self._config(IA_TEMPO_MAX_PROVEDOR=1.0), \
                patch.object(cerebro.time, "sleep", lambda _s: None), \
                patch.object(cerebro.time, "monotonic", side_effect=[0.0, 5.0]):
            with self.assertRaises(ErroHTTP):
                cerebro._com_backoff("groq", tentar)

        self.assertEqual(len(chamadas), 1)

    def test_erros_transitorios_reconhecidos(self):
        self.assertTrue(cerebro._transitorio(ErroHTTP(429)))
        self.assertTrue(cerebro._transitorio(ErroHTTP(500)))
        self.assertTrue(cerebro._transitorio(ErroHTTP(503)))
        self.assertTrue(cerebro._transitorio(TimeoutError()))
        self.assertTrue(cerebro._transitorio(ConnectionError()))
        self.assertFalse(cerebro._transitorio(ErroHTTP(401)))
        self.assertFalse(cerebro._transitorio(ErroHTTP(400)))
        self.assertFalse(cerebro._transitorio(ErroHTTP(404)))

    def test_excecoes_reais_do_sdk_sao_transitorias(self):
        import openai

        # openai>=3 sanitiza request/response nos erros (_error_request/_error_response):
        # a fake precisa de headers, history e next_request, com request identico ao da resposta.
        def _resposta_fake(status):
            req = types.SimpleNamespace(headers={})
            return types.SimpleNamespace(status_code=status, headers={}, request=req,
                                         history=[], next_request=None)

        resposta429 = _resposta_fake(429)
        resposta500 = _resposta_fake(500)
        self.assertTrue(cerebro._transitorio(
            openai.RateLimitError("limite", response=resposta429, body=None)))
        self.assertTrue(cerebro._transitorio(
            openai.APITimeoutError(request=types.SimpleNamespace(headers={}))))
        self.assertTrue(cerebro._transitorio(
            openai.APIConnectionError(request=types.SimpleNamespace(headers={}))))
        self.assertTrue(cerebro._transitorio(
            openai.InternalServerError("erro", response=resposta500, body=None)))

    def test_retry_after_invalido_cai_no_exponencial(self):
        erro = ErroHTTP(429)
        erro.response.headers["retry-after"] = "not-a-number"

        with self._config(), patch.object(cerebro.random, "uniform", return_value=0.0):
            self.assertIsNone(cerebro._retry_after(erro))
            self.assertEqual(cerebro._espera(1, cerebro._retry_after(erro)), 2.0)

    def test_prazo_total_interrompe_antes_do_limite_do_provedor(self):
        chamadas = []

        def tentar():
            chamadas.append(1)
            raise ErroHTTP(429)

        with self._config(IA_TEMPO_MAX_PROVEDOR=45.0), \
                patch.object(cerebro.time, "sleep", lambda _s: None), \
                patch.object(cerebro.time, "monotonic", side_effect=[0.0, 0.5, 0.5]):
            with self.assertRaises(ErroHTTP):
                cerebro._com_backoff("groq", tentar, prazo=1.0)

        self.assertEqual(len(chamadas), 1)

    def test_log_de_retry_nao_vaza_texto_do_erro(self):
        def tentar():
            raise ErroHTTP(500, texto="segredo do usuário")

        with self._config(), \
                patch.object(cerebro.time, "sleep", lambda _s: None), \
                patch.object(cerebro.seguranca.log, "warning") as aviso:
            with self.assertRaises(ErroHTTP):
                cerebro._com_backoff("groq", tentar)

        self.assertTrue(aviso.called)
        self.assertIn("ErroHTTP 500", str(aviso.call_args))
        self.assertNotIn("segredo", str(aviso.call_args))

    def test_parada_de_emergencia_interrompe_o_backoff(self):
        chamadas = []

        def tentar():
            chamadas.append(1)
            raise ErroHTTP(429)

        cerebro.seguranca.parada.set()
        self.addCleanup(cerebro.seguranca.parada.clear)
        with self._config(), patch.object(cerebro.time, "sleep") as dormir:
            with self.assertRaises(ErroHTTP):
                cerebro._com_backoff("groq", tentar)

        self.assertEqual(len(chamadas), 1)
        self.assertEqual(dormir.call_count, 0)

    def test_cliente_desliga_retry_do_sdk(self):
        with patch.object(cerebro, "OpenAI") as construtor:
            cerebro.esquecer_clientes()
            cerebro._cliente("groq")

        self.assertEqual(construtor.call_args.kwargs["max_retries"], 0)


def resposta(texto="ok"):
    return types.SimpleNamespace(choices=[types.SimpleNamespace(
        message=types.SimpleNamespace(content=texto, tool_calls=[]))])


class ClienteFalso:
    def __init__(self, efeitos):
        self.efeitos = list(efeitos)
        self.chamadas = 0
        self.chat = types.SimpleNamespace(
            completions=types.SimpleNamespace(create=self.create))

    def create(self, **_kwargs):
        self.chamadas += 1
        efeito = self.efeitos.pop(0)
        if isinstance(efeito, Exception):
            raise efeito
        return resposta(efeito)


class ChamarTests(unittest.TestCase):
    def setUp(self):
        cerebro.esquecer_clientes()

    def _config(self):
        return patch.multiple(
            cerebro.config,
            IA_TENTATIVAS=4,
            IA_BACKOFF_BASE=1.0,
            IA_BACKOFF_TETO=16.0,
            IA_BACKOFF_JITTER=0.0,
            IA_TEMPO_MAX_PROVEDOR=45.0,
            IA_TEMPO_MAX_TOTAL=60.0,
            REASONING="",
        )

    def test_429_repete_no_mesmo_provedor_antes_de_trocar(self):
        cliente = ClienteFalso([ErroHTTP(429), ErroHTTP(500), "ok"])
        usados = []

        def obter(p):
            usados.append(p)
            return cliente

        with self._config(), \
                patch.object(cerebro, "_provedores_com_chave", return_value=["groq", "gemini"]), \
                patch.object(cerebro, "_cliente", side_effect=obter), \
                patch.object(cerebro.ferramentas, "schemas", return_value=[]), \
                patch.object(cerebro.time, "sleep", lambda _s: None):
            msg = cerebro._chamar([])

        self.assertEqual(msg.content, "ok")
        self.assertEqual(cliente.chamadas, 3)
        self.assertEqual(usados, ["groq", "groq", "groq"])

    def test_erro_permanente_troca_de_provedor(self):
        groq = ClienteFalso([ErroHTTP(401)])
        gemini = ClienteFalso(["ok"])
        mapa = {"groq": groq, "gemini": gemini}

        with self._config(), \
                patch.object(cerebro, "_provedores_com_chave", return_value=["groq", "gemini"]), \
                patch.object(cerebro, "_cliente", side_effect=lambda p: mapa[p]), \
                patch.object(cerebro.ferramentas, "schemas", return_value=[]), \
                patch.object(cerebro.time, "sleep", lambda _s: None):
            msg = cerebro._chamar([])

        self.assertEqual(msg.content, "ok")
        self.assertEqual(groq.chamadas, 1)
        self.assertEqual(gemini.chamadas, 1)

    def test_orcamento_total_impede_novo_provedor(self):
        cliente = ClienteFalso([])

        with patch.multiple(
                cerebro.config,
                IA_TENTATIVAS=4, IA_BACKOFF_BASE=1.0, IA_BACKOFF_TETO=16.0,
                IA_BACKOFF_JITTER=0.0, IA_TEMPO_MAX_PROVEDOR=45.0,
                IA_TEMPO_MAX_TOTAL=0.0, REASONING=""), \
                patch.object(cerebro, "_provedores_com_chave", return_value=["groq", "gemini"]), \
                patch.object(cerebro, "_cliente", return_value=cliente), \
                patch.object(cerebro.ferramentas, "schemas", return_value=[]):
            with self.assertRaises(RuntimeError):
                cerebro._chamar([])

        self.assertEqual(cliente.chamadas, 0)

    def test_404_de_modelo_descobre_e_repete(self):
        cliente = ClienteFalso([ErroHTTP(404, texto="404 model not found"), "ok"])

        with self._config(), \
                patch.object(cerebro, "_provedores_com_chave", return_value=["groq"]), \
                patch.object(cerebro, "_cliente", return_value=cliente), \
                patch.object(cerebro, "_descobrir_modelo", return_value="modelo-novo") as descobrir, \
                patch.object(cerebro.ferramentas, "schemas", return_value=[]):
            msg = cerebro._chamar([])

        self.assertEqual(msg.content, "ok")
        self.assertEqual(descobrir.call_count, 1)
        self.assertEqual(cerebro._escolhido["groq"], "modelo-novo")
        self.assertEqual(cliente.chamadas, 2)

    def test_reasoning_recusado_repete_sem_o_parametro(self):
        cliente = ClienteFalso([ErroHTTP(400, texto="reasoning_effort not supported"), "ok"])

        with patch.multiple(
                cerebro.config,
                IA_TENTATIVAS=4, IA_BACKOFF_BASE=1.0, IA_BACKOFF_TETO=16.0,
                IA_BACKOFF_JITTER=0.0, IA_TEMPO_MAX_PROVEDOR=45.0,
                IA_TEMPO_MAX_TOTAL=60.0,
                REASONING="low", MODELOS={"groq": "openai/gpt-oss-120b"}), \
                patch.object(cerebro, "_provedores_com_chave", return_value=["groq"]), \
                patch.object(cerebro, "_cliente", return_value=cliente), \
                patch.object(cerebro.ferramentas, "schemas", return_value=[]):
            msg = cerebro._chamar([])

        self.assertEqual(msg.content, "ok")
        self.assertIn("groq", cerebro._sem_reasoning)
        self.assertEqual(cliente.chamadas, 2)

    def test_404_sem_texto_e_410_descobrem_novo_modelo(self):
        for status, texto in ((404, "Error code: 404"), (410, "Error code: 410 Gone")):
            cerebro.esquecer_clientes()
            cliente = ClienteFalso([ErroHTTP(status, texto=texto), "ok"])
            with self._config(), \
                    patch.object(cerebro, "_provedores_com_chave", return_value=["gemini"]), \
                    patch.object(cerebro, "_cliente", return_value=cliente), \
                    patch.object(cerebro, "_descobrir_modelo", return_value="gemini-novo-modelo") as descobrir, \
                    patch.object(cerebro.ferramentas, "schemas", return_value=[]):
                msg = cerebro._chamar([])
            self.assertEqual(msg.content, "ok")
            self.assertEqual(descobrir.call_count, 1)
            self.assertEqual(cerebro._escolhido["gemini"], "gemini-novo-modelo")

    def test_402_openrouter_busca_modelo_gratis(self):
        cliente = ClienteFalso([ErroHTTP(402, texto="Error code: 402 - Payment Required"), "ok"])
        with self._config(), \
                patch.object(cerebro, "_provedores_com_chave", return_value=["openrouter"]), \
                patch.object(cerebro, "_cliente", return_value=cliente), \
                patch.object(cerebro, "_descobrir_modelo", return_value="openrouter/free") as descobrir, \
                patch.object(cerebro.ferramentas, "schemas", return_value=[]):
            msg = cerebro._chamar([])
        self.assertEqual(msg.content, "ok")
        self.assertEqual(descobrir.call_args.kwargs.get("apenas_gratis"), True)
        self.assertEqual(cerebro._escolhido["openrouter"], "openrouter/free")


class VisaoTests(unittest.TestCase):
    def setUp(self):
        cerebro.esquecer_clientes()

    def _config(self):
        return patch.multiple(
            cerebro.config,
            IA_TENTATIVAS=4,
            IA_BACKOFF_BASE=1.0,
            IA_BACKOFF_TETO=16.0,
            IA_BACKOFF_JITTER=0.0,
            IA_TEMPO_MAX_PROVEDOR=45.0,
            IA_TEMPO_MAX_TOTAL=60.0,
            MODELOS_VISAO={"gemini": "gemini-2.0-flash"},
        )

    def test_429_repete_no_mesmo_provedor_de_visao(self):
        cliente = ClienteFalso([ErroHTTP(429), "uma xícara"])

        with self._config(), \
                patch.object(cerebro, "_provedores_com_chave", return_value=["gemini"]), \
                patch.object(cerebro, "_cliente", return_value=cliente), \
                patch.object(cerebro.time, "sleep", lambda _s: None):
            texto = cerebro.descrever_imagem(b"jpeg", "o que é isto?")

        self.assertEqual(texto, "uma xícara")
        self.assertEqual(cliente.chamadas, 2)

    def test_404_de_modelo_de_visao_descobre_e_repete(self):
        cliente = ClienteFalso([ErroHTTP(404, texto="404 model not found"), "ok"])

        with self._config(), \
                patch.object(cerebro, "_provedores_com_chave", return_value=["gemini"]), \
                patch.object(cerebro, "_cliente", return_value=cliente), \
                patch.object(cerebro, "_descobrir_visao", return_value="visao-nova") as descobrir:
            texto = cerebro.descrever_imagem(b"jpeg", "o que é isto?")

        self.assertEqual(texto, "ok")
        self.assertEqual(descobrir.call_count, 1)
        self.assertEqual(cerebro._visao_escolhido["gemini"], "visao-nova")
        self.assertEqual(cliente.chamadas, 2)


def pedaco(texto):
    return types.SimpleNamespace(
        choices=[types.SimpleNamespace(delta=types.SimpleNamespace(content=texto))])


class StreamTests(unittest.TestCase):
    def setUp(self):
        cerebro.esquecer_clientes()

    def _config(self):
        return patch.multiple(
            cerebro.config,
            IA_TENTATIVAS=4,
            IA_BACKOFF_BASE=1.0,
            IA_BACKOFF_TETO=16.0,
            IA_BACKOFF_JITTER=0.0,
            IA_TEMPO_MAX_PROVEDOR=45.0,
            IA_TEMPO_MAX_TOTAL=60.0,
            REASONING="",
        )

    def _cliente(self, abrir):
        return types.SimpleNamespace(
            chat=types.SimpleNamespace(
                completions=types.SimpleNamespace(create=abrir)))

    def test_repete_quando_falha_antes_do_primeiro_pedaco(self):
        chamadas = []

        def abrir(**_kwargs):
            chamadas.append(1)
            if len(chamadas) == 1:
                raise TimeoutError()
            return iter([pedaco("Oi, senhor. ")])

        with self._config(), \
                patch.object(cerebro, "_cliente", return_value=self._cliente(abrir)), \
                patch.object(cerebro.time, "sleep", lambda _s: None):
            frases = list(cerebro._stream_frases([], "gemini"))

        self.assertEqual(chamadas, [1, 1])
        self.assertEqual(frases, ["Oi, senhor."])

    def test_prazo_total_impede_retry_do_stream(self):
        chamadas = []

        def abrir(**_kwargs):
            chamadas.append(1)
            raise TimeoutError()

        with patch.multiple(
                cerebro.config,
                IA_TENTATIVAS=4, IA_BACKOFF_BASE=1.0, IA_BACKOFF_TETO=16.0,
                IA_BACKOFF_JITTER=0.0, IA_TEMPO_MAX_PROVEDOR=45.0,
                IA_TEMPO_MAX_TOTAL=0.0, REASONING=""), \
                patch.object(cerebro, "_cliente", return_value=self._cliente(abrir)), \
                patch.object(cerebro.time, "sleep") as dormir:
            with self.assertRaises(TimeoutError):
                list(cerebro._stream_frases([], "gemini"))

        self.assertEqual(chamadas, [1])
        self.assertEqual(dormir.call_count, 0)

    def test_nao_repete_depois_do_primeiro_pedaco(self):
        chamadas = []

        def fluxo():
            yield pedaco("Um. ")
            raise TimeoutError()

        def abrir(**_kwargs):
            chamadas.append(1)
            return fluxo()

        with self._config(), \
                patch.object(cerebro, "_cliente", return_value=self._cliente(abrir)), \
                patch.object(cerebro.time, "sleep", lambda _s: None):
            gerador = cerebro._stream_frases([], "gemini")
            self.assertEqual(next(gerador), "Um.")
            with self.assertRaises(TimeoutError):
                next(gerador)

        self.assertEqual(chamadas, [1])


if __name__ == "__main__":
    unittest.main()
