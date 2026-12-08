"""Cofre local para as chaves de API do ULTRON.

Por que existe: até aqui as chaves ficavam só no `.env` em texto puro. Este módulo
acrescenta um lugar seguro para colá-las pela interface, com estas regras:

  * cifradas com AES-GCM de 256 bits; a chave de criptografia é gerada pelo Windows
    (DPAPI do usuário) quando disponível e **nunca** sai da máquina;
  * gravadas em `dados/cofre.json` (fora do versionamento e fora do ZIP);
  * a interface **nunca** recebe a chave de volta: só o estado ("configurada",
    últimos 4 caracteres mascarados e de qual fonte veio);
  * o `.env` continua valendo. A ordem de precedência é
    `cofre → .env`, então quem já tem chave no `.env` não quebra nada;
  * a chave entra em memória só quando o provedor é usado, e todo log passa pelo
    `seguranca.redigir`, que mascara qualquer chave conhecida.

DPAPI é do próprio Windows (grátis, sem dependência): protege o arquivo contra
cópia para outro usuário/máquina. Se não estiver disponível (ex.: Linux/macOS ou
testes), o cofre cai para uma chave local em arquivo com permissão restrita e
**informa isso** no status — nunca finge que está protegido.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import threading
import time
from pathlib import Path

_RAIZ = Path(__file__).resolve().parent
try:
    import config as _cfg
    ARQUIVO = getattr(_cfg, "ARQUIVO_COFRE", getattr(_cfg, "DIR_DADOS", _RAIZ / "dados") / "cofre.json")
    ARQUIVO_CHAVE = getattr(_cfg, "ARQUIVO_CHAVE_COFRE", getattr(_cfg, "DIR_DADOS", _RAIZ / "dados") / ".cofre.chave")
except Exception:
    ARQUIVO = _RAIZ / "dados" / "cofre.json"
    ARQUIVO_CHAVE = _RAIZ / "dados" / ".cofre.chave"
_trava = threading.Lock()

PROVEDORES = ("gemini", "groq", "nvidia", "openai", "openrouter", "mistral",
              "deepseek", "cerebras", "together", "xai")
OUTROS = ("telegram_token", "telegram_uid")
# Credenciais de serviços que não são provedores de IA: e-mail (IMAP/SMTP), Spotify e Fish Audio.
SERVICOS = ("email_endereco", "email_senha", "spotify_client_id",
            "spotify_client_secret", "spotify_refresh", "voz_nuvem_chave")
CREDENCIAIS = PROVEDORES + OUTROS + SERVICOS
_INTERNOS = ("pin_hash",)
_ATRIBUTO = {"email_endereco": "EMAIL_ENDERECO", "email_senha": "EMAIL_SENHA",
             "spotify_client_id": "SPOTIFY_CLIENT_ID",
             "spotify_client_secret": "SPOTIFY_CLIENT_SECRET",
             "spotify_refresh": "SPOTIFY_REFRESH",
             "voz_nuvem_chave": "VOZ_NUVEM_CHAVE"}
NOMES = {
    "gemini": "Gemini", "groq": "Groq", "nvidia": "NVIDIA Build",
    "openai": "OpenAI", "openrouter": "OpenRouter", "mistral": "Mistral",
    "deepseek": "DeepSeek", "cerebras": "Cerebras", "together": "Together AI",
    "xai": "xAI (Grok)",
    "telegram_token": "Telegram (token do bot)", "telegram_uid": "Telegram (seu ID)",
    "email_endereco": "E-mail (endereço)", "email_senha": "E-mail (senha de app)",
    "spotify_client_id": "Spotify (client ID)", "spotify_client_secret": "Spotify (client secret)",
    "spotify_refresh": "Spotify (refresh token)",
    "voz_nuvem_chave": "Fish Audio (chave API)",
}
# Página oficial onde cada serviço mostra/cria a chave. O processo principal do
# Electron valida esta lista antes de abrir o navegador (nada de URL arbitrária).
LINKS = {
    "gemini": "https://aistudio.google.com/app/apikey",
    "groq": "https://console.groq.com/keys",
    "nvidia": "https://build.nvidia.com/settings/api-keys",
    "openai": "https://platform.openai.com/api-keys",
    "openrouter": "https://openrouter.ai/keys",
    "mistral": "https://console.mistral.ai/api-keys",
    "deepseek": "https://platform.deepseek.com/api_keys",
    "cerebras": "https://cloud.cerebras.ai/",
    "together": "https://api.together.xyz/settings/api-keys",
    "xai": "https://console.x.ai/",
    "telegram_token": "https://t.me/BotFather",
    "telegram_uid": "https://t.me/userinfobot",
    "email_endereco": "https://myaccount.google.com/apppasswords",
    "email_senha": "https://myaccount.google.com/apppasswords",
    "spotify_client_id": "https://developer.spotify.com/dashboard",
    "spotify_client_secret": "https://developer.spotify.com/dashboard",
    "spotify_refresh": "https://developer.spotify.com/dashboard",
    "voz_nuvem_chave": "https://fish.audio/app/api-keys",
}
ENTROPIA_LABEL = b"ULTRON-Cofre-v1"


class ChaveIndisponivel(RuntimeError):
    """A chave existe mas não pode ser lida. Nunca gerar outra por cima."""


AAD_DADOS = b"ultron-memoria-v1"
PREFIXO_DADOS = "v1:"
_chave_trava = threading.Lock()


# --------------------------------------------------------------------- DPAPI
# CryptProtectData exige protótipos explícitos: sem eles o ctypes não encontra a
# função com ponteiros de 64 bits (foi por isso que a primeira versão caía sempre
# para o modo "arquivo").
_ENTROPIA_DESCRICAO = "ULTRON-Cofre-v1"


def _dpapi(dados: bytes, proteger: bool) -> bytes | None:
    """CryptProtectData / CryptUnprotectData (Windows). None se indisponível."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p

        prototipo = [ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR, ctypes.c_void_p,
                     ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
        funcao = crypt32.CryptProtectData if proteger else crypt32.CryptUnprotectData
        funcao.restype = wintypes.BOOL
        funcao.argtypes = prototipo

        buffer = ctypes.create_string_buffer(dados, len(dados))
        entrada = DATA_BLOB(len(dados), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
        saida = DATA_BLOB()
        descricao = ctypes.c_wchar_p(_ENTROPIA_DESCRICAO) if proteger else None
        if not funcao(ctypes.byref(entrada), descricao, None, None, None, 0, ctypes.byref(saida)):
            return None
        try:
            return ctypes.string_at(saida.pbData, saida.cbData)
        finally:
            kernel32.LocalFree(ctypes.cast(saida.pbData, ctypes.c_void_p))
    except Exception:
        return None


def _chave_local(criar: bool = True) -> tuple[bytes, str]:
    """Chave de 32 bytes: via DPAPI (recomendado) ou arquivo restrito (reserva).

    `criar=False` nunca gera chave: histórico/credenciais existentes ficariam
    ilegíveis. Arquivo existente que não decifra também não é sobrescrito.
    """
    with _chave_trava:
        try:
            cifrada = ARQUIVO_CHAVE.read_bytes()
        except FileNotFoundError:
            cifrada = None
        except OSError as erro:
            raise ChaveIndisponivel("A chave local não pode ser lida.") from erro
        if cifrada:
            limpa = _dpapi(cifrada, proteger=False)
            if limpa and len(limpa) == 32:
                return limpa, "dpapi"
            if len(cifrada) == 32:          # modo reserva (sem DPAPI)
                return cifrada, "arquivo"
            raise ChaveIndisponivel("A chave local existe mas não pode ser decifrada.")
        if not criar:
            raise ChaveIndisponivel("A chave local não existe.")
        nova = os.urandom(32)
        ARQUIVO_CHAVE.parent.mkdir(parents=True, exist_ok=True)
        protegida = _dpapi(nova, proteger=True)
        if protegida:
            ARQUIVO_CHAVE.write_bytes(protegida)
            modo = "dpapi"
        else:
            ARQUIVO_CHAVE.write_bytes(nova)
            try:
                os.chmod(ARQUIVO_CHAVE, 0o600)
            except OSError:
                pass
            modo = "arquivo"
        return nova, modo


# ------------------------------------------------------------------- cifra
def _aesgcm():
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM


def _cifrar(texto: str) -> str:
    chave, _ = _chave_local(criar=True)
    iv = os.urandom(12)
    dados = _aesgcm()(chave).encrypt(iv, texto.encode("utf-8"), b"ultron-cofre")
    return base64.b64encode(iv + dados).decode("ascii")


def _decifrar(pacote: str) -> str:
    chave, _ = _chave_local(criar=False)
    cru = base64.b64decode(pacote.encode("ascii"))
    return _aesgcm()(chave).decrypt(cru[:12], cru[12:], b"ultron-cofre").decode("utf-8")


def cifrar_dados(texto: str) -> str:
    """Cifra o conteúdo do histórico; o prefixo v1: identifica o formato."""
    chave, _ = _chave_local(criar=True)
    iv = os.urandom(12)
    dados = _aesgcm()(chave).encrypt(iv, str(texto).encode("utf-8"), AAD_DADOS)
    return PREFIXO_DADOS + base64.b64encode(iv + dados).decode("ascii")


def decifrar_dados(pacote: str) -> str:
    """Decifra um pacote v1:; qualquer erro propaga (nunca devolve ciphertext)."""
    if not parece_cifrado(pacote):
        raise ValueError("Pacote de dados sem o prefixo esperado.")
    cru = base64.b64decode(pacote[len(PREFIXO_DADOS):].encode("ascii"), validate=True)
    if len(cru) < 12 + 16:
        raise ValueError("Pacote de dados truncado.")
    chave, _ = _chave_local(criar=False)
    return _aesgcm()(chave).decrypt(cru[:12], cru[12:], AAD_DADOS).decode("utf-8")


def parece_cifrado(texto) -> bool:
    return isinstance(texto, str) and texto.startswith(PREFIXO_DADOS)


def chave_disponivel() -> bool:
    try:
        _chave_local(criar=False)
        return True
    except ChaveIndisponivel:
        return False


def _ler() -> dict:
    try:
        dados = json.loads(ARQUIVO.read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else {}
    except (OSError, ValueError):
        return {}


def _gravar(dados: dict) -> None:
    ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
    ARQUIVO.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(ARQUIVO, 0o600)
    except OSError:
        pass


# ------------------------------------------------------------------- API
def mascarar(valor: str) -> str:
    if not valor:
        return ""
    if len(valor) <= 4:
        return "•" * len(valor)
    return "•" * max(4, len(valor) - 4) + valor[-4:]


def _esquecer_cache() -> None:
    """A chave mudou: o próximo comando precisa criar clientes novos."""
    try:
        aplicar_na_config()
    except Exception:
        pass
    try:
        _redacao_extra()
    except Exception:
        pass
    try:
        import cerebro
        cerebro.esquecer_clientes()
    except Exception:
        pass
    try:
        import spotify
        spotify._token = ""
        spotify._expira = 0.0
    except Exception:
        pass


def guardar(nome: str, valor: str) -> dict:
    """Guarda (ou substitui) uma credencial cifrada. Não devolve o valor."""
    if nome not in CREDENCIAIS:
        raise ValueError("Credencial desconhecida.")
    limpo = str(valor or "").strip()
    if nome == "email_senha":       # senha de app do Gmail vem em blocos de 4
        limpo = "".join(limpo.split())
    if not limpo:
        raise ValueError("A credencial está vazia.")
    if len(limpo) > 400:
        raise ValueError("Credencial longa demais.")
    if any(c.isspace() for c in limpo):
        raise ValueError("A credencial não pode conter espaços.")
    with _trava:
        dados = _ler()
        dados[nome] = {"valor": _cifrar(limpo), "em": time.time(), "dica": mascarar(limpo)}
        _gravar(dados)
    _esquecer_cache()
    return {"nome": nome, "dica": mascarar(limpo)}


def remover(nome: str) -> None:
    with _trava:
        dados = _ler()
        if nome in dados:
            dados.pop(nome, None)
            _gravar(dados)
            # a memória do processo também esquece
            if nome in PROVEDORES:
                import config
                config.CHAVES[nome] = ""
            elif nome == "telegram_token":
                import config
                config.TELEGRAM_TOKEN = ""
            elif nome in _ATRIBUTO:
                import config
                setattr(config, _ATRIBUTO[nome], "")
    _esquecer_cache()


def obter(nome: str) -> str:
    """Valor em claro — uso interno (provedor/telegram). Nunca expor por API."""
    dados = _ler().get(nome)
    if not isinstance(dados, dict) or "valor" not in dados:
        return ""
    try:
        return _decifrar(dados["valor"])
    except Exception:
        return ""


def status() -> dict:
    """O que a interface pode saber: configurado? de onde vem? qual o final?"""
    import config
    dados = _ler()
    try:
        _, modo = _chave_local(criar=True)
    except ChaveIndisponivel:
        modo = "indisponivel"
    itens = []
    for nome in CREDENCIAIS:
        guardado = dados.get(nome) if isinstance(dados.get(nome), dict) else None
        if nome in PROVEDORES:
            valor_env = config.CHAVES.get(nome, "")
        elif nome == "telegram_token":
            valor_env = config.TELEGRAM_TOKEN
        elif nome in _ATRIBUTO:
            valor_env = getattr(config, _ATRIBUTO[nome], "")
        else:
            valor_env = ""      # telegram_uid: o status só diz se está configurado
        do_env = bool(valor_env) or (nome == "telegram_uid" and bool(config.TELEGRAM_USER_ID))
        fonte = "cofre" if guardado else ("env" if do_env else None)
        dica = guardado.get("dica") if guardado else (mascarar(valor_env) if do_env else "")
        itens.append({"nome": nome, "rotulo": NOMES[nome], "configurada": bool(fonte),
                      "fonte": fonte, "dica": dica, "link": LINKS.get(nome, ""),
                      "testavel": nome in PROVEDORES})
    return {
        "itens": itens,
        "protecao": ("Windows DPAPI + AES-256-GCM" if modo == "dpapi"
                     else "AES-256-GCM com chave local (sem DPAPI neste sistema)" if modo == "arquivo"
                     else "indisponível — restaure dados/.cofre.chave"),
        "modo": modo,
        "arquivo": (str(ARQUIVO.relative_to(_RAIZ)) if ARQUIVO.is_relative_to(_RAIZ)
                    else ARQUIVO.name),
        "precedencia": "cofre → .env",
    }


def guardar_pin_hash(hash_str: str) -> None:
    """Armazena apenas o hash PBKDF2-SHA256 do PIN cifrado via DPAPI/AES-256-GCM."""
    limpo = str(hash_str or "").strip()
    if not limpo.startswith("pbkdf2_sha256$"):
        raise ValueError("Formato de hash de PIN inválido.")
    with _trava:
        dados = _ler()
        dados["pin_hash"] = {"valor": _cifrar(limpo), "em": time.time(), "interno": True}
        _gravar(dados)
    _esquecer_cache()


def obter_pin_hash() -> str:
    """Retorna o hash PBKDF2-SHA256 do PIN armazenado no cofre, ou vazio."""
    return obter("pin_hash")


def remover_pin_hash() -> None:
    """Remove o hash do PIN do cofre e da memória."""
    with _trava:
        dados = _ler()
        if "pin_hash" in dados:
            dados.pop("pin_hash", None)
            _gravar(dados)
    try:
        import config
        config.PIN_HASH = ""
    except Exception:
        pass
    _esquecer_cache()


def migrar_pin_legado() -> bool:
    """Migra ULTRON_PIN em texto claro do .env para PBKDF2-SHA256 cifrado no cofre DPAPI."""
    try:
        import config
        import seguranca
    except Exception:
        return False
    pin_texto = str(getattr(config, "PIN", "") or "").strip()
    if not pin_texto:
        return False
    if getattr(config, "PIN_HASH", "") or obter_pin_hash():
        config.PIN = ""
        return False
    if not (4 <= len(pin_texto) <= 64):
        config.PIN = ""
        return False
    try:
        hash_novo = seguranca.gerar_pin_hash(pin_texto)
        guardar_pin_hash(hash_novo)
        config.PIN_HASH = hash_novo
        config.PIN = ""
        seguranca.log.warning(
            "ULTRON_PIN legado migrado automaticamente para hash PBKDF2 no cofre DPAPI; "
            "remova ULTRON_PIN do arquivo .env."
        )
        return True
    except Exception:
        return False


def selo_hmac(dados: bytes) -> str:
    """Gera selo HMAC-SHA256 usando a chave local do cofre para integridade de estado."""
    import hmac as _hmac
    chave, _ = _chave_local(criar=True)
    return _hmac.new(chave, bytes(dados), "sha256").hexdigest()


def verificar_selo_hmac(dados: bytes, selo: str) -> bool:
    """Verifica selo HMAC-SHA256 contra a chave local do cofre."""
    import hmac as _hmac
    if not isinstance(selo, str) or len(selo) != 64:
        return False
    try:
        chave, _ = _chave_local(criar=False)
    except ChaveIndisponivel:
        return False
    esperado = _hmac.new(chave, bytes(dados), "sha256").hexdigest()
    return _hmac.compare_digest(esperado, selo.lower())


def aplicar_na_config() -> dict:
    """Passa as chaves do cofre para config em memória (chamado na inicialização)."""
    import config
    aplicadas = []
    for nome in PROVEDORES:
        valor = obter(nome)
        if valor:
            config.CHAVES[nome] = valor
            aplicadas.append(nome)
    token = obter("telegram_token")
    if token:
        config.TELEGRAM_TOKEN = token
        aplicadas.append("telegram_token")
    uid = obter("telegram_uid")
    if uid.isdigit():
        config.TELEGRAM_USER_ID = int(uid)
        aplicadas.append("telegram_uid")
    pin_h = obter_pin_hash()
    if pin_h and pin_h.startswith("pbkdf2_sha256$"):
        config.PIN_HASH = pin_h
        aplicadas.append("pin_hash")
    for nome, atributo in _ATRIBUTO.items():
        valor = obter(nome)
        if valor:
            setattr(config, atributo, valor)
            aplicadas.append(nome)
    return {"aplicadas": aplicadas}


def _redacao_extra() -> None:
    """Faz o redator de logs mascarar também o que está no cofre."""
    try:
        import seguranca
        valores = [obter(n) for n in CREDENCIAIS + _INTERNOS]
        seguranca.SEGREDOS_COFRE = tuple(v for v in valores if v and len(v) >= 4)
    except Exception:
        pass
