/* Renderizadores visuais proativos do Modo Palco:
   - clima: gráfico horário interativo (curva de temperatura + barras de chuva) + previsão de 5 dias
   - painel: KPIs, gráficos SVG (linha, barra, progresso) e listas estruturadas
   Estética Obsidian, zero innerHTML/eval e zero emojis nativos. */

const SVG_NS = 'http://www.w3.org/2000/svg';

function el(doc, tag, className, text) {
  const node = doc.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function svgEl(doc, tag, attrs = {}) {
  const node = typeof doc.createElementNS === 'function'
    ? doc.createElementNS(SVG_NS, tag)
    : doc.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null) continue;
    node.setAttribute(k, String(v));
  }
  return node;
}

function wmoKind(code) {
  const n = Number(code) || 0;
  if (n >= 95) return 'storm';
  if ((n >= 51 && n <= 67) || (n >= 80 && n <= 82)) return 'rain';
  if (n === 45 || n === 48) return 'fog';
  if (n === 3) return 'cloud';
  if (n === 1 || n === 2) return 'partly';
  return 'sun';
}

function createWeatherIcon(doc, code, size = 22) {
  const kind = wmoKind(code);
  const svg = svgEl(doc, 'svg', {
    viewBox: '0 0 24 24',
    width: size,
    height: size,
    fill: 'none',
    stroke: 'currentColor',
    'stroke-width': '1.5',
    'stroke-linecap': 'round',
    'stroke-linejoin': 'round',
    'aria-hidden': 'true',
  });
  const add = (tag, attrs) => svg.append(svgEl(doc, tag, attrs));

  if (kind === 'sun') {
    add('circle', { cx: 12, cy: 12, r: 4.2 });
    for (const [x1, y1, x2, y2] of [
      [12, 2.5, 12, 5], [12, 19, 12, 21.5],
      [2.5, 12, 5, 12], [19, 12, 21.5, 12],
      [5.3, 5.3, 7.1, 7.1], [16.9, 16.9, 18.7, 18.7],
      [18.7, 5.3, 16.9, 7.1], [7.1, 16.9, 5.3, 18.7],
    ]) {
      add('line', { x1, y1, x2, y2 });
    }
  } else if (kind === 'partly') {
    add('circle', { cx: 9.5, cy: 8.5, r: 3.1 });
    add('path', { d: 'M9.5 3.2V4.5M4.5 8.5H3.2M6 5l.9.9M13 5l-.9.9' });
    add('path', { d: 'M8.5 18.5h8.2a3.3 3.3 0 0 0 .4-6.58A4.6 4.6 0 0 0 8.2 11a3.6 3.6 0 0 0 .3 7.5Z' });
  } else if (kind === 'fog') {
    add('path', { d: 'M6 12.5h12a3 3 0 0 0 .2-5.98A4.4 4.4 0 0 0 9.6 6a3.4 3.4 0 0 0-3.6 6.5Z' });
    add('line', { x1: 5, y1: 16, x2: 19, y2: 16 });
    add('line', { x1: 7.5, y1: 19.2, x2: 16.5, y2: 19.2 });
  } else if (kind === 'rain') {
    add('path', { d: 'M7 14.5h9.8a3.2 3.2 0 0 0 .3-6.38A4.6 4.6 0 0 0 8.2 7.4a3.6 3.6 0 0 0-1.2 7.1Z' });
    add('line', { x1: 9, y1: 17.2, x2: 8, y2: 20.4 });
    add('line', { x1: 12.6, y1: 17.2, x2: 11.6, y2: 20.4 });
    add('line', { x1: 16, y1: 17.2, x2: 15, y2: 20.4 });
  } else if (kind === 'storm') {
    add('path', { d: 'M7 14h9.8a3.2 3.2 0 0 0 .3-6.38A4.6 4.6 0 0 0 8.2 6.9a3.6 3.6 0 0 0-1.2 7.1Z' });
    add('polyline', { points: '13 14.2 10.2 18.2 13 18.2 11.2 21.6' });
  } else {
    add('path', { d: 'M7 17.5h10a3.5 3.5 0 0 0 .4-6.98A5 5 0 0 0 7.7 9.5a4 4 0 0 0-.7 8Z' });
  }
  return svg;
}

