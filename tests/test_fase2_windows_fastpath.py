"""Testes da Frente A (Fase 2): Fast-Path ampliado, WASAPI/Win32 honestos e zero 2ª volta LLM."""
from __future__ import annotations

import os
import sys
import types
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import audio_apps
import cerebro
import fast_path
import ferramentas
import ferramentas_apps
import personalidade


def test_fast_path_novas_rotas_e_bloqueios(monkeypatch):
    monkeypatch.setattr(ferramentas_apps, "buscar_no_cache", lambda _nome: (None, 0.0))

    assert fast_path.resolver("abra o spotify") == "abrir_app:Spotify"
    assert fast_path.resolver("feche o discord") == "fechar_app:Discord"
    assert fast_path.resolver("coloque o volume em 40%") == "volume_exato:40"
    assert fast_path.resolver("ajuste o volume do spotify em 25") == "volume_app:spotify:definir:25"
    assert fast_path.resolver("aumenta o volume do discord") == "volume_app:discord:aumentar:-1"
    assert fast_path.resolver("mute o chrome") == "volume_app:chrome:mutar:-1"
    assert fast_path.resolver("coloque o brilho em 70") == "brilho:70"
    assert fast_path.resolver("ative o modo escuro") == "modo_escuro:ligar"
    assert fast_path.resolver("desative o modo escuro") == "modo_escuro:desligar"
    assert fast_path.resolver("bloqueia a tela") == "bloquear_tela"
    assert fast_path.resolver("me lembre em 15 minutos de tirar o bolo") == "lembrete_rapido:15|tirar o bolo"
    assert fast_path.resolver("crie um timer de 10 min de foco") == "lembrete_rapido:10|foco"
    assert fast_path.resolver("quanto de ram esta usando") == "status_pc"

    # Compostos e perguntas abertas não são sequestrados pelo Fast-Path
    assert fast_path.resolver("abra o spotify e depois me explique como funciona") is None
    assert fast_path.resolver("por que o volume do pc esta baixo?") is None
    assert fast_path.resolver("feche o discord e toque musica") is None


def test_guardrail3_fast_path_nao_dispara_catalogo_sincrono(monkeypatch):
    chamou_catalogo = {"n": 0}

    def _boom(*_a, **_kw):
        chamou_catalogo["n"] += 1
        raise AssertionError("_catalogo sincrono nao deve rodar no Fast-Path")

    monkeypatch.setattr(ferramentas_apps, "_catalogo", _boom)
    with ferramentas_apps._cache_lock:
        cache_antigo = (dict(ferramentas_apps._cache_apps["dados"]), ferramentas_apps._cache_apps["t"])
        ferramentas_apps._cache_apps["dados"] = {}
        ferramentas_apps._cache_apps["t"] = 0.0

    try:
        # App fora de aliases com cache frio retorna None sem chamar _catalogo()
        assert fast_path.resolver("abre o photoshop") is None
        assert chamou_catalogo["n"] == 0

        # Com cache já aquecido em memória, resolve sem chamar _catalogo()
        with ferramentas_apps._cache_lock:
            ferramentas_apps._cache_apps["dados"] = {"photoshop": ("Photoshop", "arquivo", r"C:\ps.exe")}
            ferramentas_apps._cache_apps["t"] = 9999999999.0
        assert fast_path.resolver("abre o photoshop") == "abrir_app:Photoshop"
        assert chamou_catalogo["n"] == 0
    finally:
        with ferramentas_apps._cache_lock:
            ferramentas_apps._cache_apps["dados"] = cache_antigo[0]
            ferramentas_apps._cache_apps["t"] = cache_antigo[1]


@pytest.mark.parametrize(
    "chave,detalhe",
    [
        ("fechar_app", "Discord"),
        ("volume_exato", "40%"),
        ("volume_app", "Spotify"),
        ("brilho", "70%"),
        ("modo_escuro", "escuro"),
        ("bloquear_tela", ""),
        ("lembrete_rapido", "15 min"),
    ],
)
def test_confirmacoes_perfil_respeitam_tom_canone(monkeypatch, chave, detalhe):
    monkeypatch.setattr(personalidade.config, "NOME", "Núcleo", raising=False)

    msg_ultron = personalidade.confirmacao_perfil(chave, detalhe=detalhe, perfil="ultron")
    assert "senhor" not in msg_ultron.lower()
    assert msg_ultron

    msg_jarvis = personalidade.confirmacao_perfil(chave, detalhe=detalhe, perfil="jarvis")
    assert msg_jarvis

    msg_visao = personalidade.confirmacao_perfil(chave, detalhe=detalhe, perfil="visao")
    assert msg_visao
    assert len({msg_ultron, msg_jarvis, msg_visao}) >= 2


