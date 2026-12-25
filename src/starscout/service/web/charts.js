"use strict";
/* Рисунки в SVG: профиль игрока, поле с ударами, тепловая карта, карта кандидатов, шкала времени.
   Цвета берутся из style.css, поэтому светлая и тёмная темы работают сами. */

const GROUPS = [
  { cls: "g-attack", title: "Удар и голевые передачи", axes: { goals: "Голы", npxg: "npxG", assists: "Ассисты", xag: "xAG" } },
  { cls: "g-create", title: "Созидание", axes: { key_passes: "Ключевые пасы", sca: "Действия до удара" } },
  { cls: "g-move", title: "Продвижение мяча", axes: { prog_passes: "Пасы вперёд", prog_carries: "Ведения вперёд", take_ons_won: "Обводки", touches: "Касания" } },
  { cls: "g-defend", title: "Оборона", axes: { tackles: "Отборы", int_blocks: "Перехваты и блоки", recoveries: "Возвраты мяча", aerials_won: "Верховые" } },
];

const f1 = (x) => Math.round(x * 10) / 10;
const polar = (r, a) => [f1(r * Math.sin(a)), f1(-r * Math.cos(a))];

/* Круговая диаграмма процентилей: чем длиннее сектор, тем выше игрок среди своей позиции. */
function radarSvg(stats) {
  const axes = GROUPS.flatMap((g) => Object.entries(g.axes).map(([key, label]) => ({ key, label, cls: g.cls })));
  const R = 100, step = 2 * Math.PI / axes.length, gap = 0.015;
  const slices = axes.map((axis, i) => {
    const value = stats[axis.key], r = Math.max(3, value), from = i * step + gap, to = (i + 1) * step - gap;
    const [x1, y1] = polar(r, from), [x2, y2] = polar(r, to);
    const mid = (from + to) / 2, [lx, ly] = polar(R + 12, mid);
    const anchor = Math.abs(lx) < 25 ? "middle" : lx > 0 ? "start" : "end";
    const words = axis.label.split(" "), top = words.length > 1 ? ly - 5 : ly;
    const text = words.length > 1
      ? `<tspan x="${lx}" dy="0">${words[0]}</tspan><tspan x="${lx}" dy="11">${words.slice(1).join(" ")}</tspan>`
      : axis.label;
    return `<path class="slice ${axis.cls}" style="--i:${i}" d="M0 0L${x1} ${y1}A${r} ${r} 0 0 1 ${x2} ${y2}Z"><title>${axis.label}: ${value}</title></path>
      <text x="${lx}" y="${top}" text-anchor="${anchor}" dominant-baseline="middle">${text}</text>`;
  }).join("");
  const rings = [25, 50, 75, 100].map((r) => `<circle class="ring" r="${r}"/>`).join("");
  const label = axes.map((a) => `${a.label} ${stats[a.key]}`).join(", ");
  return `<svg class="radar" viewBox="-190 -138 380 276" role="img" aria-label="Процентили: ${label}">${rings}${slices}</svg>`;
}

/* Половина поля с ударами, ворота сверху. Координаты PitchAPI: x 0…105, y 0…68, атака к x = 105,
   y = 0 это правый фланг (проверено по правым вингерам), поэтому на рисунке он справа. */
function shotSvg(shots) {
  const dots = shots.map(([x, y, xg, goal], i) => {
    const px = f1(68 - y), py = f1(Math.min(105 - x, 54));
    return `<circle class="${goal ? "goal" : "shot"}" style="--i:${i % 40}" cx="${px}" cy="${py}" r="${f1(0.7 + Math.sqrt(xg / 100) * 2.6)}"/>`;
  }).join("");
  return `<svg class="pitch shots" viewBox="-2 -3 72 60" aria-hidden="true">
    <rect class="grass" x="-2" y="-3" width="72" height="60"/>
    <path class="line" d="M0 55V0H68V55M13.84 0V16.5H54.16V0M24.84 0V5.5H43.16V0M26.7 16.5A9.15 9.15 0 0 0 41.3 16.5M30.34 0V-2H37.66V0M24.85 52.5A9.15 9.15 0 0 1 43.15 52.5M0 52.5H68"/>
    ${dots}</svg>`;
}

