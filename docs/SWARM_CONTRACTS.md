# U.L.T.R.O.N. Ecosystem Swarm — Normative Wave 1 Contracts

> **Status:** LOCKED (Wave 1 Contract Lead)
> **Applies to:**
> - **Desktop:** `D:\downloads\Projeto Padrão\ultron-repo` (branch `feat/swarm-update`)
> - **Mobile + Plugins:** `d:\downloads\Projeto Padrão\pasta para o antigravity\U.L.T.R.O.N.-Mobile` (branch `feat/swarm-update`)
> **Companion Machine Schema:** [`docs/bridge_protocol.json`](./bridge_protocol.json)

---

## 0. Mandatory Ecosystem Invariants

All Wave 2 workers (`desktop-visual`, `desktop-hud`, `desktop-ai`, `mobile-ui`, `mobile-ai`, `vault-plugin`) MUST enforce these non-negotiable invariants:

1. **Total Cognitive Independence:** Desktop AI (`cerebro.py`, Electron) and Mobile AI (`cognicao_service.dart`, `ai_provider_service.dart`) are completely autonomous engines. NEVER share system prompts, tool registries, or LLM inference pipelines across devices. Cross-device communication occurs strictly through the optional LAN/Tailscale RPC defined in `docs/bridge_protocol.json`.
2. **Air-Gapped Vault Isolation:** `plugins/ultron-vault/**` is 100% local and offline (ZERO `INTERNET` permission, ZERO network/Tailscale/LAN bridge, ZERO AI indexing, ZERO cloud sync). Core may pass ONLY the three visual/acoustic extras (`primaryHex`, `sfxBank`, `discreetMode`) on launch.
3. **Strict 3-Core Canon:** ONLY `ultron` (`#D92332`), `jarvis` (`#3E8FBF`), and `visao` (`#F5A623`) exist. **ZERO `E.D.I.T.H.` references anywhere** (code, themes, comments, tests, assets, or docs). Note: legacy `#2B82FF` for `jarvis` MUST be migrated to `#3E8FBF`.
4. **Zero-Spoiler & Dynamic Identity:** Clean installs start 100% in `ultron` (`unlocks: { jarvis: false, visao: false }`). Locked cores MUST NOT appear as disabled icons, lock badges, hints, or debug panels. Shared UI greetings, TTS, status captions, input placeholders, and wake-word prompts MUST bind dynamically to `activeProfile` — ZERO hardcoded `"Ultron"` strings in shared surfaces.
5. **Obsidian Palette:**
   - Primary void background: `#07090D`
   - Secondary deep background: `#080A0F`
   - Dark steel surfaces: `#252A30`
   - Structural hairlines: `1px` `#BFC7CE` at `10%–15%` alpha (`rgba(191, 199, 206, 0.10)` .. `rgba(191, 199, 206, 0.15)`).

---

## Contract 1 — `activeProfile` Schema (Strict 3-Core Canon)

Both `electron/site/src/core-ui/profiles-config.js` (Desktop) and `lib/models/assistant_persona.dart` (Mobile) MUST expose equivalent fields conforming to this canonical schema.

### 1.1 Field Definitions

