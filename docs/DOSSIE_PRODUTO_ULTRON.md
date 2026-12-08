# Dossiê Técnico e Auditoria de Produto — U.L.T.R.O.N. Desktop (`v3.1.0`)

**Escopo auditado:** `ultron-repo` (Windows x64 Desktop + backend Python + shell Electron + instaladores/ferramentas), com verificação cruzada da ponte Mobile em `ultron-mobile` e `pasta para o antigravity/U.L.T.R.O.N.-Mobile`.  
**Modo da auditoria:** Somente leitura estática + execução da suíte de testes existente (nenhum código, teste ou configuração foi alterado).

---

### 1. O que o U.L.T.R.O.N. é (Identidade e Proposta Real)

#### Definição Técnica Objetiva
O **U.L.T.R.O.N. Desktop** (`com.ultron.desktop`, versão `3.1.0` em `electron/package.json`) é um assistente pessoal local-first exclusivo para **Windows x64** composto por:
1. **Um backend Python** (`desktop.py`, `desktop_runtime.py`, `main.py`, `cerebro.py`, `ferramentas.py`) que orquestra captura/DSP de áudio, transcrição (STT), síntese de fala (TTS), roteamento determinístico Zero-LLM (`fast_path.py`), loop agêntico multi-provedor com *function calling* (`cerebro.py`), memória cifrada em SQLite + Obsidian Markdown, automações Win32/OS (`ferramentas.py`, `disco_ops.py`, `processos_ops.py`) e um portão de risco/confirmação (`seguranca.py`, `permissoes.json`).
2. **Uma casca desktop Electron (`^45.1.0`)** que atua apenas como interface visual: janela principal (`1440x900`) com Modo Tático e Modo Foco, além de uma janela transparente *always-on-top* (`miniWindow`) alternável entre **Ilha Dinâmica** e **Orbe Flutuante**.
3. **Uma ponte opcional LAN/Tailscale (`mobile_api.py`, `mobile_bridge.py`)** via WebSocket RPC (`ultron-bridge/2.0`) e HTTP assinado com HMAC-SHA256 para pareamento com o cliente Flutter (`U.L.T.R.O.N. Mobile`) e controle opcional por bot single-user no Telegram (`telegram_bot.py`).

#### Fluxo Completo de Uso Desde a Abertura
1. **Lançamento nativo (`ULTRON.exe` -> `launcher.py`):**
   - No modo empacotado, o executável C# `ULTRON.exe` (`tools/ultron_launcher.cs`, 84.480 bytes) resolve o interpretador em `runtime/python/pythonw.exe` (ou `venv`/`.venv` em modo dev), isola `PATH` para `[runtime_dir, runtime_dir/Scripts, System32, WINDIR]`, define `PYTHONNOUSERSITE=1` e inicia `launcher.py` sem console.
   - `launcher.py` (flags `--doctor`/`--diagnostico`, `--texto`, `--bandeja`, `--instalar-inicio`, `--remover-inicio`) dispara `desktop.py` em processo destacado (`DETACHED_PROCESS | CREATE_NO_WINDOW`) e sonda TCP em `127.0.0.1:3900` por até 8,0 s (`_wait_for_api()`).
2. **Inicialização do Backend (`desktop.py` + `desktop_runtime.py`):**
   - `config.py` detecta o modo (`instalado`, `portatil` ou `desenvolvimento`), migra dados legados se instalado, lê `.env` (`DIR_CONFIG/.env` e `BASE/.env`) e aplica segredos do cofre cifrado (`cofre.aplicar_na_config()`).
   - `desktop.py:97-99` valida se há ao menos uma chave de IA configurada em `config.CHAVES`; caso contrário, exibe erro via `tkinter.messagebox.showerror` e encerra com código `1`.
   - Adquire lock de instância única na porta TCP `127.0.0.1:47653` (`main.instancia_unica()`), desativa QuickEdit e Efficiency Mode do Windows (`preparar_windows()`), registra o atalho global `HOTKEY_PARAR` (`ctrl+alt+x`) e inicia `telegram_bot` (se configurado).
   - `DesktopRuntime.start()` aquece em background o catálogo de apps (`ferramentas_apps`), inicia o monitor SMTC (`midia_windows.py`), conecta `AudioFrontEnd` (`afe.py`), inicia threads daemon (`_command_loop`, `_island_monitor_loop` a cada 0,5 s, `_session_monitor` a cada 5 s, `_speech_loop`, `_voice_loop`, `VigilanciaDisco`, `VigilanciaProcessos`), inicia `agendador.loop` (5 s), sobe `desktop_api.py` em `127.0.0.1:3900` (fallback porta `0`) com token aleatório de 43 chars (`secrets.token_urlsafe(32)`) e, se houver pareamento ativo, sobe `mobile_api.py` em `0.0.0.0:8765`.
   - `desktop.py` inicia o processo Electron passando `ULTRON_API_URL`, `ULTRON_API_TOKEN`, `ULTRON_ROOT` e `ULTRON_DATA_DIR` via variáveis de ambiente.
3. **Autenticação Local (`sessao.py` -> `#unlock`):**
   - A sessão nasce bloqueada em memória (`desbloqueada=False`).
   - A tela `#unlock` (`electron/site/src/unlock.js`) abre automaticamente com `stage.inert = true`. Ela solicita `getUserMedia({ video: true, audio: false })` **apenas para preview visual de câmera** (não há reconhecimento facial próprio no JavaScript nem no Python); antes de disparar o prompt do Windows Hello (`biometria.py` via WinRT `UserConsentVerifier`), o stream da webcam é encerrado para não conflitar com a biometria do SO.
   - Alternativamente, aceita PIN local (`POST /api/v1/unlock` `method="pin"`), validado contra `ULTRON_PIN_HASH` (PBKDF2-SHA256) ou `ULTRON_PIN` em texto plano, com bloqueio de 30 s após 5 falhas (`dados/sessao.json`).
4. **Boot Pós-Desbloqueio e Modos de Operação:**
   - Ao desbloquear, `#bootOverlay` (`boot-screen.js`) acompanha 4 estágios reais (`01 Núcleo`, `02 Cofre`, `03 Áudio AFE`, `04 Pronto`), com timeout de 12 s para retry ou bypass em modo texto.
   - **Modos de interface:** **Modo Tático** (cockpit de 3 colunas), **Modo Foco** (núcleo no canto + barra flutuante + palco adaptativo), **Mini-HUD** (Ilha Dinâmica 520×460 ou Orbe Flutuante), além de **Modo Texto CLI** (`launcher.py --texto` / `main.py --texto`) e **Modo Bandeja** (`--bandeja`).

> **Quebras reais registradas no fluxo de boot/auth:**
> - **Deadlock nos modos `--bandeja` e `python main.py` sem UI:** `main.py` só chama `_desbloquear_inicial()` em `modo_texto()` (`main.py:749-753`). Ao rodar `python main.py` ou `ULTRON.exe --bandeja`, `modo_voz()` nunca desbloqueia `sessao`, ficando preso em loop infinito publicando `"bloqueado"` (`main.py:444-450`), e `bandeja.py` não possui opção de desbloqueio.
> - **Sem fallback sem autenticação:** Se Windows Hello não estiver disponível e `ULTRON_PIN`/`ULTRON_PIN_HASH` não estiverem configurados, `unlock_pin` retorna `no_method_configured` e não há caminho de desbloqueio.
> - **Dissonância de porta no launcher:** `launcher.py:249` sonda apenas `127.0.0.1:3900`; se a porta `3900` estiver ocupada, `desktop_api.py` cai para porta efêmera `0`, fazendo o launcher esperar os 8 s completos.
> - **Contradição na documentação de primeiro uso:** `LEIA-ME.txt` afirma que sem chave de IA o painel abre normalmente, mas `desktop.py:97-99` aborta a inicialização com erro fatal.

#### Stack Completa
- **Linguagens:** Python (`3.12+` exigido em `diagnostico.py`/CI; `3.14.10` no runtime embarcado; `3.15.1` no `venv` local), JavaScript ES Modules & CommonJS, HTML5, CSS3, GLSL (WebGL2/WebGL1), C# (.NET Framework `csc.exe` para `ULTRON.exe`), Inno Setup (`.iss`), PowerShell e Batch.
- **Frameworks & Runtimes:** Electron `^45.1.0`, `electron-builder` `^26.0.12`, `http.server.ThreadingHTTPServer` (stdlib Python para desktop e mobile/WS RFC 6455 manual), Node test runner (`node --test`).
- **Bancos de Dados:** SQLite3 local em `dados/ultron.db` (tabelas `mensagens`, `fatos`, `lembretes`, `agenda`, `obsidian_md_index`, com campos cifrados via AES-256-GCM + DPAPI) e `dados/telemetria.db` (tabela `chamadas_ia`).
- **Áudio / Voz:** `sounddevice` (PortAudio), `pyaudiowpatch` (WASAPI loopback), `numpy`, `scipy` (DSP/resampling/HPF), `sherpa-onnx` (Silero VAD v5 + GTCRN denoiser), `vosk` (KWS local), `edge-tts`, `pygame-ce` (`pygame.mixer`), `pyttsx3` (SAPI5 fallback), `SpeechRecognition` (Google Web Speech), `audioop-lts` / `standard-aifc` / `standard-chunk` (compatibilidade Python >=3.13), `comtypes` (WASAPI COM, transitivo via `pyttsx3`), `websockets` (usado em `voz_live.py`, **ausente do `requirements.txt`**) e `webrtcvad` (opcional em `voz.py`, **ausente do `requirements.txt`**).
- **Visão & Automação OS/Web:** `opencv-python-headless` (`cv2`), `pillow`, `pillow_heif` (importado em `disco_ops.py`, **ausente do `requirements.txt`**), `pytesseract` (importado em `ferramentas.py`, **ausente do `requirements.txt`**) + binário externo `tesseract.exe`, `pyautogui`, `pyperclip`, `psutil`, `send2trash`, `pywin32`, `keyboard`, `pystray`, `winrt-runtime`, `winrt-Windows.Security.Credentials.UI`, `playwright` (opcional em `navegador.py`, **ausente do `requirements.txt`**), `pypdf` (importado em `disco_ops.py`, **ausente do `requirements.txt`**).
- **3D & Gráficos no Frontend:** **Não usa Three.js** nem bibliotecas WebGL de terceiros. O núcleo 3D (`persona-cores.js`) é desenhado por projeção 3D em **Canvas2D na CPU** (`getContext('2d')`), e a grade de fundo (`fluid-grid-shader.js`) usa **WebGL2/WebGL1 puro com shaders GLSL** inline.
- **Rede, IA & Segurança:** `openai` SDK (OpenAI-compatible para 10+ provedores), `requests`, `ddgs`, `feedparser`, `python-telegram-bot`, `python-dotenv`, `cryptography` (AES-256-GCM + Ed25519).

#### Arquitetura de Camadas

```mermaid
flowchart TB
    User["Usuário (Microfone / Teclado / Mouse / Touch)"] --> AFE["Captura e DSP (afe.py, afe_dsp.py, voz.py, voz_live.py)"]
    AFE -->|"Texto STT / Barge-in / Live WS"| Main["Orquestrador e Sessão (main.py, desktop_runtime.py, sessao.py)"]
    Main -->|"1. Parada / Fast-Path"| FP["Via Expressa Zero-LLM (fast_path.py, cerebro._acao_rapida)"]
    Main -->|"2. Turno LLM"| Brain["Cérebro Multi-Provedor (cerebro.py, personalidade.py, nuance.py, registro.py)"]
    Brain -->|"Contexto + Recall"| Mem["Memória & Conhecimento (memoria.py SQLite AES-GCM, obsidian.py, skills.py, contexto_vivo.py)"]
    FP -->|"Chamada direta"| Gate["Portão de Segurança (seguranca.py, permissoes.json, confirmacao.py)"]
    Brain -->|"Roteador <=15 tools (max 6 passos)"| Gate
    Gate -->|"Autorizado"| Tools["125 Ferramentas & OS (ferramentas.py, audio_apps.py, disco_ops.py, processos_ops.py, navegador.py, spotify.py)"]
    Tools -->|"Desfazer / Palco"| Side["Diário Undo & Palco (desfazer.py, palco.py)"]
    Workers["Workers Daemon (agendador, midia_windows, vigilancia_disco, vigilancia_processos, keep_awake, tarefas_longas)"] --> Main

    Main -->|"IslandEventBus SSE + Estado"| DApi["Servidor Loopback HTTP/SSE (desktop_api.py 127.0.0.1:3900 + X-ULTRON-Token)"]
    Main <-->|"WS RPC ultron-bridge/2.0 + HMAC"| MApi["Ponte Mobile LAN/Tailscale (mobile_api.py 0.0.0.0:8765)"]
    MApi <-->|"LAN / Tailscale"| Mob["U.L.T.R.O.N. Mobile (Flutter)"]

    DApi <-->|"HTTP /api/v1/* + SSE /api/v1/stream"| EMain["Processo Principal Electron (electron/main.js, api.js, palco-protocol.js, links.js)"]
    EMain <-->|"IPC contextBridge (preload.js)"| RMain["Renderer Principal (app.js, adaptive-stage.js, stage-modules/*, persona-cores.js, fluid-grid-shader.js)"]
    EMain <-->|"IPC + hit_rects (mini-preload.js)"| RMini["Mini-HUD / Ilha Dinâmica / Orbe (mini-hud.js, webUtils.getPathForFile)"]
```

---

### 2. Tudo o que ele tem (Inventário Completo de Módulos e Subsistemas)

#### A. Inventário Completo dos Módulos Python de Produção (85 arquivos)

**Boot, Runtime e APIs Desktop:**
- `launcher.py`: Resolve Python embutido/dev, isola variáveis de ambiente, inicia `desktop.py` ou modos CLI e sonda a porta `3900`.
- `desktop.py`: Inicializa `config`, `DesktopRuntime`, `desktop_api`, `mobile_api` (se pareado) e lança o executável Electron.
- `desktop_runtime.py`: Monólito central (2.856 linhas) que gerencia loops de comandos, fala, voz, sessão, SSE (`IslandEventBus`), tela cheia Win32 e snapshots de UI.
- `desktop_api.py`: Servidor `ThreadingHTTPServer` exclusivo em `127.0.0.1` com 29 rotas GET ativas (+ 1 morta), stream SSE e 50 rotas POST autenticadas por `X-ULTRON-Token`.
- `desktop_autostart.py`: Cria/remove o script `ULTRON Desktop.vbs` na pasta Inicializar do Windows (`%APPDATA%\...\Startup`).
- `main.py`: Loop clássico de voz/texto/bandeja, atalhos globais via `keyboard`, proteção de instância única (`47653`) e flags Win32 de console.
- `config.py`: Carrega `.env` e cofre, define caminhos (`BASE`, `DIR_DADOS`, `DIR_CONFIG`), provedores LLM, parâmetros de voz, skills e mobile.
- `bandeja.py`: Ícone de bandeja (`pystray`) com pausar/retomar escuta, abrir pasta de logs e sair.

