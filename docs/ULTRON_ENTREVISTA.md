# U.L.T.R.O.N. — Entrevista de Visão · Registro Completo

> **Tipo:** transcrição integral das 50 perguntas, opções, respostas e leituras.
> **Data:** 08/12/2026 · **Código de referência:** Desktop v3.1.0
> **Documento derivado:** `docs/ULTRON_VISION.md` (manifesto + roadmap consolidado).
> **Uso:** este arquivo é a fonte primária. O `ULTRON_VISION.md` é a síntese.
> Nada aqui foi implementado. Nenhum arquivo do projeto foi modificado além deste registro.

---

## Sumário

- [Contexto do repositório (lido antes da entrevista)](#contexto)
- [Bloco 1 — Identidade & Personalidade](#bloco-1)
- [Bloco 2 — Experiência & Interface](#bloco-2)
- [Bloco 3 — Ecossistema & Arquitetura](#bloco-3)
- [Bloco 4 — Funcionalidades Futuras & Superpoderes](#bloco-4)
- [Bloco 5 — Visão de Longo Prazo & Anti-metas](#bloco-5)
- [Mapa de decisões](#mapa-de-decisoes)
- [Itens em aberto](#em-aberto)

---

<a id="contexto"></a>
## Contexto do repositório (lido antes da entrevista)

Fatos levantados no repositório, usados para evitar perguntas óbvias:

- **Backend Python local-first**: `desktop.py`, `cerebro.py`, `ferramentas.py` — 125 ferramentas, fast-path zero-LLM, gate de risco `BAIXO/MÉDIO/ALTO/CRÍTICO`, allowlist, diário de undo.
- **Memória**: SQLite cifrado (AES-256-GCM + DPAPI) em `dados/ultron.db` + export Obsidian.
- **Electron** como casca visual: Modo Tático, Modo Foco, Mini-HUD (Ilha 520×460 / Orbe), Palco adaptativo com 5 módulos.
- **3 perfis de personalidade** codificados em `personalidade.py`: ULTRON (direto/sarcástico), JARVIS (elegante/britânico), VISÃO (sereno/analítico), com confirmações próprias por perfil.
- **Mobile**: repositório separado (Flutter), ponte LAN/Tailscale via WebSocket `ultron-bridge/2.0` + HMAC, pareamento QR. Telegram bot single-user.
- **Docs existentes**: `DOSSIE_PRODUTO_ULTRON.md` (auditoria v3.1.0), `MATRIZ-CAPACIDADES.md` (104 capacidades, 10 lacunas priorizadas), `SWARM_CONTRACTS.md`.
- **Beads**: 21 issues abertas, incluindo epics de voz/wake word, integrações e "nova interface espacial".
- **Skills**: Markdown com fluxo de aprovação (`skills.py`), mini-apps em sandbox efêmero (`mini_app_sandbox.py`), fluxos fixos no código.

---

<a id="bloco-1"></a>
# BLOCO 1 — Identidade & Personalidade

## 1. A essência em uma frase

Se você tivesse que escolher *uma* metáfora para o ULTRON, qual é?

- **A)** Uma extensão da minha vontade — eu penso, ele executa.
- **B)** Um parceiro de operação — ele tem opinião e discorda de mim.
- **C)** Um sistema operacional da minha vida — ele está sempre lá, onipresente e discreto.
- **D)** Um personagem — a relação com ele é parte do valor, não só a função.

**Resposta:** *"estou entre A e C, porém acho que é A"* → **A**

## 2. Tratamento e voz

Hoje o JARVIS chama de "senhor" e o ULTRON fala "no comando". Isso é o que você quer ouvir daqui a um ano?

- **A)** Manter o cerimonial ("senhor") — reforça o personagem.
- **B)** Tratamento neutro e direto, sem título — mais próximo de um colega.
- **C)** Tratamento pessoal pelo meu nome, variável conforme o contexto.
- **D)** Depende do perfil: cada um mantém seu registro.

**Resposta:** **D**

## 3. Os 3 perfis são definitivos?

ULTRON / JARVIS / VISÃO já existem no código. O que fazer com eles?