| Field | Type | Description |
| :--- | :--- | :--- |
| `id` | `'ultron' \| 'jarvis' \| 'visao'` | Canonical profile identifier (never `'edith'`). |
| `displayName` | `string` | Stylized title: `'U.L.T.R.O.N.'` \| `'J.A.R.V.I.S.'` \| `'V.I.S.Ã.O.'`. |
| `shortDockLabel` | `string` | Compact badge/dock label: `'ULTRON'` \| `'JARVIS'` \| `'VISÃO'`. |
| `primaryHex` | `string` | Canonical primary accent hex (`#D92332` \| `#3E8FBF` \| `#F5A623`). |
| `glowHex` | `string` | Outer bloom/glow hex (`#FF4A57` \| `#6EC4F7` \| `#FFD466`). |
| `darkHex` | `string` | Deep tinted container fill (`#280B10` \| `#0D202C` \| `#2E1E06`). |
| `borderHex` | `string` | Accent border hex (`#4D161F` \| `#1E4B66` \| `#61400E`). |
| `onlineAnnouncement` | `string` | Spoken/HUD boot line bound to `activeProfile`. |
| `speakingHudCaption` | `string` | Live HUD caption when core TTS is speaking. |
| `inputPlaceholder` | `string` | Dynamic composer placeholder (zero hardcoded `"Ultron"` when another core is active). |
| `fastPathLabel` | `string` | Local fast-path badge: `'LOCAL // FAST-PATH'`. |
| `cloudFailoverLabel` | `string` | Cloud fallback badge: `'CLOUD // FAILOVER'`. |
| `sfxBank` | `object` | Acoustic bank ID + timbre/frequency profile per core. |
| `wakeWords` | `string[]` | Canonical wake phrase + normalized pt-BR phonetic aliases. |
| `forbiddenSubservienceWords` | `string[]` | Words actively blocked in system prompt & post-generation filter (`ultron`: `["senhor", "mestre", "patrão"]`). |

### 1.2 Canonical Core Instances

```json
{
  "obsidianPalette": {
    "bgPrimary": "#07090D",
    "bgSecondary": "#080A0F",
    "surfaceSteel": "#252A30",
    "borderSteelHex": "#BFC7CE",
    "borderAlphaMin": 0.10,
    "borderAlphaMax": 0.15
  },
  "profiles": {
    "ultron": {
      "id": "ultron",
      "displayName": "U.L.T.R.O.N.",
      "shortDockLabel": "ULTRON",
      "primaryHex": "#D92332",
      "glowHex": "#FF4A57",
      "darkHex": "#280B10",
      "borderHex": "#4D161F",
      "onlineAnnouncement": "U.L.T.R.O.N. online. Diga logo o que precisa.",
      "speakingHudCaption": "U.L.T.R.O.N. está respondendo.",
      "inputPlaceholder": "Diga 'Ultron' ou digite um comando...",
      "fastPathLabel": "LOCAL // FAST-PATH",
      "cloudFailoverLabel": "CLOUD // FAILOVER",
      "sfxBank": {
        "bankId": "ultron_crimson_pulse",
        "waveform": "sine_subharmonic_pulse",
        "attackRatio": 0.10,
        "releaseRatio": 0.30,
        "rootHz": 659.25,
        "accentHz": 987.77,
        "intervalProfile": "minor_fifth_tactical"
      },
      "wakeWords": [
        "ultron", "ultrom", "outron", "oultron", "uoltron",
        "hultron", "utron", "ultrao", "ultram", "ultran", "altron"
      ],
      "forbiddenSubservienceWords": ["senhor", "mestre", "patrão"]
    },
    "jarvis": {
      "id": "jarvis",
      "displayName": "J.A.R.V.I.S.",
      "shortDockLabel": "JARVIS",
      "primaryHex": "#3E8FBF",
      "glowHex": "#6EC4F7",
      "darkHex": "#0D202C",
      "borderHex": "#1E4B66",
      "onlineAnnouncement": "J.A.R.V.I.S. online, senhor. Todos os sistemas estáveis.",
      "speakingHudCaption": "J.A.R.V.I.S. está falando.",
      "inputPlaceholder": "Diga 'Jarvis' ou digite um comando...",
      "fastPathLabel": "LOCAL // FAST-PATH",
      "cloudFailoverLabel": "CLOUD // FAILOVER",
      "sfxBank": {
        "bankId": "jarvis_cobalt_chime",
        "waveform": "crystalline_sine_third",
        "attackRatio": 0.16,
        "releaseRatio": 0.40,
        "rootHz": 523.25,
        "accentHz": 783.99,
        "intervalProfile": "major_fifth_chime"
      },
      "wakeWords": [
        "jarvis", "ei jarvis", "jarves", "jarviz", "djarvis",
        "javis", "jarvi", "yarvis", "garvis", "jarbas"
      ],
      "forbiddenSubservienceWords": []
    },
    "visao": {
      "id": "visao",
      "displayName": "V.I.S.Ã.O.",
      "shortDockLabel": "VISÃO",
      "primaryHex": "#F5A623",
      "glowHex": "#FFD466",
      "darkHex": "#2E1E06",
      "borderHex": "#61400E",
      "onlineAnnouncement": "V.I.S.Ã.O. online. Os sistemas estão em equilíbrio.",
      "speakingHudCaption": "V.I.S.Ã.O. está respondendo.",
      "inputPlaceholder": "Diga 'Visão' ou digite um comando...",
      "fastPathLabel": "LOCAL // FAST-PATH",
      "cloudFailoverLabel": "CLOUD // FAILOVER",
      "sfxBank": {
        "bankId": "visao_mind_harmonic",
        "waveform": "pure_sine_octave_shimmer",
        "attackRatio": 0.22,
        "releaseRatio": 0.45,
        "rootHz": 440.00,
        "accentHz": 659.25,
        "intervalProfile": "suspended_fourth_harmonic"
      },
      "wakeWords": [
        "visao", "visão", "vizao", "vizão", "vision", "vison", "fisao", "vizaum"
      ],
      "forbiddenSubservienceWords": []
    }
  }
}
```

