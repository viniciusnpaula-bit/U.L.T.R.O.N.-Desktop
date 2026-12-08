"""Verificações locais sem executar comandos do usuário ou consultar serviços externos."""
import ast
import importlib.util
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent


def _executar(nome, verificacao):
    try:
        return nome, True, verificacao()
    except Exception as erro:
        return nome, False, f"Verificação indisponível ({type(erro).__name__})."


def _python():
    if sys.version_info < (3, 12):
        raise RuntimeError("Python 3.12 ou superior necessário.")
    return f"Python {sys.version_info.major}.{sys.version_info.minor} disponível."


def _dependencias():
    modulos = {
        "python-dotenv": "dotenv", "openai": "openai", "requests": "requests",
        "feedparser": "feedparser", "ddgs": "ddgs", "edge-tts": "edge_tts",
        "pygame-ce": "pygame", "pyttsx3": "pyttsx3", "SpeechRecognition": "speech_recognition",
        "sounddevice": "sounddevice", "numpy": "numpy", "pyautogui": "pyautogui",
        "pyperclip": "pyperclip", "psutil": "psutil", "send2trash": "send2trash",
        "keyboard": "keyboard", "python-telegram-bot": "telegram", "pillow": "PIL",
        "pystray": "pystray",
    }
    ausentes = []
    for pacote, modulo in modulos.items():
        try:
            disponivel = modulo in sys.modules or importlib.util.find_spec(modulo) is not None
        except (ImportError, ValueError):
            disponivel = False
        if not disponivel:
            ausentes.append(pacote)
    if ausentes:
        raise RuntimeError("Dependências ausentes: " + ", ".join(ausentes))
    return f"{len(modulos)} dependências verificadas sem importá-las ou chamar serviços."


def _configuracao():
    chaves = ("GEMINI_API_KEY", "GROQ_API_KEY", "NVIDIA_API_KEY", "OPENAI_API_KEY",
              "OPENROUTER_API_KEY", "MISTRAL_API_KEY", "DEEPSEEK_API_KEY",
              "CEREBRAS_API_KEY", "TOGETHER_API_KEY", "XAI_API_KEY")
    valores = {nome: os.environ.get(nome, "") for nome in chaves}
    env_candidatos = [BASE / ".env"]
    try:
        import config
        env_cfg = Path(getattr(config, "ARQUIVO_ENV", BASE / ".env"))
        if env_cfg not in env_candidatos:
            env_candidatos.append(env_cfg)
    except Exception:
        pass
    for arquivo in env_candidatos:
        if arquivo.is_file():
            from dotenv import dotenv_values
            valores.update({nome: valor or "" for nome, valor in dotenv_values(arquivo).items() if nome in chaves})
    # Chaves coladas pela interface ficam no cofre cifrado, não no .env.
    try:
        import cofre
        for nome in cofre.PROVEDORES:
            if cofre.obter(nome):
                valores[f"{nome.upper()}_API_KEY"] = "cofre"
    except Exception:
        pass
    quantidade = sum(bool(valores.get(nome)) for nome in chaves)
    if not quantidade:
        raise RuntimeError("Nenhuma chave de provedor configurada; valores nunca são exibidos.")
    return f"{quantidade} provedor(es) configurado(s); valores ocultos e sem teste de rede."


def _ferramentas():
    arquivo = BASE / "ferramentas.py"
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"), filename=str(arquivo))
    nomes = []
    for no in ast.walk(arvore):
        if not isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if any(isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id == "ferramenta"
               for d in no.decorator_list):
            nomes.append(no.name)
    if not nomes:
        raise RuntimeError("Nenhuma ferramenta declarada no registro.")
    return f"{len(nomes)} ferramenta(s) declarada(s); nenhuma foi executada."


def _api_local():
    import desktop_api
    from desktop_runtime import DesktopRuntime
    if not callable(desktop_api.create_server) or not callable(DesktopRuntime):
        raise RuntimeError("Módulos locais incompletos.")
    return "API autenticada e runtime carregáveis; nenhum servidor foi iniciado."


def _audio():
    import sounddevice as audio
    dispositivos = audio.query_devices()
    entradas = sum(int(item.get("max_input_channels", 0)) > 0 for item in dispositivos)
    saidas = sum(int(item.get("max_output_channels", 0)) > 0 for item in dispositivos)
    if not entradas:
        raise RuntimeError("Nenhuma entrada de áudio detectada.")
    if not saidas:
        raise RuntimeError("Nenhuma saída de áudio detectada.")
    return f"{entradas} entrada(s) e {saidas} saída(s) detectadas; sem gravar ou reproduzir áudio."


def _voz():
    disponiveis = []
    for modulo, nome in (("edge_tts", "voz online"), ("pyttsx3", "voz local"), ("speech_recognition", "reconhecimento")):
        try:
            if importlib.util.find_spec(modulo) is not None:
                disponiveis.append(nome)
        except (ImportError, ValueError):
            pass
    if not disponiveis:
        raise RuntimeError("Nenhum mecanismo de voz instalado.")
    return "Mecanismos instalados: " + ", ".join(disponiveis) + "; sem falar ou enviar áudio."


