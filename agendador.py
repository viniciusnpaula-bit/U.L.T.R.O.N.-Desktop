"""Agendador único do núcleo: lembretes, agenda, fluxos agendados e briefing.

`tick()` é o passo testável; `loop()` só repete o tick a cada poucos segundos.
Fluxos agendados rodam PELO portão de ferramentas e qualquer etapa que exija
confirmação é negada (não há ninguém presente para confirmar).
"""
from __future__ import annotations

import datetime
import json
import logging
import os
import re
import threading
from pathlib import Path
from urllib.request import Request, urlopen

import briefing
import config
import fluxos
import memoria
import sessao

_log = logging.getLogger("ultron.agendador")


def _negar(_pedido) -> bool:
    return False


_HEARTBEAT_COOLDOWN_S = 6 * 3600.0
_GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_CI_CONCLUSOES_FALHA = frozenset({"failure", "timed_out", "startup_failure"})


def _checar_inventario_vencimentos(hoje: datetime.date, dias_aviso: int = 7) -> list[dict]:
    """Varredura estritamente somente-leitura de vencimentos em `Inventario/*.md` no Obsidian."""
    import obsidian
    if not obsidian.ativo():
        return []
    base = obsidian.raiz()
    pasta = (base / "Inventario").resolve()
    if base not in pasta.parents or not pasta.is_dir() or pasta.is_symlink():
        return []

    limite_data = hoje + datetime.timedelta(days=max(0, int(dias_aviso)))
    achados: list[dict] = []
    for root, dirs, files in os.walk(pasta, followlinks=False):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for nome in sorted(files):
            if not nome.lower().endswith(".md"):
                continue
            p = Path(root, nome)
            try:
                if p.is_symlink() or not p.is_file():
                    continue
                info = p.stat()
                if info.st_size > 512 * 1024:
                    continue
                texto = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            vence_data = None
            okf = obsidian.metadados_okf(texto, info.st_mtime, hoje=hoje)
            if okf.get("vence_em"):
                vence_data = obsidian._parse_data_iso(okf["vence_em"])
            if vence_data is None:
                fm = re.match(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", texto, re.S)
                if fm:
                    for linha in fm.group(1).splitlines():
                        m_kv = re.match(r"^\s*(validade|vencimento|expires_at|vence_em)\s*:\s*(.*?)\s*$", linha, re.I)
                        if m_kv:
                            vence_data = obsidian._parse_data_iso(m_kv.group(2))
                            if vence_data is not None:
                                break

            if vence_data is not None and vence_data <= limite_data:
                rel = p.relative_to(base).as_posix()
                achados.append({
                    "nota": rel,
                    "titulo": obsidian._titulo(texto, p.stem),
                    "vence_em": vence_data.isoformat(),
                    "vencido": vence_data < hoje,
                })
                if len(achados) >= 20:
                    return achados
    return achados


def _checar_ci_github(repo: str, *, fetch_fn=None) -> list[dict]:
    """Consulta somente-leitura do último status de workflow runs no GitHub Actions."""
    repo_limpo = str(repo or "").strip()
    if not _GITHUB_REPO_RE.fullmatch(repo_limpo):
        return []
    url = f"https://api.github.com/repos/{repo_limpo}/actions/runs?per_page=5"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "ULTRON-Desktop-Heartbeat/1.0",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        if callable(fetch_fn):
            dados = fetch_fn(url, headers)
        else:
            req = Request(url, headers=headers, method="GET")
            with urlopen(req, timeout=5.0) as resp:
                dados = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return []

    runs = dados.get("workflow_runs") if isinstance(dados, dict) else []
    if not isinstance(runs, list):
        return []

    falhas: list[dict] = []
    for run in runs:
        if not isinstance(run, dict):
            continue
        conclusao = str(run.get("conclusion") or "").strip().lower()
        if conclusao in _CI_CONCLUSOES_FALHA:
            falhas.append({
                "id": str(run.get("id") or "")[:32],
                "nome": str(run.get("name") or "workflow")[:80],
                "branch": str(run.get("head_branch") or "")[:60],
                "conclusao": conclusao,
                "url": str(run.get("html_url") or "")[:200],
            })
    return falhas


def executar_heartbeat(agora: float | None = None, *, checagens: dict | None = None) -> list[dict]:
    """Executa verificações estritamente somente-leitura e devolve apenas anomalias reais.

    Nunca altera arquivos, processos ou estado: serve apenas para filtrar sinal vs. ruído.
    """
    ref = float(datetime.datetime.now().timestamp() if agora is None else agora)
    data_ref = datetime.datetime.fromtimestamp(ref).date()
    alertas: list[dict] = []
    deps = checagens or {}

    # 1. Notas OKF vencidas no Obsidian
    try:
        fn_vencidas = deps.get("obsidian_vencidas")
        if fn_vencidas is None:
            import obsidian
            if obsidian.ativo():
                vencidas = obsidian.notas_vencidas(hoje=data_ref, limite=10)
            else:
                vencidas = []
        else:
            vencidas = list(fn_vencidas() or [])
        if vencidas:
            nomes = ", ".join(str(n.get("titulo") or n.get("nota") or "") for n in vencidas[:3])
            alertas.append({
                "chave": "obsidian_okf_vencidas",
                "severidade": "aviso",
                "mensagem": f"Cofre Obsidian: {len(vencidas)} nota(s) com prazo OKF vencido ({nomes}).",
            })
    except Exception:
        pass

    # 2. Taxa elevada de rate-limit (429) nas últimas 24h
    try:
        fn_tele = deps.get("telemetria_resumo")
        if fn_tele is None:
            import telemetria
            resumo_ia = telemetria.resumo(dias=1, agora=ref)
        else:
            resumo_ia = fn_tele() or {}
        tot = resumo_ia.get("totais") or {}
        rl = int(tot.get("rate_limits") or 0)
        if rl >= 3:
            alertas.append({
                "chave": "ia_rate_limit",
                "severidade": "aviso",
                "mensagem": f"Provedores de IA acumularam {rl} rate-limit(s) nas últimas 24h.",
            })
    except Exception:
        pass

    # 3. Tarefas longas de subagentes que falharam recentemente
    try:
        fn_tarefas = deps.get("tarefas_listar")
        if fn_tarefas is None:
            import tarefas_longas
            tarefas = tarefas_longas.listar()
        else:
            tarefas = list(fn_tarefas() or [])
        falhas = [t for t in tarefas if t.get("status") == "erro" and (ref - float(t.get("concluido_em") or 0)) <= 3600.0]
        if falhas:
            alertas.append({
                "chave": f"subagente_erro_{falhas[0].get('id', '')}",
                "severidade": "aviso",
                "mensagem": f"{len(falhas)} tarefa(s) de subagente falharam na última hora.",
            })
    except Exception:
        pass

    # 4. Temperatura de CPU elevada (somente leitura)
    try:
        fn_temp = deps.get("cpu_temp")
        if fn_temp is None:
            import processos_ops
            temp = processos_ops._obter_temperatura_cpu()
        else:
            temp = fn_temp()
        if temp is not None and float(temp) >= 85.0:
            alertas.append({
                "chave": "cpu_temperatura_alta",
                "severidade": "alerta",
                "mensagem": f"Atenção: temperatura da CPU em {float(temp):.1f}°C.",
            })
    except Exception:
        pass

    # 5. Vencimentos em Inventario/ no Obsidian (somente leitura)
    try:
        fn_inv = deps.get("inventario_vencimentos")
        if fn_inv is None:
            venc_inv = _checar_inventario_vencimentos(hoje=data_ref)
        else:
            venc_inv = list(fn_inv() or [])
        if venc_inv:
            nomes = ", ".join(str(v.get("titulo") or v.get("nota") or "") for v in venc_inv[:3])
            alertas.append({
                "chave": "inventario_vencimentos",
                "severidade": "aviso",
                "mensagem": f"Inventário: {len(venc_inv)} item(ns) vencido(s) ou perto do vencimento ({nomes}).",
            })
    except Exception:
        pass

    # 6. Falhas em CI / GitHub Actions (somente leitura)
    try:
        fn_ci = deps.get("ci_falhas")
        if fn_ci is None:
            repo_ci = str(getattr(config, "HEARTBEAT_GITHUB_REPO", "") or "").strip()
            falhas_ci = _checar_ci_github(repo_ci) if repo_ci else []
        else:
            falhas_ci = list(fn_ci() or [])
        for falha in falhas_ci[:3]:
            fid = str(falha.get("id") or falha.get("nome") or "run")
            nome_ci = str(falha.get("nome") or "CI")
            branch_ci = str(falha.get("branch") or "")
            sufixo_branch = f" ({branch_ci})" if branch_ci else ""
            alertas.append({
                "chave": f"ci_falha_{fid}",
                "severidade": "alerta",
                "mensagem": f"CI/GitHub Actions falhou em {nome_ci}{sufixo_branch}: {falha.get('conclusao', 'failure')}.",
            })
    except Exception:
        pass

    return alertas


class Agendador:
    def __init__(self, notificar=None, executar_ferramenta=None, intervalo=5.0, agora=None, stop_event=None):
        self._notificar = notificar
        self._executar = executar_ferramenta
        self.intervalo = max(0.5, float(intervalo))
        self._agora = agora or (lambda: datetime.datetime.now().timestamp())
        self._ultimo_briefing: str | None = None
        self._ultimo_heartbeat: float | None = None
        self._alertas_heartbeat: dict[str, float] = {}
        self._lock = threading.RLock()
        self._stop = stop_event

    def _parando(self) -> bool:
        return self._stop is not None and self._stop.is_set()

    def _avisar(self, texto: str) -> None:
        try:
            if self._notificar is not None:
                self._notificar(str(texto))
            else:
                import cerebro
                cerebro.notificar(str(texto))
        except Exception:
            pass

    def _rodar_ferramenta(self, nome, args, confirmar, origem):
        if self._executar is not None:
            return self._executar(nome, args, confirmar, origem)
        import ferramentas
        return ferramentas.executar(nome, args, confirmar, origem)

    def _executar_evento(self, item: dict) -> None:
        fluxo_id = str(item.get("fluxo_id") or "")
        if fluxo_id:
            try:
                desbloqueada = bool(sessao.estado().get("desbloqueada"))
            except Exception:
                desbloqueada = False
            if not desbloqueada:
                self._avisar(f"Agenda: “{item['texto']}” não rodou porque a sessão está bloqueada.")
            else:
                resultado = fluxos.executar(fluxo_id, self._rodar_ferramenta, _negar, "agendado")
                self._avisar(resultado.get("resumo") or item["texto"])
        else:
            self._avisar(f"Agenda, {config.NOME}: {item['texto']}")
        if item.get("repetir_minutos", 0) > 0:
            memoria.reagendar_evento(item["id"], item["repetir_minutos"], item.get("quando"))
        else:
            memoria.marcar_evento_feito(item["id"])

    def tick(self, agora=None) -> None:
        with self._lock:
            if self._parando():
                return
            agora = self._agora() if agora is None else float(agora)

            try:
                for item in memoria.lembretes_vencidos_detalhado():
                    if self._parando():
                        return
                    self._avisar(f"Lembrete, {config.NOME}: {item['texto']}")
                    if item.get("repetir_minutos", 0) > 0:
                        memoria.reagendar_lembrete(item["id"], item["repetir_minutos"], item.get("due"))
                    else:
                        memoria.marcar_feito(item["id"])
            except Exception as exc:
                _log.warning("Falha ao processar lembretes no agendador: %s", exc)

            if self._parando():
                return

            try:
                for item in memoria.eventos_vencidos_detalhado():
                    if self._parando():
                        return
                    self._executar_evento(item)
            except Exception as exc:
                _log.warning("Falha ao processar eventos no agendador: %s", exc)

            if self._parando():
                return

            quando = datetime.datetime.fromtimestamp(agora)
            if briefing.devido(quando, self._ultimo_briefing):
                self._ultimo_briefing = quando.date().isoformat()
                texto = briefing.compor(agora=quando, executar_ferramenta=self._executar)
                if texto and not self._parando():
                    self._avisar(texto)

            if self._parando():
                return

            if bool(getattr(config, "HEARTBEAT_ATIVO", True)):
                intervalo_hb = max(300.0, float(getattr(config, "HEARTBEAT_INTERVALO_MIN", 30) or 30) * 60.0)
                if self._ultimo_heartbeat is None:
                    self._ultimo_heartbeat = agora
                elif (agora - self._ultimo_heartbeat) >= intervalo_hb:
                    self._ultimo_heartbeat = agora
                    try:
                        for alerta in executar_heartbeat(agora=agora):
                            chave = str(alerta.get("chave") or "")
                            ultimo = self._alertas_heartbeat.get(chave)
                            if ultimo is None or (agora - ultimo) >= _HEARTBEAT_COOLDOWN_S:
                                self._alertas_heartbeat[chave] = agora
                                if not self._parando():
                                    self._avisar(alerta["mensagem"])
                    except Exception as exc:
                        _log.warning("Falha ao processar heartbeat no agendador: %s", exc)

    def loop(self, stop_event=None) -> None:
        stop = stop_event or self._stop or threading.Event()
        self._stop = stop
        while not stop.wait(self.intervalo):
            self.tick()


def loop(stop_event=None) -> None:
    Agendador().loop(stop_event)
