"""Testes dos 3 novos recursos: follow-up sem wake-word, contexto vivo por perfil e capa de mídia SMTC."""
from __future__ import annotations

import base64
import datetime
import io
from types import SimpleNamespace

import pytest
from PIL import Image

import cerebro
import config
import contexto_vivo
import desktop_runtime
import main
import midia_windows


def test_resposta_espera_continuacao_e_janela_pergunta(monkeypatch):
    main.limpar_janela_seguimento()
    try:
        assert main.resposta_espera_continuacao("Quer que eu feche o Discord?") is True
        assert main.resposta_espera_continuacao("Qual você prefere, Spotify ou YouTube") is True
        assert main.resposta_espera_continuacao("Posso prosseguir") is True
        assert main.resposta_espera_continuacao("Volume ajustado para 40%.") is False

        monkeypatch.setattr(config, "JANELA_SEGUIMENTO", 15.0)
        monkeypatch.setattr(config, "JANELA_PERGUNTA", 45.0)

        main.estender_janela_seguimento("Você quer abrir a pasta agora?")
        assert main.aguardando_resposta_ativa() is True
        restante = main.janela_seguimento_restante()
        assert 35.0 <= restante <= 46.0

        main.limpar_janela_seguimento()
        main.estender_janela_seguimento("Feito.")
        assert main.aguardando_resposta_ativa() is False
        restante_curto = main.janela_seguimento_restante()
        assert 10.0 <= restante_curto <= 16.0
    finally:
        main.limpar_janela_seguimento()


def test_loop_voz_aceita_resposta_apos_pergunta_sem_wake_word(monkeypatch):
    import threading
    import voz

    main.limpar_janela_seguimento()
    stop_ev = threading.Event()
    chamadas_escuta = []
    comandos_cerebro = []

    respostas_audio = [
        {"texto": f"{main.fala.nome_despertar()} abra a calculadora", "alternativas": [], "erro": None, "wake_detectado": True},
        {"texto": "sim pode abrir agora", "alternativas": [], "erro": None, "wake_detectado": False},
    ]

    class _FakeOuvido:
        device_index = 0
        device_generation = 1
        pausado = None
        pedido_manual = None
        ultimo_erro = None

        def __init__(self, **_kw):
            pass

        def calibrar(self):
            pass

        def recalibrar_se_necessario(self):
            pass

        def escutar_detalhado(self, espera=60, exigir_wake=True):
            chamadas_escuta.append({"espera": espera, "exigir_wake": exigir_wake})
            if not respostas_audio:
                stop_ev.set()
                return {"texto": None, "alternativas": [], "erro": None}
            return respostas_audio.pop(0)

        def notificar_comando_reconhecido(self):
            pass

    def _fake_processar_stream(cmd, _confirmar, _origem):
        comandos_cerebro.append(cmd)
        if len(comandos_cerebro) == 1:
            return iter([]), lambda: "Encontrei duas opções. Qual você prefere?"
        stop_ev.set()
        return iter([]), lambda: "Calculadora aberta."

    monkeypatch.setattr(voz, "Ouvido", _FakeOuvido)
    monkeypatch.setattr(voz, "falar", lambda *_a, **_kw: None)
    monkeypatch.setattr(voz, "falar_partes", lambda *_a, **_kw: "")
    monkeypatch.setattr(main.personalidade, "saudacao_ao_abrir", lambda: False)
    monkeypatch.setattr(main.sessao, "estado", lambda: {"desbloqueada": True})
    monkeypatch.setattr(main.sessao, "tocar", lambda: None)
    monkeypatch.setattr(main.cerebro, "processar_stream", _fake_processar_stream)
    monkeypatch.setattr(main.cerebro, "interpretacao_incerta", lambda *_a, **_kw: {"confirmar": False})
    monkeypatch.setattr(main, "atalho_falar", lambda _ev: None)
    monkeypatch.setattr(main, "remover_atalhos", lambda: None)

    try:
        main.modo_voz(
            entrada_teclado=False,
            notificar_voz=False,
            stop_event=stop_ev,
        )
        assert comandos_cerebro == ["abra a calculadora", "sim pode abrir agora"]
        assert chamadas_escuta[0]["exigir_wake"] is True
        assert chamadas_escuta[1]["exigir_wake"] is False
    finally:
        main.limpar_janela_seguimento()