def test_guardrail2_definir_volume_mestre_com_clamp_e_unmute(monkeypatch):
    if sys.platform != "win32":
        pytest.skip("Teste WASAPI específico de Windows")

    chamadas = {"coinit": 0, "couninit": 0, "scalar": None, "mute": []}
    fake_ep = MagicMock()
    fake_ep.SetMasterVolumeLevelScalar.side_effect = lambda val, _guid: chamadas.__setitem__("scalar", val)
    fake_ep.SetMute.side_effect = lambda flag, _guid: chamadas["mute"].append(flag)

    fake_iface = MagicMock()
    fake_iface.QueryInterface.return_value = fake_ep
    fake_dev = MagicMock()
    fake_dev.Activate.return_value = fake_iface
    fake_enum = MagicMock()
    fake_enum.GetDefaultAudioEndpoint.return_value = fake_dev

    fake_comtypes = types.SimpleNamespace(
        CLSCTX_ALL=23,
        CoCreateInstance=lambda *_a, **_kw: fake_enum,
    )
    fake_ep_cls = SimpleNamespace(_iid_="iid-ep")
    monkeypatch.setitem(sys.modules, "comtypes", fake_comtypes)
    monkeypatch.setattr(audio_apps, "_construir_interfaces_wasapi", lambda: ("c", "i", None, None, None))
    monkeypatch.setattr(audio_apps, "_construir_endpoint_volume", lambda: fake_ep_cls)

    ole32_mock = SimpleNamespace(
        CoInitializeEx=lambda *_a: (chamadas.__setitem__("coinit", chamadas["coinit"] + 1) or 0),
        CoUninitialize=lambda: chamadas.__setitem__("couninit", chamadas["couninit"] + 1),
    )
    fake_windll = SimpleNamespace(ole32=ole32_mock)
    monkeypatch.setattr(audio_apps.ctypes, "windll", fake_windll, raising=False)

    assert audio_apps.definir_volume_mestre(140) == 100
    assert pytest.approx(chamadas["scalar"], rel=1e-4) == 1.0
    assert chamadas["mute"] == [0]
    assert chamadas["coinit"] == 1 and chamadas["couninit"] == 1

    chamadas["mute"].clear()
    assert audio_apps.definir_volume_mestre(-5) == 0
    assert chamadas["scalar"] == 0.0
    assert chamadas["mute"] == []  # 0% não força desmutar
    assert chamadas["coinit"] == 2 and chamadas["couninit"] == 2


def test_ajustar_volume_usa_wasapi_sem_pyautogui(monkeypatch):
    monkeypatch.setattr(audio_apps, "definir_volume_mestre", lambda n: max(0, min(100, int(n))))
    res = ferramentas.executar("ajustar_volume", {"nivel": 42}, lambda *_a: True, "texto")
    assert "42%" in res


def test_app_rodando_polling_curto_sem_sleep_1s(monkeypatch):
    sleeps = []
    monkeypatch.setattr(ferramentas.time, "sleep", lambda dt: sleeps.append(dt))

    proc_seq = [[], [SimpleNamespace(info={"name": "Spotify.exe"})]]

    def _iter(_attrs):
        return proc_seq.pop(0) if proc_seq else [SimpleNamespace(info={"name": "Spotify.exe"})]

    fake_psutil = SimpleNamespace(process_iter=_iter)
    orig_import = __import__

    def _mock_import(name, *a, **kw):
        if name == "psutil":
            return fake_psutil
        return orig_import(name, *a, **kw)

    monkeypatch.setattr("builtins.__import__", _mock_import)
    monkeypatch.setattr(ferramentas, "_janelas_visiveis", lambda: [])

    assert ferramentas._app_rodando(("Spotify", "arquivo", "C:/sp.exe"), "Spotify") is True
    assert sleeps == [0.1, 0.1]