def _inicializacao():
    arquivos = (
        "desktop.py", "desktop_api.py", "desktop_runtime.py", "main.py", "cerebro.py",
        "ferramentas.py", "seguranca.py", "electron/package.json", "electron/main.js",
        "electron/preload.js", "electron/site/index.html",
    )
    ausentes = [nome for nome in arquivos if not (BASE / nome).is_file()]
    if ausentes:
        raise RuntimeError("Arquivos de inicialização ausentes: " + ", ".join(ausentes))
    return f"{len(arquivos)} arquivos de inicialização encontrados."


def diagnosticar():
    """Retorna verificações de configuração e disponibilidade sem ações externas."""
    verificacoes = (
        ("Python", _python), ("Dependências", _dependencias), ("Configuração", _configuracao),
        ("Registro de ferramentas", _ferramentas), ("API local", _api_local),
        ("Microfone e saída de áudio", _audio), ("Recursos de voz", _voz),
        ("Inicialização", _inicializacao),
    )
    return [_executar(nome, verificar) for nome, verificar in verificacoes]


def diagnosticar_estruturado(runtime=None) -> dict:
    """Retorna diagnóstico estruturado distinguindo componentes essenciais e integrações opcionais."""
    _ = runtime
    import sqlite3
    import config
    import seguranca

    def _item(item_id: str, nome: str, fn) -> dict:
        _, ok, detalhe = _executar(nome, fn)
        return {"id": item_id, "nome": nome, "ok": bool(ok), "detalhe": str(detalhe)}

    def _cofre_ok() -> str:
        import cofre
        if cofre._dpapi_disponivel():
            return "Cofre DPAPI + AES-256-GCM operacional no Windows."
        return "Cofre carregável (DPAPI indisponível fora do Windows)."

    def _sqlite_ok() -> str:
        db_path = Path(getattr(config, "ARQUIVO_BANCO", BASE / "dados" / "ultron.db"))
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=2.0)
        try:
            conn.execute("SELECT 1").fetchone()
        finally:
            conn.close()
        return f"Banco SQLite acessível em {db_path.name}."

    def _seguranca_ok() -> str:
        tem_pin = bool(seguranca.pin_configurado())
        hello_disp = False
        try:
            import biometria
            hello_disp = bool(biometria.disponivel().get("disponivel"))
        except Exception:
            hello_disp = False
        if not tem_pin and not hello_disp:
            raise RuntimeError("Configure um PIN ou Windows Hello para proteger o acesso.")
        metodos = []
        if hello_disp:
            metodos.append("Windows Hello")
        if tem_pin:
            metodos.append("PIN PBKDF2-SHA256")
        return "Autenticação ativa: " + " + ".join(metodos) + "."

    obrigatorios = [
        _item("python", "Runtime Python", _python),
        _item("dependencias", "Dependências essenciais", _dependencias),
        _item("cofre", "Cofre DPAPI", _cofre_ok),
        _item("sqlite", "Banco SQLite", _sqlite_ok),
        _item("seguranca", "Autenticação (Windows Hello ou PIN)", _seguranca_ok),
        _item("inicializacao", "Componentes Desktop", _inicializacao),
    ]

    def _opt_obsidian() -> str:
        import obsidian
        if obsidian.ativo():
            return "Vault Obsidian configurado e acessível."
        return "Não configurado (opcional)."

    def _opt_spotify() -> str:
        if getattr(config, "SPOTIFY_CLIENT_ID", "") or getattr(config, "SPOTIFY_ATIVADO", False):
            return "Credenciais Spotify configuradas."
        return "Não configurado (opcional)."

    def _opt_telegram() -> str:
        if getattr(config, "TELEGRAM_TOKEN", "") and getattr(config, "TELEGRAM_USER_ID", ""):
            return "Token e usuário do Telegram configurados."
        return "Não configurado (opcional)."

    def _opt_mobile() -> str:
        try:
            import mobile_pairing
            if mobile_pairing.tem_pareamento_ativo():
                return "Ponte Mobile LAN/Tailscale pareada."
        except Exception:
            pass
        return "Nenhum dispositivo mobile pareado (opcional)."

    ia_item = _item("ia", "Provedor de IA", _configuracao)
    audio_item = _item("audio", "Microfone e áudio (ou modo texto)", _audio)
    opcionais = [
        {**ia_item, "obrigatorio": False},
        {**audio_item, "obrigatorio": False},
        {**_item("obsidian", "Obsidian Vault", _opt_obsidian), "obrigatorio": False},
        {**_item("spotify", "Spotify", _opt_spotify), "obrigatorio": False},
        {**_item("telegram", "Telegram Bot", _opt_telegram), "obrigatorio": False},
        {**_item("mobile", "Mobile LAN/Tailscale", _opt_mobile), "obrigatorio": False},
    ]

    return {
        "obrigatorios": obrigatorios,
        "opcionais": opcionais,
        "ok_obrigatorios": all(i["ok"] for i in obrigatorios),
        "modo_diagnostico": not ia_item["ok"],
    }


def main():
    for nome, ok, detalhe in diagnosticar():
        print(f"[{'OK' if ok else 'ATENÇÃO'}] {nome}: {detalhe}")
    print("Diagnóstico local concluído. Nenhuma rede, captura, fala ou ação em aplicativos foi executada.")


if __name__ == "__main__":
    main()