**Cognição, Roteamento, Segurança e Execução:**
- `cerebro.py`: Constrói contexto/prompt, executa `fast_path` e `_acao_rapida`, gerencia failover multi-provedor, streaming, loop de ferramentas e confirmações diretas.
- `fast_path.py`: Roteador determinístico Zero-LLM por regex (máx. 100 chars) para mídia, volume geral/por app, brilho, apps, perfis, status do PC e lembretes rápidos.
- `ferramentas.py`: Monólito (3.697 linhas) que registra e executa as 125 ferramentas sob guardião `_AUTORIZADO`, além do roteador semântico de domínios (`rotear_ferramentas`).
- `agentes.py`: Executa 5 perfis de subagentes em segundo plano (`pesquisador`, `analista_arquivos`, `dev_worktree`, `lote_pdfs`, `mini_app`).
- `tarefas_longas.py`: Fila/gerenciador de tarefas assíncronas (máx. 2 simultâneas, histórico 20) com relatórios em `dados/relatorios/` e atualização no Palco.
- `seguranca.py`: Portão de risco (`BAIXO`/`MEDIO`/`ALTO`/`CRITICO`), política fail-closed, bypass de Modo Admin, validação de PIN, logging rotativo com redator de segredos.
- `confirmacao.py`: Canais de confirmação por teclado (`msvcrt`) e por voz para o modo CLI/voz clássico.
- `cofre.py`: Cofre de credenciais e chave mestra do banco usando AES-256-GCM protegido por Windows DPAPI (`CryptProtectData`).
- `biometria.py`: Invoca Windows Hello (`UserConsentVerifier` via WinRT) em thread dedicada com timeout de 60 s.
- `sessao.py`: Estado em memória da sessão local (`desbloqueada`, `ultima_atividade`) e detecção de mudança de usuário/bloqueio.
- `desfazer.py`: Diário atômico (`dados/desfazer/diario.json`, TTL 7 dias, máx. 50 itens) para reverter operações de arquivo/Obsidian e restaurar da Lixeira via COM.
- `latencia.py`: Rastreamento de waterfall por turno (`t_fim_fala`, `t_fim_stt`, `t_inicio_llm`, `t_primeiro_token`, `t_fim_tool`, `t_primeiro_audio`).

**Áudio, Voz e Mídia:**
- `afe.py`: Front-end contínuo de áudio (`sounddevice` 16 kHz + loopback `pyaudiowpatch`, Silero VAD, GTCRN, Vosk KWS e barge-in por palavra/fala livre).
- `afe_dsp.py`: Filtros DSP em NumPy/SciPy: cancelador de eco PBFDAF (128 ms), filtro passa-alta Butterworth 80 Hz e AGC suave.
- `afe_modelos.py`: Baixa e valida SHA-256 dos modelos `silero_vad.onnx`, `gtcrn_simple.onnx` e `vosk-model-small-pt-0.3.zip`.
- `voz.py`: Pipeline TTS (`Fish Audio` -> `edge-tts` -> `pyttsx3` via `pygame.mixer`), `ReprodutorPcmStream` 24 kHz e gravador/VAD legado (`Ouvido._Vad`).
- `voz_live.py`: Cliente WebSocket bidirecional para Gemini Live (`BidiGenerateContent`) com áudio nativo e ponte para `ferramentas.executar`.
- `voz_nativa.py`: Fallback STT offline chamando `powershell.exe` + `tools/reconhecer_nativo.ps1` (`System.Speech`).
- `transcricao.py`: Cliente Groq Whisper (`whisper-large-v3`) em memória com gate de silêncio RMS, confiança por logprob e circuit breaker de 300 s.
- `fala.py`: Corretor pós-STT para PT-BR (normalização de wake words por perfil, correção de verbos/apps e matching fuzzy).
- `correcoes_voz.py`: Dicionário local aprendido de correções de transcrição (`dados/correcoes_voz.json`).
- `microphone_devices.py`: Gera IDs estáveis (`[hostapi, name, occurrence]`) e resolve dispositivos de entrada `sounddevice`.
- `audio_apps.py`: Interfaces COM/WASAPI via `comtypes` para mixer por aplicativo, volume mestre/mudo e medidor de pico.
- `midia_windows.py`: Worker PowerShell persistente (poll a cada 2 s) lendo WinRT SMTC e redimensionando capa do álbum com Pillow.
- `letras_lrclib.py`: Cliente HTTP para `https://lrclib.net/api/get` com parser LRC e cache TTL em memória (128 entradas).
- `spotify.py`: Cliente direto da Spotify Web API (OAuth refresh token) + fallback local via `os.startfile` + `pyautogui.press("playpause")`.
- `headset_handoff.py`: Alterna dongle USB PnP do headset (padrão `"Attack Shark L30 Pro"`) via `pnputil`/PowerShell e transfere Spotify entre PC e Mobile.

**Memória, Conhecimento, Personalidades e Rotinas:**
- `memoria.py`: Banco SQLite cifrado (`mensagens`, `fatos`, `lembretes`, `agenda`), compactação de histórico, recall por palavras-chave e parser de datas PT-BR.
- `obsidian.py`: Integração com vault Markdown local (`Preferencias.md`, ciclo de vida OKF, índice SQLite `obsidian_md_index` e `md_delta_sync`).
- `agendador.py`: Loop de 5 s disparando lembretes, eventos/fluxos agendados, briefing matinal e heartbeat proativo de 6 checagens.
- `fluxos.py`: Fluxos multi-passo (`abrir.rocket`, `modo_jogo`, `minimizar` + `dados/fluxos.json`) e despachante para subagentes.
- `skills.py`: Repositório de skills em Markdown (`dados/skills/<slug>/SKILL.md`) com fila `.pendentes/` e curadoria por uso.
- `aprendizado.py`: Extrai preferências, hábitos e apelidos da fala do usuário via 4 regexes fixas e salva em `fatos`.
- `autoconhecimento.py`: Injeta bloco de auto-descrição do sistema (OS, RAM, CPU, versão, contagem de ferramentas e limites fixos) com cache de 1 h.
- `contexto_vivo.py`: Injeta horário, duração de sessão, mídia atual e no máximo 1 micro-observação por turno respeitando cooldowns e perfil.
- `habilidades_grafo.py`: Gera o JSON do grafo de ferramentas/sinergias e o arquivo estático `docs/grafo-habilidades.html`.
- `personalidade.py`: Gerencia perfis (`ultron`, `jarvis`, `visao`), 13 `JEITOS`, prompts anti-chatbot e filtro pós-geração de servilismo.
- `unlocks_state.py`: Estado persistente do Synthesis Protocol (`dados/unlocks_state.json`), provocação 3× Jarvis, detector Konami e fusão Visão.
- `nuance.py`: Analisador léxico local de 7 emoções + urgência no texto do usuário sem chamadas de IA.
- `registro.py`: Parser de tags emocionais `[[registro:NOME]]` que aplica deltas de `rate`/`pitch` (`registros_emocionais.json`) ao Edge TTS.
- `briefing.py`: Compõe resumo matinal com clima, notícias, agenda/lembretes e notas Obsidian OKF vencidas.

**Automações Windows, Palco, Sandbox e Operações:**
- `ferramentas_apps.py`: Descobre aplicativos e jogos (StartApps, `.lnk`/`.url`, Steam, Epic, overrides do usuário) e os executa.
- `ferramentas_sites.py`: Gera arquivo HTML estático único em tema escuro para a ferramenta `criar_site`.
- `navegador.py`: Thread dedicada com Playwright síncrono (Edge/Chromium), bloqueio SSRF/senhas e borda visual de controle.
- `teclado.py`: Leitura não-bloqueante de teclado no console Windows (`msvcrt`) para confirmações/PIN em modo texto.
- `visao.py`: Captura webcam (`cv2` DirectShow), detecção de contornos Canny e rastreamento de mão/dedos em YCrCb movendo o cursor via `pyautogui`.
- `arquivos.py`: Organização determinística de pastas (tipo/data/extensão) e compactação/extração `.zip` segura.
- `disco_ops.py`: Operações de disco do Bloco 1 (PDFs, RAR/ZIP, duplicados SHA-256, limpeza Docker/caches, WebP/HEIC, `.tar.zst`, backup, NTFS ACLs, ejeção USB).
- `processos_ops.py`: Operações do Bloco 2 (suspender abas via `NtSuspendProcess`, encerrar travados, prioridade/afidade, purga RAM, planos de energia, térmica, startup, brilho/gama, Bluetooth).
- `hardware.py`: Relatório de hardware (cache 60 s) agregando CIM PowerShell, `nvidia-smi` e `psutil`.
- `keep_awake.py`: Thread dedicada executando `SetThreadExecutionState` para impedir suspensão/desligamento de tela.
- `vigilancia_disco.py`: Daemon de monitoramento autônomo do Bloco 1 (PDFs 10 s, USB 15 s, capturas 30 s, limpeza 300 s) quando em Modo Admin.
- `vigilancia_processos.py`: Daemon de monitoramento autônomo do Bloco 2 (janela 4 s, térmica/energia 15 s, travados 20 s, abas/RAM 60 s) quando em Modo Admin.
- `palco.py`: Orquestra o Palco central, gerencia `dados/palco/manifest.json` (IDs opacos de 32 hex, TTL 12 h, máx. 40 entradas) e emite eventos `palco_show`/`palco_hide`.
- `mini_app_sandbox.py`: Servidor HTTP efêmero local (porta `0`, token de sessão, TTL 60–3600 s) para hospedar mini-apps HTML gerados.
- `worktree_adapter.py`: Cria/testa/coleta diff e remove `git worktree` isolados (`DIR_DADOS/worktrees/wt-*`) e invoca CLIs externos (`claude`, `codex`, `gemini`, `opencode`, `ollama`).
- `atualizacao.py`: Auto-updater contra GitHub Releases com validação Ed25519 + SHA-256, backup/rollback e `.bat` com `robocopy` para arquivos bloqueados.
- `assinatura.py`: Geração, assinatura e verificação Ed25519 para pacotes de atualização.
- `diagnostico.py`: Checagem offline (`--diagnostico`) de versão Python, 19 imports, chaves, contagem AST de ferramentas e dispositivos de áudio.
- `telemetria.py`: Registra latência, tokens, erros e rate limits 429 de chamadas de IA em `dados/telemetria.db`.
- `registro.py`: *(listado acima em Personalidades/Voz)*.

**Ponte Mobile e Telegram:**
- `mobile_api.py`: Servidor HTTP + WebSocket RFC 6455 em `0.0.0.0:8765` para `ultron-bridge/2.0`, long-poll legado e `/killswitch`.
- `mobile_bridge.py`: Coordena peers WebSocket conectados, futures RPC, filas de comandos reversos (27 permitidos), telemetria 1 Hz e validação de pushes da Ilha.
- `mobile_commands.py`: Despachante de 26 comandos Mobile -> Desktop + `/killswitch` + redação de clipboard + 11 sub-ferramentas em `PC_EXEC_TOOL`.
- `mobile_pairing.py`: Armazena segredos de pareamento cifrados (`dados/mobile_pairing.json`), filtra NICs virtuais, gera payloads `ultron://pair` e gerencia regra `netsh`.
- `mobile_qr.py`: Gerador puro em Python de QR Code SVG (versões 1–12, ECC M).
- `telegram_bot.py`: Ponte Telegram single-user (`TELEGRAM_USER_ID`) para comandos, `/parar`, `/skills` e confirmações/PIN via botões inline.

**Instalador e Utilitários (`installer/` e `tools/` — 11 arquivos `.py`):**
- `installer/ultron_setup.py`: Instalador bootstrap em Python (empacotado em `ULTRON-Setup.exe` via PyInstaller) que cria `venv` e roda `pip`/`npm install` online.
- `tools/build_python_runtime.py`: Baixa Python 3.14.10 Embedded e instala wheels travados por hash em `runtime/python/`.
- `tools/build_setup.py`: Orquestra build do launcher C#, runtime embutido, `electron-builder --dir`, Inno Setup (`ULTRON-Setup-v3.1.0.exe`) e pacote ZIP + PyInstaller.
- `tools/publicar.py`: Assina `SHA256SUMS.txt` com Ed25519 e publica assets no GitHub Releases via `gh`.
- `tools/aplicar_nesta_pc.py`: Copia atualização local para pasta fixa no PC do mantenedor (`C:/U.L.T.R.O.N/...`).
- `tools/autorizar_spotify.py`: Fluxo OAuth local (`127.0.0.1:8888/callback`) para gerar `refresh_token` do Spotify e salvar no cofre.
- `tools/backup_dados.py`: Gera ZIP local de backup de `dados/` (incluindo `.cofre.chave` e `ultron.db`).
- `tools/definir_pin.py`: Gera hash PBKDF2-SHA256 e grava `ULTRON_PIN_HASH` no `.env`.
- `tools/gerar_chaves.py`: Gera par de chaves Ed25519 para assinatura de releases.
- `tools/make_icon.py`: Converte `U.L.T.R.O.N.-Logo.png` para `electron/assets/ULTRON.ico` multi-resolução.
- `tools/parear_mobile.py`: CLI interativa para pareamento mobile no terminal.

---

#### B. Inventário Completo dos Arquivos de Produção do Electron (54 arquivos de código/UI/config)

**Processo Principal, Preloads, Transporte e Protocolo (`electron/`):**
- `electron/package.json`: Manifesto (`v3.1.0`), dependências (`electron ^45.1.0`, `electron-builder ^26.0.12`) e allowlist explícita `build.files`.
- `electron/main.js`: Processo principal (1.232 linhas): janelas `mainWindow`/`miniWindow`, protocolo `ultron-palco://`, 80+ handlers IPC, fan-out SSE, guarda fullscreen Win32, `hit_rects`, patch YouTube embed e `powerMonitor`.
- `electron/preload.js`: `contextBridge` (`window.ultron`) da janela principal expondo ~80 métodos congelados.
- `electron/mini-preload.js`: `contextBridge` da Mini-HUD expondo 18 métodos + `webUtils.getPathForFile()` para o Shelf.
- `electron/api.js`: Cliente HTTP + SSE (`GET /api/v1/stream`) restrito a loopback `127.0.0.1` com `X-ULTRON-Token` e reconexão exponencial.
- `electron/links.js`: Validação anti-SSRF (bloqueio de IPs privados/loopback/CGNAT/DNS local) antes de `shell.openExternal`.
- `electron/palco-protocol.js`: Handler de `ultron-palco://media/<id>` com streaming HTTP 206 (`Range`), checagem de TTL/manifesto e abertura segura de PDF.

**Páginas, Estilos, Entrypoints e Cinemática (`electron/site/`):**
- `electron/site/package.json`: Define `"type": "module"` para ESM no renderer e nos testes Node.
- `electron/site/index.html`: DOM principal (864 linhas): cabeçalho, dock chat, câmara central, dock diário/subagentes, console/focus-dock, drawer de ajustes (5 abas), overlays `#unlock` e `#bootOverlay`, modais.
- `electron/site/app.js`: Orquestrador principal do renderer (2.970 linhas): transportes, painel de ajustes, modais, atalhos de teclado, palco e eventos Synthesis.
- `electron/site/style.css`: Folha de estilos Obsidian (`#07090D`, 4.404 linhas) com temas `ultron`/`jarvis`/`amber`, Modo Tático/Foco e módulos.
- `electron/site/mini-hud.html`: DOM single-surface da Mini-HUD (Ilha Dinâmica com abas Pergunte/Mídia/Mixer + Shelf 3 zonas + Notices + Orbe Livre).
- `electron/site/mini-hud.js`: Controlador da Mini-HUD (1.472 linhas): `hit_rects`, passthrough, espectro HiDPI, letras LRCLIB, mixer WASAPI, Keep-Awake, timer e drag-and-drop.
- `electron/site/mini-hud.css`: Estilos da Mini-HUD (1.403 linhas) para 5 posições da ilha, expansões, avisos e cartão holográfico do orbe.
- `electron/site/preview.html` e `electron/site/preview-mock.js`: Prévia standalone para navegador simulando `window.ultron` (não empacotados em `dist`).
- `electron/site/zoom-lock.js`: Bloqueia zoom por atalho/pinça e trava zoom em 1x.
- `electron/site/cinematics/vision_fusion.html` e `vision_fusion.js`: Iframe isolado de 4 atos (7,85 s) em Canvas2D + Web Audio para desbloqueio do Visão.