### 1.3 Alias & Guard Rules
- Accepted normalization aliases (`vision`, `amber` -> `visao`) are internal theme/input aliases ONLY and MUST always resolve to `id: "visao"`.
- When `activeProfile.id === "ultron"`, both Desktop AI (`cerebro.py` / `fala.py`) and Mobile AI (`cognicao_service.dart` / `ai_provider_service.dart`) MUST forbid `["senhor", "mestre", "patrão"]` in system directives and strip/rephrase accidental subservience before TTS/UI output.

---

## Contract 2 — `SfxEvent` Enum & Android `res/raw/` Mapping

All 13 acoustic events share identical camelCase enum identifiers across Desktop JS (`SfxEvent`), Mobile Dart (`SfxEvent`), Android Kotlin (`SfxEvent` / `UltronSoundCue`), and `plugins/ultron-vault`.

### 2.1 Normative 13-Event Mapping

| # | `SfxEvent` Enum | Snake ID | Android `res/raw/` Filename | Trigger Context |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `wakeDetected` | `wake_detected` | `sfx_wake_detected.wav` | Wake-word recognized (`sherpa-onnx` / STT). |
| 2 | `speechEnd` | `speech_end` | `sfx_speech_end.wav` | VAD/silence end-of-utterance detected. |
| 3 | `ttsStart` | `tts_start` | `sfx_tts_start.wav` | Core begins speaking TTS response. |
| 4 | `ttsEnd` | `tts_end` | `sfx_tts_end.wav` | Core finishes speaking TTS response. |
| 5 | `actionDone` | `action_done` | `sfx_action_done.wav` | Fast-path or device action completed. |
| 6 | `modeSwitch` | `mode_switch` | `sfx_mode_switch.wav` | Active core or Focus/Tactical mode switched. |
| 7 | `cardOpen` | `card_open` | `sfx_card_open.wav` | Stage module / Smart Island / overlay card opened. |
| 8 | `cardDismiss` | `card_dismiss` | `sfx_card_dismiss.wav` | Stage module / Smart Island / overlay card dismissed. |
| 9 | `jarvisTakeover` | `jarvis_takeover` | `sfx_jarvis_takeover.wav` | 3x provocation Nexus Backup unlock of `J.A.R.V.I.S.`. |
| 10 | `visionFusion` | `vision_fusion` | `sfx_vision_fusion.wav` | 4-act Synthesis Fusion awakening of `V.I.S.Ã.O.`. |
| 11 | `vaultUnlock` | `vault_unlock` | `sfx_vault_unlock.wav` | Plugin Cofre (`ultron-vault`) authenticated/unlocked. |
| 12 | `vaultLock` | `vault_lock` | `sfx_vault_lock.wav` | Plugin Cofre locked or RAM wiped on pause. |
| 13 | `clipboardSecureCopy` | `clipboard_secure_copy` | `sfx_clipboard_secure_copy.wav` | Secret copied to clipboard with 30s auto-clear armed. |