- **A)** São os três finais — só polir.
- **B)** Um perfil deve ser o padrão absoluto; os outros são "modos de férias".
- **C)** Perfil deve controlar **personalidade + autonomia + voz + UI** num pacote só.
- **D)** Trocar perfis por "modos de trabalho" (ex.: Foco, Estudo, Caos, Silêncio), não por personagens.

**Resposta:** **C**

## 4. Proatividade padrão

Sem comando seu, o que o ULTRON faz por padrão?

- **A)** Nada. Fala só quando falo.
- **B)** Observa e sugere, mas não age (notificação silenciosa).
- **C)** Age no reversível e me reporta depois ("fiz X, desfaço com um comando").
- **D)** Age em tudo que estiver pré-autorizado e só me interrompe em risco.

**Resposta:** **B**

## 5. A linha da autonomia

Hoje: `BAIXO` = automático, `MÉDIO` = confirma, `ALTO` = confirma + registro. Onde mover essa linha?

- **A)** Manter como está — segurança acima de fluidez.
- **B)** Automatizar MÉDIO **desde que reversível** (com undo garantido).
- **C)** Automatizar tudo que for reversível, confirmar só o irreversível.
- **D)** Autonomia total por área (ex.: arquivos sim, dinheiro nunca).

**Resposta:** **C**

## 6. O que NUNCA sem confirmação explícita

Marque tudo que é intocável (pode marcar várias):

- **A)** Apagar/sobrescrever arquivos
- **B)** Enviar mensagem/e-mail em meu nome
- **C)** Gastar dinheiro/comprar
- **D)** Publicar/postar algo
- **E)** Mexer em credenciais/senhas
- **F)** Alterar configuração de segurança
- **G)** Instalar/desinstalar software
- **H)** Outro: ______

**Resposta:** **A, B (só com confirmação), C (nunca em hipótese alguma), D, E, F, G** — todos os itens.

## 7. Honestidade acima de fluência

O dossiê registra "mentira de conclusão" (dizer que fez sem verificar). Qual é a regra de personalidade?

- **A)** Nunca afirmar conclusão sem evidência — mesmo que soe lento e burocrático.
- **B)** Afirmar, mas com marcador de confiança ("provavelmente", "não verifiquei").
- **C)** Verificar sempre que houver custo baixo; senão, declarar incerteza.
- **D)** Não é traço de personalidade, é requisito técnico — resolva na engenharia, não no tom.

**Resposta:** **A**

## 8. Emoção: real ou teatro?

Existe `registro_emocional` no projeto. O ULTRON deve ter **estado emocional persistente** que muda o tom entre sessões?

- **A)** Sim — humor/energia acumulam e ele pode estar "de mau humor" num dia.
- **B)** Só reação ao momento — nunca persistir humor entre sessões.
- **C)** Estado persistente mas **invisível**, usado só para calibrar respostas.
- **D)** Zero emoção — tom constante, previsível, profissional.

**Resposta:** **A** — *"vou fazer que isso possa ser configurável"*

## 9. O quanto ele sabe de mim

Qual o nível de intimidade desejado?

- **A)** Profissional: sabe o que eu mandar, esquece o resto.
- **B)** Assistente que lembra preferências e projetos, mas não opina sobre minha vida.
- **C)** Parceiro que conhece meus objetivos, prazos e padrões — e cobra.
- **D)** Diário vivo: memória contínua de tudo, com busca semântica.

**Resposta:** **C**

## 10. Direito de dizer "não"

Se o ULTRON discorda de uma decisão sua (arquitetura, rotina, gasto), ele:

- **A)** Obedece sem comentário — hierarquia clara.
- **B)** Obedece, mas registra a objeção uma vez.
- **C)** Insiste uma vez; se eu mantiver, obedece e anota o resultado.
- **D)** Pode recusar tarefas que julgar prejudiciais (ex.: apagar backup, mandar mensagem impulsiva).

**Resposta:** **C**

## Leitura do Bloco 1 (observações registradas)

