"""Monitor persistente da sessão de mídia do Windows (SMTC / WinRT) com capa do álbum.

Usa um único processo PowerShell oculto em loop a cada 2s em segundo plano, evitando
spawn repetido e expondo `estado_atual()` em memória (< 0.1 ms) para o DesktopRuntime.
"""
from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import sys
import threading
import time

_PS_WORKER_CODE = r'''
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$asTaskProg = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperationWithProgress`2' })[0]
Function Await($WinRtTask, $ResultType) {
    $netTask = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
$tMgr = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$tProps = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime]
$tRas = [Windows.Storage.Streams.IRandomAccessStreamWithContentType,Windows.Storage.Streams,ContentType=WindowsRuntime]
$tIn = [Windows.Storage.Streams.IInputStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$tBuf = [Windows.Storage.Streams.Buffer,Windows.Storage.Streams,ContentType=WindowsRuntime]
$tIBuf = [Windows.Storage.Streams.IBuffer,Windows.Storage.Streams,ContentType=WindowsRuntime]
$tOpt = [Windows.Storage.Streams.InputStreamOptions,Windows.Storage.Streams,ContentType=WindowsRuntime]
$readM = $tIn.GetMethod("ReadAsync")
$toArrM = ([System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions].GetMethods() | Where-Object { $_.Name -eq 'ToArray' -and $_.GetParameters().Count -eq 1 })[0]

$mgr = Await ($tMgr::RequestAsync()) $tMgr
$lastKey = ""
$lastHasThumb = $false
while ($true) {
    try {
        $s = $mgr.GetCurrentSession()
        if ($null -eq $s) {
            if ($lastKey -ne "__NONE__") {
                $lastKey = "__NONE__"
                $lastHasThumb = $false
                Write-Output '{"active":false}'
            }
        } else {
            $p = Await ($s.TryGetMediaPropertiesAsync()) $tProps
            $info = $s.GetPlaybackInfo()
            $title = [string]$p.Title
            $artist = [string]$p.Artist
            $album = [string]$p.AlbumTitle
            $status = [string]$info.PlaybackStatus
            $app = [string]$s.SourceAppUserModelId
            $key = "$title|$artist|$album|$app"
            $thumbB64 = ""
            $ct = ""
            $thumbChanged = $false
            if (($key -ne $lastKey) -or (-not $lastHasThumb -and $null -ne $p.Thumbnail)) {
                $lastKey = $key
                $thumbChanged = $true
                if ($null -ne $p.Thumbnail) {
                    try {
                        $stream = Await ($p.Thumbnail.OpenReadAsync()) $tRas
                        $ct = [string]$stream.ContentType
                        $ms = New-Object System.IO.MemoryStream
                        $chunkSize = [uint32]65536
                        while ($ms.Length -lt 1048576) {
                            $buf = $tBuf::new($chunkSize)
                            $op = $readM.Invoke($stream, @($buf, $chunkSize, $tOpt::Partial))
                            $t2 = $asTaskProg.MakeGenericMethod($tIBuf, [uint32]).Invoke($null, @($op))
                            $t2.Wait(-1) | Out-Null
                            $rb = $t2.Result
                            if ($rb.Length -eq 0) { break }
                            $arr = $toArrM.Invoke($null, @($rb))
                            $ms.Write($arr, 0, $arr.Length)
                        }
                        $bytes = $ms.ToArray()
                        $ms.Dispose()
                        $stream.Dispose()
                        if ($bytes.Length -gt 0) {
                            $thumbB64 = [Convert]::ToBase64String($bytes)
                            $lastHasThumb = $true
                        }
                    } catch {
                        $lastHasThumb = $false
                    }
                } else {
                    $lastHasThumb = $false
                }
            }
            $obj = [PSCustomObject]@{
                active = $true
                title = $title
                artist = $artist
                album = $album
                status = $status
                app = $app
                thumbChanged = $thumbChanged
                contentType = $ct
                thumbB64 = $thumbB64
            }
            Write-Output ($obj | ConvertTo-Json -Compress)
        }
    } catch {
        # mantém loop resiliente
    }
    Start-Sleep -Milliseconds 2000
}
'''

_trava = threading.Lock()
_estado: dict = {
    "title": "",
    "artist": "",
    "album": "",
    "playing": False,
    "status": "",
    "app": "",
    "cover_data_url": "",
    "updated_at": 0.0,
}
_stop_ev = threading.Event()
_thread: threading.Thread | None = None
_proc: subprocess.Popen | None = None
_ouvintes: set = set()


def registrar_ouvinte(cb) -> None:
    if callable(cb):
        with _trava:
            _ouvintes.add(cb)


def remover_ouvinte(cb) -> None:
    with _trava:
        _ouvintes.discard(cb)


def _notificar_ouvintes(snapshot: dict) -> None:
    with _trava:
        alvos = list(_ouvintes)
    for cb in alvos:
        try:
            cb(dict(snapshot))
        except Exception:
            pass


