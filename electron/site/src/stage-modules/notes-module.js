// Módulo IStageModule: Split-Pane Editorial 35% Agenda / 65% Notas Markdown (DOM API segura, sem innerHTML).
import { applyObsidianPanelStyle } from './text-effects.js';
import { createSvgIcon } from './svg-icons.js';

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = String(text);
  return node;
}

const STORAGE_KEY = 'ultron-quick-notes';

function loadNotes() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    if (Array.isArray(parsed) && parsed.length) return parsed;
  } catch {}
  return [
    {
      id: 'welcome',
      title: 'Notas do Dia',
      body: '# Resumo Rápido\n- Diga **"adicionar nota ..."** para ditar.\n- Use `Markdown` básico para organizar tarefas.',
      updatedAt: Date.now(),
    },
  ];
}

function saveNotes(notes) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(notes.slice(0, 30)));
  } catch {}
}

function appendInlineMarkdown(parent, text) {
  const tokens = String(text || '').split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  for (const tok of tokens) {
    if (!tok) continue;
    if (tok.startsWith('**') && tok.endsWith('**') && tok.length > 4) {
      const b = document.createElement('strong');
      b.textContent = tok.slice(2, -2);
      parent.append(b);
    } else if (tok.startsWith('`') && tok.endsWith('`') && tok.length > 2) {
      const code = document.createElement('code');
      code.textContent = tok.slice(1, -1);
      parent.append(code);
    } else {
      parent.append(document.createTextNode(tok));
    }
  }
}