- **1A + 10C**: "extensão da minha vontade" não é obediência cega — ele **discorda uma vez, com argumento, e depois executa**. Tratado como "consciência subordinada", não como "sim-sir".
- **5C + 6**: autonomia ampla no reversível, mas a lista do 6 **vence sempre** (dinheiro = nunca; mensagens/publicação/credenciais/segurança/instalação = confirmação explícita). O gate vira "reversível → auto; irreversível → pergunta".
- **3C + 8A**: perfil = pacote completo (personalidade + autonomia + voz + UI) e humor persistente configurável.

---

<a id="bloco-2"></a>
# BLOCO 2 — Experiência & Interface

## 1. A superfície dos 90%

Qual modo é o "estado natural" no seu dia?

- **A)** Modo Tático — quero o cockpit visível, com histórico e status.
- **B)** Modo Foco — tela limpa, núcleo no canto, só o essencial.
- **C)** Mini-HUD / Orbe — flutuando sobre tudo, quase invisível.
- **D)** Nenhum: voz + bandeja, UI só quando eu chamar.

**Resposta:** **B**

## 2. Proporção voz vs. teclado

No uso real, quanto é fala e quanto é digitação?

- **A)** 90/10 — hands-free é a promessa.
- **B)** 70/30 — falo para agir, digito para conteúdo longo.
- **C)** 50/50 — voz para comando, teclado para pensar.
- **D)** 30/70 — prefiro digitar; voz é conveniência.

**Resposta:** **B**

## 3. Como ele me escuta

Qual modelo de ativação?

- **A)** Wake word sempre ativo ("Ultron, ...") — precisa estar sempre ouvindo.
- **B)** Push-to-talk por hotkey — zero escuta passiva, zero falso positivo.
- **C)** Híbrido: hotkey no desktop, wake word no mobile/ambiente.
- **D)** VAD contínuo sem wake word — fala natural, ele decide quando é com ele.

**Resposta:** **C**

## 4. Interromper

Quando ele está falando ou executando, como você o cala?

- **A)** Falar por cima ("para") — barge-in obrigatório, prioridade máxima.
- **B)** Hotkey `Ctrl+Alt+X` — gesto físico, sem depender de mic.
- **C)** Clicar no orbe/ilha.
- **D)** Todos os três, e o principal é a voz.

**Resposta:** **B** — *"porém gostaria que fosse dos três jeitos"*

## 5. Feedback de estado

Como você sabe o que ele está fazendo (ouvindo / pensando / executando / falhou)?

- **A)** Só o orbe muda de cor/forma — visual, silencioso.
- **B)** Orbe + som curto de confirmação (bipe discreto).
- **C)** Orbe + som + uma linha de texto sempre visível.
- **D)** O mínimo: nada, a menos que dê erro. Silêncio é o padrão.

**Resposta:** **D**

## 6. Latência e "pensando"

O que ele faz enquanto trabalha em algo de 5–15s?

- **A)** Narra ("verificando...", "encontrei 3 resultados") — quero companhia.
- **B)** Fica em silêncio com indicador visual — narração me irrita.
- **C)** Narra só se passar de 3s.
- **D)** Começa a responder o que já sabe e completa depois (streaming).

**Resposta:** *"ele só fala quando acaba a ação (não gosto disso)"* — rejeita o comportamento atual de despejar tudo no fim.

## 7. Onde as notificações caem

Hoje: toast do Windows, painel, Telegram, mobile. Qual é a regra?

- **A)** Tudo no desktop, um lugar só.
- **B)** Roteado por urgência: urgente = toast, resto = inbox no painel.
- **C)** Tudo no Telegram/mobile — o desktop é só quando estou nele.
- **D)** Uma inbox unificada, sincronizada entre desktop e mobile.

**Resposta:** *"não sei..."* — sem decisão. Proposta aceita como premissa (ver "Itens em aberto").

## 8. Comportamento de janela

Como ele convive com o que já está na tela?

- **A)** Sempre no topo, flutuando sobre tudo (inclusive jogos/vídeo fullscreen).
- **B)** Sempre no topo, mas **some** em fullscreen e volta depois.
- **C)** Janela normal, eu organizo — sem intromissão.
- **D)** Fica no monitor secundário e nunca invade o principal.

**Resposta:** **B**

## 9. Sua rotina real

Quais momentos ele *precisa* estar presente? (marque vários)