**Módulos Renderer (`electron/site/src/` — 16 arquivos):**
- `src/real.js`: Classe `RealTransport` conectando IPC, push SSE (`onPushEvent`) e fallback polling de 750 ms.
- `src/orb.js`: Controlador do orbe (delega 3D para `persona-cores.js`, mantém fallback 2D, parallax estelar e ~270 linhas mortas de `desenhar3d`).
- `src/persona-cores.js`: Renderizador 3D puro em Canvas2D (projeção perspectiva na CPU) com geometrias distintas para `ultron`, `jarvis` e `visao`.
- `src/fluid-grid-shader.js`: Shaders GLSL (WebGL2/WebGL1 + fallback Canvas2D) da grade gravitacional reativa.
- `src/reactive-grid.js`: Loop 60 FPS do `#gridCanvas` gerenciando uniforms de áudio, ondas de choque, alerta e pausa em jogos.
- `src/adaptive-stage.js`: Orquestra Modo Foco/Tático, animação de dock do núcleo, pílula de voz, abas do palco, popovers e swipes.
- `src/palco-visual.js`: Renderizadores SVG para `clima` (curva horária + 5 dias) e `painel` (KPIs + gráficos + listas).
- `src/palco-noticias.js`: Renderizador editorial de `noticias` com destaque hero, grade de até 6 cards e navegação por setas.
- `src/sfx-player.js`: Sintetizador Web Audio para os 13 `SFX_EVENTS` modulados por perfil (sem arquivos `.wav` reais).
- `src/synthesis-cinematics.js`: Efeitos visuais/sonoros de glitch cobalto, takeover `[NEXUS_BACKUP]` e lançamento do iframe de fusão.
- `src/unlock.js`: Overlay `#unlock` com preview visual da webcam, disparo de Windows Hello, PIN e log das últimas 5 tentativas.
- `src/boot-screen.js`: Overlay `#bootOverlay` de 4 estágios reais pós-desbloqueio com timeout de 12 s e bypass.
- `src/skills.js`: UI de listagem, aprovação e descarte de skills em `dados/skills/`.
- `src/personalidade-painel.js`: Painel de identidade, 13 jeitos, tratamento por perfil, sobre o usuário e saudação inicial.
- `src/memoria-painel.js`: Painel de fatos (edição quebrada via `window.prompt`), lembretes e agenda.
- `src/bloco12-painel.js`: Painel de configuração e disparo manual das automações dos Blocos 1 e 2.

**Núcleo Puro de UI (`electron/site/src/core-ui/` — 9 arquivos):**
- `core-ui/index.js`: Reexportação central dos módulos puros.
- `core-ui/profiles-config.js`: Metadados dos 3 perfis (`ultron`, `jarvis`, `visao`), cores, wake words, bancos SFX e filtro de servilismo.
- `core-ui/theme-tokens.js`: Tokens Obsidian e gerador de variáveis CSS por tema.
- `core-ui/core-state-machine.js`: Máquina de 4 estados do núcleo (`IDLE_CENTER`, `LISTENING`, `DOCKED_CORNER`, `TACTICAL_FULL`).
- `core-ui/anti-collision-anchor.js`: Seleção de canto livre sem colisão com o palco e curva `cubic-bezier` (`stepSpring` não utilizado).
- `core-ui/stage-tab-manager.js`: Gerenciador de até 8 abas abertas e histórico de 30 abas fechadas.
- `core-ui/voice-intent-parser.js`: Parser regex PT-BR de intenções de interface/módulos locais.
- `core-ui/local-fast-path.js`: Roteador local de UI no frontend (só atua na camada `ui`, deixando comandos `system` ao backend).
- `core-ui/synthesis-protocol.js`: Lógica pura do protocolo zero-spoiler, contagem de provocação 3×, sequência Konami+Enter e merge OR.

**Módulos Interativos do Palco (`electron/site/src/stage-modules/` — 9 arquivos):**
- `stage-modules/index.js`: Registro dos 5 módulos (`graph`, `hardware`, `map`, `notes`, `media`).
- `stage-modules/graph-module.js`: Grafo Canvas2D com aba `Habilidades` (real, `/skills/graph`) e aba `Notas .md` (quebrada na leitura de fatos/skills).
- `stage-modules/hardware-module.js`: Cockpit de CPU/RAM/Disco em SVG/Canvas + telemetria mobile 1 Hz sob demanda.
- `stage-modules/map-module.js`: Mapa vetorial polar mockado com contorno fixo do Brasil e apenas 9 cidades hardcoded.
- `stage-modules/notes-module.js`: Editor de notas Markdown em `localStorage` + painel lateral de Agenda (quebrado por mismatch de JSON).
- `stage-modules/media-module.js`: Deck de mídia com metadados reais, mas barra de progresso fake (`0.28` + loop) e waveform sintética.
- `stage-modules/profile-adapter.js`: Normalizador de perfil ativo (`resolveActiveProfile`).
- `stage-modules/svg-icons.js`: Fábrica de 34 ícones SVG via `createElementNS` sem `innerHTML`.
- `stage-modules/text-effects.js`: Estilização Obsidian e animações de texto (`DecryptedText`, `GlitchText`).

---

#### C. Inventário Completo das 125 Ferramentas (`ferramentas.py`) e Caminhos de Execução

A verificação por AST e inspeção de `ferramentas.FERRAMENTAS` confirma exatamente **125 ferramentas** distribuídas em **12 domínios** (`DOMINIOS_FERRAMENTAS`). Todas são protegidas pelo decorador `@ferramenta` + `ContextVar` `_AUTORIZADO`.

**Legenda dos 3 modos de execução:**
- **`Fast-Path` (Zero-LLM):** Executado diretamente em `cerebro.processar()`/`processar_stream()` via `fast_path.py` ou `cerebro._acao_rapida()` sem chamar nenhuma API de IA.
- **`Confirmação Direta` (1 turno):** O LLM emite 1 chamada de ferramenta, ela executa com sucesso e `cerebro._confirmar_ferramenta_direta()` devolve uma resposta curta pré-moldada sem uma 2ª chamada ao LLM (ocorre apenas nas **9 ferramentas** especificadas em `cerebro.py:915-966`).
- **`Fluxo Agêntico Completo` (LLM):** O roteador `ferramentas.rotear_ferramentas()` seleciona até 15 schemas (com janela de continuidade de 30 s, fallback de 6 schemas para verbos genéricos ou 0 schemas em conversa pura) e o loop `cerebro._loop()` roda até 6 passos (`MAX_PASSOS_FERRAMENTA=6`) sintetizando a resposta final em uma 2ª chamada LLM.
- *(Nota: "Confirmação Humana" via `seguranca.autorizar()` / `permissoes.json` é ortogonal ao roteamento LLM e está indicada na coluna de Risco/Gate.)*

##### 1. Domínio `web_info` (14 ferramentas)
| Ferramenta | Risco Base / Gate | Caminho(s) de Execução | Papel Real |
|---|---|---|---|
| `clima` | `BAIXO` | `Fast-Path` (`_acao_rapida` temperatura/previsão) + `LLM` | Geocoding e previsão 5 dias/48 h via Open-Meteo + projeção no Palco. |
| `noticias` | `BAIXO` | `Fast-Path` (`_acao_rapida` notícias) + `LLM` | Lê RSS G1/GE (6 itens), raspa `og:image` em paralelo e envia ao Palco. |
| `pesquisar_web` | `BAIXO` | `LLM` | Busca texto no DuckDuckGo (`ddgs`, 5 resultados `br-pt`). |
| `youtube` | `BAIXO` | `LLM` | Busca primeiro vídeo no YouTube via DDGS/scraping e abre no navegador padrão. |
| `abrir_site` | `BAIXO` / `MEDIO` (URL longa/`?`/`#`) | `LLM` | Abre URL no navegador padrão do sistema. |
| `navegar` | `BAIXO` / `MEDIO` (`_cls_site`) | `LLM` | Abre URL no Playwright headed bloqueando loopback/LAN. |
| `ler_pagina` | `BAIXO` | `LLM` | Extrai até 6.000 chars visíveis da página aberta no Playwright. |
| `ler_elementos_pagina` | `BAIXO` | `LLM` | Lista botões, links e campos da página no Playwright. |
| `clicar_pagina` | `MEDIO` (sempre confirma) | `LLM` | Clica em elemento por texto visível no Playwright. |
| `preencher_campo` | `MEDIO` (sempre confirma) | `LLM` | Preenche input no Playwright (bloqueia campos de senha/cartão). |
| `enviar_formulario` | `ALTO` (`IRREVERSIVEIS`: confirma) | `LLM` | Submete formulário no Playwright. |
| `print_pagina` | `BAIXO` | `LLM` | Salva captura da página do Playwright em `Pictures\ULTRON`. |
| `fechar_navegador` | `BAIXO` | `LLM` | Fecha a instância controlada do Playwright. |
| `mostrar_na_interface` | `BAIXO` (`_cls_palco`) | `Fast-Path` (vídeo/notícias) + `LLM` | Envia vídeo, imagem, PDF, site, texto, clima, notícias ou painel ao Palco. |

##### 2. Domínio `sistema_apps` (15 ferramentas)
| Ferramenta | Risco Base / Gate | Caminho(s) de Execução | Papel Real |
|---|---|---|---|
| `abrir_programa` | `BAIXO` (allowlist/cache >=0.9) / `MEDIO` | `Fast-Path` + `Confirmação Direta` (1 turno) + `LLM` | Inicia app/jogo via Menu Iniciar, Steam, Epic, overrides ou `shutil.which`. |
| `registrar_programa` | `BAIXO` (**sem confirmação**) | `LLM` | Salva caminho/executável/URI customizado em `programas_usuario.json`. *(Risco: permite encadear `.bat` sem confirmação.)* |
| `fechar_aplicativo` | `BAIXO` | `Fast-Path` + `Confirmação Direta` (1 turno) + `LLM` | Envia `WM_CLOSE` via Win32 para janela visível correspondente. |
| `minimizar_janelas` | `BAIXO` | `Fast-Path` + `Confirmação Direta` (1 turno) + `LLM` | Minimiza janelas comuns visíveis via `ShowWindow(SW_MINIMIZE)`. |
| `listar_jogos` | `BAIXO` | `LLM` | Lista jogos instalados encontrados no Steam e Epic Games. |
| `info_sistema` | `BAIXO` | `Fast-Path` (`status_pc`) + `LLM` | Lê CPU (`cpu_percent(0.5)` bloqueante), RAM, temperatura, disco, bateria + Palco. |
| `info_hardware` | `BAIXO` | `LLM` | Relatório de CPU/RAM/GPU/discos via CIM + `nvidia-smi` + `psutil` + Palco. |
| `bloquear_tela` | `BAIXO` | `Fast-Path` + `Confirmação Direta` (1 turno) + `LLM` | Chama Win32 `LockWorkStation()`. |
| `executar_comando` | `CRITICO` (`IRREVERSIVEIS`, exige PIN se bloqueado) | `LLM` | Executa comando de diagnóstico allowlisted (`shell=False`) ou shell arbitrário se habilitado. |
| `desligar_pc` | `ALTO` (`IRREVERSIVEIS`: confirma) | `LLM` | Executa `shutdown /s /t 30`. |
| `reiniciar_pc` | `ALTO` (`IRREVERSIVEIS`: confirma) | `LLM` | Executa `shutdown /r /t 30`. |
| `cancelar_desligamento` | `BAIXO` | `LLM` | Executa `shutdown /a`. |
| `alternar_modo_escuro` | `MEDIO` (sempre confirma) | `Fast-Path` + `Confirmação Direta` (1 turno) + `LLM` | Altera chaves `Personalize` no Registro HKCU e envia `WM_SETTINGCHANGE`. |
| `ejetar_usb_ocioso` | `ALTO` (auto-permitido se desbloqueado) | `LLM` | Ejeta volumes USB via `DeviceIoControl` (`disco_ops`, sem medir ociosidade real). |
| `permutacao_do_fone` | `BAIXO` | `Fast-Path` (`_acao_rapida`) + `LLM` | Alterna dongle PnP (padrão `"Attack Shark L30 Pro"`) e transfere mídia PC<->Mobile. |

##### 3. Domínio `midia_audio` (9 ferramentas)
| Ferramenta | Risco Base / Gate | Caminho(s) de Execução | Papel Real |
|---|---|---|---|
| `ajustar_volume` | `BAIXO` | `Fast-Path` + `Confirmação Direta` (1 turno) + `LLM` | Ajusta volume mestre via WASAPI (`audio_apps`), com fallback de 50× teclas `pyautogui`. |
| `ajustar_volume_app` | `BAIXO` | `Fast-Path` + `Confirmação Direta` (1 turno) + `LLM` | Altera volume/mudo de um app específico na sessão WASAPI. |
| `listar_volumes_apps` | `BAIXO` | `LLM` | Lista sessões de áudio ativas no Windows e volumes atuais. |
| `controlar_midia` | `BAIXO` | `Fast-Path` + `Confirmação Direta` (1 turno) + `LLM` | Envia teclas globais de mídia (`playpause`, `nexttrack`, `prevtrack`, `volume*`, stop). |
| `spotify_tocar` | `BAIXO` | `Fast-Path` (`_acao_rapida`) + `LLM` | Toca faixa/artista/playlist via Spotify Web API com fallback local. |
| `spotify_buscar` | `BAIXO` | `LLM` | Pesquisa faixas na API do Spotify. |
| `spotify_estado` | `BAIXO` | `LLM` | Consulta faixa, artista e dispositivo ativo no Spotify. |
| `spotify_listar_playlists` | `BAIXO` | `LLM` | Lista playlists da conta do usuário no Spotify. |
| `spotify_adicionar_playlist` | `BAIXO` | `Fast-Path` (`_acao_rapida`) + `LLM` | Adiciona a música atual ou buscada a uma playlist ou Curtidas no Spotify. |

##### 4. Domínio `janelas_ui_visao` (14 ferramentas)
| Ferramenta | Risco Base / Gate | Caminho(s) de Execução | Papel Real |
|---|---|---|---|
| `digitar_texto` | `MEDIO` (sempre confirma) | `LLM` | Sobrescreve o clipboard (`pyperclip`) e cola via `pyautogui.hotkey('ctrl','v')`. |
| `pressionar_tecla` | `BAIXO` (`teclas_seguras`) / `MEDIO` / `ALTO` | `LLM` | Envia atalho/tecla via `pyautogui.hotkey` (recusa `alt+f4`). |
| `clicar` | `MEDIO` (sempre confirma) | `LLM` | Clica em coordenada absoluta `(x, y)` via `pyautogui`. |
| `ver_tela` | `ALTO` (`SEMPRE_CONFIRMAR`) | `LLM` | Tira print da tela (<=1280 px) e envia à IA de visão (`cerebro.descrever_imagem`). |
| `ler_texto_tela` | `BAIXO` | `LLM` | Salva print temporário e roda `tesseract.exe` local (`por+eng`). |
| `localizar_na_tela` | `BAIXO` | `LLM` | Busca bounding box de palavra na tela usando `pytesseract.image_to_data`. |
| `clicar_em_texto` | `MEDIO` (sempre confirma) | `LLM` | **QUEBRADA:** chama `clicar(x, y)` diretamente, violando `_AUTORIZADO` e lançando `PermissionError`. |
| `rolar_tela` | `BAIXO` | `LLM` | Rola a tela na janela ativa via `pyautogui.scroll`. |
| `ajustar_zoom` | `MEDIO` (sempre confirma) | `LLM` | Envia `ctrl+=`, `ctrl+-` ou `ctrl+0` na janela em foco. |
| `ajustar_brilho` | `BAIXO` | `Fast-Path` + `Confirmação Direta` (1 turno) + `LLM` | Spawna PowerShell `WmiMonitorBrightnessMethods` *(redundante com `ajustar_brilho_e_cor_tela`)*. |
| `webcam_foto` | `ALTO` (`SEMPRE_CONFIRMAR`) | `LLM` | Captura foto local da webcam em `dados/webcams/` via OpenCV. |
| `detectar_objetos` | `ALTO` (**ausente de `SEMPRE_CONFIRMAR`**) | `LLM` | Detecta contornos via OpenCV; pode abrir a webcam sem confirmação se sessão desbloqueada. |
| `detectar_gestos_mao` | `ALTO` (**ausente de `SEMPRE_CONFIRMAR`**) | `LLM` | Lê gestos na webcam por até 30 s sem confirmação se sessão desbloqueada. |
| `controlar_mouse_com_gesto` | `ALTO` (`SEMPRE_CONFIRMAR`) | `LLM` | Move ponteiro/clica via gestos de mão na webcam por até 30 s. |