function smoothCurvePath(pts) {
  if (!pts.length) return '';
  if (pts.length === 1) return `M ${pts[0].x.toFixed(1)} ${pts[0].y.toFixed(1)}`;
  let d = `M ${pts[0].x.toFixed(1)} ${pts[0].y.toFixed(1)}`;
  for (let i = 0; i < pts.length - 1; i += 1) {
    const p0 = pts[Math.max(0, i - 1)];
    const p1 = pts[i];
    const p2 = pts[i + 1];
    const p3 = pts[Math.min(pts.length - 1, i + 2)];
    const cp1x = p1.x + (p2.x - p0.x) / 6;
    const cp1y = p1.y + (p2.y - p0.y) / 6;
    const cp2x = p2.x - (p3.x - p1.x) / 6;
    const cp2y = p2.y - (p3.y - p1.y) / 6;
    d += ` C ${cp1x.toFixed(1)} ${cp1y.toFixed(1)}, ${cp2x.toFixed(1)} ${cp2y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`;
  }
  return d;
}

function createTempGradient(doc, id) {
  const defs = svgEl(doc, 'defs');
  const grad = svgEl(doc, 'linearGradient', { id, x1: '0', y1: '0', x2: '0', y2: '1' });
  grad.append(
    svgEl(doc, 'stop', { offset: '0%', 'stop-color': 'var(--core)', 'stop-opacity': '0.32' }),
    svgEl(doc, 'stop', { offset: '82%', 'stop-color': 'var(--core)', 'stop-opacity': '0.04' }),
    svgEl(doc, 'stop', { offset: '100%', 'stop-color': 'var(--core)', 'stop-opacity': '0' }),
  );
  defs.append(grad);
  return defs;
}

