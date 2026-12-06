"""Voz: fala (edge-tts, voz grave) e escuta (microfone + reconhecimento do Google, grátis)."""
from __future__ import annotations

import asyncio
import json
import collections
import glob
import math
import os
import queue
import re
import tempfile
import threading
import time
import uuid
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import numpy as np
import requests
from requests.adapters import HTTPAdapter
import sounddevice as sd
import speech_recognition as sr

import config
import latencia
import registro
import seguranca
from microphone_devices import resolve_input_device

try:
    import transcricao
except Exception:      # atualização parcial: sem o módulo, cai para o Google
    transcricao = None

try:
    import voz_nativa
except Exception:      # o Windows pode não ter PowerShell/System.Speech
    voz_nativa = None

# VAD opcional: webrtcvad quando instalado; caso contrário, um VAD simples em
# Python puro (energia nas bandas de voz humana + cruzamento por zero) que já
# é bem mais robusto que volume RMS sozinho.
try:
    import webrtcvad as _webrtcvad
    _VAD_DISPONIVEL = True
except Exception:
    _webrtcvad = None
    _VAD_DISPONIVEL = False

_VAD_FRAME_MS = 20          # frame de 20 ms (320 amostras a 16 kHz)
_VAD_AGRESSIVIDADE = 2      # 0 (permissivo) a 3 (restrito)
_VAD_VOZ_MIN_HZ = 300       # banda inferior da fala humana
_VAD_VOZ_MAX_HZ = 3400      # banda superior da fala humana


def _normalizar_pcm(pcm: bytes, alvo_rms=3000.0, pico_max=30000) -> bytes:
    """Normaliza o PCM int16 para o alvo de RMS, sem passar do pico.

    Fala baixa (RMS 100-200) chega ao STT no mesmo nível de uma fala normal;
    silêncio/ruído abaixo do limiar de energia fica intocado, para não
    transformar chiado em "fala".
    """
    if not pcm or len(pcm) < 2:
        return pcm
    amostras = np.frombuffer(pcm[:len(pcm) - len(pcm) % 2], dtype=np.int16)
    if amostras.size == 0:
        return pcm
    rms = float(np.sqrt(np.mean(amostras.astype(np.float32) ** 2)))
    limite = float(getattr(transcricao, "LIMITE_ENERGIA", 50.0)) if transcricao else 50.0
    if rms <= 0 or rms < limite:
        return pcm
    pico = float(np.max(np.abs(amostras.astype(np.float32)))) or 1.0
    ganho = min(alvo_rms / rms, pico_max / pico)
    if ganho == 1.0:
        return pcm
    saida = np.clip(amostras.astype(np.float32) * ganho, -32768, 32767)
    return saida.astype(np.int16).tobytes()


class _Vad:
    """Detecção de atividade de voz.

    Prefere webrtcvad quando instalado. Caso contrário, usa um VAD simples em
    Python puro: um frame é voz quando tem energia nas bandas da fala humana
    (300-3400 Hz) e padrão de cruzamento por zero compatível — muito mais
    robusto que volume RMS sozinho, que confunde silêncio com voz baixa.
    """

    def __init__(self, agressividade=_VAD_AGRESSIVIDADE):
        self.disponivel = _VAD_DISPONIVEL
        self._vad = None
        if self.disponivel:
            try:
                self._vad = _webrtcvad.Vad(agressividade)
            except Exception:
                self.disponivel = False
                self._vad = None
        self._frame = int(16000 * _VAD_FRAME_MS / 1000)  # 320 amostras

    def _energia_bandas_voz(self, quadro: np.ndarray) -> float:
        """Energia normalizada nas bandas de frequência da fala humana."""
        if quadro.size < self._frame:
            return 0.0
        janela = np.hanning(quadro.size)
        espectro = np.abs(np.fft.rfft(quadro.astype(np.float32) * janela))
        freqs = np.fft.rfftfreq(quadro.size, d=1 / 16000)
        mask = (freqs >= _VAD_VOZ_MIN_HZ) & (freqs <= _VAD_VOZ_MAX_HZ)
        if not mask.any():
            return 0.0
        total = float(espectro.sum()) or 1.0
        return float(espectro[mask].sum() / total)

    def _taxa_cruzamento_zero(self, quadro: np.ndarray) -> float:
        """Taxa de cruzamento por zero: voz tem padrão característico."""
        if quadro.size < 2:
            return 0.0
        sinais = np.sign(quadro.astype(np.float32))
        mudancas = np.where(sinais[:-1] * sinais[1:] < 0, 1, 0)
        return float(mudancas.sum()) / max(quadro.size - 1, 1)

    def is_speech(self, quadro: np.ndarray, sample_rate: int = 16000) -> bool:
        """True se o quadro parece fala humana."""
        quadro = np.asarray(quadro, dtype=np.int16).reshape(-1)
        if quadro.size != self._frame:
            # preenche/corta para o tamanho do frame
            if quadro.size < self._frame:
                quadro = np.pad(quadro, (0, self._frame - quadro.size))
            else:
                quadro = quadro[: self._frame]
        if self.disponivel and self._vad is not None:
            try:
                return bool(self._vad.is_speech(quadro.tobytes(), sample_rate))
            except Exception:
                pass
        # Fallback puro Python: energia em bandas de voz + ZCR.
        energia = self._energia_bandas_voz(quadro)
        zcr = self._taxa_cruzamento_zero(quadro)
        nivel = float(np.sqrt(np.mean(quadro.astype(np.float32) ** 2)))
        # Voz: energia nas bandas de fala, ZCR na faixa da voz (não muito baixa,
        # não muito alta) e nível acima de um ruído mínimo.
        return (
            energia > 0.25
            and 0.02 < zcr < 0.35
            and nivel > 60
        )


try:
    import afe as _afe
except Exception:
    _afe = None

_lock_fala = threading.RLock()
_parar = threading.Event()
_interrompido = threading.Event()
_ganchos_parada = []
_lock_ganchos = threading.Lock()
falando = threading.Event()   # ligado enquanto o ULTRON está falando (a interface mostra no orbe)


def registrar_gancho_parada(cb):
    with _lock_ganchos:
        if cb not in _ganchos_parada:
            _ganchos_parada.append(cb)


def remover_gancho_parada(cb):
    with _lock_ganchos:
        if cb in _ganchos_parada:
            _ganchos_parada.remove(cb)


def foi_interrompido() -> bool:
    return _interrompido.is_set()


def parar_fala():
    _parar.set()
    _interrompido.set()
    with _lock_ganchos:
        callbacks = list(_ganchos_parada)
    for cb in callbacks:
        try:
            cb()
        except Exception:
            pass