- **A)** Manhã — briefing (clima, agenda, notícias, pendências).
- **B)** Durante o trabalho — foco, comandos, automação.
- **C)** Tarde/noite — fechamento do dia, resumo, lembretes.
- **D)** Madrugada/insônia — companhia, ideias, pesquisa.
- **E)** Nenhum fixo: só sob demanda.

**Resposta:** **E**

## 10. Estética e custo visual

Que sensação a interface deve passar?

- **A)** Sci-fi cockpit (Iron Man) — denso, tecnológico, animado.
- **B)** Minimalista tipo macOS — quase nada na tela, muito respiro.
- **C)** Terminal/dev — texto, precisão, zero enfeite.
- **D)** Ambiente/invisível — o menos visual possível, ele é voz e resultado.

**Resposta:** **A e B**

**Bônus obrigatório:** aceita pagar CPU/GPU por animação constante (orbe 3D, shaders) ou o orbe deve ficar estático quando ocioso?
**Resposta:** *sem resposta* → item em aberto.

## Leitura do Bloco 2 (observações registradas)

- **5D + 6**: silêncio no ocioso, mas **tarefa longa tem progresso visível e curto** ("lendo 3 arquivos...", "5s restantes"). Nada de narração contínua — só marcos.
- **10A + 10B**: cockpit denso **quando ativo**, minimalista **quando ocioso** (revelação progressiva). A densidade é um estado, não um estilo fixo.
- **4**: os três caminhos existem, mas o **primário é a hotkey** — barge-in por voz entra como reforço, não como única saída.
- **7 (sem decisão)**: premissa adotada — roteamento por urgência: bloqueante → toast + som; informativo → inbox única no painel; resumo → 1x por dia.

---

<a id="bloco-3"></a>
# BLOCO 3 — Ecossistema & Arquitetura

## 1. Para que serve o Mobile?

- **A)** Controle remoto do PC — falar/agir quando estou longe da mesa.
- **B)** Companion de bolso — mesma memória, conversa contínua, notificações.
- **C)** Sensores e contexto — localização, câmera, microfone ambiente, saúde.
- **D)** Segunda tela — espelhar painel/palco quando estou na mesa.

**Resposta (texto livre):** *"o mobile é um projeto junto do ultron, ele não é uma outra parte, ele é outro ultron, um que mexa no seu celular, é +/- um espelho do ultron desktop, algo para substituir o google assistente ou o bixby da samsung."*

→ **Mobile é um segundo ULTRON autônomo**, não um terminal do desktop.

## 2. Onde vive o cérebro?

- **A)** Só no PC. Sem PC ligado, sem ULTRON. Simples, privado, barato.
- **B)** PC como principal + nuvem leve só para notificação/roteamento.
- **C)** Núcleo na nuvem, PC e celular como clientes. Sempre disponível, custo e risco maiores.
- **D)** PC + um "modo degradado" no celular (respostas simples offline).

**Resposta:** **A** (válido para o Desktop)

## 3. O que sincroniza entre dispositivos?

- **A)** Memória/fatos
- **B)** Conversas
- **C)** Preferências e perfis
- **D)** Skills
- **E)** Agenda/lembretes
- **F)** Notificações
- **G)** Nada além do essencial

**Resposta:** **A, B, C, D, E, F** — *"isso tudo deve ser implementado"*

## 4. Linhas vermelhas de privacidade

O que **nunca** pode sair da sua máquina, nem para a IA?

- **A)** Nada é absoluto — tudo pode ir para o provedor de IA se melhorar a resposta.
- **B)** Histórico de conversa nunca é enviado além do necessário do turno.
- **C)** Arquivos, tela e clipboard nunca saem; só texto que eu digitar/falar.
- **D)** Nem texto: exigir modelo local para assuntos sensíveis (financeiro, saúde, trabalho).

**Resposta:** **C e D**

## 5. Windows para sempre?

O Desktop deve continuar exclusivo de Windows x64?

- **A)** Sim — otimizar fundo no Windows, ignorar o resto.
- **B)** Windows primeiro, mas código sem dependência dura de Win32 para portar depois.
- **C)** Linux/Mac no horizonte de 1 ano.
- **D)** Web app resolve multiplataforma; o nativo é só o PC principal.