##### 5. Domínio `arquivos` (12 ferramentas)
| Ferramenta | Risco Base / Gate | Caminho(s) de Execução | Papel Real |
|---|---|---|---|
| `listar_pasta` | `BAIXO` (allowlist) / `MEDIO` (fora) | `LLM` | Lista até 60 itens de um diretório (bloqueia caminhos protegidos). |
| `ler_arquivo` | `BAIXO` (allowlist) / `MEDIO` (fora) | `LLM` | Lê até 4.000 chars UTF-8 de arquivo texto. |
| `criar_arquivo` | `MEDIO` (`arquivo.criar` allowlisted) | `LLM` | Cria novo arquivo sem sobrescrever e registra no `desfazer`. |
| `criar_pasta` | `MEDIO` (`pasta.criar` allowlisted) | `LLM` | Cria diretório e registra no `desfazer`. |
| `mover_arquivo` | `MEDIO` (`arquivo.mover` allowlisted) | `LLM` | Move/renomeia sem sobrescrever e registra no `desfazer`. |
| `procurar_arquivo` | `BAIXO` (allowlist) / `MEDIO` (fora) | `LLM` | Busca recursiva (`rglob`, máx. 10 achados ou 8 s). |
| `apagar_arquivo` | `ALTO` (`IRREVERSIVEIS`: confirma) | `LLM` | Envia arquivo/pasta para Lixeira (`send2trash`) e registra no `desfazer`. |
| `desfazer` | `BAIXO` (vazio) / `MEDIO` (confirma) | `Fast-Path` (`_acao_rapida`) + `LLM` | Reverte a operação mais recente do diário local (`desfazer.py`). |
| `prever_organizacao` | `BAIXO` (só allowlist) | `LLM` | Simula organização de pasta sem mover arquivos (`tipo`/`data`/`extensao`). |
| `organizar_arquivos` | `ALTO` (auto-permitido se desbloqueado) | `LLM` | Move arquivos para subpastas na allowlist e registra no `desfazer`. |
| `compactar_arquivos` | `MEDIO` (`arquivo.compactar` allowlisted) | `LLM` | Cria arquivo `.zip` (sem sobrescrever) com registro no `desfazer`. |
| `descompactar_arquivo` | `MEDIO` (sempre confirma) | `LLM` | Extrai `.zip` com checagem zip-slip/symlink/2 GB e registra no `desfazer`. |

##### 6. Domínio `manutencao_disco` (10 ferramentas — Bloco 1)
| Ferramenta | Risco Base / Gate | Caminho(s) de Execução | Papel Real |
|---|---|---|---|
| `organizar_pdf_downloads` | `MEDIO` (confirma) | `LLM` | Extrai texto com `pypdf`, sugere título via LLM isolado e renomeia PDFs. |
| `extrair_e_limpar_instalador` | `ALTO` (auto-permitido se desbloqueado) | `LLM` | Extrai `.zip`/`.rar` (`UnRAR`/`7z`) e opcionalmente envia pacote à Lixeira *(parâmetro `aguardar_saida` não usado)*. |
| `limpar_duplicados` | `ALTO` (auto-permitido se desbloqueado) | `LLM` | Deduplica arquivos por tamanho + SHA-256 enviando excedentes à Lixeira. |
| `limpar_disco` | `ALTO` (auto-permitido se desbloqueado) | `LLM` | Remove caches de navegador, `%TEMP%`, imagens Docker órfãs e `node_modules`/builds inativos. |
| `converter_imagens` | `MEDIO` (confirma) | `LLM` | Converte `.webp`/`.heic` em lote para `.png`/`.jpg` (`PIL`/`pillow_heif`). |
| `arquivar_projetos_antigos` | `ALTO` (auto-permitido se desbloqueado) | `LLM` | Compacta pastas antigas em `.tar.zst`/`.tar.gz` e envia originais à Lixeira. |
| `executar_backup_incremental` | `MEDIO` (confirma) | `LLM` | Copia alterações recentes de diretórios críticos com manifesto SHA-256. |
| `arquivar_capturas_desktop` | `MEDIO` (confirma) | `LLM` | Move screenshots antigos da Área de Trabalho para `Capturas/AAAA/MM`. |
| `corrigir_permissoes_pasta` | `CRITICO` (não listado em `IRREVERSIVEIS`) | `LLM` | Roda `attrib -R` e `icacls /grant` para destravar permissões NTFS. |
| `configurar_bloco1` | `MEDIO` (confirma) | `LLM` | Lê ou altera parâmetros JSON de automação do Bloco 1. |

##### 7. Domínio `obsidian_memoria` (11 ferramentas)
| Ferramenta | Risco Base / Gate | Caminho(s) de Execução | Papel Real |
|---|---|---|---|
| `obsidian_buscar` | `BAIXO` | `LLM` | Busca notas por palavra-chave no vault Obsidian. |
| `obsidian_ler` | `BAIXO` | `LLM` | Lê nota Markdown relativa ao vault. |
| `obsidian_notas` | `BAIXO` | `LLM` | Lista as notas mais recentes do vault. |
| `obsidian_tarefas` | `BAIXO` | `LLM` | Lista checkboxes abertos (`- [ ]`) nas notas do vault. |
| `obsidian_status` | `BAIXO` | `LLM` | Exibe caminho, contagem de notas e última atualização do vault. |
| `obsidian_criar` | `BAIXO` (escrita autônoma + undo) | `LLM` | Cria nota no vault sem pedir confirmação e registra `desfazer`. |
| `obsidian_anexar` | `BAIXO` (escrita autônoma + undo) | `LLM` | Anexa conteúdo a uma nota (ou cria se ausente) com `desfazer` por truncamento. |
| `obsidian_diario` | `BAIXO` (escrita autônoma + undo) | `LLM` | Registra entrada datada em `Diario/AAAA-MM-DD.md` com `desfazer`. |
| `obsidian_okf_status` | `BAIXO` | `LLM` | Lista notas OKF com `stale_after` vencido. |
| `lembrar_fato` | `MEDIO` (confirma) | `LLM` | Grava fato permanente na tabela cifrada `fatos` (limite 50 fatos). |
| `esquecer_fato` | `BAIXO` | `LLM` | Remove fato correspondente do SQLite (mín. 3 chars). |

##### 8. Domínio `agenda_lembretes` (7 ferramentas)
| Ferramenta | Risco Base / Gate | Caminho(s) de Execução | Papel Real |
|---|---|---|---|
| `criar_lembrete` | `BAIXO` | `Fast-Path` (`lembrete_rapido`) + `LLM` | Cria lembrete no SQLite a partir de minutos/horas ou texto PT-BR. |
| `cancelar_lembrete` | `BAIXO` | `LLM` | Cancela lembrete pendente por número ou trecho. |
| `listar_lembretes` | `BAIXO` | `LLM` | Lista lembretes pendentes e projeta no Palco. |
| `criar_evento` | `BAIXO` | `LLM` | Cria evento na tabela `agenda` com recorrência opcional. |
| `listar_agenda` | `BAIXO` | `LLM` | Lista eventos da agenda e projeta no Palco. |
| `cancelar_evento` | `BAIXO` | `LLM` | Cancela evento da agenda por número ou trecho. |
| `briefing_matinal` | `BAIXO` | `LLM` | Agrega clima, notícias, agenda/lembretes e OKF vencido + projeta no Palco. |

##### 9. Domínio `otimizacao_pc` (11 ferramentas — Bloco 2)
| Ferramenta | Risco Base / Gate | Caminho(s) de Execução | Papel Real |
|---|---|---|---|
| `suspender_abas_navegador` | `MEDIO` (confirma) | `LLM` | Suspende/retoma renderers de navegador >500 MB via `NtSuspendProcess`. |
| `encerrar_apps_travados` | `ALTO` (auto-permitido se desbloqueado) | `LLM` | Detecta janelas `IsHungAppWindow` e encerra via `TerminateProcess`. |
| `controlar_plano_energia` | `MEDIO` (confirma) | `LLM` | Alterna plano de energia Windows via `powercfg`. |
| `otimizar_cpu_jogos_reunioes` | `BAIXO` | `LLM` | Reduz prioridade de indexadores/atualizadores em segundo plano. |
| `verificar_protecao_termica` | `BAIXO` | `Fast-Path` (`_acao_rapida`) + `LLM` | Lê temperatura CPU/GPU e, se `simular=False`, reduz prioridade de secundários. |
| `gerenciar_inicializacao_sistema` | `ALTO` (auto-permitido se desbloqueado) | `LLM` | Audita, aprova ou remove entradas de Startup (`winreg`/pasta Startup). |
| `otimizar_prioridade_janela` | `BAIXO` | `LLM` | Eleva prioridade/afinidade do processo da janela em foco. |
| `purgar_memoria_ram` | `MEDIO` (confirma) | `LLM` | Chama `EmptyWorkingSet` e `NtSetSystemInformation` (Standby List). |
| `ajustar_brilho_e_cor_tela` | `BAIXO` | `LLM` | Ajusta brilho (WMI), gama/temperatura de cor (`SetDeviceGammaRamp`) e taxa Hz (`ChangeDisplaySettingsW`). |
| `desconectar_bluetooth_inativo` | `MEDIO` (confirma) | `LLM` | **NO-OP na prática:** `_listar_dispositivos_bluetooth()` fixa `minutos_sem_audio=0` e `idle_medido=False`, nunca atingindo `>=1` min. |
| `configurar_bloco2` | `MEDIO` (confirma) | `LLM` | Consulta ou edita JSON de configurações do Bloco 2. |

##### 10. Domínio `automacao_fluxos` (9 ferramentas)
| Ferramenta | Risco Base / Gate | Caminho(s) de Execução | Papel Real |
|---|---|---|---|
| `executar_fluxo` | `BAIXO` | `LLM` | Executa sequência de ferramentas (`fluxos.py`); cada passo ainda passa por `seguranca.autorizar`. |
| `listar_fluxos` | `BAIXO` | `LLM` | Lista fluxos fixos e do usuário (`dados/fluxos.json`). |
| `criar_fluxo` | `MEDIO` (confirma) | `LLM` | Cria fluxo JSON customizado (máx. 12 passos). |
| `remover_fluxo` | `MEDIO` (confirma) | `LLM` | Remove fluxo customizado do usuário. |
| `agendar_fluxo` | `BAIXO` | `LLM` | Agenda fluxo no SQLite (etapas que exigem confirmação são negadas no disparo automático). |
| `usar_skill` | `BAIXO` | `LLM` | Carrega instruções de `SKILL.md` aprovada para o LLM seguir. |
| `listar_skills` | `BAIXO` | `LLM` | Lista skills ativas, obsoletas, arquivadas e pendentes. |
| `criar_skill` | `MEDIO` (`skill.criar` allowlisted) | `LLM` | Cria rascunho de skill em `dados/skills/.pendentes/` aguardando aprovação humana. |
| `descartar_skill` | `MEDIO` (`skill.descartar` allowlisted) | `LLM` | Descarta uma skill pendente. |

##### 11. Domínio `dev_tarefas` (9 ferramentas)
| Ferramenta | Risco Base / Gate | Caminho(s) de Execução | Papel Real |
|---|---|---|---|
| `delegar_tarefa` | `BAIXO` | `LLM` | Lança tarefa em segundo plano em um perfil de subagente (`tarefas_longas.py`). |
| `listar_tarefas` | `BAIXO` | `LLM` | Lista tarefas em andamento/concluídas e seus IDs. |
| `consultar_tarefa` | `BAIXO` | `LLM` | Retorna estado e resultado de tarefa por ID de 12 hex. |
| `cancelar_tarefa` | `BAIXO` | `LLM` | Cancela execução de subagente em andamento. |
| `rodar_codigo` | `CRITICO` (`IRREVERSIVEIS`, PIN se bloqueado) | `LLM` | Executa script Python/Node em `dados/sandbox` com timeout de 20 s e env filtrado. |
| `criar_site` | `MEDIO` (`site.criar` allowlisted) | `LLM` | Grava HTML estático único em pasta autorizada com `desfazer`. |
| `preparar_worktree_dev` | `MEDIO` (confirma) | `Fast-Path` (`/modo dev`) + `LLM` | **QUEBRADA no próprio repo:** padrão `repositorio=config.BASE` é bloqueado por `_protegido()`. |
| `create_mini_app` | `ALTO` (auto-permitido se desbloqueado) | `LLM` | Sobe sandbox HTTP efêmero local e projeta o preview no Palco. |
| `resumo_telemetria_ia` | `BAIXO` | `LLM` | Consulta métricas de chamadas IA/tokens/latência/429 em `dados/telemetria.db`. |

##### 12. Domínio `mobile_bridge` (4 ferramentas)
| Ferramenta | Risco Base / Gate | Caminho(s) de Execução | Papel Real |
|---|---|---|---|
| `celular_status` | `BAIXO` | `Fast-Path` (`_acao_rapida`) + `LLM` | Envia `DEVICE_STATUS` ao celular via `mobile_bridge`. |
| `celular_consultar` | `BAIXO` | `LLM` | Consulta agenda, notificações, status, ping ou skills no celular. |
| `celular_controlar` | `BAIXO` | `Fast-Path` (`_acao_rapida`) + `LLM` | Controla lanterna, volume, mídia, vibração, notas, apps ou handoff no celular. |
| `celular_acao_sensivel` | `CRITICO` (`IRREVERSIVEIS`) | `LLM` | Dispara WhatsApp, SMS, ligações ou criação de evento com confirmação no PC e no celular. |

**Atalhos Zero-LLM fora do mapa de ferramentas (em `cerebro.py`):**
- Parada de emergência (`seguranca.eh_parada`), provocação `unlocks_state.processar_provocacao`, aprovação/descarte rápido de skills (`cerebro._skill_rapida`), e pergunta de hora local (`_pedido_hora`).

---

#### D. Subsistemas de Memória e Conhecimento
- **Banco SQLite (`memoria.py`, `dados/ultron.db`):**
  - 4 tabelas principais: `mensagens(id, ts, papel, texto)`, `fatos(id, texto UNIQUE)`, `lembretes(id, due, texto, feito, repetir_minutos)` e `agenda(id, quando, texto, repetir_minutos, fluxo_id, feito)`, mais `obsidian_md_index` gerenciada por `obsidian.py`.
  - Todos os campos textuais (`texto`) são cifrados por registro em **AES-256-GCM** (`v1:...`) com chave protegida via DPAPI (`cofre.py`) e `PRAGMA secure_delete=ON`. Não há `PRAGMA journal_mode=WAL` ativo, embora `obsidian.py` abra conexões separadas para o mesmo arquivo `.db`.
  - **Histórico & Recall:** Envia últimas `HISTORICO_MSGS=12` mensagens (compactando turnos antigos do assistente acima de 320 chars via `compactar_historico()`). Para `recordar()` (`RECALL_MSGS=4`, janela `RECALL_DIAS=120`), lê e decifra até **400 mensagens** em Python a cada turno para ranquear interseção de tokens + recência (sem embeddings nem FTS).