_SIGLAS_FALADAS = (
    (re.compile(r"\bU\.\s*L\.\s*T\.\s*R\.\s*O\.\s*N\.?", re.IGNORECASE), "Ultron"),
    (re.compile(r"\bJ\.\s*A\.\s*R\.\s*V\.\s*I\.\s*S\.?", re.IGNORECASE), "Jarvis"),
    (re.compile(r"\bV\.\s*I\.\s*S\.\s*[ÃA]\.\s*O\.?", re.IGNORECASE), "Visão"),
)


def limpar(texto):
    texto = re.sub(r"https?://\S+", "", texto)
    texto = re.sub(r"[*#_`>~|]", "", texto)
    for padrao, falado in _SIGLAS_FALADAS:
        texto = padrao.sub(falado, texto)
    return re.sub(r"\s+", " ", texto).strip()


_URL_VOZ_NUVEM = "https://api.fish.audio/v1/tts"
_sessao_nuvem = requests.Session()
_sessao_nuvem.mount("https://", HTTPAdapter(pool_connections=4, pool_maxsize=4))
_sessao_nuvem.mount("http://", HTTPAdapter(pool_connections=4, pool_maxsize=4))
PERFIS_VOZ_NUVEM = ("ultron", "jarvis", "visao")
_ATTR_VOZ_NUVEM_PERFIL = {
    "ultron": "VOZ_NUVEM_ID_ULTRON",
    "jarvis": "VOZ_NUVEM_ID_JARVIS",
    "visao": "VOZ_NUVEM_ID_VISAO",
}
_VOZ_NUVEM_IDS_ENV = {
    p: str(getattr(config, attr, "") or "").strip()
    for p, attr in _ATTR_VOZ_NUVEM_PERFIL.items()
}


def _perfil_ativo() -> str:
    try:
        import personalidade
        perfil = str((personalidade.carregar() or {}).get("perfil") or "").strip().lower()
        if perfil in PERFIS_VOZ_NUVEM:
            return perfil
    except Exception:
        pass
    return "ultron"


def id_voz_nuvem_ativo(perfil: str | None = None) -> str:
    """Resolve o reference_id do Fish Audio conforme a personalidade ativa."""
    chave = str(perfil or _perfil_ativo()).strip().lower()
    attr = _ATTR_VOZ_NUVEM_PERFIL.get(chave)
    if attr:
        especifico = str(getattr(config, attr, "") or "").strip()
        if especifico:
            return especifico
    return str(getattr(config, "VOZ_NUVEM_ID", "") or "").strip()


def _sintetizar_nuvem(texto, arquivo):
    """Voz clonada no Fish Audio. Levanta exceção para o chamador cair no Edge."""
    reference_id = id_voz_nuvem_ativo()
    if not reference_id:
        raise ValueError("ID de voz na nuvem não configurado")
    resposta = _sessao_nuvem.post(
        _URL_VOZ_NUVEM,
        headers={"Authorization": f"Bearer {config.VOZ_NUVEM_CHAVE}",
                 "Content-Type": "application/json",
                 "model": config.VOZ_NUVEM_MODELO},
        json={"text": texto, "reference_id": reference_id, "format": "mp3"},
        timeout=(3.0, 8.0),
    )
    resposta.raise_for_status()
    if not resposta.content:
        raise ValueError("resposta de áudio vazia")
    Path(arquivo).write_bytes(resposta.content)


async def _sintetizar(texto, arquivo, emocao=registro.NEUTRO):
    if config.VOZ_NUVEM_CHAVE and id_voz_nuvem_ativo():
        try:
            await asyncio.to_thread(_sintetizar_nuvem, texto, arquivo)
            return
        except Exception as e:
            seguranca.log.warning(f"Voz clonada na nuvem falhou ({type(e).__name__}); usando Edge TTS.")
    import edge_tts
    # o delta é somado à voz do painel "Voz e Jeito", nunca a substitui
    rate, pitch = registro.aplicar_voz(emocao, config.VOZ_RATE, config.VOZ_PITCH)
    await edge_tts.Communicate(texto, config.VOZ, rate=rate, pitch=pitch).save(arquivo)


def _tocar(arquivo):
    import pygame
    if not pygame.mixer.get_init():
        pygame.mixer.init()
    pygame.mixer.music.load(arquivo)
    pygame.mixer.music.play()
    while pygame.mixer.music.get_busy() and not _parar.is_set():
        time.sleep(0.015)
    pygame.mixer.music.stop()
    pygame.mixer.music.unload()
    try:
        os.remove(arquivo)
    except OSError:
        pass


class ReprodutorPcmStream:
    """Reprodutor de áudio PCM16 mono em streaming de baixa latência (ex.: Gemini Live 24 kHz).

    Limpar/interromper descarta imediatamente os chunks pendentes (<15 ms) e libera
    o sinal `falando`, garantindo barge-in instantâneo.
    """

    def __init__(self, sample_rate: int = 24000, stream_factory=None):
        self.sample_rate = int(sample_rate)
        self._stream_factory = stream_factory
        self._fila: queue.Queue[bytes | None] = queue.Queue(maxsize=256)
        self._lock = threading.RLock()
        self._parar_ev = threading.Event()
        self._limpar_ev = threading.Event()
        self._stream = None
        self._thread: threading.Thread | None = None
        self._ativo = False
        self._ultimo_audio_ts = 0.0
        self.chunks_reproduzidos = 0

    @property
    def ativo(self) -> bool:
        return self._ativo and not self._parar_ev.is_set()

    def _abrir_stream(self):
        if self._stream_factory is not None:
            st = self._stream_factory(
                samplerate=self.sample_rate,
                channels=1,
                dtype="int16",
            )
            if hasattr(st, "start"):
                st.start()
            return st
        st = sd.RawOutputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="int16",
        )
        st.start()
        return st

    def _fechar_stream(self) -> None:
        with self._lock:
            st = self._stream
            self._stream = None
        if st is not None:
            for metodo in ("abort", "stop", "close"):
                fn = getattr(st, metodo, None)
                if callable(fn):
                    try:
                        fn()
                    except Exception:
                        pass

    def _loop(self) -> None:
        try:
            while not self._parar_ev.is_set():
                try:
                    chunk = self._fila.get(timeout=0.05)
                except queue.Empty:
                    if falando.is_set() and (time.monotonic() - self._ultimo_audio_ts) > 0.25:
                        falando.clear()
                    continue
                if chunk is None:
                    break
                if self._limpar_ev.is_set():
                    self._limpar_ev.clear()
                    continue
                if not chunk:
                    continue
                with self._lock:
                    if self._stream is None:
                        self._stream = self._abrir_stream()
                    st = self._stream
                falando.set()
                self._ultimo_audio_ts = time.monotonic()
                try:
                    st.write(chunk)
                    self.chunks_reproduzidos += 1
                except Exception:
                    self._fechar_stream()
        finally:
            falando.clear()
            self._fechar_stream()

    def iniciar(self) -> None:
        with self._lock:
            if self._ativo:
                return
            self._parar_ev.clear()
            self._limpar_ev.clear()
            self._ativo = True
            registrar_gancho_parada(self.limpar)
            self._thread = threading.Thread(
                target=self._loop,
                name="ultron-pcm-stream-out",
                daemon=True,
            )
            self._thread.start()

    def escrever(self, pcm_bytes: bytes) -> None:
        if not pcm_bytes or not self._ativo or self._parar_ev.is_set():
            return
        self._limpar_ev.clear()
        try:
            self._fila.put_nowait(bytes(pcm_bytes))
        except queue.Full:
            try:
                self._fila.get_nowait()
                self._fila.put_nowait(bytes(pcm_bytes))
            except queue.Empty:
                pass

    def limpar(self) -> None:
        """Descarta imediatamente todo o áudio pendente (chamado no barge-in)."""
        self._limpar_ev.set()
        while True:
            try:
                self._fila.get_nowait()
            except queue.Empty:
                break
        self._fechar_stream()
        falando.clear()

    def fechar(self) -> None:
        with self._lock:
            if not self._ativo:
                return
            self._ativo = False
            self._parar_ev.set()
        remover_gancho_parada(self.limpar)
        self.limpar()
        try:
            self._fila.put_nowait(None)
        except queue.Full:
            pass
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=1.5)
        self._thread = None