export function renderPalcoClima({ corpo, dados, doc = document }) {
  if (!corpo || !dados || typeof dados !== 'object') return null;

  const dias = Array.isArray(dados.dias) ? dados.dias.slice(0, 5) : [];
  const horas = Array.isArray(dados.horas) ? dados.horas : [];
  const atual = dados.atual && typeof dados.atual === 'object' ? dados.atual : null;
  let diaAtivo = Math.max(0, Math.min(Math.max(0, dias.length - 1), Number(dados.dia_foco) || 0));

  const root = el(doc, 'div', 'palco-clima');
  const hero = el(doc, 'section', 'palco-clima-hero');
  const chartCard = el(doc, 'section', 'palco-clima-chart');
  const daysStrip = el(doc, 'div', 'palco-clima-days');
  daysStrip.setAttribute('role', 'tablist');
  daysStrip.setAttribute('aria-label', 'Previsão diária');

  root.append(hero, chartCard, daysStrip);
  corpo.append(root);

  const gradId = `climaGrad-${String(dados.id || '0').slice(0, 8)}`;

  function renderHero() {
    hero.replaceChildren();
    const dia = dias[diaAtivo] || null;
    const isHoje = diaAtivo === 0 && Boolean(atual);

    const left = el(doc, 'div', 'palco-clima-hero-main');
    const iconBox = el(doc, 'div', 'palco-clima-icon');
    const wmo = isHoje ? atual.codigo_wmo : (dia ? dia.codigo_wmo : 0);
    iconBox.append(createWeatherIcon(doc, wmo, 36));

    const tempWrap = el(doc, 'div', 'palco-clima-temp-wrap');
    const mainVal = isHoje
      ? `${Math.round(Number(atual.temp))}°`
      : (dia ? `${Math.round(Number(dia.max))}°` : '--°');
    const mainTemp = el(doc, 'strong', 'palco-clima-temp', mainVal);
    const condTxt = isHoje ? atual.condicao : (dia?.condicao || 'previsão diária');
    const titleSub = el(
      doc,
      'div',
      'palco-clima-loc',
      `${dados.cidade || 'Clima'}${dados.regiao ? ` · ${dados.regiao}` : ''}`,
    );
    const descEl = el(
      doc,
      'span',
      'palco-clima-cond',
      dia ? `${dia.rotulo} · ${condTxt}` : condTxt,
    );
    tempWrap.append(titleSub, descEl);
    left.append(iconBox, mainTemp, tempWrap);

    const metrics = el(doc, 'div', 'palco-clima-metrics');
    const chips = isHoje
      ? [
          ['Sensação', `${Math.round(Number(atual.sensacao))}°C`],
          ['Umidade', `${Math.round(Number(atual.umidade))}%`],
          ['Vento', `${Math.round(Number(atual.vento))} km/h`],
        ]
      : [
          ['Máxima', dia ? `${Math.round(Number(dia.max))}°C` : '--'],
          ['Mínima', dia ? `${Math.round(Number(dia.min))}°C` : '--'],
          ['Chuva', dia ? `${Math.round(Number(dia.chuva_prob))}%` : '--'],
        ];
    for (const [k, v] of chips) {
      const chip = el(doc, 'div', 'palco-clima-chip');
      chip.append(el(doc, 'span', '', k), el(doc, 'b', '', v));
      metrics.append(chip);
    }

    hero.append(left, metrics);
  }

  function renderChart() {
    chartCard.replaceChildren();
    const diaInfo = dias[diaAtivo] || { rotulo: diaAtivo === 1 ? 'Amanhã' : 'Hoje' };
    const dayHours = horas.filter(h => Number(h.dia_idx) === diaAtivo);

    const top = el(doc, 'div', 'palco-clima-chart-head');
    const title = el(doc, 'span', 'palco-clima-chart-title', `Curva horária · ${diaInfo.rotulo}`);
    const readout = el(doc, 'span', 'palco-clima-readout', '');

    const dayPills = el(doc, 'div', 'palco-clima-switch');
    for (const idx of [0, 1]) {
      const hasDia = idx < dias.length && horas.some(h => Number(h.dia_idx) === idx);
      if (!hasDia) continue;
      const btn = el(doc, 'button', 'palco-clima-switch-btn', dias[idx].rotulo);
      btn.type = 'button';
      btn.setAttribute('aria-pressed', String(diaAtivo === idx));
      btn.addEventListener('click', () => {
        if (diaAtivo === idx) return;
        diaAtivo = idx;
        renderAll();
      });
      dayPills.append(btn);
    }

    top.append(title, readout, dayPills);
    chartCard.append(top);

    if (!dayHours.length) {
      readout.textContent = diaInfo ? `${Math.round(diaInfo.min)}°C a ${Math.round(diaInfo.max)}°C` : '';
      const empty = el(
        doc,
        'p',
        'palco-clima-empty',
        'Curva horária detalhada disponível para Hoje e Amanhã; selecione outro dia na barra abaixo.',
      );
      chartCard.append(empty);
      return;
    }

    const W = 640;
    const H = 142;
    const padL = 28;
    const padR = 24;
    const padT = 22;
    const padB = 26;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const temps = dayHours.map(h => Number(h.temp));
    let tMin = Math.min(...temps);
    let tMax = Math.max(...temps);
    if (tMax - tMin < 2) {
      tMin -= 1;
      tMax += 1;
    }
    const span = Math.max(0.5, tMax - tMin);

    const pts = dayHours.map((h, i) => {
      const ratioX = dayHours.length === 1 ? 0.5 : i / (dayHours.length - 1);
      const x = padL + ratioX * plotW;
      const normY = (Number(h.temp) - tMin) / span;
      const y = padT + plotH * (1 - normY) * 0.86;
      const chuva = Math.max(0, Math.min(100, Number(h.chuva_prob) || 0));
      return { x, y, hora: h.hora, temp: Number(h.temp), chuva };
    });

    const svg = svgEl(doc, 'svg', {
      viewBox: `0 0 ${W} ${H}`,
      class: 'palco-clima-svg',
      role: 'img',
      'aria-label': `Temperatura horária e chuva para ${diaInfo.rotulo}`,
    });
    svg.append(createTempGradient(doc, gradId));

    // Linhas horizontais de grade sutis
    const baseY = H - padB;
    for (const frac of [0.25, 0.5, 0.75, 1.0]) {
      const gy = padT + plotH * frac;
      svg.append(svgEl(doc, 'line', {
        x1: padL, y1: gy.toFixed(1), x2: W - padR, y2: gy.toFixed(1),
        stroke: 'rgba(191, 199, 206, 0.08)', 'stroke-width': '1',
        'stroke-dasharray': frac < 1 ? '3 5' : undefined,
      }));
    }

    // Barras de probabilidade de chuva no terço inferior
    const barW = Math.max(5, Math.min(16, (plotW / Math.max(1, pts.length)) * 0.48));
    for (const pt of pts) {
      if (pt.chuva <= 0) continue;
      const bh = Math.max(2, (pt.chuva / 100) * (plotH * 0.34));
      svg.append(svgEl(doc, 'rect', {
        x: (pt.x - barW / 2).toFixed(1),
        y: (baseY - bh).toFixed(1),
        width: barW.toFixed(1),
        height: bh.toFixed(1),
        rx: '2',
        fill: 'rgba(110, 196, 247, 0.30)',
      }));
    }

    // Área preenchida + curva suave
    const lineD = smoothCurvePath(pts);
    const areaD = `${lineD} L ${pts[pts.length - 1].x.toFixed(1)} ${baseY.toFixed(1)} L ${pts[0].x.toFixed(1)} ${baseY.toFixed(1)} Z`;
    svg.append(svgEl(doc, 'path', { d: areaD, fill: `url(#${gradId})` }));
    svg.append(svgEl(doc, 'path', {
      d: lineD,
      fill: 'none',
      stroke: 'var(--core)',
      'stroke-width': '2.2',
      'stroke-linecap': 'round',
      'stroke-linejoin': 'round',
    }));

    // Marcador interativo do ponto ativo (pico por padrão)
    let activeIdx = pts.reduce((best, p, i) => (p.temp > pts[best].temp ? i : best), 0);
    const guideLine = svgEl(doc, 'line', {
      x1: pts[activeIdx].x.toFixed(1), y1: padT - 4,
      x2: pts[activeIdx].x.toFixed(1), y2: baseY,
      stroke: 'rgba(255, 255, 255, 0.24)', 'stroke-width': '1',
      'stroke-dasharray': '2 3',
    });
    const activeHalo = svgEl(doc, 'circle', {
      cx: pts[activeIdx].x.toFixed(1), cy: pts[activeIdx].y.toFixed(1), r: '7',
      fill: 'var(--core)', opacity: '0.24',
    });
    const activeDot = svgEl(doc, 'circle', {
      cx: pts[activeIdx].x.toFixed(1), cy: pts[activeIdx].y.toFixed(1), r: '3.6',
      fill: '#ffffff', stroke: 'var(--core)', 'stroke-width': '2',
    });
    svg.append(guideLine, activeHalo, activeDot);

    const setFocusPoint = idx => {
      activeIdx = idx;
      const pt = pts[idx];
      guideLine.setAttribute('x1', pt.x.toFixed(1));
      guideLine.setAttribute('x2', pt.x.toFixed(1));
      activeHalo.setAttribute('cx', pt.x.toFixed(1));
      activeHalo.setAttribute('cy', pt.y.toFixed(1));
      activeDot.setAttribute('cx', pt.x.toFixed(1));
      activeDot.setAttribute('cy', pt.y.toFixed(1));
      readout.textContent = `${pt.hora} · ${pt.temp.toFixed(1)}°C · ${pt.chuva}% chuva`;
    };
    setFocusPoint(activeIdx);

    const stride = pts.length > 16 ? 3 : pts.length > 10 ? 2 : 1;
    const slotW = plotW / Math.max(1, pts.length);
    for (let i = 0; i < pts.length; i += 1) {
      const pt = pts[i];
      if (i % stride === 0 || i === pts.length - 1) {
        svg.append(svgEl(doc, 'circle', {
          cx: pt.x.toFixed(1), cy: pt.y.toFixed(1), r: '2.2',
          fill: 'var(--core)', opacity: '0.85',
        }));
        const tVal = svgEl(doc, 'text', {
          x: pt.x.toFixed(1), y: (pt.y - 8).toFixed(1),
          'text-anchor': 'middle', class: 'palco-clima-svg-temp',
        });
        tVal.textContent = `${Math.round(pt.temp)}°`;
        const tHour = svgEl(doc, 'text', {
          x: pt.x.toFixed(1), y: (H - 7).toFixed(1),
          'text-anchor': 'middle', class: 'palco-clima-svg-hour',
        });
        tHour.textContent = pt.hora;
        svg.append(tVal, tHour);
      }
      const hit = svgEl(doc, 'rect', {
        x: (pt.x - slotW / 2).toFixed(1),
        y: '0',
        width: Math.max(10, slotW).toFixed(1),
        height: String(H),
        fill: 'transparent',
        class: 'palco-clima-svg-hit',
      });
      hit.addEventListener('pointerenter', () => setFocusPoint(i));
      hit.addEventListener('click', () => setFocusPoint(i));
      svg.append(hit);
    }

    chartCard.append(svg);
  }

  function renderDays() {
    daysStrip.replaceChildren();
    if (!dias.length) return;
    const gMin = Math.min(...dias.map(d => Number(d.min)));
    const gMax = Math.max(...dias.map(d => Number(d.max)));
    const gSpan = Math.max(1, gMax - gMin);

    dias.forEach((d, idx) => {
      const btn = el(doc, 'button', 'palco-clima-day');
      btn.type = 'button';
      btn.setAttribute('role', 'tab');
      btn.setAttribute('aria-selected', String(idx === diaAtivo));

      const topRow = el(doc, 'div', 'palco-clima-day-top');
      topRow.append(el(doc, 'span', 'palco-clima-day-lbl', d.rotulo));
      const ico = el(doc, 'span', 'palco-clima-day-ico');
      ico.append(createWeatherIcon(doc, d.codigo_wmo, 16));
      topRow.append(ico);

      const rangeTrack = el(doc, 'div', 'palco-clima-range');
      const leftPct = ((Number(d.min) - gMin) / gSpan) * 100;
      const widthPct = Math.max(14, ((Number(d.max) - Number(d.min)) / gSpan) * 100);
      const fill = el(doc, 'i');
      fill.style.left = `${leftPct.toFixed(1)}%`;
      fill.style.width = `${Math.min(100 - leftPct, widthPct).toFixed(1)}%`;
      rangeTrack.append(fill);

      const tempsRow = el(doc, 'div', 'palco-clima-day-temps');
      tempsRow.append(
        el(doc, 'span', 'min', `${Math.round(Number(d.min))}°`),
        el(doc, 'b', 'max', `${Math.round(Number(d.max))}°`),
      );
      const rainEl = el(doc, 'span', 'palco-clima-day-rain', `${Math.round(Number(d.chuva_prob))}% chuva`);

      btn.append(topRow, rangeTrack, tempsRow, rainEl);
      btn.addEventListener('click', () => {
        diaAtivo = idx;
        renderAll();
      });
      daysStrip.append(btn);
    });
  }

  function renderAll() {
    renderHero();
    renderChart();
    renderDays();
  }

  renderAll();
  return root;
}

