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
/* Оси карты кандидатов: у каждой позиции свои. Значение на оси это среднее перцентилей из списка. */
const DEFENCE = { title: "Оборона", text: "отборы, перехваты и блоки, возвраты мяча, верховые", keys: ["tackles", "int_blocks", "recoveries", "aerials_won"] };
const PROGRESS = { title: "Продвижение мяча", text: "пасы вперёд, ведения вперёд, обводки, касания", keys: ["prog_passes", "prog_carries", "take_ons_won", "touches"] };
const CREATE = { title: "Создание моментов", text: "ассисты, xAG, ключевые пасы, действия до удара", keys: ["assists", "xag", "key_passes", "sca"] };
const SCORING = { title: "Голевая угроза", text: "голы и npxG", keys: ["goals", "npxg"] };
const MAP_AXES = {
  DF: { name: "Защитники", of: "защитников", x: DEFENCE, y: PROGRESS },
  MF: { name: "Полузащитники", of: "полузащитников", x: PROGRESS, y: CREATE },
  FW: { name: "Нападающие", of: "нападающих", x: SCORING, y: CREATE },
};
/* Роли внутри позиции. У опорных полузащитников свои оси: их работа это оборона и начало атаки. */
const ROLES = {
  DF: { c: { name: "Центральные", one: "центральный защитник", peers: "центральных защитников" },
        w: { name: "Фланговые", one: "фланговый защитник", peers: "фланговых защитников" } },
  MF: { d: { name: "Опорные", one: "опорный полузащитник", peers: "опорных полузащитников", x: DEFENCE, y: PROGRESS },
        c: { name: "Центральные", one: "центральный полузащитник", peers: "центральных полузащитников" },
        a: { name: "Атакующие и фланги", title: "Атакующие и фланговые полузащитники", one: "атакующий полузащитник", peers: "атакующих и фланговых полузащитников" } },
  FW: { c: { name: "Центральные", one: "центральный нападающий", peers: "центральных нападающих" },
        w: { name: "Фланговые", one: "фланговый нападающий", peers: "фланговых нападающих" } },
};
const roleOf = (p) => (p.role ? ROLES[p.pos][p.role] : null);

/* Атрибуты точки: первое место в списке красное, верхние 10% жёлтые. */
const dotAttrs = (p, top, active) =>
  `class="${[p.rank === 1 ? "first" : p.rank <= top ? "best" : "", active.has(p.tm_id) ? "" : "faded"].join(" ")}" data-id="${p.tm_id}" style="--i:${p.rank % 60}"`;
const dotRadius = (p, top) => (p.rank === 1 ? 9 : p.rank <= top ? 7 : 5);

/* Итог экзамена виден и по цвету, и по форме: треугольник вверх, круг, треугольник вниз, пустой круг. */
const OUTCOMES = { double: "подорожал вдвое или больше", up: "подорожал меньше чем вдвое или не изменился в цене", down: "подешевел", none: "нет цены через два года" };

function outcomeMark(kind, cx, cy, r, attrs) {
  const x = Number(cx), y = Number(cy);
  if (kind === "up" || kind === "none") return `<circle ${attrs} cx="${cx}" cy="${cy}" r="${f1(r * 0.9)}"/>`;
  const tip = kind === "double" ? -1 : 1, h = r * 1.25;
  return `<path ${attrs} d="M${x} ${f1(y + tip * h)}L${f1(x + h)} ${f1(y - tip * h * 0.75)}H${f1(x - h)}Z"/>`;
}

/* Одна точка на любом из графиков. У экзамена есть итог, у прогноза его ещё нет. */
function dot(p, top, active, cx, cy, size) {
  if (!p.outcome) return `<circle ${dotAttrs(p, top, active)} cx="${cx}" cy="${cy}" r="${size(p)}"/>`;
  const cls = `mark out-${p.outcome}${p.picked ? " picked" : ""}${active.has(p.tm_id) ? "" : " faded"}`;
  return outcomeMark(p.outcome, cx, cy, size(p), `class="${cls}" data-id="${p.tm_id}"`);
}
const order = (p) => (p.picked ? -1 : p.rank ?? 1e9);

/* Карта позиции: players уже только этой позиции и роли. Жёлтые и красная рисуются поверх остальных. */
function scatterSvg(players, top, active, axes) {
  const W = 480, H = 440, pad = 36;
  const x = (v) => f1(pad + v / 100 * (W - 2 * pad));
  const y = (v) => f1(H - pad - v / 100 * (H - 2 * pad));
  const at = (p) => [x(mean(p.stats, axes.x.keys)), y(mean(p.stats, axes.y.keys))];
  const size = (p) => (p.outcome ? (p.picked ? 8 : 5.5) : dotRadius(p, top));
  const dots = [...players].sort((a, b) => order(b) - order(a)).map((p) => dot(p, top, active, ...at(p), size)).join("");
  const first = players.find((p) => !p.outcome && p.rank === 1 && active.has(p.tm_id));
  let name = "";
  if (first) {
    const [cx, cy] = at(first), right = cx < W - 170;
    name = `<text class="name" x="${right ? cx + 13 : cx - 13}" y="${cy + 5}" text-anchor="${right ? "start" : "end"}">${esc(first.name)}</text>`;
  }
  return `<svg class="scatter" viewBox="0 0 ${W} ${H + 8}" role="img" aria-label="${axes.name}: ${axes.x.title} и ${axes.y.title}">
    <path class="axis" d="M${pad} ${pad}V${H - pad}H${W - pad}"/><path class="mid" d="M${x(50)} ${pad}V${H - pad}M${pad} ${y(50)}H${W - pad}"/>
    <text x="${W - pad}" y="${H - 10}" text-anchor="end">${axes.x.title} →</text>
    <text transform="translate(20 ${pad}) rotate(-90)" text-anchor="end">${axes.y.title} →</text>
    <text class="soft" x="${x(50)}" y="${pad - 8}" text-anchor="middle">50</text><text class="soft" x="${W - pad + 6}" y="${y(50) + 5}">50</text>
    ${dots}${name}</svg>`;
}