def _falar_offline(texto):
    import pyttsx3
    motor = pyttsx3.init()
    for v in motor.getProperty("voices"):
        if "pt" in (v.id + v.name).lower() or "portug" in v.name.lower():
            motor.setProperty("voice", v.id)
            break
    motor.setProperty("rate", 165)

    def _on_word(_name, _location, _length):
        if _parar.is_set():
            try:
                motor.stop()
            except Exception:
                pass

    try:
        motor.connect("started-word", _on_word)
    except Exception:
        pass
    motor.say(texto)
    motor.runAndWait()


def _frases(texto):
    """Divide em frases (juntando as muito curtas) para tocar a 1ª enquanto a 2ª ainda é gerada."""
    saida = []
    for p in re.split(r"(?<=[.!?])\s+", texto):
        if saida and len(saida[-1]) < 25:
            saida[-1] += " " + p
        else:
            saida.append(p)
    return saida


def falar_partes(partes, eco=0.3):
    """Fala frases conforme elas chegam (streaming da IA).

    Diferente de `falar(texto)`, `partes` é um iterável que pode BLOQUEAR: cada item
    é uma frase completa produzida pela IA. A síntese de cada frase roda em paralelo,
    então a 1ª toca enquanto as próximas ainda estão sendo geradas.
    Devolve o texto completo falado (útil para o histórico e para o painel).
    """
    with _lock_fala:
        _parar.clear()
        _interrompido.clear()
        t0 = time.perf_counter()
        turno_tts = latencia.atual()
        base = os.path.join(tempfile.gettempdir(), f"ultron_{os.getpid()}_{uuid.uuid4().hex[:6]}")
        fila, parou = queue.Queue(maxsize=4), threading.Event()
        completo = []
        tom = {"nome": registro.NEUTRO, "decidido": False}

        def _enfileirar(item_fila):
            while not parou.is_set() and not _parar.is_set():
                try:
                    fila.put(item_fila, timeout=0.1)
                    return True
                except queue.Full:
                    continue
            return False

        def produzir():
            indice = 0
            try:
                for bruto in partes:
                    if not tom["decidido"]:
                        # decidido UMA vez para a resposta inteira, no primeiro item
                        tom["nome"] = getattr(partes, "registro", registro.NEUTRO) or registro.NEUTRO
                        tom["decidido"] = True
                    if parou.is_set() or _parar.is_set():
                        break
                    for frase in _frases(str(bruto or "").strip()):
                        try:
                            import personalidade
                            frase = personalidade.filtrar_servilismo(frase)
                        except Exception:
                            pass
                        if not frase.strip():
                            continue
                        completo.append(frase)
                        arq = f"{base}_{indice}.mp3"
                        indice += 1
                        try:
                            asyncio.run(_sintetizar(frase, arq, tom["nome"]))
                        except Exception as e:
                            seguranca.log.warning(f"Voz online falhou ({e}); usando voz offline.")
                            pendentes = list(completo[indice - 1:])
                            for pendente in partes:
                                for f_rest in _frases(str(pendente or "").strip()):
                                    if f_rest.strip():
                                        completo.append(f_rest)
                                        pendentes.append(f_rest)
                            _enfileirar((None, " ".join(pendentes)))
                            return
                        if not _enfileirar((arq, frase)):
                            return
            finally:
                try:
                    fila.put(None, timeout=0.2)
                except queue.Full:
                    pass

        threading.Thread(target=produzir, daemon=True).start()
        primeira = True
        try:
            while True:
                item = fila.get()
                if item is None:
                    break
                arq, resto = item
                if arq is None:
                    falando.set()
                    try:
                        _falar_offline(resto)
                    except Exception as e2:
                        seguranca.log.error(f"Voz offline falhou: {e2}")
                    break
                if primeira:
                    seguranca.log.info(f"[tempo] 1º áudio {time.perf_counter() - t0:.1f}s")
                    latencia.marcar("t_primeiro_audio", turno=turno_tts)
                    latencia.finalizar_e_logar(turno_tts)
                    primeira = False
                    falando.set()
                _tocar(arq)
                if _parar.is_set():
                    break
        finally:
            falando.clear()
            parou.set()
            for sobra in glob.glob(base + "_*.mp3"):
                try:
                    os.remove(sobra)
                except OSError:
                    pass
        if completo and not _parar.is_set():
            time.sleep(eco)  # evita o microfone captar o eco
        return " ".join(completo)


def testar_microfone(segundos=1.5):
    """Mede o nível de entrada por alguns segundos. Não grava nem envia nada."""
    try:
        import sounddevice as sd
        import numpy as np
    except Exception:
        return {"ok": False, "erro": ERROS["sem_microfone"], "nivel": 0}
    try:
        dados = sd.rec(int(segundos * 16000), samplerate=16000, channels=1, dtype="int16")
        sd.wait()
        nivel = float(np.sqrt(np.mean(dados.astype(np.float32) ** 2)))
        return {"ok": nivel > 0, "nivel": int(nivel), "limiar_padrao": 400,
                "resumo": ("O microfone está captando áudio." if nivel > 20
                           else "O microfone respondeu, mas o nível está muito baixo. Aproxime-se ou aumente o ganho.")}
    except Exception as e:
        return {"ok": False, "erro": ERROS["sem_microfone"], "detalhe": type(e).__name__, "nivel": 0}


