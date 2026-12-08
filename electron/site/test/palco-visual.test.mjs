import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { renderPalcoClima, renderPalcoPainel } from '../src/palco-visual.js';

function createMockNode(tag, ns = '') {
  const listeners = new Map();
  const node = {
    tag,
    ns,
    type: '',
    className: '',
    textContent: '',
    children: [],
    attrs: {},
    classes: new Set(),
    style: {},
    classList: {
      add: c => node.classes.add(c),
      remove: c => node.classes.delete(c),
      contains: c => node.classes.has(c),
    },
    setAttribute(k, v) {
      node.attrs[k] = String(v);
      if (k === 'class') node.className = String(v);
    },
    getAttribute(k) { return node.attrs[k] ?? null; },
    addEventListener(ev, fn) {
      if (!listeners.has(ev)) listeners.set(ev, []);
      listeners.get(ev).push(fn);
    },
    trigger(ev) {
      for (const fn of listeners.get(ev) || []) fn({});
    },
    append(...items) { node.children.push(...items); },
    replaceChildren(...items) { node.children = [...items]; },
  };
  return node;
}

function createMockDoc() {
  return {
    createElement: tag => createMockNode(tag),
    createElementNS: (ns, tag) => createMockNode(tag, ns),
  };
}

function findAll(root, pred, out = []) {
  if (pred(root)) out.push(root);
  for (const child of root.children || []) {
    findAll(child, pred, out);
  }
  return out;
}

test('palco-visual renderiza clima com curva SVG horária, barras de chuva e alternância Hoje -> Amanhã', async () => {
  const doc = createMockDoc();
  const corpo = doc.createElement('div');
  const dados = {
    id: 'cl1234',
    tipo: 'clima',
    cidade: 'São Paulo',
    regiao: 'São Paulo, Brasil',
    dia_foco: 0,
    atual: { temp: 21, sensacao: 21, umidade: 64, vento: 12, condicao: 'parcialmente nublado', codigo_wmo: 2 },
    horas: [
      { hora: '06h', dia_idx: 0, temp: 17.5, chuva_prob: 10 },
      { hora: '12h', dia_idx: 0, temp: 23.0, chuva_prob: 15 },
      { hora: '18h', dia_idx: 0, temp: 19.5, chuva_prob: 20 },
      { hora: '06h', dia_idx: 1, temp: 18.0, chuva_prob: 40 },
      { hora: '12h', dia_idx: 1, temp: 26.5, chuva_prob: 65 },
      { hora: '18h', dia_idx: 1, temp: 22.0, chuva_prob: 55 },
    ],
    dias: [
      { rotulo: 'Hoje', min: 16, max: 24, chuva_prob: 20, codigo_wmo: 2, condicao: 'parcialmente nublado' },
      { rotulo: 'Amanhã', min: 18, max: 27, chuva_prob: 65, codigo_wmo: 61, condicao: 'chuva fraca' },
      { rotulo: 'Ter', min: 15, max: 23, chuva_prob: 30, codigo_wmo: 3, condicao: 'nublado' },
    ],
  };

  renderPalcoClima({ corpo, dados, doc });

  const svgs = findAll(corpo, n => n.tag === 'svg' && n.className === 'palco-clima-svg');
  assert.equal(svgs.length, 1);
  const paths = findAll(svgs[0], n => n.tag === 'path');
  assert.equal(paths.length, 2); // área + curva
  const rects = findAll(svgs[0], n => n.tag === 'rect' && n.attrs.fill !== 'transparent');
  assert.equal(rects.length, 3); // 3 barras de chuva no dia 0

  const dayTabs = findAll(corpo, n => n.className === 'palco-clima-day');
  assert.equal(dayTabs.length, 3);
  assert.equal(dayTabs[0].getAttribute('aria-selected'), 'true');

  // Clique em Amanhã alterna foco e título do gráfico
  dayTabs[1].trigger('click');
  const titleNode = findAll(corpo, n => n.className === 'palco-clima-chart-title')[0];
  assert.match(titleNode.textContent, /Amanhã/);

  const dayTabsAfter = findAll(corpo, n => n.className === 'palco-clima-day');
  assert.equal(dayTabsAfter[1].getAttribute('aria-selected'), 'true');
});

test('palco-visual renderiza painel com KPIs, gráficos barra/progresso/linha, itens e package.json inclui módulo', async () => {
  const doc = createMockDoc();
  for (const tipo of ['barra', 'progresso', 'linha']) {
    const corpo = doc.createElement('div');
    renderPalcoPainel({
      corpo,
      dados: {
        id: `p-${tipo}`,
        tipo: 'painel',
        badge: 'SISTEMA',
        subtitulo: 'Telemetria',
        metricas: [{ rotulo: 'CPU', valor: '34%', detalhe: 'ok', destaque: true }],
        grafico: {
          tipo,
          titulo: `Gráfico ${tipo}`,
          unidade: '%',
          series: [
            { rotulo: 'CPU', valor: 34, destaque: true },
            { rotulo: 'RAM', valor: 62 },
          ],
        },
        itens: [{ titulo: 'Processo A', detalhe: 'Estável', tag: 'OK', tempo: 'agora' }],
      },
      doc,
    });
    assert.ok(findAll(corpo, n => n.className === 'palco-painel-kpi').length === 1);
    assert.ok(findAll(corpo, n => n.className === 'palco-painel-item').length === 1);
    if (tipo === 'progresso') {
      assert.equal(findAll(corpo, n => n.className === 'palco-painel-prog-track').length, 2);
    } else {
      assert.equal(findAll(corpo, n => n.tag === 'svg' && n.className === 'palco-painel-svg').length, 1);
    }
  }

  const [src, css, pkg] = await Promise.all([
    readFile(new URL('../src/palco-visual.js', import.meta.url), 'utf8'),
    readFile(new URL('../style.css', import.meta.url), 'utf8'),
    readFile(new URL('../../package.json', import.meta.url), 'utf8'),
  ]);
  assert.doesNotMatch(src, /\.innerHTML\s*=|\.outerHTML\s*=|\beval\s*\(/);
  assert.doesNotMatch(css, /#2B82FF|\b(?:edith|emerald)\b/i);
  assert.ok(JSON.parse(pkg).build.files.includes('site/src/palco-visual.js'));
});