- **Obsidian Vault (`obsidian.py`):**
  - Pasta padrão `~/Documents/ULTRON-Vault` (configurável por `OBSIDIAN_VAULT`). Bloqueia path traversal, symlinks, nomes reservados Windows e `plugins/ultron-vault`.
  - Injeta sempre `Preferencias.md` (até 4.000 chars) + até `OBSIDIAN_RECALL=3` notas ranqueadas por título, tags e corpo.
  - Ciclo **OKF (Open Knowledge Format):** frontmatter YAML (`updated_at`, `verified`, `stale_after`, `sources`) aplicado a `Memoria/*` e `Preferencias.md`, classificando notas em `ativo`, `obsoleto` e `arquivado` (>=60 dias vencida).
- **Agendador (`agendador.py`):** Thread única com tick de **5 s** processando lembretes, eventos/fluxos da agenda (sempre via `_negar` para ações que exijam confirmação), `briefing_matinal` diário (desligado por padrão, `BRIEFING_ATIVO=0`) e `executar_heartbeat` a cada 30 min (6 checagens read-only: OKF vencido, >=3 erros 429 em 24 h, subagentes falhos na última hora, CPU >=85 °C, vencimentos em `Inventario/*.md` e runs falhas no GitHub Actions).
- **Fluxos (`fluxos.py`):** 3 fluxos fixos (`abrir.rocket`, `modo_jogo`, `minimizar`) + CRUD em `dados/fluxos.json` (máx. 12 passos). Para no primeiro passo que der erro (detectado por heurística textual como `"cancelad"` ou `"Não encontrei"`). Também despacha 4 fluxos assíncronos para `tarefas_longas` (`pesquisa_profunda`, `lote_pdfs`, `create_mini_app`, `modo_dev`).
- **Skills (`skills.py`):** Procedimentos em `dados/skills/<slug>/SKILL.md` (corpo <=2.000 chars, índice <=15 skills ativas no prompt). Skills criadas pela IA ficam isoladas em `.pendentes/` (máx. 3) até aprovação humana. Curadoria automática marca obsoletas (>=30 d) e arquivadas (>=90 d) via `.uso.json`.
- **Aprendizado, Contexto Vivo, Autoconhecimento e Grafo:**
  - `aprendizado.py` extrai estilo, regras (`quando eu falar X...`), hábitos e apps favoritos por 4 regexes fixas e salva em `fatos` (máx. 50 fatos no total).
  - `contexto_vivo.py` injeta hora local, duração da sessão, mídia SMTC atual e no máximo 1 micro-observação por turno respeitando cooldowns.
  - `autoconhecimento.py` gera bloco com hardware, contagem de ferramentas e limites (cache 1 h).
  - `habilidades_grafo.py` gera o atlas completo (`docs/grafo-habilidades.html`, CSP estrita) com 12 domínios, 125 ferramentas e 40 arestas de sinergia.

---

#### E. Sistema de Voz e Áudio
- **Audio Front-End (`afe.py`, `afe_dsp.py`, `afe_modelos.py`):**
  - Captura contínua a 16 kHz mono via `sounddevice.InputStream` (blocos de 512 amostras / 32 ms, pré-buffer de 48 blocos ≈ 1,54 s, watchdog USB de 2,5 s).
  - Referência de eco via `pyaudiowpatch` (loopback WASAPI default render device, reamostrado por `scipy.signal.resample_poly`).
  - DSP em tempo real: **AEC PBFDAF** (8 partições × 256 amostras = cauda de **128 ms**, passo 0,25, guarda simples de *double-talk* sem compensação de *clock drift*), filtro passa-alta Butterworth 80 Hz e AGC suave pós-enunciado (`alvo_rms=0.12`).
  - Modelos baixados em `dados/modelos/afe/` com verificação SHA-256: `silero_vad.onnx`, `gtcrn_simple.onnx` e `vosk-model-small-pt-0.3.zip`.
- **Wake Word & VAD / Endpointing:**
  - **KWS local (`vosk`):** gramática restrita a variações de `ei ultron`, `ei jarvis`, `ei visao`, `para` e `[unk]`, filtrada pelo perfil ativo.
  - **VAD primário:** `sherpa_onnx` Silero VAD v5 (`threshold=0.45`); após o fim da fala (`SILENCIO_FIM=0.6s`, padrão `0.9s` no `.env.example`), o enunciado completo passa pelo denoiser GTCRN de forma síncrona na thread de áudio.
  - **VAD legado (`voz.py:Ouvido._Vad`):** tenta `webrtcvad` (ausente do `requirements.txt`), caindo sempre no fallback em Python puro (energia na banda 300–3400 Hz + ZCR + limiar RMS calibrado).
- **STT (Transcrição):**
  1. **Modo Live (`voz_live.py`):** WebSocket bidirecional Gemini Live (`gemini-2.5-flash-native-audio-preview-12-2025`, voz `Charon`), envia PCM 16 kHz e recebe PCM 24 kHz + chamadas de ferramentas locais. **Inativo em instalações limpas porque `websockets` não consta no `requirements.txt`.**
  2. **Pipeline Clássico (`voz.py` -> `transcricao.py` -> `voz_nativa.py`):** Groq Whisper `whisper-large-v3` (gate RMS >= 50, rejeição `no_speech_prob >= 0.60` / `avg_logprob <= -1.0`, circuit breaker de 300 s após 2 falhas) -> Google Web Speech (`SpeechRecognition`) -> Windows `System.Speech` via PowerShell (`tools/reconhecer_nativo.ps1`). Pós-processado por `correcoes_voz.aplicar()` e `fala.corrigir()` / `resolver_comando()`.
- **Failover de Provedores de LLM (`cerebro.py`, `config.py`):**
  - Ordem padrão (`PROVEDORES`): `groq -> gemini -> nvidia -> openai -> openrouter -> mistral -> deepseek -> cerebras -> together -> xai` (+ `ollama` / `lmstudio` locais se configurados).
  - Backoff exponencial com jitter (`IA_TENTATIVAS=2`, `IA_TEMPO_MAX_PROVEDOR=15s`, `IA_TEMPO_MAX_TOTAL=28s` em `config.py`; valores diferentes no `.env.example`), respeitando `Retry-After` e tentando auto-descoberta via `models.list()` em HTTP `404`/`410`/`402` (`:free`).
  - No streaming (`processar_stream`), tenta apenas o 1º provedor; se falhar, cai no `_loop()` completo excluindo-o. **Ressalva:** `cerebro._chamar_ia_isolada()` (usado por subagentes e renomeação de PDFs) ignora `PROVEDORES`, usa ordem fixa `("gemini", "groq", "openai", "openrouter", "deepseek")` e não tem failover, backoff nem telemetria.
- **TTS e Barge-In:**
  - Cadeia TTS (`voz.py`): **1º** Fish Audio (`https://api.fish.audio/v1/tts`, sem deltas emocionais de `registro.py`) -> **2º** Microsoft Edge TTS (`edge-tts`, aplica `rate`/`pitch` de `registro.py` + `registros_emocionais.json`) -> **3º** `pyttsx3` offline (SAPI5). Reproduz frase a frase gravando `.mp3` temporário em disco e tocando no `pygame.mixer.music` (loop poll de 15 ms); no modo Live usa `ReprodutorPcmStream` via `sounddevice.RawOutputStream` (24 kHz).
  - **Barge-in:** KWS local (`"para"` ou wake word do perfil) ou **fala livre** (`VOZ_BARGE_IN_LIVRE=True` exigindo `aec_ativo` + 6 blocos consecutivos de fala >= `0.015` RMS) interrompe `pygame.mixer` / `pyttsx3` / `ReprodutorPcmStream` e preserva o pré-buffer do comando.
- **Mixer WASAPI, SMTC, LRCLIB, Spotify, Headset Handoff e SFX:**
  - `audio_apps.py`: enumera sessões WASAPI e controla volume/mudo por processo usando `comtypes` diretamente (sem `pycaw`).
  - `midia_windows.py`: processo PowerShell oculto em loop de 2 s consultando WinRT SMTC e gerando capa `data:image/jpeg;base64` (<=256 px).
  - `letras_lrclib.py`: consulta `https://lrclib.net/api/get`, limpa sufixos no fallback 404, parseia `[mm:ss.xx]` e guarda em cache TTL (30 min hits / 5 min misses).
  - `spotify.py`: OAuth refresh token, controle de player, busca e playlists.
  - `headset_handoff.py`: desabilita/habilita dongle USB PnP (`pnputil` / `Disable-PnpDevice`) e transfere reprodução Spotify.
  - **Efeitos sonoros:** 0 sons no backend Python; todos os 13 eventos sonoros (`wakeDetected`, `speechEnd`, etc.) são sintetizados por osciladores Web Audio API no frontend (`electron/site/src/sfx-player.js`), sem nenhum `.wav` real no projeto.

---

### 3. Interface, Experiência Visual e Personalidades

#### Mapeamento de Telas, Janelas e Superfícies
1. **Tela de Desbloqueio (`#unlock`, `src/unlock.js`):** Overlay modal de 3 colunas bloqueando `#stage.inert = true`. Exibe preview ao vivo da webcam apenas como retículo estético, status real de Windows Hello / PIN / ações irreversíveis, campo de PIN e histórico das últimas 5 tentativas. Botão `"Agora não"` fecha o overlay mantendo a sessão bloqueada no backend.
2. **Overlay de Boot (`#bootOverlay`, `src/boot-screen.js`):** Exibido uma vez após o primeiro desbloqueio da sessão; acompanha 4 estágios reais (`01 Núcleo`, `02 Cofre`, `03 Áudio AFE`, `04 Pronto`) com campo estelar e mini-orbe giratório. Timeout de 12 s entra em `FALHA DE CANAL` e habilita retry ou bypass textual.
3. **Janela Principal — Modo Tático (`data-ui-mode="tactical"`, padrão):**
   - **Cabeçalho (`.bridge`):** Identidade ativa, botões de perfil/tema (ocultos no Nível 0), pílulas de status (`CPU`, `RAM`, `Disco`, `Núcleo`, `Mic`), relógio, botões de pareamento mobile, bloqueio/desbloqueio, painéis laterais e Ajustes (`Ctrl+,`).
   - **Dock Esquerdo (`#drawerChat`, `Ctrl+1`):** Histórico em memória de até 15 turnos de conversa (voz e texto).
   - **Câmara Central (`.chamber`):** Núcleo 3D/2D + grade WebGL ao fundo, pílula de voz/estado e Palco Central quando ativo.
   - **Dock Direito (`#sidePanel`, `Ctrl+2`):** Card de pareamento mobile, card de tarefas/subagentes, diário read-only das últimas 10 operações reversíveis (`/api/v1/undo`) e sinais técnicos.
   - **Console Inferior (`.console-hull`):** Última resposta, 7 chips de ação rápida, barra de comando textual e botão de microfone com medidor de nível.
4. **Janela Principal — Modo Foco (`data-ui-mode="focus"`, `Ctrl+M`):** Oculta os dois docks laterais e barras auxiliares; expande câmara e palco adaptativo para tela cheia da janela, com pílula de comando flutuante, dock inferior central (`.focus-dock`) com popovers de Histórico, Mídia e Perfil/Módulos, e ancora o núcleo no canto livre sem colisão (`anti-collision-anchor.js`, escala `0.25`).
5. **Palco Central (`palco.py` + `adaptive-stage.js` + `stage-modules/*`):**
   - **Projeções do Backend:** `video` (local via `ultron-palco://` ou YouTube/Vimeo embutido, iniciando no mudo), `imagem`, `pdf` (cartão com abertura no visualizador externo do Windows), `site` (iframe sandboxed), `texto` (progresso/mini-app via `textContent`), `noticias` (editorial 1 hero + 6 cards com setas) e `clima`/`painel` (SVGs procedurais em `palco-visual.js`).
   - **5 Módulos Interativos de Frontend (`stage-modules/`):**
     - `graph-module.js` (**Grafo .md**): aba *Habilidades* é **real e funcional** (consome `/api/v1/skills/graph`, física orbital/força, filtros, inspetor e exportação JSON); aba *Notas .md* está **quebrada** porque `app.js:2882-2883` lê `.itens` e `.ativas`, mas a API retorna `{ fatos: [...] }` e `{ skills: [...] }`, ocultando todos os fatos/skills reais.
     - `hardware-module.js` (**Hardware**): **real e funcional** (medidores SVG duplos CPU/RAM, sparklines HiDPI CPU/RAM/Disco, chip térmico e toggle de telemetria mobile 1 Hz).
     - `map-module.js` (**Mapa Tático**): **MOCK/HARDCODED** — contorno vetorial fixo do Brasil com apenas 9 cidades; origem fixa em São Paulo e qualquer destino desconhecido cai silenciosamente em Brasília (`-15.79, -47.89`), com link externo para OpenStreetMap.
     - `notes-module.js` (**Agenda & Notas**): **PARCIAL/QUEBRADO** — editor Markdown da direita funciona apenas em `localStorage` (`ultron-quick-notes`), sem botão de excluir; painel esquerdo de Agenda está **quebrado** (`app.js:2895-2896` lê `.itens` em vez de `.eventos`/`.lembretes`, e `notes-module.js` espera campos inexistentes `ev.titulo`/`ev.quando`), exibindo sempre `"Agenda livre"`.
     - `media-module.js` (**Player de Mídia**): **PARCIAL/FAKE** — metadados SMTC/Spotify são reais, mas a barra de progresso inicia fixa em `0.28` com incremento falso de `+0.0005` por frame sem seek real, a onda sonora é um seno sintético guiado pelo microfone e os botões enviam frases ao LLM/chat (e mudo sempre envia `"Mute o volume do PC"` mesmo para desmutar).
6. **Gaveta de Ajustes (`#drawer`) e Modais:** Drawer de 5 abas (`Núcleo e Voz`, `Cofre e Canal`, `Memória`, `Skills e Fluxos`, `Automação`) + rodapé de atualização/desfazer; modal de pareamento QR Mobile; modal dinâmico de confirmação de segurança. *(Nota: clicar "editar" fato em `memoria-painel.js` chama `window.prompt()`, que não é suportado no Electron.)*
7. **Mini-HUD (`mini-hud.html`, `mini-hud.js`, `mini-hud.css`):**
   - **Estilo 1 — Ilha Dinâmica (`#island`):** Janela transparente fixa `520×460` (`alwaysOnTop`, 5 posições configuráveis, 4 modos de abertura). Contém barra compacta (estado + micro-espectro HiDPI + ticker/mídia + keep-awake + timer), pilha de até 3 notificações (`island:notices`), e área expandida com 3 abas: **Pergunte** (streaming SSE + 6 ações rápidas + quit em 2 cliques), **Mídia** (capa, `media:control`, espectro e letras LRCLIB) e **Mixer** (WASAPI mestre/mic/apps com debounce 150 ms).
   - **Estilo 2 — Orbe Livre (`#freeCore`):** Orbe 3D arrastável (`116×116` compacto -> `492×320` expandido com cartão lateral e auto-teleporte 0–60 s persistido em `userData/ultron-orb-pos.json`).
8. **Shelf Drag-and-Drop (`#islandShelfOverlay`):** Sobreposição de 3 zonas (`Analisar`, `Obsidian`, `Celular`) ativa apenas no estilo Ilha. Na prática: (a) sofre corrida de *click-through* porque `miniWindow` permanece em `setIgnoreMouseEvents(true, { forward: true })` até receber `dragenter`; (b) imagens e binários (PDF/ZIP) não são analisados — viram apenas string `[Imagem: nome (bytes)]` ou `[Arquivo binário: ...]`; (c) zona `Celular` envia apenas nota de texto (<=2.000 chars) e exibe o nome hardcoded `"Galaxy A34"`; (d) zona `Analisar` quebra ao passar de 4.000 chars na chamada `submit_command()`.
9. **Núcleo 3D e Shaders GLSL:**
   - **Núcleo 3D (`persona-cores.js`):** Projeção 3D em Canvas2D CPU com blending aditivo `'lighter'` e DPR <= 2 (modo 2D disponível via `desenhar2d()`).
   - **Shader GLSL (`fluid-grid-shader.js` + `reactive-grid.js`):** WebGL2 (fallback WebGL1/Canvas2D) fullscreen fragment shader em `#gridCanvas` com 8 uniforms (`uTime`, `uResolution`, `uCorePos`, `uAudioLevel`, `uShockProgress`, `uColor`, `uAlertMix`, `uModeBoost`) gerando poço gravitacional, ondulação por áudio, ondas de choque, grade 15×15 e vinheta.