### 2.2 Audio Format & Playback Rules
- **Canonical Asset Format:** Uncompressed RIFF/WAV, **24,000 Hz** (matches `WakeConfirmationSound.kt` `SAMPLE_RATE = 24000`), **16-bit signed PCM**, **Mono**.
- **Android Raw Location:**
  - Core: `android/app/src/main/res/raw/sfx_*.wav` (names strictly lowercase `a-z0-9_`).
  - Vault Plugin: `plugins/ultron-vault/android/app/src/main/res/raw/` (or shared asset generator) MAY bundle its own offline copy for `vaultUnlock`, `vaultLock`, `clipboardSecureCopy` + `sfxBank` timbre selection so Vault remains 100% self-contained with zero IPC reads back to Core.
- **Discreet Mode:** When `discreetMode == true`, all `SfxEvent` playback MUST be suppressed (silent) except explicit user-initiated haptic feedback if configured.
- **Core Timbre Bank (`sfxBank`):** Desktop WebAudio (`sfx-player.js`) and Mobile (`WakeConfirmationSound.kt`) modulate synthesis/playback pitch/timbre according to `activeProfile.sfxBank.bankId` (`ultron_crimson_pulse`, `jarvis_cobalt_chime`, `visao_mind_harmonic`).

---

## Contract 3 — `bridge_protocol.json` (LAN / Tailscale WebSocket RPC)

Full JSON Schema and message definitions live in [`docs/bridge_protocol.json`](./bridge_protocol.json).

### 3.1 Security & Transport Rules
- **Optional & Local-Only:** Works strictly over private LAN (RFC1918 / ULA), loopback, or Tailscale (`100.64.0.0/10` / `*.ts.net`). Public IPs are rejected (`403 lan_client_required`).
- **Authentication:** Reuses QR-paired `device_id` and `shared_secret` via HMAC-SHA256 (`sha256=<64-hex>` over `${timestamp}.${nonce}.${canonicalPayloadJson}`), ±60s clock skew (`maxClockSkewMs: 60000`), 32-hex nonce, and 120s anti-replay window.
- **Primary Transport:** WebSocket `/ws/mobile/bridge`, with legacy HTTP long-poll fallback (`/api/mobile/poll`, `/api/mobile/command`, `/api/mobile/result`, `/killswitch`).

### 3.2 Normative RPC Methods

1. **`unlocks_sync` (OR-Merge Rule):**
   - Payload wraps `SynthesisUnlocksState`: `{ activeProfile, unlocks: { jarvis, visao }, lastSyncTimestamp }`.
   - **Rule:** `merged.unlocks.jarvis = local.jarvis || remote.jarvis`; `merged.unlocks.visao = local.visao || remote.visao` (and `visao == true` implies `jarvis == true`). Unlocked cores are **never** revoked by sync. `activeProfile` adopts whichever side has the higher `lastSyncTimestamp`, clamped to unlocked cores.
2. **`md_delta_sync` (Obsidian `.md` Delta Sync):**
   - Phase `manifest`: peers exchange `[{ relativePath, sha256, sizeBytes, modifiedAtMs }]` for `.md` files inside the Obsidian vault (excluding `.obsidian`, `.trash`, `.git`, `.beads`, `__pycache__`, `node_modules`; **never** touching `plugins/ultron-vault`).
   - Phase `fetch` / `push`: transfers only missing or hash-divergent `.md` UTF-8 payloads (max 512 KiB/note).
   - **Conflict Rule (`keep_both_with_device_suffix`):** If both peers diverged from the base hash (or lack a common ancestor with different `sha256`), NEVER overwrite either version. Keep the local file at `relativePath` and write the incoming peer copy as `<stem>.conflict-<deviceSuffix>-<timestampMs>.md`.