function renderPainelChart(doc, grafico, idSeed) {
  const wrap = el(doc, 'section', 'palco-painel-chart');
  const series = Array.isArray(grafico.series) ? grafico.series : [];
  if (!series.length) return wrap;

  const unidade = grafico.unidade ? ` ${grafico.unidade}` : '';
  const head = el(doc, 'div', 'palco-painel-chart-head');
  head.append(el(doc, 'span', 'palco-painel-chart-title', grafico.titulo || 'Série de dados'));
  const readout = el(doc, 'span', 'palco-painel-readout', '');
  head.append(readout);
  wrap.append(head);

  if (grafico.tipo === 'progresso') {
    const list = el(doc, 'div', 'palco-painel-progress-list');
    const maxVal = Math.max(100, ...series.map(s => Number(s.valor) || 0));
    for (const s of series) {
      const val = Number(s.valor) || 0;
      const pct = Math.max(0, Math.min(100, (val / maxVal) * 100));
      const row = el(doc, 'div', 'palco-painel-prog-row');
      if (s.destaque) row.classList.add('destaque');
      const top = el(doc, 'div', 'palco-painel-prog-top');
      top.append(
        el(doc, 'span', '', s.rotulo),
        el(doc, 'b', '', `${val % 1 === 0 ? val : val.toFixed(1)}${unidade.trim()}`),
      );
      const bar = el(doc, 'div', 'palco-painel-prog-track');
      const fill = el(doc, 'i');
      fill.style.width = `${pct.toFixed(1)}%`;
      bar.append(fill);
      row.append(top, bar);
      list.append(row);
    }
    wrap.append(list);
    return wrap;
  }

  const W = 600;
  const H = 144;
  const padL = 28;
  const padR = 20;
  const padT = 22;
  const padB = 26;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const vals = series.map(s => Number(s.valor) || 0);
  const vMax = Math.max(1, ...vals);
  const vMin = grafico.tipo === 'linha' ? Math.min(0, ...vals) : 0;
  const span = Math.max(1, vMax - vMin);
  const baseY = H - padB;

  const svg = svgEl(doc, 'svg', {
    viewBox: `0 0 ${W} ${H}`,
    class: 'palco-painel-svg',
    role: 'img',
    'aria-label': grafico.titulo || 'Gráfico de dados',
  });
  for (const frac of [0.25, 0.5, 0.75, 1]) {
    const gy = padT + plotH * frac;
    svg.append(svgEl(doc, 'line', {
      x1: padL, y1: gy.toFixed(1), x2: W - padR, y2: gy.toFixed(1),
      stroke: 'rgba(191, 199, 206, 0.08)', 'stroke-width': '1',
    }));
  }

  if (grafico.tipo === 'linha') {
    const gradId = `painelGrad-${String(idSeed || '0').slice(0, 8)}`;
    svg.append(createTempGradient(doc, gradId));
    const pts = series.map((s, i) => ({
      x: padL + (series.length === 1 ? 0.5 : i / (series.length - 1)) * plotW,
      y: baseY - ((Number(s.valor) - vMin) / span) * plotH * 0.88,
      rotulo: s.rotulo,
      valor: Number(s.valor),
    }));
    const lineD = smoothCurvePath(pts);
    const areaD = `${lineD} L ${pts[pts.length - 1].x.toFixed(1)} ${baseY.toFixed(1)} L ${pts[0].x.toFixed(1)} ${baseY.toFixed(1)} Z`;
    svg.append(svgEl(doc, 'path', { d: areaD, fill: `url(#${gradId})` }));
    svg.append(svgEl(doc, 'path', {
      d: lineD, fill: 'none', stroke: 'var(--core)', 'stroke-width': '2.2', 'stroke-linecap': 'round',
    }));
    for (let i = 0; i < pts.length; i += 1) {
      const pt = pts[i];
      const dot = svgEl(doc, 'circle', {
        cx: pt.x.toFixed(1), cy: pt.y.toFixed(1), r: '3.2',
        fill: '#ffffff', stroke: 'var(--core)', 'stroke-width': '1.8',
      });
      const vTxt = svgEl(doc, 'text', { x: pt.x.toFixed(1), y: (pt.y - 7).toFixed(1), 'text-anchor': 'middle', class: 'palco-clima-svg-temp' });
      vTxt.textContent = `${pt.valor}${unidade.trim()}`;
      const lbl = svgEl(doc, 'text', { x: pt.x.toFixed(1), y: (H - 7).toFixed(1), 'text-anchor': 'middle', class: 'palco-clima-svg-hour' });
      lbl.textContent = pt.rotulo.slice(0, 10);
      dot.addEventListener('pointerenter', () => { readout.textContent = `${pt.rotulo}: ${pt.valor}${unidade}`; });
      svg.append(dot, vTxt, lbl);
    }
    readout.textContent = `${pts[pts.length - 1].rotulo}: ${pts[pts.length - 1].valor}${unidade}`;
  } else {
    const slotW = plotW / Math.max(1, series.length);
    const barW = Math.max(12, Math.min(46, slotW * 0.56));
    series.forEach((s, i) => {
      const val = Number(s.valor) || 0;
      const bh = Math.max(3, ((val - vMin) / span) * plotH * 0.88);
      const x = padL + slotW * i + (slotW - barW) / 2;
      const y = baseY - bh;
      const rect = svgEl(doc, 'rect', {
        x: x.toFixed(1), y: y.toFixed(1), width: barW.toFixed(1), height: bh.toFixed(1),
        rx: '4', fill: s.destaque ? 'var(--core)' : 'rgba(191, 199, 206, 0.36)',
        stroke: s.destaque ? 'var(--core)' : 'rgba(191, 199, 206, 0.55)', 'stroke-width': '1',
      });
      const vTxt = svgEl(doc, 'text', { x: (x + barW / 2).toFixed(1), y: (y - 6).toFixed(1), 'text-anchor': 'middle', class: 'palco-clima-svg-temp' });
      vTxt.textContent = `${val}${unidade.trim()}`;
      const lbl = svgEl(doc, 'text', { x: (x + barW / 2).toFixed(1), y: (H - 7).toFixed(1), 'text-anchor': 'middle', class: 'palco-clima-svg-hour' });
      lbl.textContent = s.rotulo.slice(0, 11);
      rect.addEventListener('pointerenter', () => { readout.textContent = `${s.rotulo}: ${val}${unidade}`; });
      svg.append(rect, vTxt, lbl);
    });
  }

  wrap.append(svg);
  return wrap;
}