#### Sistema de Perfis / Personalidades (`personalidade.py`, `unlocks_state.py`, `profiles-config.js`)
*(Nota: `.env.example` e `README.md` ainda citam `EDITH`, mas nenhuma 4ª persona existe no código Python ou JS — `docs/SWARM_CONTRACTS.md` proíbe explicitamente `edith`.)*

| Dimensão | `U.L.T.R.O.N.` (`ultron`) | `J.A.R.V.I.S.` (`jarvis`) | `V.I.S.Ã.O.` (`visao`) |
|---|---|---|---|
| **Estado inicial** | Desbloqueado por padrão | Bloqueado (`unlocks.jarvis=false`) | Bloqueado (`unlocks.visao=false`, exige Jarvis antes) |
| **Palavra de despertar** | `Ei, ULTRON` (+ variações ASR) | `Ei, JARVIS` (+ `jarbas`, etc.) | `Ei, VISÃO` (+ `vision`, `vizaum`, etc.) |
| **Paleta HUD** | Carmesim `#D92332` / Glow `#FF4A57` | Cobalto `#3E8FBF` / Glow `#6EC4F7` | Âmbar `#F5A623` / Glow `#FFD466` |
| **Geometria 3D (`persona-cores.js`)** | Octaedro interno + gaiola icosaédrica + íris 6 lâminas + geodésica nível 1 + 2 gimbals | Esfera aramada + dodecaedro + 3 gimbals + grade polar + 84 nós orbitantes | Jóia da Mente octaédrica alongada + nó toroidal `(2,3)` + hélice dupla + 16 fragmentos |
| **Comportamento / Prompt** | Direto, incisivo, sarcasmo sutil; **proíbe** `"senhor"`, `"mestre"`, `"patrão"` (`filtrar_servilismo` ativo) | Elegante, leal, calmo, humor britânico sutil; usa `"senhor"` | Sereno, analítico, ponderado e conciso |
| **Voz TTS real** | Fish Audio (`VOZ_NUVEM_ID_ULTRON`); **Edge TTS e Gemini Live usam voz global única** | Fish Audio (`VOZ_NUVEM_ID_JARVIS`); **Edge TTS/Live iguais ao Ultron** | Fish Audio (`VOZ_NUVEM_ID_VISAO`); **Edge TTS/Live iguais ao Ultron** |
| **Banco SFX Web Audio** | `ultron_crimson_pulse` | `jarvis_cobalt_chime` | `visao_mind_harmonic` |

- **Modulação adicional:** 13 `JEITOS` (`equilibrado`, `brincalhao`, `profissional`, `mordomo`, `amigo`, `direto`, `motivador`, `narrador`, `amoroso`, `sarcastico`, `malandro`, `ignorante`, `rigoroso`), análise léxica de entrada (`nuance.py`) e prosódia Edge TTS via tags `[[registro:NOME]]` (`registro.py`).
- **Sequências exatas de desbloqueio (Synthesis Protocol):**
  1. **J.A.R.V.I.S. (3× Provocação):** Com `jarvis` bloqueado, mencionar `jarvis`/`jarbas` 3 vezes (2 comandos normais seguidos zeram o contador) dispara: 1º choque carmesim -> 2º glitch cobalto -> 3º takeover `[NEXUS_BACKUP]` (5,5 s) + desbloqueio e ativação de `jarvis`.
  2. **V.I.S.Ã.O. (Konami + Enter):** Sequência silenciosa `ArrowUp, ArrowUp, ArrowDown, ArrowDown, ArrowLeft, ArrowRight, ArrowLeft, ArrowRight, Enter` (sem `B`/`A`). Se `jarvis` estiver bloqueado, recusa (`"Você está tentando fundir algo que ainda não encontrou."`); se `jarvis` já estiver desbloqueado, lança o iframe `vision_fusion.html` (4 atos, 7,85 s) e ativa `visao`.
  3. **Sincronia Desktop <-> Mobile:** Merge lógico `OR` (`merge_unlocks_or`), impedindo regressão de núcleos já desbloqueados.

#### Interações Suportadas
- **Voz:** Captura 100% no backend Python (wake word, fala livre / barge-in, janela de seguimento de 15 s / 45 s em pergunta, push-to-talk `ctrl+alt+space` no modo clássico).
- **Texto:** Barra principal `#consoleForm`, Mini-HUD `#islandForm`/`#coreForm`, chips de verbos e modo CLI `--texto`.
- **Atalhos:** No Electron **não existe nenhum `globalShortcut` registrado** — apenas atalhos de teclado quando a janela principal está em foco (`Ctrl+1`, `Ctrl+2`, `Ctrl+,`, `Ctrl+K`, `Ctrl+M`, `Ctrl+Tab`, `Esc`, duplo-`Esc` para parada de emergência, Konami+Enter). Atalhos globais de sistema existem apenas no backend Python via biblioteca `keyboard` (`HOTKEY_FALAR` e `HOTKEY_PARAR`).
- **Drag-and-Drop & Gestos/Hover:** Arraste do Orbe Livre, Shelf na Ilha (limitado pelo passthrough), arraste/pan no Grafo e Mapa, swipe horizontal no Palco (>64 px, <500 ms), hover da Ilha, parallax/arraste no núcleo 3D.
- **Multi-monitor:** **Não suportado** para Mini-HUD e Orbe Livre (`main.js` fixa tudo em `screen.getPrimaryDisplay()`).
- **Tela cheia:** Detecção Win32 real no backend (`desktop_runtime.py:_janela_tela_cheia_ativa`) ocultando a Mini-HUD e pausando todos os loops de animação no Electron (`game-aware`).

---

### 4. Integrações e Ponte com o Ecossistema

#### Integrações Locais do Windows
- **APIs Win32 (`ctypes`):**
  - `kernel32.dll`: `SetThreadExecutionState` (`keep_awake.py`), `GetLogicalDrives`/`GetDriveTypeW`, `CreateFileW` + `DeviceIoControl` para ejeção USB (`FSCTL_LOCK_VOLUME`, `FSCTL_DISMOUNT_VOLUME`, `IOCTL_STORAGE_EJECT_MEDIA`), `OpenProcess`/`TerminateProcess`/`SetPriorityClass`/`SetProcessAffinityMask`, `SetConsoleMode` (desativa QuickEdit), `SetProcessInformation` (desativa EcoQoS), `GetTickCount`, `LocalFree`.
  - `ntdll.dll`: `NtSuspendProcess`, `NtResumeProcess`, `NtSetSystemInformation(80, 5)` (purga de Standby List).
  - `user32.dll`: `EnumWindows`, `ShowWindow`, `PostMessageW(WM_CLOSE)`, `GetForegroundWindow`, `IsHungAppWindow`, `GetLastInputInfo`, `LockWorkStation`, `keybd_event` *(legado; `SendInput` não é usado)*, `SendMessageTimeoutW(ImmersiveColorSet)`, `EnumDisplaySettingsW`/`ChangeDisplaySettingsW`, `MessageBoxW`.
  - `psapi.dll` (`EmptyWorkingSet`), `gdi32.dll` (`SetDeviceGammaRamp`), `dwmapi.dll` (`DwmGetWindowAttribute`), `shell32.dll` (`SHQueryUserNotificationState`, `IsUserAnAdmin`), `crypt32.dll` (`CryptProtectData`/`CryptUnprotectData`), `ole32.dll` (`CoInitializeEx`/`CoUninitialize`).
- **COM / WASAPI / `pywin32` / WinRT:**
  - `audio_apps.py` implementa interfaces COM do Core Audio (`IMMDeviceEnumerator`, `IAudioSessionManager2`, `ISimpleAudioVolume`, `IAudioEndpointVolume`, `IAudioMeterInformation`) diretamente via `comtypes` (**não usa `pycaw`**).
  - `pywin32` (`win32com.client`) é usado exclusivamente em `desfazer.py` para restaurar itens da Lixeira (`Shell.Application` `NameSpace(10)`).
  - `winrt` (`winrt-Windows.Security.Credentials.UI`) é usado em `biometria.py` para o Windows Hello; já o SMTC em `midia_windows.py` usa PowerShell chamando `System.Runtime.WindowsRuntime` em vez dos bindings `winrt` em Python.
- **Registro e Energia:** `winreg` para tema escuro (`HKCU\...\Personalize`), caminho do Steam e entradas de Startup (`Run`/`RunOnce`); `powercfg` via subprocesso para planos de energia; `KeepAwakeController` para impedir suspensão.
- **Processos, Arquivos e Automação de UI/Tela:** `psutil`, `send2trash`, `pyautogui` (`FAILSAFE=True`, `PAUSE=0.02`), `pyperclip`, `pytesseract` + `tesseract.exe` (`por+eng`), `opencv-python-headless` (`cv2` webcam + gestos) e `playwright` opcional (Edge/Chromium headed). **Não utiliza `mss`, `selenium`, `uiautomation` nem `pywinauto`.**

#### Integrações Externas e APIs
| Integração | Módulo(s) | Biblioteca / Protocolo | Endpoints / Destinos Reais | Configuração / Chaves |
|---|---|---|---|---|
| **Provedores LLM (10 + 2 locais)** | `cerebro.py`, `config.py` | SDK `openai` (HTTP/SSE) | Groq, Gemini, NVIDIA Build, OpenAI, OpenRouter, Mistral, DeepSeek, Cerebras, Together, xAI, Ollama (`127.0.0.1:11434/v1`), LM Studio (`127.0.0.1:1234/v1`) | `PROVEDORES`, `*_API_KEY`, `*_MODEL`, `*_BASE_URL` |
| **Gemini Live Áudio** | `voz_live.py` | `websockets` (WSS, header `x-goog-api-key`) | `wss://generativelanguage.googleapis.com/.../BidiGenerateContent` | `GEMINI_API_KEY`, `GEMINI_LIVE_MODEL`, `GEMINI_LIVE_VOICE` |
| **Groq Whisper STT** | `transcricao.py` | `requests` (multipart POST) | `https://api.groq.com/openai/v1/audio/transcriptions` (`whisper-large-v3`) | `GROQ_API_KEY`, `VOZ_MOTOR` |
| **Google Web Speech** | `voz.py` | `SpeechRecognition` | API web não-oficial do Google (`recognize_google`) | `VOZ_MOTOR`, `VOZ_NATIVA` |
| **Fish Audio TTS** | `voz.py` | `requests` (POST) | `https://api.fish.audio/v1/tts` | `VOZ_NUVEM_CHAVE`, `VOZ_NUVEM_ID*`, `VOZ_NUVEM_MODELO` |
| **Microsoft Edge TTS** | `voz.py` | `edge-tts` (WebSocket) | Serviço Microsoft Edge Read Aloud | `VOZ`, `VOZ_RATE`, `VOZ_PITCH` |
| **Spotify Web API** | `spotify.py`, `tools/autorizar_spotify.py` | `requests` (OAuth2) | `https://accounts.spotify.com/api/token`, `https://api.spotify.com/v1/*` | `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`, `SPOTIFY_REFRESH` (cofre/`.env`) |
| **LRCLIB Letras** | `letras_lrclib.py` | `requests` (GET) | `https://lrclib.net/api/get` | Pública (sem chave) |
| **Clima (Open-Meteo)** | `ferramentas.py` | `requests` (GET) | `geocoding-api.open-meteo.com`, `api.open-meteo.com/v1/forecast` | `CIDADE` |
| **Notícias (G1 / GE)** | `ferramentas.py` | `feedparser` + `requests` | `g1.globo.com/rss/g1/{,tecnologia,economia,mundo}`, `ge.globo.com/rss/ge` | Sem chave |
| **Busca Web & YouTube** | `ferramentas.py` | `ddgs` + `requests` | DuckDuckGo + fallback `youtube.com/results` | Sem chave |
| **Telegram Bot** | `telegram_bot.py` | `python-telegram-bot` | Telegram Bot API (long polling) | `TELEGRAM_TOKEN`, `TELEGRAM_USER_ID` |
| **GitHub Releases & Actions** | `atualizacao.py`, `agendador.py` | `urllib` / `requests` | `api.github.com/repos/.../releases/latest` e `/actions/runs` | `HEARTBEAT_GITHUB_REPO`, `GITHUB_TOKEN` |
| **Modelos AFE** | `afe_modelos.py` | `requests` (stream + SHA-256) | Releases `k2-fsa/sherpa-onnx` e `alphacephei.com/vosk/models/` | `AFE_ATIVO` |

#### Ponte Desktop <-> Mobile (`mobile_api.py`, `mobile_bridge.py`, `mobile_commands.py`, `mobile_pairing.py`, `docs/bridge_protocol.json`)
- **Rede & Transporte:** Ouve em `0.0.0.0:8765` (quando há pareamento ativo) aceitando apenas IPs privados RFC 1918/ULA, loopback (`127.0.0.0/8`, `::1`), faixa Tailscale CGNAT (`100.64.0.0/10`) e hosts `.local`/`*.ts.net` (a menos que `ULTRON_MOBILE_ALLOW_NON_PRIVATE_CLIENTS=1`).
- **5 Rotas em `mobile_api.py` (ZERO rotas SSE no servidor mobile):**
  1. `GET /ws/mobile/bridge` (Upgrade `websocket`): canal primário RFC 6455 (`ultron-bridge/2.0`, heartbeat 5 s / timeout 15 s; código aceita frame até 1 MiB, embora `bridge_protocol.json` declare 256 KiB).
  2. `GET /api/mobile/poll?wait_s=1..25`: long-poll legado (padrão 20 s) para entregar comandos Desktop -> Mobile.
  3. `POST /api/mobile/command`: executa comandos Mobile -> Desktop via `MobileCommandDispatcher`.
  4. `POST /api/mobile/result`: devolve resultado de comando polled ao Desktop.
  5. `POST /killswitch`: trava a estação Windows (`LockWorkStation()`) e bloqueia `sessao.bloquear()` mediante `command == "LOCK_WORKSTATION"` e `source == "ULTRON_MOBILE"`.