3. **`telemetry_subscribe` (1 Hz On-Demand Stream):**
   - Sent by Desktop ONLY while the Mobile Telemetry tab/panel is actively open (`action: "subscribe"`, `intervalMs: 1000`).
   - Mobile streams `telemetry_sample` events at **1 Hz** (`batteryLevel`, `isCharging`, `batteryTempC`, `ramUsedMb`, `ramTotalMb`, `ramFreeMb`, `cpuLoadPct`, `wifiConnected`, `cellularConnected`, `networkType`, `torchOn`, `volumePercent`, `ringerMode`, `activeProfile`, `discreetMode`, `uptimeMs`, `sampledAtMs`).
   - **Auto-Unsubscribe:** Desktop MUST send `action: "unsubscribe"` on tab close/blur; Mobile MUST also auto-unsubscribe immediately on `ws_disconnect` or `heartbeatTimeoutMs` (15,000 ms).
4. **`desktop_remote_action`:**
   - Executes allowlisted device/system actions (`ActionGate` + local biometric/PIN confirmation on Mobile for sensitive commands).
   - **Cognitive Boundary:** NEVER transports system prompts, tool registries, or LLM inference requests/responses.
5. **`mobile_island_push`:**
   - Desktop pushes transient status cards (`mode`, `title`, `subtitle`, `activeProfileId`, `primaryHex`, `sfxEvent`, `ttlMs`, `priority`) to Mobile Core, which forwards locally to `SmartIslandCoreBridge`. NEVER routed to `ultron-vault`.

---

## Contract 4 — Unidirectional Mobile Core -> Plugin Cofre Contract

`plugins/ultron-vault` is an isolated, air-gapped companion APK (`com.viniciusnpaula.ultron_vault`).

### 4.1 Launch Intent & Strict Extra Allowlist

- **Intent Action:** `com.viniciusnpaula.ultron_vault.ACTION_OPEN_VAULT`
- **Target Package:** `com.viniciusnpaula.ultron_vault`
- **Signing Verification (Both Sides):** Core MUST verify `SmartIslandCoreBridge.hasSameSigningCert(context, "com.viniciusnpaula.ultron_vault")` (SHA-256 signing certificate match) before launching; Vault MUST verify caller certificate matches `com.viniciusnpaula.ultron_mobile` (when launched via Intent).
- **Allowed Intent Extras ONLY:**

| Extra Key | Kotlin/Dart Type | Allowed Values | Purpose |
| :--- | :--- | :--- | :--- |
| `primaryHex` | `String` | `'#D92332'` \| `'#3E8FBF'` \| `'#F5A623'` | Matches active core Obsidian accent color. |
| `sfxBank` | `String` | `'ultron_crimson_pulse'` \| `'jarvis_cobalt_chime'` \| `'visao_mind_harmonic'` | Selects offline acoustic timbre bank. |
| `discreetMode` | `Boolean` | `true` \| `false` | Suppresses Vault SFX when Core discreet mode is active. |

- Any unrecognized extra MUST NOT be sent by Core and MUST be stripped/ignored by Vault.

### 4.2 Explicit Prohibitions (Air-Gapped Boundary)
- **NO Reverse Data Read:** Core CANNOT query, bind, read files, inspect ContentProviders, or receive secret broadcasts from `ultron-vault`. Data flow is strictly 1-way (`Core -> Vault` launch metadata only).
- **NO AI Indexing:** Vault entries MUST NEVER be indexed into Obsidian `.md`, `VaultSearchService`, `KnowledgeGraphService`, or any AI context/RAG prompt.
- **NO Network Permissions:** `plugins/ultron-vault/android/app/src/main/AndroidManifest.xml` MUST NOT declare `INTERNET`, `ACCESS_NETWORK_STATE`, `ACCESS_WIFI_STATE`, `BLUETOOTH`, `BLUETOOTH_CONNECT`, or `NEARBY_WIFI_DEVICES`.
- **NO Cloud / Tailscale / LAN Sync:** Vault MUST NOT open sockets, HTTP clients, WebSockets, or export backups over network/Tailscale.