def test_contexto_vivo_horario_cooldown_e_perfis():
    contexto_vivo.resetar_estado()
    assert contexto_vivo.faixa_horaria(2) == "madrugada_tardia"
    assert contexto_vivo.faixa_horaria(6) == "amanhecer"
    assert contexto_vivo.faixa_horaria(10) == "manha"
    assert contexto_vivo.faixa_horaria(12) == "almoco"
    assert contexto_vivo.faixa_horaria(15) == "tarde"
    assert contexto_vivo.faixa_horaria(20) == "noite"
    assert contexto_vivo.faixa_horaria(23) == "fim_de_noite"

    madrugada = datetime.datetime(2026, 12, 6, 2, 20)
    bloco_jarvis = contexto_vivo.bloco_prompt(
        perfil_id="jarvis",
        agora=madrugada,
        midia={"title": "Segunda a Sexta", "artist": "Enzo Cello", "playing": True},
    )
    assert "[CONTEXTO SITUACIONAL]" in bloco_jarvis
    assert "02:20" in bloco_jarvis
    assert "Já não está um pouco tarde, senhor?" in bloco_jarvis
    assert "Segunda a Sexta" in bloco_jarvis

    # Imediatamente depois (cooldown), não repete micro-interação de madrugada
    bloco_seguinte = contexto_vivo.bloco_prompt(
        perfil_id="jarvis",
        agora=madrugada + datetime.timedelta(minutes=5),
    )
    assert "Micro-interação sugerida" not in bloco_seguinte

    # Em ULTRON durante madrugada (sem cooldown prévio): respeita proibição de "senhor"
    contexto_vivo.resetar_estado()
    bloco_ultron = contexto_vivo.bloco_prompt(perfil_id="ultron", agora=madrugada)
    assert "sem usar 'senhor'" in bloco_ultron

    # Retorno longo após 5h + carga alta dispara alerta discreto
    bloco_carga = contexto_vivo.bloco_prompt(
        perfil_id="visao",
        agora=madrugada + datetime.timedelta(hours=5),
        ram_percent=93.0,
    )
    assert "RAM em 93%" in bloco_carga


def test_cerebro_contexto_inclui_contexto_situacional(monkeypatch):
    contexto_vivo.resetar_estado()
    monkeypatch.setattr(cerebro.memoria, "bloco_contexto", lambda *_a, **_kw: "")
    monkeypatch.setattr(cerebro.obsidian, "contexto", lambda *_a, **_kw: "")
    monkeypatch.setattr(cerebro.memoria, "bloco_compromissos_proximos", lambda: "")
    monkeypatch.setattr(cerebro.aprendizado, "bloco_adaptativo", lambda: "")
    monkeypatch.setattr(cerebro.nuance, "instrucao", lambda _t: "")
    monkeypatch.setattr(midia_windows, "estado_atual", lambda: {"title": "Faixa Teste", "artist": "Artista", "playing": True})

    out = cerebro._contexto("olá")
    assert "[CONTEXTO SITUACIONAL]" in out
    assert "Faixa Teste — Artista" in out


def test_midia_windows_smtc_normaliza_capa_e_preserva_cache():
    buf = io.BytesIO()
    Image.new("RGBA", (512, 512), (217, 35, 50, 255)).save(buf, format="PNG")
    b64_png = base64.b64encode(buf.getvalue()).decode("ascii")

    estado1 = midia_windows.processar_payload_smtc(
        {
            "active": True,
            "title": "Segunda a Sexta",
            "artist": "Enzo Cello",
            "album": "Acústico",
            "status": "Playing",
            "app": "Spotify.exe",
            "thumbChanged": True,
            "contentType": "image/png",
            "thumbB64": b64_png,
        },
        agora=100.0,
    )
    assert estado1["title"] == "Segunda a Sexta"
    assert estado1["playing"] is True
    assert estado1["cover_data_url"].startswith("data:image/jpeg;base64,")

    # Mesmo título sem mudança de thumbnail mantém capa anterior
    estado2 = midia_windows.processar_payload_smtc(
        {
            "active": True,
            "title": "Segunda a Sexta",
            "artist": "Enzo Cello",
            "album": "Acústico",
            "status": "Paused",
            "app": "Spotify.exe",
            "thumbChanged": False,
            "thumbB64": "",
        },
        capa_anterior=estado1["cover_data_url"],
        agora=102.0,
    )
    assert estado2["playing"] is False
    assert estado2["cover_data_url"] == estado1["cover_data_url"]

    # Sem sessão ativa limpa capa e metadados
    estado3 = midia_windows.processar_payload_smtc({"active": False}, capa_anterior=estado1["cover_data_url"])
    assert estado3["title"] == ""
    assert estado3["cover_data_url"] == ""


def test_desktop_runtime_snapshot_expoe_midia_e_awaiting_reply(monkeypatch):
    rt = desktop_runtime.DesktopRuntime(start_voice=False)
    monkeypatch.setattr(
        midia_windows,
        "estado_atual",
        lambda: {
            "title": "Musica Teste",
            "artist": "Banda Teste",
            "album": "Album Teste",
            "playing": True,
            "status": "Playing",
            "app": "Spotify.exe",
            "cover_data_url": "data:image/jpeg;base64,AAAA",
            "updated_at": 123.0,
        },
    )
    rt._main = SimpleNamespace(
        pausado=SimpleNamespace(is_set=lambda: False),
        aguardando_resposta_ativa=lambda: True,
    )
    snap = rt.get_snapshot()
    assert snap["awaiting_reply"] is True
    assert snap["spotify_track"] == "Musica Teste"
    assert snap["spotify_artist"] == "Banda Teste"
    assert snap["spotify_playing"] is True
    assert snap["media_cover"] == "data:image/jpeg;base64,AAAA"
    assert snap["media_album"] == "Album Teste"