def testar_voz(texto=None):
    """Fala uma frase curta com a voz configurada para o perfil ativo (usa reserva se offline)."""
    if not texto:
        try:
            import personalidade
            rotulo = (personalidade.carregar().get("rotulo") or "U.L.T.R.O.N.").strip()
            limpo = rotulo.replace(".", "").upper()
            if limpo == "ULTRON":
                rotulo = "Ultron"
            elif limpo in ("VISÃO", "VISAO"):
                rotulo = "Visão"
        except Exception:
            rotulo = "Assistente"
        texto = f"{rotulo}, testes de voz concluídos."
    try:
        falar(texto, eco=0)
        return {"ok": True, "voz": voz_ativa()}
    except Exception as e:
        return {"ok": False, "erro": "Não consegui falar: a voz online e a reserva falharam.",
                "detalhe": type(e).__name__}


def falar(texto, eco=0.5, emocao=registro.NEUTRO):
    try:
        import personalidade
        texto = personalidade.filtrar_servilismo(str(texto or ""))
    except Exception:
        pass
    texto = limpar(texto)
    if not texto:
        return
    with _lock_fala:
        _parar.clear()
        _interrompido.clear()
        t0 = time.perf_counter()
        turno_tts = latencia.atual()
        frases = _frases(texto)
        base = os.path.join(tempfile.gettempdir(), f"ultron_{os.getpid()}_{uuid.uuid4().hex[:6]}")
        fila, parou = queue.Queue(), threading.Event()

        def produzir():
            for i, f in enumerate(frases):
                if parou.is_set() or _parar.is_set():
                    break
                arq = f"{base}_{i}.mp3"
                try:
                    asyncio.run(_sintetizar(f, arq, emocao))
                except Exception as e:
                    seguranca.log.warning(f"Voz online falhou ({e}); usando voz offline.")
                    fila.put((None, " ".join(frases[i:])))
                    return
                fila.put((arq, f))
            fila.put(None)

        threading.Thread(target=produzir, daemon=True).start()
        primeira = True
        try:
            while True:
                item = fila.get()
                if item is None:
                    break
                arq, resto = item
                if arq is None:
                    falando.set()
                    try:
                        _falar_offline(resto)
                    except Exception as e2:
                        seguranca.log.error(f"Voz offline falhou: {e2}")
                    break
                if primeira:
                    seguranca.log.info(f"[tempo] 1º áudio {time.perf_counter() - t0:.1f}s")
                    latencia.marcar("t_primeiro_audio", turno=turno_tts)
                    latencia.finalizar_e_logar(turno_tts)
                    primeira = False
                    falando.set()
                _tocar(arq)
                if _parar.is_set():
                    break
        finally:
            falando.clear()
            parou.set()
            for sobra in glob.glob(base + "_*.mp3"):   # arquivos gerados mas não tocados (parada)
                try:
                    os.remove(sobra)
                except OSError:
                    pass
        if not _parar.is_set():
            time.sleep(eco)  # evita o microfone captar o eco


# Erros de voz em português: o que houve e o que fazer (nada de mensagem técnica solta).
ERROS = {
    "sem_microfone": "Nenhum microfone disponível. Conecte um microfone ou escolha outra entrada em Ajustes › Voz.",
    "microfone_desconectado": "O microfone selecionado foi desconectado. Escolha outra entrada em Ajustes › Voz.",
    "sem_internet": "O reconhecimento de voz precisa de internet e ela parece estar fora. Os comandos escritos continuam funcionando.",
    "nao_entendi": "Não entendi a fala. Repita mais devagar ou escreva o comando.",
    "silencio": "Não ouvi nada. Fale mais perto do microfone.",
    "audio_falhou": "O microfone parou de enviar áudio. Vou tentar reiniciar a captura.",
    "calibracao": "Não consegui medir o ruído do ambiente. Vou seguir com o limiar padrão.",
}

VOZES_PT = [
    {"id": "pt-BR-AntonioNeural", "rotulo": "Antônio (masculina, grave)"},
    {"id": "pt-BR-FranciscaNeural", "rotulo": "Francisca (feminina)"},
    {"id": "pt-BR-ThalitaNeural", "rotulo": "Thalita (feminina, jovem)"},
    {"id": "pt-BR-BrendaNeural", "rotulo": "Brenda (feminina, calma)"},
    {"id": "pt-BR-DonatoNeural", "rotulo": "Donato (masculina)"},
    {"id": "pt-BR-FabioNeural", "rotulo": "Fábio (masculina)"},
    {"id": "pt-BR-GiovannaNeural", "rotulo": "Giovanna (feminina)"},
    {"id": "pt-BR-HumbertoNeural", "rotulo": "Humberto (masculina, madura)"},
    {"id": "pt-BR-JulioNeural", "rotulo": "Júlio (masculina)"},
    {"id": "pt-BR-LeilaNeural", "rotulo": "Leila (feminina)"},
    {"id": "pt-BR-LeticiaNeural", "rotulo": "Letícia (feminina)"},
    {"id": "pt-BR-ManuelaNeural", "rotulo": "Manuela (feminina)"},
    {"id": "pt-BR-NicolauNeural", "rotulo": "Nicolau (masculina)"},
    {"id": "pt-BR-ValerioNeural", "rotulo": "Valério (masculina)"},
    {"id": "pt-BR-YaraNeural", "rotulo": "Yara (feminina)"},
]


ARQUIVO_PREFERENCIAS = getattr(config, "DIR_DADOS", Path(__file__).resolve().parent / "dados") / "voz.json"


MODOS_VOZ = ("auto", "live", "classico")


def _vozes_nuvem_configuradas():
    """Estado atual dos IDs Fish Audio por perfil (config em memória/.env)."""
    saida = {}
    for p, attr in _ATTR_VOZ_NUVEM_PERFIL.items():
        val = str(getattr(config, attr, "") or _VOZ_NUVEM_IDS_ENV.get(p, "") or "").strip()
        saida[p] = val
    if not saida["ultron"]:
        saida["ultron"] = str(getattr(config, "VOZ_NUVEM_ID", "") or "").strip()
    return saida