**Resposta:** **C** — *"não sei o que é Web app, porém deve ser uma opção considerável"*

## 6. Modelo de IA

Hoje é multi-provedor com fallback. Qual a política de 1 ano?

- **A)** Nuvem sempre — melhor qualidade, custo variável aceito.
- **B)** Híbrido: local para tarefas simples/privadas, nuvem para raciocínio difícil.
- **C)** Local sempre que possível — privacidade acima de qualidade.
- **D)** Você escolhe por perfil/tarefa, com transparência de custo.

**Resposta (texto livre):** *"o ultron foi projetado para ser um assistente grátis, porém caso você tenha uma máquina restante, ela poderá servir de cérebro para ele, caso o contrário use APIs grátis."*

## 7. O que DEVE virar plugin/módulo?

- **A)** Ferramentas/ações
- **B)** Integrações (e-mail, calendário, Spotify, etc.)
- **C)** Painéis do Palco
- **D)** Vozes/TTS
- **E)** Perfis de personalidade
- **F)** Rotinas/fluxos criados por mim
- **G)** Modelos de IA

**Resposta:** **B**

## 8. Quem escreve plugins?

- **A)** Só você — sistema fechado, sem SDK.
- **B)** Você + agentes (o próprio ULTRON cria skills/plugins com aprovação).
- **C)** Terceiros — SDK público e marketplace.
- **D)** B agora, C só se houver demanda real.

**Resposta:** **D**

## 9. Telegram: manter, expandir ou aposentar?

- **A)** Manter como está (single-user, comandos).
- **B)** Expandir — vira a inbox/notificação oficial fora de casa.
- **C)** Aposentar — o app mobile cobre tudo.
- **D)** Só como fallback de emergência.

**Resposta:** **C**

## 10. Continuidade

Se o PC morrer/formatar, o que acontece?

- **A)** Backup automático cifrado em nuvem (OneDrive/Drive) — restauro e sigo.
- **B)** Export manual periódico (Obsidian + JSON) — eu cuido.
- **C)** Nada crítico mora no PC: memória vive em serviço externo.
- **D)** Snapshot local em disco externo, sob meu comando.

**Resposta:** **A**

## Leitura do Bloco 3 (observações registradas)

- **1 + 2A**: o celular não é terminal — é um **segundo ULTRON**. Isso quebra a premissa atual (ponte LAN onde o PC é o cérebro) e exige **cérebro próprio por dispositivo + camada de sincronização**. "Cérebro só no PC" vale só para o Desktop; no celular ele precisa sobreviver sozinho (modelo on-device + APIs grátis).
- **5C**: *web app* = a mesma interface no navegador, sem instalar. Serve como painel remoto, não acessa arquivos nem automação local. Se Linux/Mac em 1 ano é meta, é preciso separar o núcleo do Windows (`pywin32`, WASAPI, WinRT).
- **6**: abriu a opção de **máquina sobrando como servidor-cérebro** ("ULTRON Core"), combinando com a 10A (backup em nuvem) e com o celular autônomo.
- **3A–F + 1**: a sincronização de tudo é o maior item de arquitetura e não existe hoje.

---

<a id="bloco-4"></a>
# BLOCO 4 — Funcionalidades Futuras & Superpoderes

## 1. O superpoder nº1

Se só um item puder existir em 1 ano, qual é?

- **A)** Automação confiável — ele executa tarefas repetitivas no PC sem eu tocar.
- **B)** Segundo cérebro — memória e contexto melhores que a minha.
- **C)** Companheiro sempre presente — conversa, voz, presença em todos os dispositivos.
- **D)** Agente proativo — ele percebe o que preciso antes de eu pedir.

**Resposta:** *"sinceramente eu queria todos, porém eu escolho A"*

## 2. A tarefa que você mais odeia repetir

**Resposta:** *"organizar pastas do pc"*

## 3. Como você cria uma automação?

- **A)** Falando em linguagem natural: "toda sexta, organize a pasta X e me mande o resumo".
- **B)** Painel visual com blocos (gatilho → ação → condição).
- **C)** Gravando o que eu faço uma vez e ele replica.
- **D)** Editando arquivo/script — eu sou técnico, quero controle total.

