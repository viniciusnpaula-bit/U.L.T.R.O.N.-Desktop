// Módulo IStageModule: Agenda & Notas Rápidas em Markdown (DOM API segura, sem innerHTML).
import { applyObsidianPanelStyle } from './text-effects.js';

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

export const notesModule = {
  id: 'notes',
  kind: 'notes',
  title: 'Agenda & Notas Rápidas',
  icon: '✎',

  mount(container, ctx) {
    const root = el('div', 'stage-mod stage-mod-notes');

    // Coluna esquerda: Agenda + Lembretes do núcleo
    const left = el('section', 'notes-col');
    applyObsidianPanelStyle(left, { radius: '12px' });
    left.style.padding = '12px';
    const leftHead = el('div', 'notes-col-head');
    leftHead.append(el('span', 'eyebrow', 'agenda e lembretes'));
    const refreshAgendaBtn = el('button', 'ghost tiny', 'atualizar');
    refreshAgendaBtn.type = 'button';
    leftHead.append(refreshAgendaBtn);
    const agendaList = el('div', 'notes-agenda-list');
    left.append(leftHead, agendaList);

    // Coluna direita: Notas rápidas Markdown
    const right = el('section', 'notes-col');
    applyObsidianPanelStyle(right, { radius: '12px' });
    right.style.padding = '12px';
    const rightHead = el('div', 'notes-col-head');
    rightHead.append(el('span', 'eyebrow', 'notas rápidas'));
    const newNoteBtn = el('button', 'ghost tiny', '+ nova');
    newNoteBtn.type = 'button';
    const previewBtn = el('button', 'ghost tiny', 'visualizar');
    previewBtn.type = 'button';
    const sendNoteBtn = el('button', 'ghost tiny', 'enviar ao núcleo');
    sendNoteBtn.type = 'button';
    rightHead.append(newNoteBtn, previewBtn, sendNoteBtn);

    const pills = el('div', 'notes-pills');
    const editor = document.createElement('textarea');
    editor.className = 'notes-editor';
    editor.placeholder = 'Escreva sua nota em Markdown (# Título, - item, **negrito**, `código`)…';
    const preview = el('div', 'notes-preview');
    preview.hidden = true;

    right.append(rightHead, pills, editor, preview);
    root.append(left, right);
    container.replaceChildren(root);

    let notes = loadNotes();
    let activeId = notes[0]?.id || null;
    let previewMode = false;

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
        renderSafeMarkdown(preview, cur.body || '');
      }
    }

    function addNote(text) {
      const clean = String(text || '').trim();
      if (!clean) return false;
      const note = {
        id: `n-${Date.now()}`,
        title: clean.split(/\r?\n/)[0].slice(0, 22) || 'Nota',
        body: clean,
        updatedAt: Date.now(),
      };
      notes.unshift(note);
      activeId = note.id;
      saveNotes(notes);
      paintNotes();
      return true;
    }

    async function loadAgenda() {
      agendaList.replaceChildren(el('p', 'micro nano', 'Carregando agenda…'));
      if (typeof ctx?.loadAgenda !== 'function') {
        agendaList.replaceChildren(el('p', 'micro nano', 'Agenda indisponível no modo atual.'));
        return;
      }
      try {
        const res = await ctx.loadAgenda();
        const eventos = Array.isArray(res?.eventos) ? res.eventos : [];
        const lembretes = Array.isArray(res?.lembretes) ? res.lembretes : [];
        agendaList.replaceChildren();
        if (!eventos.length && !lembretes.length) {
          agendaList.append(el('p', 'micro nano', 'Nenhum compromisso ou lembrete pendente.'));
          return;
        }
        for (const ev of eventos) {
          const card = el('div', 'notes-agenda-item');
          card.append(el('strong', '', ev.titulo || ev.resumo || String(ev)));
          if (ev.quando || ev.horario) card.append(el('span', 'micro nano', ev.quando || ev.horario));
          agendaList.append(card);
        }
        for (const lb of lembretes) {
          const card = el('div', 'notes-agenda-item');
          card.append(el('strong', '', lb.texto || lb.lembrete || String(lb)));
          if (lb.quando) card.append(el('span', 'micro nano', lb.quando));
          agendaList.append(card);
        }
      } catch {
        agendaList.replaceChildren(el('p', 'micro nano', 'Não foi possível consultar a agenda agora.'));
      }
    }

    editor.addEventListener('input', () => {
      const cur = notes.find(n => n.id === activeId);
      if (!cur) return;
      cur.body = editor.value;
      cur.title = (editor.value.split(/\r?\n/)[0] || 'Nota').replace(/^#+\s*/, '').slice(0, 22) || 'Nota';
      cur.updatedAt = Date.now();
      saveNotes(notes);
      renderSafeMarkdown(preview, cur.body);
    });

    newNoteBtn.addEventListener('click', () => addNote('# Nova Nota\n- '));
    previewBtn.addEventListener('click', () => {
      previewMode = !previewMode;
      editor.hidden = previewMode;
      preview.hidden = !previewMode;
      previewBtn.textContent = previewMode ? 'editar' : 'visualizar';
      if (previewMode) renderSafeMarkdown(preview, editor.value);
    });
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