def preferencias():
    """Preferências de voz salvas (voz, tom, velocidade, modo, barge_in_livre, vozes_nuvem). Padrão = .env."""
    modo_cfg = str(getattr(config, "VOZ_MODO", "auto") or "auto").strip().lower()
    base_nuvem = _vozes_nuvem_configuradas()
    base = {
        "voz": getattr(config, "VOZ", "pt-BR-AntonioNeural"),
        "pitch": getattr(config, "VOZ_PITCH", "-12Hz"),
        "rate": getattr(config, "VOZ_RATE", "+0%"),
        "modo": modo_cfg if modo_cfg in MODOS_VOZ else "auto",
        "barge_in_livre": bool(getattr(config, "VOZ_BARGE_IN_LIVRE", True)),
        "vozes_nuvem": base_nuvem,
    }
    try:
        salvo = json.loads(ARQUIVO_PREFERENCIAS.read_text(encoding="utf-8"))
        for chave, limite in (("voz", 64), ("pitch", 12), ("rate", 12)):
            if isinstance(salvo.get(chave), str) and salvo[chave].strip():
                base[chave] = salvo[chave].strip()[:limite]
        modo_salvo = salvo.get("modo")
        if isinstance(modo_salvo, str) and modo_salvo.strip().lower() in MODOS_VOZ:
            base["modo"] = modo_salvo.strip().lower()
        if isinstance(salvo.get("barge_in_livre"), bool):
            base["barge_in_livre"] = salvo["barge_in_livre"]
        nuvem_salva = salvo.get("vozes_nuvem")
        if isinstance(nuvem_salva, dict):
            for p in PERFIS_VOZ_NUVEM:
                if p in nuvem_salva and isinstance(nuvem_salva[p], str):
                    base_nuvem[p] = nuvem_salva[p].strip()[:128]
    except (OSError, ValueError, AttributeError):
        pass
    return base


def salvar_preferencias(valores):
    """Grava a escolha do usuário e passa a usá-la na hora."""
    atual = preferencias()
    for chave, limite in (("voz", 64), ("pitch", 12), ("rate", 12)):
        valor = valores.get(chave)
        if isinstance(valor, str) and valor.strip():
            atual[chave] = valor.strip()[:limite]
    modo = valores.get("modo")
    if isinstance(modo, str) and modo.strip().lower() in MODOS_VOZ:
        atual["modo"] = modo.strip().lower()
    if isinstance(valores.get("barge_in_livre"), bool):
        atual["barge_in_livre"] = valores["barge_in_livre"]
    nuvem_entrada = valores.get("vozes_nuvem")
    if isinstance(nuvem_entrada, dict):
        vozes_nuvem = dict(atual.get("vozes_nuvem") or _vozes_nuvem_configuradas())
        for p in PERFIS_VOZ_NUVEM:
            if p in nuvem_entrada:
                bruto = nuvem_entrada[p]
                limpo = str("" if bruto is None else bruto).strip()[:128]
                if any(c.isspace() for c in limpo):
                    raise ValueError("ID de voz Fish Audio não pode conter espaços.")
                vozes_nuvem[p] = limpo
        atual["vozes_nuvem"] = vozes_nuvem
    ARQUIVO_PREFERENCIAS.parent.mkdir(parents=True, exist_ok=True)
    ARQUIVO_PREFERENCIAS.write_text(json.dumps(atual, ensure_ascii=False, indent=2), encoding="utf-8")
    config.VOZ, config.VOZ_PITCH, config.VOZ_RATE = atual["voz"], atual["pitch"], atual["rate"]
    config.VOZ_MODO = atual["modo"]
    config.VOZ_BARGE_IN_LIVRE = atual["barge_in_livre"]
    if isinstance(atual.get("vozes_nuvem"), dict):
        for p, attr in _ATTR_VOZ_NUVEM_PERFIL.items():
            if p in atual["vozes_nuvem"]:
                setattr(config, attr, atual["vozes_nuvem"][p])
    return atual


def restaurar_preferencias():
    try:
        ARQUIVO_PREFERENCIAS.unlink()
    except FileNotFoundError:
        pass
    for p, attr in _ATTR_VOZ_NUVEM_PERFIL.items():
        setattr(config, attr, _VOZ_NUVEM_IDS_ENV.get(p, ""))
    padrao = preferencias()
    config.VOZ_MODO = padrao["modo"]
    config.VOZ_BARGE_IN_LIVRE = padrao["barge_in_livre"]
    return padrao


def _aplicar_preferencias_salvas():
    try:   # preferências salvas vencem o .env, mas nunca quebram a inicialização
        if not ARQUIVO_PREFERENCIAS.exists():
            return
        salvo = json.loads(ARQUIVO_PREFERENCIAS.read_text(encoding="utf-8"))
        if not isinstance(salvo, dict):
            return
        pref = preferencias()
        config.VOZ, config.VOZ_PITCH, config.VOZ_RATE = pref["voz"], pref["pitch"], pref["rate"]
        if pref.get("modo") in MODOS_VOZ:
            config.VOZ_MODO = pref["modo"]
        if isinstance(pref.get("barge_in_livre"), bool):
            config.VOZ_BARGE_IN_LIVRE = pref["barge_in_livre"]
        nuvem_salva = salvo.get("vozes_nuvem")
        if isinstance(nuvem_salva, dict):
            for p, attr in _ATTR_VOZ_NUVEM_PERFIL.items():
                if p in nuvem_salva and isinstance(nuvem_salva[p], str):
                    setattr(config, attr, nuvem_salva[p].strip()[:128])
    except Exception:
        pass


_aplicar_preferencias_salvas()


def vozes_disponiveis():
    """Catálogo conhecido do Edge TTS (online). A voz reserva local é o pyttsx3."""
    return [dict(v) for v in VOZES_PT]


def voz_ativa():
    perfil = _perfil_ativo()
    nuvem_id = id_voz_nuvem_ativo(perfil)
    chave_ok = bool(str(getattr(config, "VOZ_NUVEM_CHAVE", "") or "").strip())
    return {
        "id": getattr(config, "VOZ", "pt-BR-AntonioNeural"),
        "reserva": "pyttsx3 (local, sem internet)",
        "modo": getattr(config, "VOZ_MODO", "auto"),
        "barge_in_livre": bool(getattr(config, "VOZ_BARGE_IN_LIVRE", True)),
        "live_disponivel": bool(getattr(config, "CHAVES", {}).get("gemini")),
        "perfil": perfil,
        "nuvem_ativa": bool(chave_ok and nuvem_id),
        "nuvem_id": nuvem_id,
        "nuvem_chave_configurada": chave_ok,
        "nuvem_modelo": str(getattr(config, "VOZ_NUVEM_MODELO", "s2.1-pro-free") or "s2.1-pro-free"),
    }