**Resposta:** **A** — *"porém gostaria que tivesse a opção B, e a C"*

## 4. Gatilhos aceitáveis

O que pode iniciar uma ação sem você pedir?

- **A)** Horário/agenda
- **B)** Evento do sistema (app abriu, arquivo mudou, PC ligou)
- **C)** Localização (cheguei em casa/trabalho)
- **D)** Contexto detectado (estou em reunião, jogando, estudando)
- **E)** Conteúdo (e-mail novo, mensagem, notícia)
- **F)** Nenhum — só comando explícito

**Resposta:** **A, B, C, D**

## 5. Integrações prioritárias

Escolha as **3** primeiras:

- **A)** E-mail (IMAP/SMTP)
- **B)** Calendário (Google/Outlook)
- **C)** WhatsApp
- **D)** GitHub
- **E)** Notion/Obsidian
- **F)** Banco/finanças
- **G)** Spotify/YouTube
- **H)** Discord/Slack

**Resposta:** **E, G, A, B** (quatro, na ordem)

## 6. Estudos — qual o papel dele?

- **A)** Tutor ativo: explica, testa, cobra, adapta ao meu nível.
- **B)** Organizador: resumos, flashcards, revisão espaçada do que eu estudo.
- **C)** Companheiro de foco: cronômetro, silêncio, bloqueio de distração.
- **D)** Só busca/responde quando pergunto.

**Resposta:** **A, B e C** — *"porém quero um método para desviar o gasto excessivo de tokens com isso, pois APIs gratuitas não duram tanto assim."*

## 7. Treinos e saúde

Até onde vai?

- **A)** Plano de treino e dieta gerados e ajustados com dados.
- **B)** Registro e lembrete (treinei, bebi água, dormi).
- **C)** Integração com relógio/app de saúde para contexto.
- **D)** Fora de escopo — não é papel dele.

**Resposta:** **C** — *"só se o usuário quiser e ativar, também é só para o mobile"*

## 8. Trabalho profundo

Ele deve **interferir** no meu ambiente para me proteger?

- **A)** Sim: silencia notificações, bloqueia apps/sites, agenda pausas.
- **B)** Só sugere; eu decido e executo.
- **C)** Só mede e reporta no fim do dia.
- **D)** Não mexe em nada disso.

**Resposta:** **B**

## 9. Controle do PC

Qual o teto?

- **A)** Abrir/fechar apps, arquivos, volume, mídia — o que já faz.
- **B)** + preencher formulários e clicar em telas por visão/OCR (computer use).
- **C)** + operar qualquer app como um humano faria, com verificação pós-ação.
- **D)** Só o que tiver API oficial; nada de simular humano.

**Resposta:** **A**

## 10. Enquanto você dorme

O que ele pode fazer sozinho na madrugada?

- **A)** Organizar arquivos, backups, limpeza, indexação.
- **B)** Pesquisar e preparar material (relatórios, resumos, comparações).
- **C)** Rodar rotinas que eu agendei, com relatório ao acordar.
- **D)** Nada — dorme junto.

**Resposta:** **A, B e C** — *"porém quase nunca deixo o pc ligado na madrugada"*

## Leitura do Bloco 4 (observações registradas)

- **9A**: sem clique por visão. Automação só via API oficial do SO/app. A verificação pós-ação vira "checar estado do sistema", não "olhar a tela". Isso limita o alcance de "organizar apps" (nada de operar app sem API).
- **6**: estudo é caro em token por natureza. Desenho obrigatório **material-first**: gerar uma vez, cachear, revisão espaçada sem LLM, modelo local para o barato. Se o custo não fechar, o módulo morre — é requisito, não detalhe.
- **10**: PC raramente ligado de madrugada → trabalho noturno precisa ser **fila persistente que retoma no próximo boot**, não cron às 3h.
- **4C**: localização só faz sentido via mobile.

---

<a id="bloco-5"></a>
# BLOCO 5 — Visão de Longo Prazo & Anti-metas

## 1. Em 1 ano, o ULTRON é...

- **A)** "É o assistente que eu uso todo dia, no PC e no celular."
- **B)** "É a plataforma onde eu automatizo minha vida."
- **C)** "É um companheiro que me conhece melhor que qualquer app."
- **D)** "É um projeto técnico que eu domino de ponta a ponta."