### 4.3 Mandatory Vault Security Controls
1. **`FLAG_SECURE`:** Set `WindowManager.LayoutParams.FLAG_SECURE` on every Activity, dialog, and bottom sheet in `ultron-vault` (prevents screenshots, screen recording, and task-switcher previews).
2. **Storage Encryption:** Master key stored in **Android Keystore** (hardware-backed AES-256 / StrongBox when available) unlocking an encrypted **SQLCipher AES-256** database (`ultron_vault.db`).
3. **Camouflage Mode:** Toggleable neutral launcher alias / decoy facade (e.g., utility/calculator disguise) hiding U.L.T.R.O.N. Vault branding when enabled.
4. **Duress PIN:** Secondary PIN distinct from primary PIN that unlocks an empty/plausible decoy vault state (without revealing real entries or alerting an observer).
5. **Clipboard Auto-Clear (30s):** Copying any secret marks `ClipData` as sensitive (`ClipDescription.EXTRA_IS_SENSITIVE = true` on Android 13+), plays `SfxEvent.clipboardSecureCopy` (if `!discreetMode`), and schedules an automatic wipe replacing clipboard contents after **30 seconds** (`30000 ms`).
6. **RAM Wipe on Pause:** On Flutter `AppLifecycleState.paused` (and Android `onPause`/`onStop`), immediately zero-fill decrypted secret buffers/keys in RAM, close/re-lock SQLCipher handle, and require PIN/Biometric re-authentication on resume.

---

## Contract 5 — Wave 2 File Ownership Matrix & Design / Environment Constraints

Every Wave 2 worker owns ONLY its `ALLOW` paths. Editing outside `ALLOW` or inside another worker's `ALLOW` is forbidden.

### 5.1 Wave 2 Ownership Matrix

| Worker | Repo | `ALLOW` (Exclusive Write Scope) | `FORBID` |
| :--- | :--- | :--- | :--- |
| **`desktop-visual`** | Desktop (`ultron-repo`) | `electron/site/style.css`, `electron/site/index.html`, `electron/site/mini-hud.css`, `electron/site/mini-hud.html`, `electron/site/src/orb.js`, `electron/site/src/persona-cores.js`, `electron/site/src/reactive-grid.js`, `electron/site/src/fluid-grid-shader.js`, `electron/site/src/synthesis-cinematics.js`, `electron/site/cinematics/**`, `electron/site/src/core-ui/theme-tokens.js`, `electron/site/test/orb.test.mjs` | `*.py`, `electron/site/app.js`, `electron/site/mini-hud.js`, `electron/site/src/real.js`, `electron/site/src/adaptive-stage.js`, `electron/site/src/stage-modules/**`, `electron/site/src/core-ui/{profiles-config,local-fast-path,synthesis-protocol,voice-intent-parser}.js`, Mobile repo |
| **`desktop-hud`** | Desktop (`ultron-repo`) | `electron/site/app.js`, `electron/site/mini-hud.js`, `electron/site/preview-mock.js`, `electron/site/src/boot-screen.js`, `electron/site/src/adaptive-stage.js`, `electron/site/src/unlock.js`, `electron/site/src/palco-noticias.js`, `electron/site/src/bloco12-painel.js`, `electron/site/src/memoria-painel.js`, `electron/site/src/personalidade-painel.js`, `electron/site/src/skills.js`, `electron/site/src/real.js`, `electron/site/src/sfx-player.js`, `electron/site/src/core-ui/{anti-collision-anchor,core-state-machine,stage-tab-manager}.js`, `electron/site/src/stage-modules/**`, `electron/{main,preload,mini-preload,api}.js`, `electron/site/test/**` (except `orb.test.mjs`), `electron/test/**` | `electron/site/style.css`, `electron/site/index.html`, `electron/site/src/{orb,persona-cores,reactive-grid,fluid-grid-shader,synthesis-cinematics}.js`, `electron/site/src/core-ui/{profiles-config,local-fast-path,synthesis-protocol}.js`, `*.py`, Mobile repo |
| **`desktop-ai`** | Desktop (`ultron-repo`) | `electron/site/src/core-ui/{profiles-config,local-fast-path,synthesis-protocol,voice-intent-parser,index}.js`, `cerebro.py`, `personalidade.py`, `fast_path.py`, `unlocks_state.py`, `fala.py`, `nuance.py`, `voz.py`, `voz_live.py`, `voz_nativa.py`, `transcricao.py`, `correcoes_voz.py`, `obsidian.py`, `desktop_api.py`, `desktop_runtime.py`, `mobile_api.py`, `mobile_bridge.py`, `mobile_commands.py`, `mobile_pairing.py`, Python tests | `electron/site/style.css`, `electron/site/index.html`, `electron/site/app.js`, `electron/site/src/{orb,persona-cores,adaptive-stage}.js`, `electron/site/src/stage-modules/**`, Mobile repo |
| **`mobile-ui`** | Mobile (`U.L.T.R.O.N.-Mobile`) | `lib/ui/**`, `lib/main.dart` (UI/theme/navigation wiring), `android/app/src/main/kotlin/com/viniciusnpaula/ultron_mobile/{MainActivity,FloatingOrbService,DynamicIslandService,SmartIslandCoreBridge,VisionFusionActivity,WakeConfirmationSound}.kt`, `android/app/src/main/res/raw/**`, `plugins/ultron-smart-island/**`, `plugins/plugins.json`, `test/ui/**` | `lib/services/**`, `lib/core/**`, `lib/models/**`, `plugins/ultron-vault/**`, Desktop repo |
| **`mobile-ai`** | Mobile (`U.L.T.R.O.N.-Mobile`) | `lib/models/{assistant_persona,execution_route_info,tactical_mode,chat_message}.dart`, `lib/services/**`, `lib/core/**`, `android/app/src/main/kotlin/com/viniciusnpaula/ultron_mobile/{AudioCaptureHandler,AudioInputRouter,UltronAudioService,BackgroundVoiceResponder,WakeWordMatcher,UltronTtsHelper}.kt`, `test/**` (except `test/ui/**` & `plugins/ultron-vault/**`) | `lib/ui/**`, `plugins/ultron-smart-island/**`, `plugins/ultron-vault/**`, `android/app/src/main/res/raw/**`, Desktop repo |
| **`vault-plugin`** | Mobile (`U.L.T.R.O.N.-Mobile`) | `plugins/ultron-vault/**` | Everything outside `plugins/ultron-vault/**` in Mobile, and ALL of Desktop repo |