class Ouvido:
    FS = 16000

    # Recalibração automática do limiar durante o uso.
    # Se passar esse tempo sem um comando reconhecido, ou se vários "não entendi"
    # seguidos acontecerem, o limiar de volume é reajustado ao ruído atual do
    # ambiente. Nunca recalibra enquanto o ULTRON está falando (não captura eco).
    RECALIBRAR_SEM_COMANDO_SEG = 300          # 5 minutos sem comando reconhecido
    MAX_NAO_ENTENDI_RECALIBRAR = 3            # não-entendi seguidos que disparam recalibração

    def __init__(self, device_index=None, device_id=None):
        self.rec = sr.Recognizer()
        self.limiar = getattr(config, "LIMIAR_VOZ", 0) or 400.0
        self._pausado = None  # threading.Event: quando ligado, o microfone é liberado
        self.capturando = threading.Event()  # ligado somente enquanto InputStream está aberto
        self.ultimo_erro = None
        self.ultimo_stt = None
        self.nivel_atual = 0.0
        self.device_index = device_index
        self.device_id = device_id
        self.device_generation = 0
        self.nativo_tentado = False
        self.nativo_ok = False
        self.rec.operation_timeout = 15
        self.vad = _Vad()
        # Estado da recalibração automática.
        self._ultimo_comando_ok = 0.0         # timestamp do último comando reconhecido
        self._nao_entendi_consecutivos = 0    # contador de "não entendi" seguidos
        self.afe = None
        self.ultimo_barge_in = None
        self.on_barge_in_extra = None
        if _afe is not None and getattr(config, "AFE_ATIVO", True):
            try:
                self.afe = _afe.AudioFrontEnd(
                    falando_event=falando,
                    capturando_event=self.capturando,
                    on_barge_in=self._ao_barge_in,
                )
            except Exception:
                self.afe = None

    @property
    def pausado(self):
        return getattr(self, "_pausado", None)

    @pausado.setter
    def pausado(self, evento):
        self._pausado = evento
        afe = getattr(self, "afe", None)
        if afe is not None and evento is not None:
            afe.pausado_event = evento

    def _ao_barge_in(self, tipo: str, pcm) -> None:
        self.ultimo_barge_in = {"tipo": tipo, "ts": time.time(), "tem_pcm": bool(pcm)}
        parar_fala()
        extra = getattr(self, "on_barge_in_extra", None)
        if callable(extra):
            try:
                extra(tipo, pcm)
            except Exception:
                pass

    def registrar_consumidor_audio(self, cb) -> bool:
        afe = getattr(self, "afe", None)
        if afe is not None and hasattr(afe, "registrar_consumidor_audio"):
            afe.registrar_consumidor_audio(cb)
            return True
        return False

    def remover_consumidor_audio(self, cb) -> None:
        afe = getattr(self, "afe", None)
        if afe is not None and hasattr(afe, "remover_consumidor_audio"):
            afe.remover_consumidor_audio(cb)

    def preparar_afe(self) -> None:
        """Pré-carrega/baixa modelos do AFE na RAM sem abrir o microfone."""
        afe = getattr(self, "afe", None)
        if afe is not None:
            afe.iniciar_provisionamento()

    def iniciar_afe(self) -> None:
        """Abre a captura contínua e o loopback WASAPI (chamar apenas após desbloquear)."""
        afe = getattr(self, "afe", None)
        if afe is None:
            return
        idx = self._capture_device()
        afe.set_device(idx)
        afe.iniciar_captura(device_index=idx, on_barge_in=self._ao_barge_in)

    def parar_afe(self) -> None:
        afe = getattr(self, "afe", None)
        if afe is not None:
            afe.parar_captura()

    def set_device(self, device_index, device_id=None):
        self.device_index = device_index
        self.device_id = device_id
        self.device_generation += 1
        afe = getattr(self, "afe", None)
        if afe is not None:
            afe.set_device(device_index)

    def _capture_device(self):
        if self.device_id is not None:
            index = resolve_input_device(self.device_id)
            if index is None:
                raise RuntimeError("O microfone selecionado foi desconectado. Escolha outra entrada de áudio.")
            self.device_index = index
        if self.device_index == -1:
            raise RuntimeError("O microfone selecionado não está disponível. Escolha outra entrada de áudio.")
        return self.device_index

    def _preferir_nativo(self):
        """“sempre”: tenta o motor do Windows antes do Google."""
        return str(getattr(config, "VOZ_NATIVA", "auto")).lower() in ("sempre", "on", "1")

    def _nativo_disponivel(self):
        modo = str(getattr(config, "VOZ_NATIVA", "auto")).lower()
        if voz_nativa is None or modo in ("nunca", "off", "0"):
            return False
        if not getattr(self, "nativo_tentado", False):
            self.nativo_tentado = True
            try:
                self.nativo_ok = bool(voz_nativa.disponivel())
            except Exception:
                self.nativo_ok = False
            if self.nativo_ok:
                seguranca.log.info("Reconhecimento nativo do Windows disponível.")
        return bool(getattr(self, "nativo_ok", False))

    def _tentar_nativo(self, pcm):
        """Transcreve pelo motor do Windows. None quando não há motor ou fala."""
        if not pcm or not self._nativo_disponivel():
            return None
        try:
            texto = voz_nativa.reconhecer(pcm, self.FS)
        except Exception:
            return None
        if texto:
            self.ultimo_erro = None
            seguranca.log.info("[voz] reconhecimento nativo")
            return texto.strip() or None
        return None

    def _motor_escuta(self):
        """Motor principal: auto/groq (Groq grátis), google ou nativo."""
        motor = str(getattr(config, "VOZ_MOTOR", "auto") or "auto").strip().lower()
        return motor if motor in ("auto", "groq", "google", "nativo") else "auto"

    def _tentar_remoto(self, pcm):
        """Transcreve pela Groq. None quando não é remoto ou falhou de verdade.

        Também devolve o resultado quando a Groq conclui que não houve fala:
        nesse caso não vale gastar uma chamada no Google nem contar como
        "não entendi" (o silêncio não pede recalibração).
        """
        if transcricao is None or self._motor_escuta() not in ("auto", "groq"):
            return None
        try:
            resultado = transcricao.transcrever(pcm, self.FS)
        except Exception as erro:
            seguranca.log.warning(f"[stt] falha inesperada ({type(erro).__name__})")
            return None
        self.ultimo_stt = resultado
        if resultado.get("texto"):
            self.ultimo_erro = None
            confianca = (resultado.get("confianca") or {}).get("nivel") or "?"
            seguranca.log.info(
                f"[stt] groq {float(resultado.get('latencia') or 0):.2f}s conf={confianca}")
            return resultado
        if resultado.get("motivo") == "sem_fala":
            return resultado
        if resultado.get("erro"):
            seguranca.log.warning(f"[stt] Groq sem resultado ({resultado['erro']})")
        return None

    def calibrar(self):
        afe = getattr(self, "afe", None)
        if afe is not None and self.capturando.is_set():
            self.nivel_atual = float(getattr(afe, "nivel_atual", 0.0))
            ambiente = self.nivel_atual
            self.limiar = getattr(config, "LIMIAR_VOZ", 0) or max(300.0, ambiente * 3)
            self._ultimo_comando_ok = time.time()
            self._nao_entendi_consecutivos = 0
            return
        self.capturando.set()
        try:
            d = sd.rec(int(1.5 * self.FS), samplerate=self.FS, channels=1, dtype="int16",
                       device=self._capture_device())
            sd.wait()
        finally:
            self.capturando.clear()
        ambiente = float(np.sqrt(np.mean(d.astype(np.float32) ** 2)))
        self.limiar = getattr(config, "LIMIAR_VOZ", 0) or max(300.0, ambiente * 3)
        print(f"[mic] ruído ambiente {ambiente:.0f}, limiar {self.limiar:.0f}")
        # Uma calibração (manual ou automática) sempre reinicia os gatilhos, senão
        # o primeiro laço do uso recalibraria de novo logo após calibrar.
        self._ultimo_comando_ok = time.time()
        self._nao_entendi_consecutivos = 0

    def notificar_comando_reconhecido(self):
        """Chamado quando um comando é reconhecido com sucesso: reseta os gatilhos de recalibração."""
        self._ultimo_comando_ok = time.time()
        self._nao_entendi_consecutivos = 0

    def notificar_nao_entendido(self):
        """Chamado quando a fala não foi compreendida: após N seguidos, dispara recalibração."""
        self._nao_entendi_consecutivos += 1

    def precisa_recalibrar(self) -> bool:
        """True se o limiar deve ser reajustado ao ambiente atual."""
        if self._nao_entendi_consecutivos >= self.MAX_NAO_ENTENDI_RECALIBRAR:
            return True
        if time.time() - self._ultimo_comando_ok > self.RECALIBRAR_SEM_COMANDO_SEG:
            return True
        return False

    def recalibrar_se_necessario(self):
        """Recalibra o limiar se precisar, mas nunca enquanto o ULTRON está falando."""
        import voz as _voz  # falando é um atributo de módulo
        if getattr(self, "afe", None) is not None and getattr(self.afe, "modo_neural_ativo", False):
            return False
        if _voz.falando.is_set():
            return False
        if not self.precisa_recalibrar():
            return False
        self.calibrar()
        self._nao_entendi_consecutivos = 0
        self._ultimo_comando_ok = time.time()
        return True

    def _eh_voz(self, dados: np.ndarray, fator: float = 1.0) -> bool:
        """True se o bloco de áudio contém fala humana (VAD com fallback de volume)."""
        bloco = dados.reshape(-1)
        # 1) webrtcvad, quando instalado: detecção baseada no padrão de voz humana.
        if self.vad.disponivel and self.vad._vad is not None:
            frame = self.vad._frame
            votos = 0
            total = 0
            for ini in range(0, len(bloco) - frame + 1, frame):
                votos += 1 if self.vad.is_speech(bloco[ini:ini + frame]) else 0
                total += 1
            if total == 0:
                return False
            return votos >= max(1, total // 2)  # maioria dos frames de 20 ms é voz
        # 2) Fallback puro Python: energia nas bandas da fala (300-3400 Hz) +
        #    taxa de cruzamento por zero compatível com voz. Muito mais robusto
        #    que volume RMS sozinho, que confunde qualquer som alto com fala.
        #    O nível mínimo vem do limiar calibrado: é isso que faz a
        #    recalibração automática valer alguma coisa quando a sala muda.
        energia = self.vad._energia_bandas_voz(bloco)
        zcr = self.vad._taxa_cruzamento_zero(bloco)
        nivel = float(np.sqrt(np.mean(bloco.astype(np.float32) ** 2)))
        # Fração do limiar calibrado que já conta como fala: 0.35 capta fala
        # normal a 30-50 cm sem disparar com ruído estável (0.5 era alto demais).
        fator_limiar = getattr(config, "LIMIAR_VOZ_FATOR", 0.35)
        return (
            energia > 0.25
            and 0.02 < zcr < 0.35
            and nivel > max(60.0, self.limiar * fator_limiar) * fator
        )

    def _gravar(self, espera, max_seg=15, silencio=None, min_voz=3, fator=1.0, gatilho=None):
        """Captura áudio. Com `gatilho` (Event), grava SÓ enquanto ele estiver ligado."""
        silencio = getattr(config, "SILENCIO_FIM", 0.6) if silencio is None else silencio
        if self.pausado is not None and self.pausado.is_set():
            return None
        bloco = int(self.FS * 0.1)
        fila = queue.Queue()
        pre = collections.deque(maxlen=4)
        quadros, falou, sil, voz_n = [], False, 0.0, 0
        ini = ini_fala = time.time()

        def cb(indata, frames, tempo, status):
            fila.put(indata.copy())

        manual = gatilho is not None
        try:
            self.capturando.set()
            with sd.InputStream(samplerate=self.FS, channels=1, dtype="int16", blocksize=bloco,
                                device=self._capture_device(), callback=cb):
                while True:
                    if manual and not gatilho.is_set():
                        break          # soltou a tecla: encerra e usa tudo o que já foi captado
                    if self.pausado is not None and self.pausado.is_set():
                        return None
                    try:
                        dados = fila.get(timeout=3)
                    except queue.Empty:
                        raise RuntimeError("o microfone parou de enviar áudio")
                    nivel = float(np.sqrt(np.mean(dados.astype(np.float32) ** 2)))
                    self.nivel_atual = nivel
                    agora = time.time()
                    if manual:
                        # segurar para falar: guarda tudo, sem depender de limiar/silêncio
                        quadros.append(dados)
                        falou = True
                        if agora - ini > max_seg:
                            break
                        continue
                    if self._eh_voz(dados, fator):
                        if not falou:
                            quadros, falou, ini_fala = list(pre), True, agora
                        sil, voz_n = 0.0, voz_n + 1
                        quadros.append(dados)
                    elif falou:
                        quadros.append(dados)
                        sil += 0.1
                        if sil >= silencio:
                            latencia.marcar("t_fim_fala", turno=latencia.iniciar_turno("voz"))
                            break
                    else:
                        pre.append(dados)
                        if agora - ini > espera:
                            return None
                    if falou and agora - ini_fala > max_seg:
                        break
        finally:
            self.capturando.clear()
        if voz_n < min_voz:
            return None
        return _normalizar_pcm(np.concatenate(quadros).tobytes())

    def escutar_manual(self, limite=30.0):
        """Segurar para falar: grava enquanto `pedido_manual` estiver ligado.

        Devolve o texto reconhecido (None se nada foi dito ou se a escuta estava
        pausada). Nunca grava com a escuta pausada.
        """
        gatilho = getattr(self, "pedido_manual", None)
        if gatilho is None or (self.pausado is not None and self.pausado.is_set()):
            return None
        pcm = self._gravar(0.2, max_seg=limite, silencio=limite, min_voz=1, gatilho=gatilho)
        if not pcm:
            return None
        nativo_tentado = False
        if self._motor_escuta() == "nativo" or self._preferir_nativo():
            nativo = self._tentar_nativo(pcm)
            nativo_tentado = True
            if nativo:
                return nativo
        remoto = self._tentar_remoto(pcm)
        if remoto:
            if not remoto.get("texto"):
                return None
            return remoto["texto"]
        audio = sr.AudioData(pcm, self.FS, 2)
        t0 = time.perf_counter()
        try:
            texto = self.rec.recognize_google(audio, language="pt-BR")
            self.ultimo_erro = None
            seguranca.log.info(f"[tempo] reconhecimento de voz {time.perf_counter() - t0:.1f}s")
            return (texto or "").strip() or None
        except Exception as e:
            if not nativo_tentado:
                nativo = self._tentar_nativo(pcm)
                if nativo:
                    return nativo
            self.ultimo_erro = str(e)[:180]
            seguranca.log.warning(f"Reconhecimento manual falhou ({type(e).__name__})")
            return None

    def _capturar_pcm(self, espera=60, curto=False, exigir_wake=False):
        """Usa o AudioFrontEnd contínuo quando ativo; caso contrário, cai para _gravar."""
        afe = getattr(self, "afe", None)
        if afe is not None and not getattr(self, "_forcar_gravar_legado", False):
            silencio = getattr(config, "SILENCIO_FIM", 0.6)
            res = afe.aguardar_enunciado(
                espera=espera,
                silencio_fim=silencio,
                exigir_wake=exigir_wake,
                curto=curto,
            )
            self.nivel_atual = float(getattr(afe, "nivel_atual", 0.0))
            if res.get("erro"):
                self.ultimo_erro = res["erro"]
            return res.get("pcm"), {
                "wake_detectado": bool(res.get("wake_detectado")),
                "comando_direto": bool(res.get("comando_direto")),
            }
        if curto:
            pcm = self._gravar(espera, max_seg=5, silencio=0.7, min_voz=2, fator=0.8)
        else:
            pcm = self._gravar(espera)
        return pcm, {"wake_detectado": False, "comando_direto": False}

    def escutar_detalhado(self, espera=60, exigir_wake=False):
        """Como escutar(), mas devolve todas as interpretações (para confirmar incerteza).

        Retorna {"texto": str|None, "alternativas": [str], "erro": str|None,
                 "confianca": dict|None}. Nada aqui executa ação: quem decide é o núcleo.
        """
        def _com_meta(d: dict) -> dict:
            if meta.get("wake_detectado") or meta.get("comando_direto"):
                d["wake_detectado"] = bool(meta.get("wake_detectado"))
                d["comando_direto"] = bool(meta.get("comando_direto"))
            return d

        pcm, meta = self._capturar_pcm(espera=espera, curto=False, exigir_wake=exigir_wake)
        if not pcm:
            return _com_meta({"texto": None, "alternativas": [], "erro": None, "confianca": None})
        nativo_tentado = False
        if self._motor_escuta() == "nativo" or self._preferir_nativo():
            nativo = self._tentar_nativo(pcm)
            nativo_tentado = True
            if nativo:
                latencia.marcar("t_fim_stt")
                return _com_meta({"texto": nativo, "alternativas": [nativo], "erro": None,
                                  "confianca": None})
        remoto = self._tentar_remoto(pcm)
        if remoto:
            texto = remoto.get("texto")
            if not texto:
                # Silêncio confirmado pela Groq: nada para o Google acrescentar.
                return _com_meta({"texto": None, "alternativas": [], "erro": None,
                                  "confianca": remoto.get("confianca")})
            latencia.marcar("t_fim_stt")
            return _com_meta({"texto": texto,
                              "alternativas": remoto.get("alternativas") or [texto],
                              "erro": None,
                              "confianca": remoto.get("confianca")})
        audio = sr.AudioData(pcm, self.FS, 2)
        try:
            r = self.rec.recognize_google(audio, language="pt-BR", show_all=True)
            alternativas = []
            if isinstance(r, dict):
                for alt in r.get("alternative", []):
                    frase = (alt.get("transcript") or "").strip()
                    if frase and frase not in alternativas:
                        alternativas.append(frase)
            self.ultimo_erro = None
            if alternativas:
                latencia.marcar("t_fim_stt")
            return _com_meta({"texto": alternativas[0] if alternativas else None,
                              "alternativas": alternativas[:3], "erro": None, "confianca": None})
        except sr.UnknownValueError:
            self.ultimo_erro = None
            return _com_meta({"texto": None, "alternativas": [], "erro": ERROS["nao_entendi"],
                              "confianca": None})
        except sr.RequestError:
            if not nativo_tentado:
                nativo = self._tentar_nativo(pcm)
                if nativo:
                    return _com_meta({"texto": nativo, "alternativas": [nativo], "erro": None,
                                      "confianca": None})
            self.ultimo_erro = ERROS["sem_internet"]
            return _com_meta({"texto": None, "alternativas": [], "erro": ERROS["sem_internet"],
                              "confianca": None})

    def escutar(self, espera=60, curto=False, exigir_wake=False):
        """Espera você falar. Devolve o texto (None se nada foi entendido).
        curto=True: modo para respostas rápidas como 'sim'/'não'; devolve uma LISTA de interpretações."""
        pcm, _meta = self._capturar_pcm(espera=espera, curto=curto, exigir_wake=exigir_wake)
        if not pcm:
            return None
        nativo_tentado = False
        if self._motor_escuta() == "nativo" or self._preferir_nativo():
            nativo = self._tentar_nativo(pcm)
            nativo_tentado = True
            if nativo:
                return [nativo] if curto else nativo
        remoto = self._tentar_remoto(pcm)
        if remoto:
            texto = remoto.get("texto")
            if not texto:
                return None
            latencia.marcar("t_fim_stt")
            return [texto] if curto else texto
        audio = sr.AudioData(pcm, self.FS, 2)
        t0 = time.perf_counter()
        try:
            if curto:
                r = self.rec.recognize_google(audio, language="pt-BR", show_all=True)
                alts = [a.get("transcript", "") for a in r.get("alternative", [])] if isinstance(r, dict) else []
                self.ultimo_erro = None
                if alts:
                    latencia.marcar("t_fim_stt")
                return alts or None
            texto = self.rec.recognize_google(audio, language="pt-BR")
            self.ultimo_erro = None
            if texto:
                latencia.marcar("t_fim_stt")
            seguranca.log.info(f"[tempo] reconhecimento de voz {time.perf_counter() - t0:.1f}s")
            return texto
        except sr.UnknownValueError:
            self.ultimo_erro = None
            return None
        except sr.RequestError as e:
            if not nativo_tentado:
                nativo = self._tentar_nativo(pcm)
                if nativo:
                    return [nativo] if curto else nativo
            self.ultimo_erro = f"Reconhecimento de voz indisponível: {e}"
            seguranca.log.warning(f"Reconhecimento de voz falhou: {e}")
            print("[voz] Falha no reconhecimento (internet?)")
            return None