**Resposta:** **A, B e D**

## 2. Como você sabe que deu certo?

- **A)** Uso diário sem pensar — virou hábito.
- **B)** Nº de tarefas/semana que eu deixei de fazer na mão.
- **C)** Deixei de usar Google Assistente/Bixby/apps equivalentes.
- **D)** Ele nunca me fez perder tempo com erro ou mentira de conclusão.

**Resposta:** **A e D**

## 3. O que ele NUNCA deve ser?

- **A)** Um chatbot genérico de conversa fiada.
- **B)** Um produto que depende da nuvem para funcionar.
- **C)** Um sistema de vigilância (captura contínua de tela/áudio/mic).
- **D)** Um app social/compartilhado com outras pessoas.
- **E)** Um produto comercial com planos e cobrança.
- **F)** Um projeto que precisa de equipe para manter.
- **G)** Um "faz-tudo" que faz tudo mal.

**Resposta:** **A, B, C, D, F, G** (E não foi marcado — produto comercial permanece permitido no futuro)

## 4. Kill list

Se você pudesse apagar hoje, o que sai?

- **A)** Telegram
- **B)** Palco (vídeo/notícias/clima)
- **C)** 3 perfis de personalidade
- **D)** Mini-apps em sandbox
- **E)** Boot cinematográfico
- **F)** Multi-provedor de IA
- **G)** Obsidian
- **H)** Nada — tudo tem valor

**Resposta:** **A, D** — *"nem sabia que tinha isso"* (sobre D)

## 5. Prioridade máxima nos próximos 30 dias

- **A)** Voz confiável (barge-in + wake word) — sem isso não é assistente.
- **B)** Confiabilidade (verificação pós-ação, cancelar, não mentir).
- **C)** Mobile autônomo (o segundo ULTRON de verdade).
- **D)** Camada de sincronização entre dispositivos.
- **E)** Automação de pastas/rotinas (a tarefa que você odeia).
- **F)** Interface/estética (o que dá orgulho de abrir).

**Resposta:** **B**

## 6. Para quem é isso?

- **A)** Só para você. Privado, sem onboarding, sem licença.
- **B)** Você + amigos/pessoas próximas. Precisa de instalador e suporte.
- **C)** Produto comercial. Precisa de preço, suporte, jurídico.
- **D)** Open source. Precisa de docs, licença, comunidade.

**Resposta:** **A, depois C**

## 7. Quem constrói?

- **A)** Só você, com agentes de IA como dev.
- **B)** Você + colaboradores eventuais.
- **C)** Equipe pequena.
- **D)** Comunidade.

**Resposta:** **A e futuramente, caso tenha movimento, D**

## 8. O que te faria abandonar o projeto?

- **A)** Perder confiança nele (ele erra e eu não sei quando).
- **B)** Custo de API sair do controle.
- **C)** Manutenção virar trabalho de tempo integral.
- **D)** O celular nunca ficar bom o suficiente.
- **E)** Nada me faria abandonar.

**Resposta:** **B e D**

## 9. Polimento vs. função

Onde vai o esforço?

- **A)** Feio mas funciona — função primeiro, estética depois (ou nunca).
- **B)** Bonito e limitado — poucas coisas, impecáveis.
- **C)** Equilibrado — cada feature nasce completa (função + visual + teste).
- **D)** Depende do módulo: núcleo feio, interface bonita.

**Resposta:** *"gosto de uma interface agradável, porém a funcionalidade fica acima de qualquer coisa"*

## 10. Definição de "v1.0 pronta"

- **A)** Uso diário por 30 dias sem falha grave + mobile pareado.
- **B)** As 5 lacunas P1 implementadas (barge-in, e-mail, agenda, briefing, rotinas).
- **C)** Instalador limpo + onboarding + backup/restore funcionando.
- **D)** Eu confio nele para tarefas irreversíveis sem revisar.

**Resposta:** **A e C**

## Leitura do Bloco 5 (observações registradas)