- **Segurança & Pareamento:** Segredos de 32 bytes cifrados via `cofre` em `dados/mobile_pairing.json`; QR codes SVG separados para LAN e Tailscale (`ultron://pair?...`); toda requisição e todo envelope WS são assinados por **HMAC-SHA256** (`timestamp.nonce.payload`), com janela de clock `±60 s` e `NonceStore` anti-replay (TTL >=120 s, máx. 10.000 nonces).
- **Métodos WS RPC (7):** `ping`, `unlocks_sync`, `md_delta_sync`, `telemetry_subscribe`, `telemetry_sample`, `desktop_remote_action`, `mobile_island_push`.
- **Comandos aceitos:**
  - **Mobile -> Desktop (26 comandos em `ALLOWED_COMMANDS`):** `PING`, `STATUS`, `PC_STATUS`, `PC_TEMP`, `PC_THERMAL`, `PC_OPEN_APP`, `PC_MEDIA`, `PC_SPOTIFY`, `PC_CLIPBOARD_PUSH`, `PC_CLIPBOARD_PULL` (redige tokens/chaves), `PC_POWER_PLAN`, `PC_APP_VOLUME`, `PC_KILL_FROZEN`, `PC_BACKUP`, `PC_CLEAN_DISK`, `PC_EJECT_USB`, `PC_LIST_SKILLS`, `PC_RUN_SKILL`, `PC_SYNC_MOBILE_SKILLS`, `PC_SYNC_UNLOCKS`, `SYNC_UNLOCKS`, `PC_TASKS`, `PC_TASK_STATUS`, `PC_DELEGATE_TASK` (apenas `pesquisador`, `analista_arquivos`, `lote_pdfs`), `PC_TASK_CANCEL`, e `PC_EXEC_TOOL` (restrito a 11 sub-ferramentas seguras).
  - **Desktop -> Mobile (27 comandos em `ALLOWED_MOBILE_COMMANDS`):** 20 comuns (`PING`, `DEVICE_STATUS`, `OPEN_APP`, `OPEN_CAMERA`, `TORCH_*`, `VOLUME_*`, `MEDIA`, `VIBRATE`, `NOTE`, `READ_CALENDAR`, `READ_MESSAGES`, `LIST_SKILLS`, `RUN_SKILL`, `HEADSET_HANDOFF`, `PERMUTACAO_DO_FONE`) + 7 sensíveis (`WHATSAPP`, `WHATSAPP_CALL`, `SMS`, `REPLY_MESSAGE`, `DIAL`, `CALL_PHONE`, `CREATE_EVENT`).
- **Notificações espelhadas e separação de responsabilidades:** `mobile_island_push` valida payload e publica no barramento SSE do Desktop (`island:notices`), enquanto `POST /api/v1/mobile/island` empurra cartões do Desktop para o Mobile. A arquitetura impõe independência cognitiva (`mobile_api.py` bloqueia chaves como `system_prompt`, `tool_registry`, `llm_messages`) e isolamento air-gapped de `plugins/ultron-vault`.
- **Deriva crítica de repositórios encontrada:** O diretório `d:\downloads\Projeto Padrão\ultron-mobile` está **desatualizado** (implementa apenas HTTP `POST /api/mobile/command` e `POST /killswitch`, sem WebSocket `/ws/mobile/bridge`, sem `/api/mobile/poll`, sem parser de QR `ultron://pair` e sem suporte Tailscale `100.64.0.0/10`). A implementação completa `ultron-bridge/2.0` citada em `docs/SWARM_CONTRACTS.md` está na pasta paralela `d:\downloads\Projeto Padrão\pasta para o antigravity\U.L.T.R.O.N.-Mobile`.

---

### 5. Performance, Confiabilidade e Engenharia

#### Otimizações Reais Existentes
- **Roteador Zero-LLM + Roteador de Domínios:** Comandos triviais (`fast_path.py` + `_acao_rapida`) evitam totalmente chamadas de rede/LLM; nos demais casos, `rotear_ferramentas()` reduz de 125 schemas para `<=15` (ou `0` em conversa pura) com continuidade de 30 s.
- **Waterfall de Latência (`latencia.py`):** Mede marcas `perf_counter()` ponta a ponta (`stt`, `prep`, `ttft`, `tool`, `tts1`, `total_audio`) emitindo 1 linha `[LATENCIA]` por turno *(com lacuna em turnos só-texto e risco de sobrescrita concorrente por usar slot global único `_TURNO_ATIVO`)*.
- **Keep-Alive & Conexões:** Não existe ping Keep-Alive periódico para APIs de LLM; o reuso ocorre apenas pelo pool `httpx.Client` interno dos clientes `OpenAI(...)` em `cerebro._clientes`. O SSE `/api/v1/stream` envia `: ping` a cada 15 s, e `keep_awake.py` usa thread dedicada para `SetThreadExecutionState`.
- **Caches com TTL verificados no código:**
  - Catálogo de apps (`ferramentas_apps._cache_apps`): **600 s**
  - Relatório `hardware.descrever()`: **60 s**
  - Continuidade de domínio (`ferramentas._JANELA_CONTINUIDADE_S`): **30 s**
  - Cooldown Gemini Live fallback (`main.py`): **30 s**
  - Uso de disco (`desktop_runtime._DISK_USAGE_TTL_S`): **10 s** | Árvore de PIDs filhos: **15 s** | Dedup de fala de notificação: **2 s**
  - Autoconhecimento (`autoconhecimento.py`): **3.600 s** (1 h)
  - LRCLIB (`letras_lrclib.py`): **1.800 s** (hit) / **300 s** (miss, máx. 128 entradas)
  - Diário `desfazer.py`: **7 dias** (máx. 50 operações / 4 MB)
  - Grafo `/api/v1/skills/graph`: cache infinito em memória (nunca invalidado até reiniciar).
- **SSE Push + Superfície Única + Hardening Chromium:** `IslandEventBus` eliminou o polling de 220 ms no renderer; a Ilha Dinâmica usa superfície fixa `520×460` sem resize de HWND, enviando `hit_rects` (até 16 retângulos) com `cursorGuard` de 120 ms; `main.js` aplica 5 flags Chromium (`disable-background-networking`, `disable-component-update`, `disable-sync`, `no-pings`, `renderer-process-limit=1`) e pausa rAF/GPU ao detectar app em tela cheia Win32.

#### Cobertura Atual de Testes (Executada nesta Auditoria)
*(Nota: Os testes Python são fortemente baseados em mocks de LLM/Win32/áudio, e os testes Electron rodam 100% em Node.js com DOM simulado e asserções via regex no código-fonte — **não há nenhum teste E2E em navegador Chromium/Electron real**.)*

- **Suíte Python (`venv\Scripts\python.exe -m pytest tests -q --tb=no`):** **1.131 passaram, 2 falharam, 1 pulado, 37 subtestes passaram** em 163,76 s (118 arquivos em `tests/`).
  - **Falha real verificada hoje:** `tests/test_registro_emocional.py` (`test_fala_recebe_texto_limpo_e_o_registro` e `test_stream_remove_a_marca_da_tela_e_da_fala`). Motivo: o teste espera `"Lamento, senhor."`, mas `personalidade.filtrar_servilismo()` do perfil `ultron` remove `", senhor"` deixando `"Lamento."` — regressão não corrigida entre os módulos.
  - **Bug de execução no root:** Rodar `pytest` sem especificar `tests/` tenta coletar `build/` e `pasta para o antigravity/` e falha na importação de `numpy._core._multiarray_umath` (incompatibilidade entre `venv` em Python 3.15.1 e `runtime/python` em 3.14.10 no `sys.path`), pois não existe `pytest.ini` restringindo `testpaths = tests`.
- **Testes de Segurança (`venv\Scripts\python.exe -m unittest testes_seguranca`):** **58/58 passaram** em 3,67 s (validam pisos de risco, redator, bloqueio local vs remoto e bloqueio de chamada direta a ferramentas).
- **Suíte Electron (`cd electron && npm test`):** **130/130 passaram** em 4,56 s (23 arquivos em `electron/test/*.test.js` e `electron/site/test/*.test.mjs`).
- **Áreas sem cobertura efetiva ou cegas aos testes atuais:** UI real no Chromium (por isso `window.prompt()` quebrado em `memoria-painel.js`, o mismatch de JSON em `notes-module.js`/`graph-module.js` e a corrida de drag-and-drop do Shelf passaram despercebidos), hardware físico (webcam, microfone real, Bluetooth, ejeção USB), cadeias de bypass via `registrar_programa`, `/bloco1/executar`, `/bloco2/executar` e `/island/shelf`.

#### Segurança e Privacidade
- **Frontend (Electron):** `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`, navegação bloqueada fora de `file://`, `setWindowOpenHandler` negado, câmera bloqueada sem áudio e restrita à `mainWindow`. Varredura completa confirmou **zero** `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `eval()` ou `new Function()` em produção.
  - **Ressalvas frontend:** CSP de `index.html` permite `http:` em `img-src`/`media-src`/`frame-src` e `'unsafe-inline'` em `style-src`; 10 canais IPC `api:*` em `electron/main.js:92-100` omitem a checagem `isSender(event, mainWindow)`.
- **Armazenamento de Chaves & Histórico (`cofre.py`, `memoria.py`, `.env`):**
  - Cofre (`dados/cofre.json`) e SQLite (`dados/ultron.db`) usam **AES-256-GCM** com chave mestra em `dados/.cofre.chave` protegida por **Windows DPAPI** (`CryptProtectData`), caindo em chave em texto plano apenas se DPAPI falhar. *(A constante `cofre.ENTROPIA_LABEL` é definida e nunca passada ao `CryptProtectData`.)*
  - `.env` em texto plano continua coexistindo e sendo lido como fallback (`ULTRON_PIN` em claro ainda aceito junto a `ULTRON_PIN_HASH`).
  - Bug no redator de logs: `cofre.guardar()` não re-executa `cofre._redacao_extra()`, então novos segredos salvos via UI só entram na lista de redação após reiniciar o app.
- **Autenticação Local & API Loopback:**
  - `desktop_api.py` aceita apenas `127.0.0.1`, valida exatamente `Host`, `Origin` e `X-ULTRON-Token` (43 chars) e não emite headers CORS.
  - **Falha grave de autorização na API:** Das 79 rotas ativas, **apenas `POST /api/v1/tarefas/aprovar` verifica se `sessao` está desbloqueada**. Qualquer chamada autenticada pelo token local pode executar comandos, alterar o cofre ou ler arquivos antes mesmo do usuário desbloquear a tela.
- **Permissões e Bypasses Reais em Ações Destrutivas (`seguranca.py`, `permissoes.json`):**
  1. **Bypass de Modo Admin (`seguranca.py:317-318`):** Se o processo rodar elevado e a sessão local estiver desbloqueada, `seguranca.autorizar()` aprova **tudo** sem confirmação e sem PIN (inclusive `CRITICO`, `IRREVERSIVEIS` e `SEMPRE_CONFIRMAR`).
  2. **Bypass de `ALTO` com sessão desbloqueada:** 12 ferramentas de risco `ALTO` (incluindo `limpar_disco`, `limpar_duplicados`, `encerrar_apps_travados`, `gerenciar_inicializacao_sistema`, `create_mini_app`, `detectar_objetos` e `detectar_gestos_mao` na webcam) executam **sem pedir confirmação**.
  3. **RCE sem confirmação via `registrar_programa`:** `criar_arquivo` (`MEDIO` allowlisted em Downloads) -> `registrar_programa` (`BAIXO`, sem confirmação) -> `abrir_programa` (`BAIXO`) permite criar e executar `.bat`/`.cmd` sem nenhum prompt ao usuário.
  4. **Rotas HTTP fora do portão:** `POST /api/v1/bloco1/executar`, `POST /api/v1/bloco2/executar` e `POST /api/v1/island/shelf` não passam por `ferramentas.executar()` nem por `seguranca.autorizar()`/`_protegido()` (permitindo ler até 64 KB de arquivos fora da allowlist no Shelf).

---

### 6. Instalação, Empacotamento e Distribuição Atual

#### Como Instalar e Rodar do Zero (Código-Fonte)
1. **Pré-requisitos:** Windows x64, **Python 3.12+** (CI usa 3.12; runtime embarcado usa 3.14.10; `venv` local está em 3.15.1), **Node.js >= 18 LTS**.
2. **Backend Python:**
   ```powershell
   python -m venv venv
   .\venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
   - **Dependências extras omitidas do `requirements.txt`:** para funcionalidades completas é necessário instalar manualmente `websockets` (Gemini Live), `playwright` + `python -m playwright install chromium` (navegador controlado), `pytesseract` (localização na tela), `pypdf` (PDFs Bloco 1), `pillow-heif` (imagens HEIC) e opcionalmente `webrtcvad`.
3. **Dependências Externas (Binários):**
   - `Tesseract-OCR` (`tesseract.exe` + dados `por` e `eng`) para `ler_texto_tela`/`localizar_na_tela`.
   - `WinRAR` (`UnRAR.exe`) ou `7-Zip` (`7z.exe`) para extrair `.rar` no Bloco 1.
   - Pacote de fala `pt-BR` do Windows para `voz_nativa.py`; `git`, `docker`, `nvidia-smi` e CLIs (`claude`/`codex`/`gemini`/`opencode`/`ollama`) para ferramentas de dev/hardware. *(Observação: `ffmpeg` **não** é requerido pelo código.)*
4. **Frontend Electron:**
   ```powershell
   cd electron
   npm install
   ```
5. **Configuração (`.env`):** Copiar `.env.example` para `.env` e preencher **pelo menos uma chave de IA** (ex.: `GEMINI_API_KEY` ou `GROQ_API_KEY`), pois sem chave `desktop.py` aborta a abertura. Opcionalmente definir `ULTRON_PIN_HASH` via `python tools/definir_pin.py`, credenciais Spotify via `python tools/autorizar_spotify.py` e `TELEGRAM_TOKEN`/`TELEGRAM_USER_ID`.
6. **Execução:** `iniciar_desktop.bat`, `python desktop.py`, `python launcher.py` ou `ULTRON.exe`.

#### Empacotamento e Distribuição Existentes
O repositório mantém **dois pipelines paralelos** de empacotamento (disparados manualmente via `tools/build_setup.py` + `tools/publicar.py`; o GitHub Actions em `.github/workflows/` roda apenas testes e checagem de arquivos proibidos, **sem build/release automatizado**):
1. **Instalador Completo Nativo (Inno Setup 6):**
   - `tools/build_python_runtime.py` baixa Python `3.14.10` Embedded (64-bit) e instala pacotes em `runtime/python/` (atualmente com **416,53 MB** e **185 pacotes** em disco).
   - `electron/package.json` (`npm run pack`) gera `electron/dist/win-unpacked/U.L.T.R.O.N. Desktop.exe` + `resources/app.asar`. (`npm run dist` também declara alvos `nsis` e `portable`, não usados pelo `build_setup.py`.)
   - `tools/ultron_launcher.cs` é compilado com `csc.exe` para `ULTRON.exe` (84 KB).
   - `installer/ultron_setup.iss` (Inno Setup 6, LZMA2/max, per-user em `%LOCALAPPDATA%\Programs\ULTRON`) gera `installer/dist/ULTRON-Setup-v3.1.0.exe` (**252,34 MB** em disco; também existe `ULTRON-Setup-v3.0.0.exe` com 252,32 MB).
2. **Instalador Bootstrap Online (PyInstaller + ZIP de código):**
   - `installer/ultron_setup.py` compilado via PyInstaller vira `ULTRON-Setup.exe` (**7,88 MB**), distribuído dentro de `ULTRON-Desktop-v3.1.0.zip` (**9,26 MB**), que exige Python 3.12+ e Node.js pré-instalados na máquina de destino para rodar `venv`, `pip install` e `npm install` online.

#### Assinatura, Auto-Updater, Onboarding, Crash Recovery e Logs
- **Assinatura Authenticode:** **Todos os executáveis estão NÃO ASSINADOS (`NotSigned`)** — verificado via `Get-AuthenticodeSignature` em `ULTRON.exe`, `ULTRON-Setup.exe`, `ULTRON-Setup-v3.0.0.exe` e `ULTRON-Setup-v3.1.0.exe`.
- **Auto-Updater (`atualizacao.py` + `assinatura.py`):** **Real e funcional em nível de código** — consulta GitHub Releases, exige HTTPS + hosts GitHub, verifica assinatura **Ed25519** em `SHA256SUMS.txt.sig` e hash SHA-256 do `.zip`, faz backup prévio para `rollback()` e dispara `.bat` com `robocopy` após saída do app. **Porém, possui falha arquitetural grave:** o updater baixa `ULTRON-Desktop-vX.Y.Z.zip` (que contém código-fonte solto em `electron/site/*`, mas não atualiza `runtime/python/` nem reconstrói `electron/win-unpacked/resources/app.asar`), deixando a UI empacotada pelo Inno Setup congelada após o update.
- **Primeiro Uso (Onboarding):** Não há wizard gráfico inicial. O `ultron_setup.iss` copia `.env.example` para `%APPDATA%\ULTRON\.env` sem chaves e abre `ULTRON.exe`, que imediatamente fecha com erro Tkinter pedindo chave de IA.
- **Crash Recovery:** Não há `sys.excepthook` global no Python, nem handlers `uncaughtException` / `render-process-gone` / auto-restart no Electron `main.js`. `main.py:757` ainda encerra com `os._exit(0)`, pulando blocos `finally` e hooks `atexit` (como desligamento de `keep_awake`).
- **Logs Amigáveis:** Backend grava logs rotativos (5 MB × 3 arquivos, UTF-8, com redator) em `logs/ultron.log` e `logs/seguranca.log`, e o instalador grava em `logs/setup.log`. O processo principal Electron não grava arquivo de log próprio.