export function renderPalcoPainel({ corpo, dados, doc = document }) {
  if (!corpo || !dados || typeof dados !== 'object') return null;

  const root = el(doc, 'div', 'palco-painel');
  if (dados.badge || dados.subtitulo) {
    const meta = el(doc, 'div', 'palco-painel-head');
    if (dados.badge) meta.append(el(doc, 'span', 'palco-painel-badge', dados.badge));
    if (dados.subtitulo) meta.append(el(doc, 'span', 'palco-painel-sub', dados.subtitulo));
    root.append(meta);
  }

  const metricas = Array.isArray(dados.metricas) ? dados.metricas : [];
  if (metricas.length) {
    const kpis = el(doc, 'div', 'palco-painel-kpis');
    for (const m of metricas) {
      const card = el(doc, 'div', 'palco-painel-kpi');
      if (m.destaque) card.classList.add('destaque');
      card.append(
        el(doc, 'span', 'palco-painel-kpi-lbl', m.rotulo),
        el(doc, 'b', 'palco-painel-kpi-val', m.valor),
      );
      if (m.detalhe) card.append(el(doc, 'small', 'palco-painel-kpi-det', m.detalhe));
      kpis.append(card);
    }
    root.append(kpis);
  }

  if (dados.grafico && typeof dados.grafico === 'object') {
    root.append(renderPainelChart(doc, dados.grafico, dados.id));
  }

  const itens = Array.isArray(dados.itens) ? dados.itens : [];
  if (itens.length) {
    const list = el(doc, 'div', 'palco-painel-list');
    for (const it of itens) {
      const row = el(doc, 'div', 'palco-painel-item');
      const left = el(doc, 'div', 'palco-painel-item-main');
      if (it.tag) left.append(el(doc, 'span', 'palco-painel-item-tag', it.tag));
      left.append(el(doc, 'b', 'palco-painel-item-title', it.titulo));
      if (it.detalhe) left.append(el(doc, 'p', 'palco-painel-item-det', it.detalhe));
      row.append(left);
      if (it.tempo) row.append(el(doc, 'span', 'palco-painel-item-time', it.tempo));
      list.append(row);
    }
    root.append(list);
  }

  corpo.append(root);
  return root;
}