function renderSafeMarkdown(target, markdown) {
  target.replaceChildren();
  const lines = String(markdown || '').split(/\r?\n/);
  let listEl = null;

  for (const rawLine of lines) {
    const line = rawLine.trimEnd();
    if (!line.trim()) {
      listEl = null;
      continue;
    }
    if (/^[-*]\s+/.test(line)) {
      if (!listEl) {
        listEl = document.createElement('ul');
        target.append(listEl);
      }
      const li = document.createElement('li');
      appendInlineMarkdown(li, line.replace(/^[-*]\s+/, ''));
      listEl.append(li);
      continue;
    }
    listEl = null;
    if (/^#{1,3}\s+/.test(line)) {
      const h = document.createElement('h4');
      appendInlineMarkdown(h, line.replace(/^#{1,3}\s+/, ''));
      target.append(h);
      continue;
    }
    const p = document.createElement('p');
    appendInlineMarkdown(p, line);
    target.append(p);
  }
}

function formatEditorialDate(d = new Date()) {
  try {
    const wk = d.toLocaleDateString('pt-BR', { weekday: 'short' }).replace('.', '').toUpperCase();
    const day = String(d.getDate()).padStart(2, '0');
    const mon = d.toLocaleDateString('pt-BR', { month: 'short' }).replace('.', '').toUpperCase();
    return `${wk} · ${day} ${mon}`;
  } catch {
    return 'HOJE';
  }
}

export const notesModule = {
  id: 'notes',
  kind: 'notes',
  title: 'Agenda & Notas Rápidas',
  icon: '✎',

  mount(container, ctx) {
    const root = el('div', 'stage-mod stage-mod-notes');

    // Coluna esquerda (35%): Agenda com hierarquia de data + timeline vertical
    const left = el('aside', 'notes-agenda-pane');
    applyObsidianPanelStyle(left, { radius: '14px', background: 'rgba(13, 17, 24, 0.44)' });

    const leftHead = el('div', 'notes-agenda-head');
    const dateStack = el('div', 'notes-date-stack');
    dateStack.append(el('span', 'eyebrow', 'Agenda'), el('strong', 'notes-date-label', formatEditorialDate()));
    const refreshAgendaBtn = el('button', 'ghost tiny btn-icon');
    refreshAgendaBtn.type = 'button';
    refreshAgendaBtn.title = 'Atualizar agenda';
    refreshAgendaBtn.setAttribute('aria-label', 'Atualizar agenda');
    refreshAgendaBtn.append(createSvgIcon('refresh', { size: 13 }), el('span', '', 'atualizar'));
    leftHead.append(dateStack, refreshAgendaBtn);

    const agendaList = el('div', 'notes-timeline');
    left.append(leftHead, agendaList);

    // Coluna direita (65%): Editor moderno estilo Obsidian/Linear
    const right = el('section', 'notes-editor-pane');
    applyObsidianPanelStyle(right, { radius: '14px', background: 'rgba(11, 14, 20, 0.62)' });

    const editorTop = el('div', 'notes-editor-top');
    const pillsWrap = el('div', 'notes-tabs-bar');
    const pills = el('div', 'notes-pills');
    const newNoteBtn = el('button', 'ghost tiny btn-icon notes-add-btn');
    newNoteBtn.type = 'button';
    newNoteBtn.title = 'Nova nota';
    newNoteBtn.append(createSvgIcon('plus', { size: 13 }), el('span', '', 'nova'));
    pillsWrap.append(pills, newNoteBtn);

    const segmented = el('div', 'notes-segmented');
    segmented.setAttribute('role', 'group');
    segmented.setAttribute('aria-label', 'Modo de visualização');
    const editModeBtn = el('button', 'notes-seg-btn', 'Editar');
    editModeBtn.type = 'button';
    editModeBtn.setAttribute('aria-pressed', 'true');
    const previewModeBtn = el('button', 'notes-seg-btn', 'Preview');
    previewModeBtn.type = 'button';
    previewModeBtn.setAttribute('aria-pressed', 'false');
    segmented.append(editModeBtn, previewModeBtn);

    editorTop.append(pillsWrap, segmented);

    const editor = document.createElement('textarea');
    editor.className = 'notes-editor';
    editor.placeholder = 'Escreva sua nota em Markdown (# Título, - item, **negrito**, `código`)…';
    const preview = el('div', 'notes-preview');
    preview.hidden = true;

    const editorFoot = el('div', 'notes-editor-foot');
    const statsEl = el('span', 'notes-stats', '0 caracteres');
    const sendNoteBtn = el('button', 'ghost tiny btn-icon notes-send-btn');
    sendNoteBtn.type = 'button';
    sendNoteBtn.append(createSvgIcon('send', { size: 13 }), el('span', '', 'Enviar ao Núcleo'));
    editorFoot.append(statsEl, sendNoteBtn);

    right.append(editorTop, editor, preview, editorFoot);
    root.append(left, right);
    container.replaceChildren(root);

    let notes = loadNotes();
    let activeId = notes[0]?.id || null;
    let previewMode = false;

    function updateStats(text) {
      const str = String(text || '');
      const words = str.trim() ? str.trim().split(/\s+/).length : 0;
      statsEl.textContent = `${str.length} chars · ${words} palavras`;
    }

    function paintNotes() {
      pills.replaceChildren();
      for (const n of notes) {
        const btn = el('button', 'ghost tiny note-pill', n.title || 'Nota');
        btn.type = 'button';
        btn.setAttribute('aria-pressed', String(n.id === activeId));
        btn.addEventListener('click', () => {
          activeId = n.id;
          paintNotes();
        });
        pills.append(btn);
      }
      const cur = notes.find(n => n.id === activeId) || notes[0];
      if (cur) {
        activeId = cur.id;
        editor.value = cur.body || '';
        updateStats(editor.value);
        renderSafeMarkdown(preview, cur.body || '');
      }
    }

    function addNote(text) {
      const clean = String(text || '').trim();
      if (!clean) return false;
      const note = {
        id: `n-${Date.now()}`,
        title: clean.split(/\r?\n/)[0].replace(/^#+\s*/, '').slice(0, 22) || 'Nota',
        body: clean,
        updatedAt: Date.now(),
      };
      notes.unshift(note);
      activeId = note.id;
      saveNotes(notes);
      paintNotes();
      return true;
    }

    function setPreviewMode(on) {
      previewMode = Boolean(on);
      editor.hidden = previewMode;
      preview.hidden = !previewMode;
      editModeBtn.setAttribute('aria-pressed', String(!previewMode));
      previewModeBtn.setAttribute('aria-pressed', String(previewMode));
      if (previewMode) renderSafeMarkdown(preview, editor.value);
    }

    function renderEmptyAgenda(msg) {
      const box = el('div', 'notes-agenda-empty');
      box.append(
        createSvgIcon('calendar', { size: 22 }),
        el('strong', '', 'Agenda livre'),
        el('p', 'micro nano', msg),
      );
      agendaList.replaceChildren(box);
    }

    async function loadAgenda() {
      agendaList.replaceChildren(el('p', 'micro nano notes-agenda-loading', 'Consultando compromissos…'));
      if (typeof ctx?.loadAgenda !== 'function') {
        renderEmptyAgenda('Agenda indisponível no modo atual.');
        return;
      }
      try {
        const res = await ctx.loadAgenda();
        const eventos = Array.isArray(res?.eventos) ? res.eventos : [];
        const lembretes = Array.isArray(res?.lembretes) ? res.lembretes : [];
        agendaList.replaceChildren();
        if (!eventos.length && !lembretes.length) {
          renderEmptyAgenda('Nenhum compromisso ou lembrete pendente.');
          return;
        }
        const now = new Date();
        const nowStr = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
        const nowMarker = el('div', 'notes-timeline-now');
        nowMarker.append(el('span', 'notes-now-dot'), el('span', 'notes-now-time', `Agora · ${nowStr}`));
        agendaList.append(nowMarker);

        for (const ev of eventos) {
          const card = el('div', 'notes-timeline-item');
          card.append(el('span', 'notes-tl-dot'));
          const body = el('div', 'notes-tl-content');
          body.append(el('strong', '', ev.titulo || ev.resumo || String(ev)));
          if (ev.quando || ev.horario) body.append(el('span', 'notes-tl-time', ev.quando || ev.horario));
          card.append(body);
          agendaList.append(card);
        }
        for (const lb of lembretes) {
          const card = el('div', 'notes-timeline-item is-reminder');
          card.append(el('span', 'notes-tl-dot'));
          const body = el('div', 'notes-tl-content');
          body.append(el('strong', '', lb.texto || lb.lembrete || String(lb)));
          if (lb.quando) body.append(el('span', 'notes-tl-time', lb.quando));
          card.append(body);
          agendaList.append(card);
        }
      } catch {
        renderEmptyAgenda('Não foi possível consultar a agenda agora.');
      }
    }

    editor.addEventListener('input', () => {
      const cur = notes.find(n => n.id === activeId);
      if (!cur) return;
      cur.body = editor.value;
      cur.title = (editor.value.split(/\r?\n/)[0] || 'Nota').replace(/^#+\s*/, '').slice(0, 22) || 'Nota';
      cur.updatedAt = Date.now();
      updateStats(editor.value);
      saveNotes(notes);
      renderSafeMarkdown(preview, cur.body);
    });

    newNoteBtn.addEventListener('click', () => {
      setPreviewMode(false);
      addNote('# Nova Nota\n- ');
    });
    editModeBtn.addEventListener('click', () => setPreviewMode(false));
    previewModeBtn.addEventListener('click', () => setPreviewMode(true));
    sendNoteBtn.addEventListener('click', () => {
      const txt = editor.value.trim();
      if (txt && ctx?.sendCommand) ctx.sendCommand(`Anote isto: ${txt}`);
    });
    refreshAgendaBtn.addEventListener('click', loadAgenda);

    paintNotes();
    loadAgenda();

    this._api = { addNote, loadAgenda };
  },

  update(data) {
    if (data?.text && this._api) this._api.addNote(data.text);
  },

  handleVoiceCommand(intent) {
    if (intent?.action === 'add_note' && this._api) {
      return this._api.addNote(intent.text);
    }
    return false;
  },

  unmount() {
    this._api = null;
  },
};