/* Возраст и цена. Точной цены на сайте нет, поэтому точки лежат клетками: возраст на диапазон. */
const PRICE_BANDS = ["€0,5–1 млн", "€1–2 млн", "€2–5 млн", "€5–10 млн"];

function ageSvg(players, top, active, ages) {
  const W = 480, H = 440, left = 96, bottom = 36, up = 36, cellW = (W - left - 6) / ages.length, cellH = (H - bottom - up) / PRICE_BANDS.length;
  const cells = new Map();
  for (const p of [...players].sort((a, b) => (a.rank ?? 1e9) - (b.rank ?? 1e9))) {
    const key = `${p.age}|${p.price_band}`;
    cells.set(key, [...(cells.get(key) || []), p]);
  }
  // размер точки такой, чтобы поместилась самая полная клетка
  const most = Math.max(1, ...[...cells.values()].map((c) => c.length));
  let step = 14;
  while (Math.floor((cellW - 6) / step) * Math.floor((cellH - 6) / step) < most) step -= 0.5;
  const cols = Math.floor((cellW - 6) / step);
  const dots = [...cells].map(([key, list]) => {
    const [age, band] = key.split("|"), col = ages.indexOf(Number(age)), row = PRICE_BANDS.indexOf(band);
    if (col < 0 || row < 0) return "";
    const wide = Math.min(cols, list.length), x0 = left + col * cellW + (cellW - wide * step) / 2, y0 = H - bottom - (row + 0.5) * cellH + Math.ceil(list.length / cols) * step / 2;  // клетка по центру
    const size = (p) => f1(step * (!p.outcome && p.rank === 1 ? 0.55 : 0.43));
    return list.map((p, i) =>
      dot(p, top, active, f1(x0 + (i % cols + 0.5) * step), f1(y0 - (Math.floor(i / cols) + 0.5) * step), size)).join("");
  }).join("");
  const rows = PRICE_BANDS.map((band, i) => `<path class="mid" d="M${left} ${f1(H - bottom - (i + 1) * cellH)}H${W - 6}"/>
    <text x="${left - 8}" y="${f1(H - bottom - (i + 0.5) * cellH + 5)}" text-anchor="end">${band.replace(" млн", "")}</text>`).join("");
  const labels = ages.map((age, i) => `<text x="${f1(left + (i + 0.5) * cellW)}" y="${H - bottom + 18}" text-anchor="middle">${age}</text>`).join("");
  return `<svg class="scatter ages" viewBox="0 0 ${W} ${H + 8}" role="img" aria-label="Возраст и цена кандидатов">
    <path class="axis" d="M${left} ${up}V${H - bottom}H${W - 6}"/>${rows}${labels}
    <text x="${W - 6}" y="${H + 3}" text-anchor="end">Возраст, лет →</text><text transform="translate(20 ${up}) rotate(-90)" text-anchor="end">Цена, млн € →</text>
    ${dots}</svg>`;
}

/* Шкала времени: у каждого списка отрезок от даты прогноза до даты проверки и отметка «сегодня». */
function timelineSvg(seasons, title) {
  const from = Math.min(...seasons.map((s) => Date.parse(s.cutoff))), to = Math.max(...seasons.map((s) => Date.parse(s.check_date)));
  const W = 720, left = 10, x = (t) => f1(left + (t - from) / (to - from) * (W - 2 * left));
  const now = Date.now();
  const rows = seasons.map((s, i) => {
    const y = 34 + i * 52, a = x(Date.parse(s.cutoff)), b = x(Date.parse(s.check_date)), done = x(Math.min(Math.max(now, Date.parse(s.cutoff)), Date.parse(s.check_date)));
    // пока проверка впереди, по пройденной части бежит штрих, а на сегодняшней дате стоит точка
    const live = now > Date.parse(s.cutoff) && now < Date.parse(s.check_date);
    const flow = live ? `<path class="flow" d="M${a} ${y}H${done}"/>` : "";
    const dot = live ? `<circle class="pulse" cx="${done}" cy="${y}" r="7"/><circle class="now-dot" cx="${done}" cy="${y}" r="7"/>` : "";
    // подписи рисуются первыми, чтобы их обводка не закрывала полосу и точки
    return `<text x="${a}" y="${y - 10}">${title(s)}</text>
      <text class="soft" x="${b}" y="${y - 10}" text-anchor="end"><tspan class="long">проверка: </tspan>июль ${s.check_date.slice(0, 4)}</text>
      <path class="span" d="M${a} ${y}H${b}"/><path class="done" d="M${a} ${y}H${done}"/>${flow}
      <circle class="done-dot" cx="${a}" cy="${y}" r="6"/><circle class="check" cx="${b}" cy="${y}" r="6"/>${dot}`;
  }).join("");
  const height = 34 + seasons.length * 52;
  const today = now > from && now < to ? `<path class="today" d="M${x(now)} 4V${height - 34}"/><text x="${x(now)}" y="${height - 14}" text-anchor="middle">сегодня</text>` : "";
  return `<svg class="timeline" viewBox="0 0 ${W} ${height}" role="img" aria-label="Даты прогнозов и проверок">${today}${rows}</svg>`;
}