---

### 7. Raio-X Brutalmente Honesto: Dívidas Técnicas, Gambiarras e Fragilidades

#### 1. Automações Frágeis, Quebradas ou No-Op
- **Launcher corta o `PATH` do usuário (`tools/ultron_launcher.cs:257-269`, `launcher.py:160-169`):** Ao rodar via `ULTRON.exe`, `PATH` é sobrescrito para conter apenas `runtime/python`, `System32` e `WINDIR`. Com isso, `git`, `docker`, `nvidia-smi`, `node`, `npm`, `flutter` e agentes CLI (`claude`, `codex`, `gemini`, `ollama`) deixam de ser encontrados por `shutil.which()`.
- **Ferramentas e rotas de backend quebradas em produção:**
  - `clicar_em_texto` (`ferramentas.py:1713-1716`) chama `clicar()` diretamente e dispara `PermissionError` de `_AUTORIZADO`.
  - `preparar_worktree_dev` (`ferramentas.py:3534-3536`) usa `config.BASE` como default e é sempre bloqueado por `_protegido()`.
  - `POST /api/v1/agenda` (`desktop_api.py:617`) chama função inexistente `ferramentas._quando_do_texto` -> **HTTP 500**.
  - `POST /api/v1/media/control` (`desktop_api.py:818`) chama `ferramentas.controlar_midia()` fora de `ferramentas.executar()` -> **`PermissionError` / HTTP 500**.
  - `GET /api/v1/mobile/telemetry` tem handler implementado, mas **não foi registrada em `_GET_ROUTES`** -> **sempre retorna 404**.
  - `POST /api/v1/mobile/pairing/revoke` (`desktop_runtime.py:1291-1298`) chama por engano `midia_windows.parar_monitor()` ao revogar o último celular, matando o monitor de mídia do próprio Desktop.
- **Automações "fantasma" (No-Op):** `processos_ops.desconectar_bluetooth_inativo` fixa `minutos_sem_audio=0` para todos os dispositivos e nunca desconecta nada; `disco_ops.ejetar_usb_ocioso` ignora o parâmetro `minutos_ocioso` e tenta desmontar todo pendrive imediatamente a cada 15 s na vigilância; `processos_ops._esta_reproduzindo_audio` usa `cpu_percent > 15.0` em vez de WASAPI real para decidir se uma aba do navegador está tocando som.
- **Fragilidade de `pyautogui`, `time.sleep` e OCR:** O código Python não-teste acumula **35 chamadas `time.sleep()`** (incluindo spin-waits `0.01s` por até 4 s segurando locks HTTP em `desktop_runtime.py`, 1,2 s enumerando processos em `_app_rodando()`, 6 s de polling da Lixeira e até 3 s em `headset_handoff.py`) e **9 chamadas `pyautogui.*`** cegas (sem escala DPI, sobrescrevendo o clipboard do usuário em `digitar_texto`, ou simulando 50× `volumedown` + 50× `volumeup` em fallback). `ler_texto_tela` grava PNG em `%TEMP%` e bloqueia até 45 s no `tesseract.exe`.
- **Limitações UAC / UIPI:** Apenas `minimizar_janelas` e `fechar_aplicativo` detectam `ERROR_ACCESS_DENIED (5)`. Injeção de teclado/mouse (`pyautogui`/`keybd_event`), suspensão/encerramento de processos, purga de Standby List, exclusão de `HKLM\...\Run`, temperatura ACPI WMI e criação de regra de firewall (`netsh`) falham silenciosamente ou são negados sem elevação — mas elevar o app ativa o **Admin Mode Bypass** total de segurança.

#### 2. Telas e Componentes Visualmente Inconsistentes, Mockados ou Irregulares
- **Edição de fatos quebrada (`memoria-painel.js:29`):** Usa `window.prompt()`, inexistente no Electron — clicar em "editar" um fato não funciona no app real.
- **Módulos do Palco com fiação de dados quebrada:** `notes-module.js` (Agenda sempre mostra `"Agenda livre"`) e `graph-module.js` (aba `Notas .md` nunca exibe fatos/skills reais do backend) por incompatibilidade de chaves (`itens`/`ativas` vs `eventos`/`lembretes`/`fatos`/`skills`) que os mocks dos testes Node ocultaram.
- **Módulos simulados como se fossem reais:** `map-module.js` só conhece 9 cidades e joga qualquer endereço desconhecido em Brasília; `media-module.js` exibe barra de progresso falsa iniciando em `0.28` e waveform sintética baseada no microfone, além de enviar texto ao chat para controlar volume/mudo (e `"Mute o volume do PC"` mesmo ao desmutar).
- **Shelf Drag-and-Drop quebrado pela janela click-through:** `miniWindow` fica em `setIgnoreMouseEvents(true, { forward: true })`, impedindo drops do Windows Explorer na barra compacta quando o ponteiro não estava previamente sobre um `hit_rect`; além disso, imagens e PDFs não são lidos e o envio acima de 4.000 chars falha no `submit_command`.
- **Diálogos bloqueantes e desync visual:** 7 fluxos ainda disparam `window.confirm()` nativo do Chromium; `app.js:2958` sobrescreve `updateLine.textContent` destruindo os elementos filhos `#updateVersion` e `#updateState`; `app.js` não repassa `orb` às cinemáticas `synthesis-cinematics.js` (deixando o overlay de invasão/fusão no orbe inativo); `#bootOverlay` exibe `v2.1` hardcoded; `preview.html` divergiu de `index.html`; **não há suporte multi-monitor** para a Ilha/Orbe.
- **Testes falhando no estado atual:** Os 2 testes de integração de `test_registro_emocional.py` falham hoje contra `personalidade.filtrar_servilismo()`.

#### 3. Configurações Manuais, Hardcodes e Artefatos Pessoais
- **Dispositivos e jogos pessoais do autor no código de produção:** `"Galaxy A34"` hardcoded em `desktop_runtime.py` (4 linhas), `mini-hud.html`, `mini-hud.js` e `habilidades_grafo.py`; `"Attack Shark L30 Pro"` em `headset_handoff.py` e `ferramentas.py`; `"Rocket League"` em `cerebro.py` (`modo jogo`), `fluxos.py` (`abrir.rocket`, `modo_jogo`), `fala.py` e `correcoes_voz.py`.
- **Caminhos e perfis pessoais hardcoded:** `tools/aplicar_nesta_pc.py` (`C:/U.L.T.R.O.N/...`), `tools/publicar.py` (`viniciusnpaula-bit`), `docs/SWARM_CONTRACTS.md` (`D:\downloads\Projeto Padrão\...`), `ferramentas.py` (`C:/Program Files/Tesseract-OCR/tesseract.exe`), `disco_ops.py` (`C:\Program Files\WinRAR\UnRAR.exe` e `7z.exe`).
- **Configuração que ignora `DIR_DADOS`:** `desktop_runtime._microphone_settings_path()` grava fixo em `%LOCALAPPDATA%\ULTRON\microphone.json`, ignorando modo portátil/`ULTRON_DATA_DIR`.
- **Typo e resíduos legados:** `"Ultrason, teste de voz concluído."` (`desktop_runtime.py:770`); menções órfãs a `EDITH` em `README.md` e `.env.example`; `ultron-mobile/` desatualizado em relação a `pasta para o antigravity/U.L.T.R.O.N.-Mobile/`.

#### 4. Funcionalidades Infladas, Redundantes, Código Morto e Lockfiles Quebrados
- **Monólitos com importações circulares tardias:** `ferramentas.py` (3.697 linhas), `desktop_runtime.py` (2.856), `app.js` (2.970), `cerebro.py` (2.070), `style.css` (4.404), `graph-module.js` (1.417), `mini-hud.js` (1.472) e `mobile_commands.py` (1.412).
- **Código morto:** ~270 linhas de `desenhar3d()` em `orb.js`, constantes de tamanho não usadas em `main.js`, 17 `<span>` ocultos legados em `index.html`, `stepSpring` em `anti-collision-anchor.js`, `window.require` em `zoom-lock.js` (morto com `sandbox: true`), `consumir_pcm_barge_in()` em `afe.py`, `ENTROPIA_LABEL` em `cofre.py`, handler morto `/api/v1/mobile/telemetry` em `desktop_api.py`.
- **Redundância e contradição:** `ajustar_brilho` vs `ajustar_brilho_e_cor_tela`; normalização Unicode copiada em 9+ módulos Python; 2 sistemas de instalação concorrentes (`ultron_setup.iss` vs `ultron_setup.py` + PyInstaller); `autoconhecimento.py` ainda injeta `"não tem app de celular"` no prompt apesar de 4 ferramentas de celular ativas.
- **Runtime embutido inflado e lockfiles dessincronizados:** `runtime/python/` empacotado no instalador soma **416,53 MB / 185 pacotes** contaminado com bibliotecas alheias ao lockfile (`boto3`, `botocore`, `azure-*`, `datasets`, `fastapi`, `APScheduler`), enquanto `requirements.lock` e `tools/requirements-lock-win-py314.txt` omitem `sherpa-onnx`, `vosk`, `scipy`, `pyaudiowpatch` e `websockets`.
- **Lacuna de testes E2E:** 130 testes Node sem browser real + mocks Python extensivos dão falsa sensação de 100% funcionando.

#### 5. Gargalos Remanescentes de Latência, RAM, CPU e Startup
- **Loops gráficos pesados no Electron:** 3 a 4 loops `requestAnimationFrame` a 60 FPS simultâneos (`#field`, `#gridCanvas` WebGL fragment shader, `#orbCanvas` projeção 3D CPU, `#bootOrbCanvas`), `backgroundThrottling: false`, 40 declarações CSS `backdrop-filter` e `renderer-process-limit=1` compartilhando uma única thread entre `mainWindow` e `miniWindow`. `map-module.js` ainda chama `getComputedStyle()` a 60 FPS parado.
- **Subprocessos PowerShell recorrentes e residentes:** `midia_windows.py` mantém um PowerShell WinRT residente em poll a cada 2 s; `ajustar_brilho`, `hardware.py`, `ferramentas_apps.py` e `voz_nativa.py` (por enunciado!) abrem novos processos `powershell.exe` (500–800 ms+ de overhead cada).
- **Polling interno caro e COM churn:** `_island_monitor_tick()` roda a cada 0,5 s fazendo stat de arquivos (`desktop_autostart`, `mobile_pairing`), Win32 DWM/PID walk e `audio_apps.obter_pico_saida_wasapi()` — e `audio_apps.py` chama `CoInitializeEx`, reconstrói classes `comtypes` e `CoUninitialize` a cada chamada. `seguranca.permissoes()` relê e parseia `permissoes.json` do disco em cada autorização.
- **Vazamento de memória em `_events` e caches:** `desktop_runtime._events` (`queue.Queue()` sem `maxsize`) acumula todos os eventos eternamente na RAM quando o Electron opera em modo SSE sem chamar o endpoint legado `/api/v1/events`; `drawer(true)` dispara 11 IPCs em paralelo toda vez que Ajustes abre.
- **Serialização global e I/O bloqueante:** `cerebro._lock` (`RLock`) trava todos os canais (Voz, Desktop, Telegram, Mobile) durante chamadas de IA e esperas de confirmação de até 60 s; `memoria.recordar()` decifra até 400 linhas AES-GCM em Python a cada turno; `voz.py` escreve `.mp3` em disco e cria novo `asyncio.run()` por frase; `afe.py` roda GTCRN sincronamente na thread de consumo de áudio em enunciados de até 15 s.

---

### 8. Números Consolidados do Projeto

*(Contagens exatas sobre `ultron-repo`, excluindo `venv/`, `node_modules/`, `.git/`, `build/`, `dist/`, `runtime/`, `logs/`, `dados/`, lockfiles e o HTML gerado `docs/grafo-habilidades.html`.)*

| Métrica | Valor Real Medido |
|---|---|
| **Total de arquivos de código/configuração auditados** | **291 arquivos** (**97.693 linhas**) |
| **Python — Produção** (`*.py` raiz, `installer/`, `tools/`) | **85 arquivos** (**42.806 linhas**) |
| **Python — Testes** (`tests/` + `testes_seguranca.py`) | **119 arquivos** (**22.507 linhas**) |
| **JavaScript / ESM — Produção** (`electron/`) | **45 arquivos** (**19.335 linhas**) |
| **JavaScript / ESM — Testes** (`electron/test/` + `electron/site/test/`) | **23 arquivos** (**4.124 linhas**) |
| **CSS** (`style.css`, `mini-hud.css`) | **2 arquivos** (**5.807 linhas**) |
| **HTML** (`index.html`, `mini-hud.html`, `preview.html`, `vision_fusion.html`) | **4 arquivos** (**2.024 linhas**) |
| **Outros (C#, Inno Setup, YAML, Batch, PowerShell, JSON config)** | **13 arquivos** (**1.090 linhas**) |
| **Ferramentas registradas (`ferramentas.py`)** | **125 ferramentas** em **12 domínios** |
| **Ferramentas em Confirmação Direta (1 turno LLM)** | **9 ferramentas** |
| **Rotas `desktop_api.py` (`127.0.0.1:3900`)** | **29 GET** (1 SSE `/api/v1/stream`) + **50 POST** ativas (**79 alcançáveis** + **1 rota morta** `/api/v1/mobile/telemetry`) |
| **Rotas `mobile_api.py` (`0.0.0.0:8765`)** | **5 rotas** (1 WS `/ws/mobile/bridge`, 1 GET long-poll, 3 POST; **0 SSE**) |
| **Comandos Mobile Bridge** | **26** Mobile->Desktop (+ 11 sub-tools `PC_EXEC_TOOL`), **27** Desktop->Mobile, **7** métodos WS RPC |
| **Perfis / Jeitos / Registros Emocionais** | **3 perfis** (`ultron`, `jarvis`, `visao`), **13 jeitos**, **7 registros** emocionais |
| **Dependências Python** | **31** diretas em `requirements.txt` (+ **6** importadas fora do arquivo); **185** pacotes no `runtime/python` (**416,53 MB**) |
| **Dependências Electron (`electron/package.json`)** | **2** `devDependencies` (`electron ^45.1.0`, `electron-builder ^26.0.12`), **0** runtime `dependencies` |
| **Artefatos de Build presentes no repositório** | `ULTRON-Setup-v3.1.0.exe` (**252,34 MB**), `ULTRON-Desktop-v3.1.0.zip` (**9,26 MB**), `ULTRON-Setup.exe` (**7,88 MB**), `ULTRON.exe` (**84 KB**) |
| **Testes Python (`pytest tests/`)** | **1.131 passed, 2 failed, 1 skipped** (+ 37 subtests passed, em 163,76 s) |
| **Testes de Segurança (`unittest testes_seguranca`)** | **58 passed / 58** (em 3,67 s) |
| **Testes Electron (`npm test` em `electron/`)** | **130 passed / 130** (em 4,56 s) |
| **Total Geral de Testes Executados** | **1.319 passaram / 2 falharam / 1 pulado** (de 1.322 casos) |