> **Shared Contracts (`docs/SWARM_CONTRACTS.md` and `docs/bridge_protocol.json`):** Read-only for all Wave 2 workers. Only `@contract-lead` / `@coordinator` may revise contracts.

### 5.2 Windows `subst` Drive & Local Test Rules
- Mobile lives under a Windows path containing spaces and accented characters (`d:\downloads\Projeto Padrão\pasta para o antigravity\U.L.T.R.O.N.-Mobile`), which can break Android Gradle/NDK/CMake and Flutter toolchains.
- When running `flutter`, `dart`, or `gradlew` builds on Windows:
  1. Redirect `TEMP` and `TMP` to `D:\downloads\tmp` (avoids `C:` disk exhaustion, per `AGENTS.md`).
  2. Map an ASCII `subst` drive before invoking Gradle/Flutter (e.g., `subst U: "d:\downloads\Projeto Padrão\pasta para o antigravity\U.L.T.R.O.N.-Mobile"` and run from `U:\` or `U:\plugins\ultron-vault`). NEVER hardcode `U:\` or local drive paths into committed source/config files.

### 5.3 Mandatory Native Microphone Rule (`AGENTS.md`)
- **NEVER** use Google speech recognition (`android.speech.SpeechRecognizer`, `android.speech.RecognizerIntent`, Google voice popup/dialog, or any Google Speech package) anywhere in Mobile or Plugins.
- **ALWAYS** capture audio exclusively through the native device microphone (`AudioRecord` in `AudioCaptureHandler.kt` / `AudioCaptureSource`) or user-configurable non-Google providers (`GroqWhisperSttService` / Whisper-compatible endpoint + offline `sherpa-onnx` KWS engine in `UltronAudioService.kt`).
