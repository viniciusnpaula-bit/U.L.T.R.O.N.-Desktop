"""Testes para o worker de segundo plano vigilancia_processos.py."""
from unittest.mock import patch
import vigilancia_processos


def test_vigilancia_processos_iniciar_e_parar():
    watcher = vigilancia_processos.VigilanciaProcessos()
    assert watcher.ativo is False
    watcher.iniciar()
    assert watcher.ativo is True
    st = watcher.status()
    assert st["ativo"] is True
    watcher.parar()
    assert watcher.ativo is False


def test_vigilancia_processos_pausa_quando_sessao_bloqueada():
    watcher = vigilancia_processos.VigilanciaProcessos()
    with patch("sessao.esta_desbloqueada", return_value=False), \
         patch("processos_ops.encerrar_processos_travados") as mock_travados:
        watcher._executar_rotina_travados()
        mock_travados.assert_not_called()


def test_vigilancia_processos_executa_em_modo_consultivo_quando_desbloqueada():
    watcher = vigilancia_processos.VigilanciaProcessos()
    with patch("sessao.esta_desbloqueada", return_value=True), \
         patch("processos_ops.carregar_config_bloco2", return_value={"matar_travados_ativo": True}), \
         patch("processos_ops.encerrar_processos_travados", return_value={"encontrados": 2}) as mock_travados:
        watcher._executar_rotina_travados()
        mock_travados.assert_called_once_with(matar=False)
        assert "consultivo" in watcher.status()["ultimo_relatorio"]


def test_loop_processos_le_config_uma_vez_por_ciclo_e_espera_adaptativo():
    watcher = vigilancia_processos.VigilanciaProcessos()

    def fake_wait(timeout=None):
        watcher._parar_evento.set()
        return True

    with patch("sessao.esta_desbloqueada", return_value=True), \
         patch("processos_ops.carregar_config_bloco2", return_value={}) as mock_cfg, \
         patch.object(watcher, "_executar_rotina_janela_ativa"), \
         patch.object(watcher, "_executar_rotina_termica"), \
         patch.object(watcher, "_executar_rotina_energia"), \
         patch.object(watcher, "_executar_rotina_travados"), \
         patch.object(watcher, "_executar_rotina_abas"), \
         patch.object(watcher, "_executar_rotina_ram"), \
         patch.object(watcher._parar_evento, "wait", side_effect=fake_wait) as mock_wait:
        watcher._loop()
        mock_cfg.assert_called_once()
        mock_wait.assert_called_once()
        assert 2.0 <= mock_wait.call_args.kwargs["timeout"] <= 15.0


def test_loop_processos_nao_le_config_quando_sessao_bloqueada():
    watcher = vigilancia_processos.VigilanciaProcessos()

    def fake_wait(timeout=None):
        watcher._parar_evento.set()
        return True

    with patch("sessao.esta_desbloqueada", return_value=False), \
         patch("processos_ops.carregar_config_bloco2") as mock_cfg, \
         patch.object(watcher._parar_evento, "wait", side_effect=fake_wait) as mock_wait:
        watcher._loop()
        mock_cfg.assert_not_called()
        mock_wait.assert_called_once_with(timeout=5.0)


def test_rotinas_termica_e_energia_nao_abrem_powershell_nem_powercfg():
    import os
    watcher = vigilancia_processos.VigilanciaProcessos()
    cfg = {
        "protecao_termica_ativo": True,
        "protecao_termica_limite_celsius": 82,
        "plano_energia_ativo": True,
    }
    with patch("sessao.esta_desbloqueada", return_value=True), \
         patch("subprocess.run", side_effect=AssertionError("Não deve abrir subprocess.run em background")), \
         patch("subprocess.Popen", side_effect=AssertionError("Não deve abrir subprocess.Popen em background")):
        watcher._executar_rotina_termica(cfg)
        watcher._executar_rotina_energia(cfg)
        if os.name == "nt":
            import processos_ops
            guid = processos_ops._obter_plano_energia_ativo()
            assert isinstance(guid, str) and len(guid) >= 32