def _estado_vazio(updated_at: float = 0.0) -> dict:
    return {
        "title": "",
        "artist": "",
        "album": "",
        "playing": False,
        "status": "",
        "app": "",
        "cover_data_url": "",
        "updated_at": updated_at,
    }


def _normalizar_capa_data_url(thumb_b64: str, content_type: str = "") -> str:
    """Compacta a capa do álbum para JPEG <= 256px (ou preserva data URI válido)."""
    bruto = str(thumb_b64 or "").strip()
    if not bruto:
        return ""
    try:
        raw_bytes = base64.b64decode(bruto, validate=True)
    except Exception:
        return ""
    if not raw_bytes or len(raw_bytes) > 2 * 1024 * 1024:
        return ""

    try:
        from PIL import Image

        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.thumbnail((256, 256))
            if img.mode in ("RGBA", "LA", "P"):
                rgba = img.convert("RGBA")
                fundo = Image.new("RGB", rgba.size, (9, 12, 17))
                fundo.paste(rgba, mask=rgba.split()[3])
                final_img = fundo
            elif img.mode != "RGB":
                final_img = img.convert("RGB")
            else:
                final_img = img
            out = io.BytesIO()
            final_img.save(out, format="JPEG", quality=82, optimize=True)
            encoded = base64.b64encode(out.getvalue()).decode("ascii")
            return f"data:image/jpeg;base64,{encoded}"
    except Exception:
        mime = str(content_type or "").lower()
        if mime not in ("image/png", "image/jpeg", "image/webp"):
            mime = "image/png" if raw_bytes.startswith(b"\x89PNG") else "image/jpeg"
        return f"data:{mime};base64,{base64.b64encode(raw_bytes).decode('ascii')}"


def processar_payload_smtc(payload: dict, capa_anterior: str = "", agora: float | None = None) -> dict:
    """Normaliza um payload JSON vindo do worker WinRT SMTC para o snapshot do Desktop."""
    ts = float(agora if agora is not None else time.time())
    if not isinstance(payload, dict) or not payload.get("active"):
        return _estado_vazio(updated_at=ts)

    title = str(payload.get("title") or "").strip()
    if not title:
        return _estado_vazio(updated_at=ts)

    artist = str(payload.get("artist") or "").strip()
    album = str(payload.get("album") or "").strip()
    status = str(payload.get("status") or "").strip()
    app = str(payload.get("app") or "").strip()
    playing = status.lower() == "playing"

    if payload.get("thumbChanged"):
        b64 = str(payload.get("thumbB64") or "").strip()
        cover = _normalizar_capa_data_url(b64, str(payload.get("contentType") or "")) if b64 else ""
    else:
        cover = str(capa_anterior or "")

    return {
        "title": title,
        "artist": artist,
        "album": album,
        "playing": playing,
        "status": status,
        "app": app,
        "cover_data_url": cover,
        "updated_at": ts,
    }


def estado_atual() -> dict:
    """Retorna cópia instantânea em memória da última sessão de mídia capturada."""
    with _trava:
        return dict(_estado)


def _worker_loop() -> None:
    global _proc, _estado
    encoded = base64.b64encode(_PS_WORKER_CODE.encode("utf-16le")).decode("ascii")
    while not _stop_ev.is_set():
        proc = None
        try:
            proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-EncodedCommand", encoded],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=0x08000000 if os.name == "nt" else 0,
            )
            with _trava:
                _proc = proc
            if proc.stdout is not None:
                for linha in proc.stdout:
                    if _stop_ev.is_set():
                        break
                    bruta = linha.strip()
                    if not bruta or not bruta.startswith("{"):
                        continue
                    try:
                        payload = json.loads(bruta)
                    except json.JSONDecodeError:
                        continue
                    mudou = False
                    with _trava:
                        anterior = dict(_estado)
                        atual = processar_payload_smtc(payload, capa_anterior=_estado.get("cover_data_url", ""))
                        _estado = atual
                        chaves_cmp = ("title", "artist", "album", "playing", "status", "app", "cover_data_url")
                        mudou = any(anterior.get(k) != atual.get(k) for k in chaves_cmp)
                    if mudou:
                        _notificar_ouvintes(atual)
        except Exception:
            pass
        finally:
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=1.5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            with _trava:
                if _proc is proc:
                    _proc = None
        if not _stop_ev.is_set():
            _stop_ev.wait(3.0)


def iniciar_monitor() -> bool:
    """Inicia em segundo plano o monitor SMTC apenas no Windows."""
    global _thread
    if sys.platform != "win32":
        return False
    with _trava:
        if _thread is not None and _thread.is_alive():
            return False
        _stop_ev.clear()
        _thread = threading.Thread(target=_worker_loop, name="ultron-smtc-monitor", daemon=True)
        _thread.start()
        return True


def parar_monitor() -> None:
    """Encerra o monitor SMTC e o processo PowerShell auxiliar com limpeza segura."""
    global _thread, _proc, _estado
    _stop_ev.set()
    with _trava:
        proc = _proc
        th = _thread
        _proc = None
        _thread = None
        _estado = _estado_vazio()
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=1.5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    if th is not None and th is not threading.current_thread():
        th.join(timeout=2.0)