def test_lancar_valida_executavel_ausente_e_falha_imediata(monkeypatch, tmp_path):
    faltante = tmp_path / "nao_existe.exe"
    with pytest.raises(FileNotFoundError):
        ferramentas_apps._lancar(("Fake", "arquivo", str(faltante)))

    existente = tmp_path / "quebra.exe"
    existente.write_bytes(b"MZ")

    class _FakeProc:
        def poll(self):
            return 1

    monkeypatch.setattr(ferramentas_apps.subprocess, "Popen", lambda *_a, **_kw: _FakeProc())
    monkeypatch.setattr(ferramentas_apps.time, "sleep", lambda _s: None)
    with pytest.raises(RuntimeError, match="encerrou imediatamente"):
        ferramentas_apps._lancar(("Quebra", "arquivo", str(existente)))


def test_guardrail1_win32_uac_erro5_e_shutdown_check(monkeypatch):
    if os.name != "nt":
        pytest.skip("Teste Win32 específico de Windows")

    import ctypes

    fake_user32 = SimpleNamespace(
        ShowWindow=SimpleNamespace(argtypes=None, restype=None),
        IsIconic=SimpleNamespace(argtypes=None, restype=None),
        PostMessageW=SimpleNamespace(argtypes=None, restype=None),
        LockWorkStation=SimpleNamespace(argtypes=None, restype=None),
    )
    fake_user32.ShowWindow = MagicMock(return_value=0)
    fake_user32.IsIconic = MagicMock(return_value=0)
    fake_user32.PostMessageW = MagicMock(return_value=0)
    fake_user32.LockWorkStation = MagicMock(return_value=0)

    win_dll_calls = []

    def _fake_win_dll(name, use_last_error=False):
        win_dll_calls.append((name, use_last_error))
        return fake_user32

    monkeypatch.setattr(ctypes, "WinDLL", _fake_win_dll)
    monkeypatch.setattr(ctypes, "set_last_error", lambda _e: None)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 5)
    monkeypatch.setattr(ferramentas, "_janelas_visiveis", lambda: [(1234, "Gerenciador de Tarefas", "Taskmgr.exe")])

    msg_fechar = ferramentas.executar("fechar_aplicativo", {"nome": "Taskmgr"}, lambda *_a: True, "texto")
    assert "Administrador" in msg_fechar or "UAC/UIPI" in msg_fechar

    msg_min = ferramentas.executar("minimizar_janelas", {}, lambda *_a: True, "texto")
    assert "UAC/UIPI" in msg_min

    msg_lock = ferramentas.executar("bloquear_tela", {}, lambda *_a: True, "texto")
    assert "código 5" in msg_lock
    assert win_dll_calls and all(use_err is True for _n, use_err in win_dll_calls)

    monkeypatch.setattr(
        ferramentas.subprocess,
        "run",
        lambda *_a, **_kw: SimpleNamespace(returncode=5, stderr="Acesso negado.", stdout=""),
    )
    msg_shut = ferramentas.executar("desligar_pc", {}, lambda *_a: True, "texto")
    assert "código 5" in msg_shut and "Acesso negado" in msg_shut


def test_cerebro_loop_pula_segunda_volta_para_ferramenta_direta(monkeypatch):
    chamar_calls = {"n": 0}
    monkeypatch.setattr(
        cerebro,
        "_chamar",
        lambda *_a, **_kw: chamar_calls.__setitem__("n", chamar_calls["n"] + 1),
    )
    monkeypatch.setattr(
        cerebro.ferramentas,
        "executar",
        lambda _nome, _args, _confirmar, _origem: "Volume ajustado para 40% via WASAPI.",
    )
    monkeypatch.setattr(cerebro.config, "NOME", "Núcleo", raising=False)
    monkeypatch.setattr(personalidade, "carregar", lambda: {"perfil": "ultron", "tratamento": "senhor"})

    tc = SimpleNamespace(
        id="call_vol",
        function=SimpleNamespace(name="ajustar_volume", arguments='{"nivel": 40}'),
    )
    primeira_msg = SimpleNamespace(content="", tool_calls=[tc])
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "volume em 40"}]

    resp = cerebro._loop(msgs, lambda *_a: True, "texto", primeira_msg=primeira_msg)
    assert chamar_calls["n"] == 0
    assert "40%" in resp