- **3 (E não marcado) + 6 (A → C)**: produto comercial **não** é anti-meta; o que não pode é virar produto antes de ser bom para o dono.
- **6 (A → C) + 7 (A → D)**: hoje é privado e solo; comunidade e comercialização são condicionais a tração real.
- **8 (B e D)**: os dois critérios de abandono são custo de API e qualidade do mobile — por isso ambos são restrições de projeto, não features.

---

<a id="mapa-de-decisoes"></a>
# Mapa de decisões

| Tema | Decisão | Onde está no `ULTRON_VISION.md` |
|---|---|---|
| Essência | Extensão da vontade | §1.1 |
| Discordância | Uma vez, com argumento, depois executa + registra | §1.2 / §1.9 |
| Perfis | 3 fixos; perfil = personalidade + autonomia + voz + UI | §1.4 |
| Proatividade | Sugere, não age | §1.5 |
| Autonomia | Reversível = auto; irreversível = confirma | §1.5 |
| Muro de confirmação | 7 itens (dinheiro = nunca) | §1.5 |
| Honestidade | Sem evidência, sem "feito" | §1.6 |
| Emoção | Persistente e configurável, invisível | §1.7 |
| Intimidade | Parceiro que cobra | §1.8 |
| Modo padrão | Foco | §2 P2 |
| Voz | 70/30; hotkey primária + voz + clique | §2 P3 |
| Silêncio | Ocioso = nada; tarefa = marcos; resposta em streaming | §2 P1 |
| Janela | Always-on-top, some em fullscreen | §2 P4 |
| Notificações | Por urgência, inbox única (premissa) | §2 P5 |
| Ritmo | Sem rituais fixos; tudo agendável | §2 P6 |
| Mobile | Segundo ULTRON autônomo | §3.1 |
| Sync | Memória, conversas, prefs, skills, agenda, notificações | §3.1 |
| Privacidade | Arquivos/tela/clipboard nunca saem; modelo local p/ sensível | §3.3 |
| IA e custo | Grátis; hardware próprio opcional; funciona sem nuvem | §3.4 |
| Portabilidade | Linux/Mac em 12 meses; web app = painel | §3.5 |
| Backup | Cifrado em nuvem, restore testado | §3.6 |
| Plugin | Só integrações | §3.2 |
| Superpoder | Automação confiável; piloto = pastas | §4 |
| Prioridade 30 dias | Confiabilidade | §4.1 |
| Estudos | Tutor + organizador + foco, com orçamento de token | §4.2 |
| Saúde | Só mobile, opt-in | §4.2 / §9 A5 |
| Foco/trabalho | Sugere, não interfere | §4.2 |
| Computer use | Fora de escopo | §5 |
| Kill list | Telegram e mini-apps | §7 |
| v1.0 | 30 dias de uso + mobile + instalador + onboarding + backup | §6 |
| Abandono | Custo de API ou mobile ruim | §6 |
| Posicionamento | Privado agora, comercial depois | §8 |

---

<a id="em-aberto"></a>
# Itens em aberto

| # | Questão | Recomendação registrada | Status |
|---|---|---|---|
| A1 | Orçamento de animação/CPU do orbe | Animar só quando ativo; ocioso estático | Sem resposta |
| A2 | Arquitetura de sync entre os dois corpos | Log de eventos append-only + cursor por dispositivo | A validar |
| A3 | Modelo local mínimo para "funciona sem nuvem" | Definir tarefas que devem funcionar offline | A decidir |
| A4 | Orçamento mensal de token (estudos/proatividade) | Teto fixo + modo local + cache | A decidir |
| A5 | Saúde no mobile sincroniza para o desktop? | Manter só no celular, opt-in | A confirmar |
| A6 | Roteamento de notificação por urgência | Bloqueante = toast+som; informativo = inbox; resumo = 1x/dia | Premissa adotada |
| A7 | Web app: painel ou cliente completo | Painel remoto, sem acesso a arquivos | A decidir |
| A8 | Quando o comercial começa | Após v1.0 + 30 dias de uso | A decidir |
| A9 | "Cérebro só no PC" vs. mobile autônomo | Dois corpos independentes | A validar tecnicamente |

---

*Registro gerado a partir da entrevista de 08/12/2026. Nenhum código-fonte foi alterado.*