/* Всё поле, атака вправо. Клетки 16 x 12: чем ярче, тем чаще игрок действовал в этой зоне. */
function heatSvg(cells) {
  const max = Math.max(1, ...cells), w = 105 / 16, h = 68 / 12;
  const rects = cells.map((n, i) => {
    if (!n) return "";
    const share = n / max, col = Math.floor(i / 12), row = 11 - (i % 12);  // y = 0 это правый фланг, он снизу
    return `<rect class="heat" x="${f1(col * w)}" y="${f1(row * h)}" width="${f1(w)}" height="${f1(h)}" style="--heat:${Math.round(share * 100)}%;opacity:${Math.round((0.08 + 0.87 * share) * 100) / 100}"/>`;
  }).join("");
  return `<svg class="pitch heatmap" viewBox="-2 -2 109 72" aria-hidden="true">
    <rect class="grass" x="-2" y="-2" width="109" height="72"/>${rects}
    <path class="line" d="M0 0H105V68H0ZM52.5 0V68M0 13.84H16.5V54.16H0M105 13.84H88.5V54.16H105M0 24.84H5.5V43.16H0M105 24.84H99.5V43.16H105"/>
    <circle class="line" cx="52.5" cy="34" r="9.15"/></svg>`;
}

const mean = (stats, keys) => keys.reduce((sum, k) => sum + stats[k], 0) / keys.length;
const ATTACK = ["goals", "npxg", "assists", "xag", "key_passes", "sca"];
const PROGRESS = ["prog_passes", "prog_carries", "take_ons_won", "touches"];

/* Карта кандидатов: по горизонтали атака, по вертикали продвижение мяча. */
function scatterSvg(players, top, active) {
  const W = 720, H = 440, pad = 36;
  const x = (v) => f1(pad + v / 100 * (W - 2 * pad));
  const y = (v) => f1(H - pad - v / 100 * (H - 2 * pad));
  const dots = players.map((p) => {
    const cls = [p.rank <= top ? "best" : "", active.has(p.tm_id) ? "" : "faded"].join(" ");
    return `<circle class="${cls}" data-id="${p.tm_id}" cx="${x(mean(p.stats, ATTACK))}" cy="${y(mean(p.stats, PROGRESS))}" r="${p.rank <= top ? 7 : 5}" style="--i:${p.rank % 60}"/>`;
  }).join("");
  return `<svg class="scatter" viewBox="0 0 ${W} ${H}" role="img" aria-label="Карта кандидатов: атакующие показатели и продвижение мяча">
    <path class="axis" d="M${pad} ${pad}V${H - pad}H${W - pad}"/><path class="mid" d="M${x(50)} ${pad}V${H - pad}M${pad} ${y(50)}H${W - pad}"/>
    <text x="${W - pad}" y="${H - 10}" text-anchor="end">Забивает и создаёт моменты →</text>
    <text transform="translate(16 ${pad}) rotate(-90)" text-anchor="end">Двигает мяч вперёд →</text>
    ${dots}</svg>`;
}

/* Шкала времени: у каждого списка отрезок от даты прогноза до даты проверки и отметка «сегодня». */
function timelineSvg(seasons, title) {
  const from = Math.min(...seasons.map((s) => Date.parse(s.cutoff))), to = Math.max(...seasons.map((s) => Date.parse(s.check_date)));
  const W = 720, left = 10, x = (t) => f1(left + (t - from) / (to - from) * (W - 2 * left));
  const now = Date.now();
  const rows = seasons.map((s, i) => {
    const y = 34 + i * 52, a = x(Date.parse(s.cutoff)), b = x(Date.parse(s.check_date)), done = x(Math.min(Math.max(now, Date.parse(s.cutoff)), Date.parse(s.check_date)));
    return `<text x="${a}" y="${y - 10}">${title(s)}</text>
      <path class="span" d="M${a} ${y}H${b}"/><path class="done" d="M${a} ${y}H${done}"/>
      <circle class="done-dot" cx="${a}" cy="${y}" r="6"/><circle class="check" cx="${b}" cy="${y}" r="6"/>
      <text class="soft" x="${b}" y="${y - 10}" text-anchor="end">проверка: июль ${s.check_date.slice(0, 4)}</text>`;
  }).join("");
  const height = 34 + seasons.length * 52;
  const today = now > from && now < to ? `<path class="today" d="M${x(now)} 4V${height - 34}"/><text x="${x(now)}" y="${height - 14}" text-anchor="middle">сегодня</text>` : "";
  return `<svg class="timeline" viewBox="0 0 ${W} ${height}" role="img" aria-label="Даты прогнозов и проверок">${rows}${today}</svg>`;
}
