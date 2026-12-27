"use strict";
const DATA = window.DATA;
const POS = { DF: L("защитник", "defender"), MF: L("полузащитник", "midfielder"), FW: L("нападающий", "forward") };
const STEP = 10;
const title = (s) => (s.past ? `${L("Экзамен", "Exam")} ${s.season}` : s.experiment ? `${s.season}, ${L("вторые дивизионы", "second divisions")}` : `${L("Сезон", "Season")} ${s.season}`);
const MAIN = DATA.seasons.filter((s) => !s.experiment);
const $ = (id) => document.getElementById(id);
const state = { season: 0, limit: STEP, card: null, mapPos: "FW", mapRole: "", past: null, lastPast: 0 };
const calm = window.matchMedia("(prefers-reduced-motion: reduce)");

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const plain = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const num = (x, digits = 2) => x.toFixed(digits).replace(".", L(",", "."));
const day = (iso) => new Date(iso + "T00:00:00Z").toLocaleDateString(L("ru-RU", "en-GB"), { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).replace(" г.", " года");
const plural = (n, one, few, many) => (n % 10 === 1 && n % 100 !== 11 ? one : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20) ? few : many);
const years = (n) => L(plural(n, "год", "года", "лет"), n === 1 ? "year old" : "years old");
const days = (n) => L(plural(n, "день", "дня", "дней"), n === 1 ? "day" : "days");
const ordinal = (n) => n + (n % 100 >= 11 && n % 100 <= 13 ? "th" : ["th", "st", "nd", "rd"][n % 10] || "th");
const peersOf = (p) => roleOf(p)?.peers || L("игроков той же позиции", "players in the same position");
const month = (iso) => `${iso.slice(5, 7)}.${iso.slice(0, 4)}`;
/* Сколько осталось до даты: дни, часы, минуты, секунды. Считается от часов компьютера каждый раз заново,
   поэтому число верное и после долгого простоя вкладки в фоне. */
const timeLeft = (iso) => {
  const s = Math.max(0, Math.floor((Date.parse(iso) - Date.now()) / 1000));
  return { total: s, d: Math.floor(s / 86400), h: Math.floor(s / 3600) % 24, m: Math.floor(s / 60) % 60, s: s % 60 };
};
const firstCheck = () => [...MAIN].sort((a, b) => a.check_date.localeCompare(b.check_date));
const scrollTo = (el, block = "start") => el.scrollIntoView({ behavior: calm.matches ? "auto" : "smooth", block });
const season = () => DATA.seasons[state.season];
/* Что показывает карта: прогнозный список или сезон экзамена с известным итогом. */
const onMap = () => (state.past === null ? season() : DATA.past[state.past]);

/* Фото из Wikimedia Commons или нарисованный футболист с инициалами, если свободного снимка нет. */
function avatar(p, cls = "") {
  const initials = p.name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("");
  const photo = DATA.photos[p.tm_id];
  // у снимков в полный рост приближаем лицо и ставим его в центр, чуть выше середины круга
  const [x, y, zoom] = photo?.crop || [];
  const origin = (point, target) => Math.min(100, Math.max(0, (zoom * point - target) / (zoom - 1)));
  const crop = zoom ? ` style="object-position:${x}% ${y}%;transform-origin:${origin(x, 50)}% ${origin(y, 42)}%;transform:scale(${zoom})"` : "";
  const img = photo ? `<img${crop} src="${esc(photo.src)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()">` : "";
  // голова, плечи и футболка одного цвета для всех: цвета клубов и номера не выдумываем
  const player = `<svg class="kit" viewBox="0 0 48 48" preserveAspectRatio="xMidYMax meet"><circle class="head" cx="24" cy="13" r="8.5"/>
    <path class="shirt" d="M17 22.5 7 27 3 37l7 3 2-4v12h24V36l2 4 7-3-4-10-10-4.5c-1.500 2.500-4 3.500-7 3.500s-5.500-1-7-3.500z"/>
    <text x="24" y="39" text-anchor="middle">${esc(initials)}</text></svg>`;
  return `<span class="avatar ${cls}" aria-hidden="true">${player}${img}</span>`;
}

/* ---------- Шапка ---------- */
function hero() {
  $("clocks").innerHTML = firstCheck().map((s, i) =>
    `<li><b class="big" id="clock-${i}"></b><span><em id="clock-word-${i}"></em> ${L("до проверки списка", "until the check of list")} ${esc(s.season)}</span></li>`).join("");
  // в центре внимания первый в списке: его профиль в процентилях, то есть то, что можно сравнить с другими
  const p = MAIN[0].players[0];
  $("spotlight").innerHTML = `<button type="button" data-id="${p.tm_id}">
    <span class="who">${avatar(p, "large")}<span><span class="big">${esc(p.name)}</span>
      <span>${L(`${p.rank}-е место в списке ${esc(MAIN[0].season)}`, `${ordinal(p.rank)} on the ${esc(MAIN[0].season)} list`)}. ${esc(p.club)}, ${p.age} ${years(p.age)}</span></span></span>
    ${radarSvg(p.stats)}<span class="legend">${L("Процентили среди", "Percentiles among")} ${peersOf(p)}: ${L("чем длиннее сектор, тем выше", "the longer the slice, the higher")}.</span>
    <span class="keys">${GROUPS.map((g) => `<span class="${g.cls}">${g.title}</span>`).join("")}</span>
    <span class="open">${L("Открыть карточку", "Open player card")}</span></button>`;
}

function shotSummary(shots) {
  const goals = shots.filter((s) => s[3]).length;
  return `<span><i class="dot goal"></i>${goals} ${L(plural(goals, "гол", "гола", "голов"), goals === 1 ? "goal" : "goals")}</span>
    <span><i class="dot"></i>${shots.length} ${L(plural(shots.length, "удар", "удара", "ударов"), shots.length === 1 ? "shot" : "shots")}</span>`;
}

/* Три крупных числа справа от заголовка. Цифры крутятся, как на барабане:
   в первый раз от нуля, когда до них долистали, потом от старого числа к новому. */
const odometers = {};
const DIGITS = [..."0123456789"].map((n) => `<b>${n}</b>`).join("");

/* Экранный диктор читает только готовое число, барабаны для него скрыты. */
function reels(value, from) {
  const text = String(value);
  if (!/^\d+$/.test(text)) return esc(text);
  const start = String(from).padStart(text.length, "0").slice(-text.length);
  return `<span class="sr">${text}</span><span class="reels" aria-hidden="true">${[...text].map((digit, i) =>
    `<span class="reel"><i data-to="${digit}" style="--d:${start[i]};--i:${i}">${DIGITS}</i></span>`).join("")}</span>`;
}

function roll(box) {
  box.offsetHeight;  // браузер должен сначала нарисовать старые цифры, иначе крутить нечего
  box.querySelectorAll(".reel i").forEach((i) => i.style.setProperty("--d", i.dataset.to));
}

const counters = new IntersectionObserver((entries) => entries.forEach(({ isIntersecting, target }) => {
  if (!isIntersecting) return;
  odometers[target.id].seen = true;
  roll(target);
  // первая прокрутка медленная, дальше цифры щёлкают быстро
  setTimeout(() => target.classList.add("ticking"), 2000);
  counters.unobserve(target);
}), { threshold: 0.8 });

/* items: [число, подпись, с чего крутить в первый раз]. */
function summary(id, caption, items) {
  const known = id in odometers, box = $(id);
  const meter = odometers[id] ??= { seen: calm.matches, values: [] };
  const from = ([value, , start = 0], i) => (calm.matches ? value : meter.seen ? meter.values[i] ?? 0 : start);
  box.innerHTML = `<p>${esc(caption)}</p><dl>${items.map((item, i) =>
    `<div><dt>${item[1]}</dt><dd>${reels(item[0], from(item, i))}</dd></div>`).join("")}</dl>`;
  meter.values = items.map(([value]) => value);
  if (meter.seen) roll(box);
  else if (!known) counters.observe(box);
}

/* Сводка карты говорит о тех игроках, что сейчас на графиках. */
function mapSummary(s, players, heading) {
  const picked = players.filter((p) => p.picked), n = (kind) => picked.filter((p) => p.outcome === kind).length;
  const items = s.past
    ? [[picked.length, L("выбрала модель", "picked by the model")], [n("double"), L("из них подорожали вдвое или больше", "of them doubled or more")], [n("down"), L("из них подешевели", "of them fell")]]
    : [[players.length, L("игроков на карте", "players on the map")], [players.filter((p) => p.rank <= s.top).length, L("из них в верхних 10%", "of them in the top 10%")],
      [players.length ? Math.min(...players.map((p) => p.rank)) : L("нет", "none"), L("лучшее место в общем списке", "best place on the full list")]];
  summary("map-summary", `${title(s)}: ${heading.toLowerCase()}`, items);
}

/* ---------- Список ---------- */
/* Сезон над списком и сезон на карте это одно и то же состояние.
   Экзамен есть только у карты: это не список прогнозов. */
const seasonName = (s) => title(s) + (s.experiment ? L(" (эксперимент)", " (experiment)") : "");

function seasonButtons() {
  $("seasons").innerHTML = DATA.seasons.map((s, i) =>
    `<button type="button" data-i="${i}" aria-pressed="${i === state.season}">${esc(seasonName(s))}</button>`).join("");
}

const matches = () => {
  const q = plain($("q").value.trim()), league = $("league").value, pos = $("pos").value;
  return (p) => (!league || p.league === league) && (!pos || p.pos === pos) && (!q || plain(p.name + " " + p.club).includes(q));
};
const filtered = () => season().players.filter(matches());

function rowHtml(p, top, fresh) {
  return `<li class="${p.rank <= top ? "top" : ""}${fresh >= 0 ? " fresh" : ""}" style="--i:${Math.max(0, fresh)}">
    <button type="button" data-id="${p.tm_id}">
      <span class="rank">${p.rank}</span>${avatar(p)}
      <span class="who"><b>${esc(p.name)}</b><small>${esc(p.club)}, ${esc(p.league)}</small></span>
      <span class="meta">${POS[p.pos]}, ${p.age} ${years(p.age)}</span>
      <span class="price">${esc(bandName(p.price_band))}<small>${p.price_date ? `${L("цена от", "value from")} ${month(p.price_date)}` : L("на дату прогноза", "on forecast date")}</small></span>
    </button></li>`;
}

/* from: с какой строки анимировать появление (уже показанные не мигают) */
function render(from = 0) {
  const s = season(), found = filtered();
  const shown = found.slice(0, state.limit);
  $("season-note").textContent = L(`Прогноз на ${day(s.cutoff)}, записан ${day(s.made_on)}. Жёлтым отмечены верхние 10% списка, их ${s.top}.`,
    `Forecast as of ${day(s.cutoff)}, recorded ${day(s.made_on)}. The top 10% of the list, ${s.top} players, is marked in yellow.`);
  $("experiment").hidden = !s.experiment;
  const missing = L(`${s.not_found} ${plural(s.not_found, "игрока", "игроков", "игроков")} в списке нет: `, `${s.not_found} players are missing from the list: `);
  $("hint-list").textContent = s.experiment
    ? missing + L("у них нет свежей цены на Transfermarkt или не удалось уверенно сопоставить имя.", "they have no recent Transfermarkt value or their name could not be matched with confidence.")
    : missing + L("их не удалось найти на Transfermarkt. Из Премьер-лиги игроков мало, потому что там цены часто выше €10 млн.", "they could not be found on Transfermarkt. There are few Premier League players because values there are often above €10m.");
  summary("list-summary", title(s), [[s.players.length, L(plural(s.players.length, "кандидат", "кандидата", "кандидатов"), "candidates")],
    [s.top, L("в верхних 10%", "in the top 10%")], [s.check_date.slice(0, 4), L("год проверки", "check year"), 2000]]);
  $("count").textContent = found.length ? L(`Показано ${shown.length} из ${found.length}`, `Showing ${shown.length} of ${found.length}`) : L("Никого не нашлось. Убери один из фильтров.", "No players found. Remove one of the filters.");
  $("rows").innerHTML = shown.map((p, i) => rowHtml(p, s.top, i >= from ? Math.min(i - from, 12) : -1)).join("");
  const rest = found.length - shown.length;
  $("actions").hidden = rest <= 0;
  $("next").textContent = L(`Ещё ${Math.min(STEP, rest)}`, `${Math.min(STEP, rest)} more`);
  $("all").textContent = L(`Показать всех ${found.length}`, `Show all ${found.length}`);
  $("jump").innerHTML = `<option value="">${L("К месту", "Jump to")}</option>` + Array.from({ length: Math.ceil(shown.length / 25) }, (_, i) => {
    const at = i ? i * 25 : 0;
    return `<option value="${at}">${shown[at].rank}</option>`;
  }).join("");
  dock();
  scatter();
}

/* Панель «Свернуть» видна, пока длинный список на экране. */
let listVisible = false;
function dock() {
  $("dock").hidden = !(listVisible && state.limit > STEP && filtered().length > STEP);
}

function reset() {
  state.limit = STEP;
  render();
}

/* ---------- Карта кандидатов ---------- */
/* Значок легенды рисуется теми же стилями, что и точки на графике. */
const keyIcon = (shape) => `<svg class="scatter key" viewBox="0 0 20 20" aria-hidden="true">${shape}</svg>`;
const keyDot = (cls) => keyIcon(`<circle class="${cls}" cx="10" cy="10" r="7"/>`);
const keyMark = (kind, cls = "") => keyIcon(outcomeMark(kind, 10, 10, 6.5, `class="mark out-${kind}${cls}"`));
const keyMid = keyIcon('<path class="mid" d="M0 10H20"/>');

/* Легенда под графиками: значок и пара слов. У экзамена свои значки. */
function legend(s, hasFirst) {
  const items = s.past
    ? [...Object.entries(OUTCOMES).filter(([kind]) => kind !== "none" || s.players.some((p) => p.outcome === "none"))
        .map(([kind, text]) => [keyMark(kind), text]),
      [keyIcon('<circle class="ring-key" cx="10" cy="10" r="7"/>'), L("модель выбрала в верхние 10%", "picked by the model for the top 10%")]]
    : [[keyDot("best"), L("игрок в верхних 10% списка", "player in the top 10% of the list")],
      ...(hasFirst ? [[keyDot("first"), L("лучший кандидат на рост цены по мнению модели", "the model's top candidate for a rise in value")]] : []),
      [keyDot(""), L("остальные игроки", "other players")]];
  items.push([keyMid, L("середина среди игроков своей роли", "midpoint among players in the same role")]);
  $("map-legend").innerHTML = items.map(([icon, text]) => `<li>${icon}${text}</li>`).join("");
}

/* Переключатель режима, заголовок и короткая фраза: экзамен не должен сойти за прогноз. */
function mapMode(s) {
  const past = Boolean(s.past);
  document.querySelectorAll("#map-mode button").forEach((b) => b.setAttribute("aria-pressed", (b.dataset.mode === "past") === past));
  $("map").classList.toggle("is-past", past);
  $("why-yellow").hidden = past;
  $("map-title").textContent = past ? `${title(s)}: ${L("ответ уже известен", "the answer is already known")}` : L("Карта кандидатов", "Candidate map");
  $("map-lead").textContent = past
    ? L("Это не прогноз: что стало с этими игроками, уже известно.", "This is not a forecast: what happened to these players is already known.")
    : L("Каждая точка это игрок: наведи или нажми на неё.", "Each dot is a player: hover over it or tap it.");
  $("map-season").innerHTML = (past ? DATA.past : DATA.seasons).map((x, i) =>
    `<option value="${i}">${esc(past ? x.season : seasonName(x))}</option>`).join("");
  $("map-season").value = past ? state.past : state.season;
}

/* Что за числа на осях: у каждого графика свой пункт. */
function mapAbout(s, axes) {
  const item = (name, lines) => `<li><b>${name}</b>${lines.map((l) => `<span>${l}</span>`).join("")}</li>`;
  $("map-about").innerHTML = item(L("Первый график, средние перцентили", "First chart, average percentiles"), [`${L("Вправо", "Right")}: ${axes.x.text}`, `${L("Вверх", "Up")}: ${axes.y.text}`])
    + item(L("Второй график", "Second chart"), [L("Вправо: возраст", "Right: age"), L("Вверх: цена на дату прогноза, диапазоном", "Up: value range on the forecast date")]);
  examResult(s);
}

/* У экзамена общий итог сезона краткой таблицей. */
function examResult(s) {
  $("map-result").hidden = !s.past;
  if (!s.past) return;
  const picked = s.players.filter((p) => p.picked), n = (kind) => picked.filter((p) => p.outcome === kind).length;
  const lost = s.players.filter((p) => p.outcome === "none").length;
  const rows = [[L("Дата прогноза", "Forecast date"), day(s.cutoff)], [L("Дата итога", "Result date"), day(s.check_date)], [L("Модель выбрала в верхние 10%", "Picked by the model for the top 10%"), picked.length],
    [L("Подорожали вдвое или больше", "Value doubled or more"), n("double")], [L("Подорожали меньше чем вдвое или не изменились в цене", "Value rose less than double or held"), n("up")], [L("Подешевели", "Value fell"), n("down")]];
  $("map-result").innerHTML = `<table class="result"><caption>${L("Итог по всему сезону", "Whole-season result")}</caption><tbody>${rows.map(([name, value]) =>
    `<tr><th scope="row">${name}</th><td>${value}</td></tr>`).join("")}</tbody></table>`
    + (lost ? `<p class="note">${L(`У ${lost} кандидатов нет цены через два года, в экзаменационный список они не входили.`, `${lost} candidates have no value two years later; they were not part of the exam list.`)}</p>` : "");
}

function scatter() {
  const s = onMap(), active = new Set(s.players.filter(matches()).map((p) => p.tm_id)), roles = ROLES[state.mapPos];
  const role = roles[state.mapRole], axes = { ...MAP_AXES[state.mapPos], ...(role?.x && { x: role.x, y: role.y }) };
  const players = s.players.filter((p) => p.pos === state.mapPos && (!state.mapRole || p.role === state.mapRole));
  const ages = s.players.map((p) => p.age), from = Math.min(...ages);
  const range = Array.from({ length: Math.max(...ages) - from + 1 }, (_, i) => from + i);
  const first = players.find((p) => p.rank === 1);
  const who = role ? role.peers : axes.of;
  const unknown = s.players.filter((p) => p.pos === state.mapPos && !p.role).length;
  mapMode(s);
  $("map-pos").value = state.mapPos;
  $("map-role").innerHTML = [["", { name: L("Все роли", "All roles") }], ...Object.entries(roles)].map(([key, r]) =>
    `<option value="${key}">${r.name}</option>`).join("");
  $("map-role").value = state.mapRole;
  $("map-count").textContent = [!role && unknown ? `${L("Без точной роли", "No exact role")}: ${unknown}.` : "",
    s.experiment ? L("Эксперимент, точность не заявляется.", "Experiment, no accuracy is claimed.") : ""].filter(Boolean).join(" ");
  legend(s, !s.past && Boolean(first));
  mapAbout(s, axes);
  const heading = role ? role.title || (EN && state.mapPos === "DF" ? role.name : `${role.name} ${axes.name.toLowerCase()}`) : axes.name;
  mapSummary(s, players, heading);
  $("scatter-title").innerHTML = `<b>${heading}: ${axes.x.title.toLowerCase()} ${L("и", "and")} ${axes.y.title.toLowerCase()}</b>`;
  $("scatter").innerHTML = scatterSvg(players, s.top, active, axes);
  $("ages").innerHTML = ageSvg(players, s.top, active, range);
  unlink();
}

/* Один игрок подсвечен сразу на обоих графиках: кольцо вокруг точки и имя. */
function unlink() {
  document.querySelectorAll("#maps-row .hot").forEach((el) => el.remove());
  $("tip").hidden = true;
}

function link(dot) {
  unlink();
  showTip(dot);
  for (const twin of document.querySelectorAll(`#maps-row [data-id="${dot.dataset.id}"]`)) {
    const box = twin.getBBox(), ring = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    ring.setAttribute("class", "hot");
    ring.setAttribute("cx", box.x + box.width / 2);
    ring.setAttribute("cy", box.y + box.height / 2);
    ring.setAttribute("r", Math.max(box.width, box.height) / 2 + 6);
    twin.parentNode.append(ring);
  }
}

function showTip(dot) {
  const p = onMap().players.find((x) => x.tm_id === Number(dot.dataset.id));
  const box = dot.getBoundingClientRect(), tip = $("tip");
  tip.innerHTML = `<b>${p.rank ? `${p.rank}. ` : ""}${esc(p.name)}</b><br>${esc(p.club)}${roleOf(p) ? `, ${roleOf(p).one}` : ""}`
    + (p.outcome ? `<br>${L("Итог", "Result")}: ${OUTCOMES[p.outcome]}` : "");
  tip.hidden = false;
  const left = Math.min(Math.max(8, box.left + box.width / 2 - tip.offsetWidth / 2), document.documentElement.clientWidth - tip.offsetWidth - 8);
  tip.style.left = `${left}px`;
  tip.style.top = `${Math.max(8, box.top - tip.offsetHeight - 8)}px`;
}

/* ---------- Карточка игрока ---------- */
function mapsBlock(p, s) {
  const maps = DATA.maps[p.tm_id];
  if (s.past || !s.cutoff.startsWith(String(DATA.maps_year))) {
    const since = `${DATA.maps_year - 1}/${String(DATA.maps_year).slice(2)}`;
    return `<p class="note">${L(`Карты ударов и зон есть только с сезона ${since}: бесплатных данных за прошлые сезоны нет.`, `Shot and zone maps exist only from season ${since}: there is no free data for earlier seasons.`)}</p>`;
  }
  if (!maps) return `<p class="note">${L("Для этого игрока нет данных об ударах и зонах на поле.", "There is no shot or pitch-zone data for this player.")}</p>`;
  const shots = maps.s.length
    ? `${shotSvg(maps.s)}<p class="legend">${shotSummary(maps.s)}</p><p class="note">${L("Всего xG", "Total xG")} ${num(maps.s.reduce((sum, x) => sum + x[2], 0) / 100, 1)}. ${L("Чем крупнее круг, тем выше xG удара", "The bigger the circle, the higher the shot's xG")}.</p>`
    : `<p class="note">${L("За сезон ни одного удара.", "No shots this season.")}</p>`;
  return `<div class="maps"><figure><h3>${L("Удары", "Shots")}</h3>${shots}</figure>
    <figure><h3>${L("Где действует на поле", "Where the player operates")}</h3>${heatSvg(maps.h)}<p class="note">${L("Атака вправо. Чем краснее клетка, тем чаще игрок там действовал. Матчей", "Attacking to the right. The redder the square, the more often the player was active there. Matches")}: ${maps.m}.</p></figure></div>`;
}

/* Место в списке, а у экзамена ещё и то, что вышло на самом деле. */
function placeHtml(p, s) {
  if (!s.past) return `<p>${L("Место", "Place")} ${p.rank} ${L("из", "of")} ${s.players.length}, ${esc(title(s).toLowerCase())}${p.rank <= s.top ? L(", верхние 10%", ", top 10%") : ""}</p>`;
  const ranked = s.players.filter((x) => x.rank).length;
  const place = p.rank ? L(`Место ${p.rank} из ${ranked} по прогнозу модели, ${p.picked ? "выбран в верхние 10%" : "в верхние 10% не вошёл"}`,
      `Place ${p.rank} of ${ranked} in the model's forecast, ${p.picked ? "picked for the top 10%" : "not in the top 10%"}`)
    : L("В экзаменационный список не входил: итог неизвестен", "Not on the exam list: the result is unknown");
  return `<p><span class="badge">${L("Экзамен, это не прогноз", "Exam, not a forecast")}</span></p><p>${esc(title(s))}. ${place}</p><p>${L("Что вышло к", "Outcome by")} ${day(s.check_date)}: <b>${OUTCOMES[p.outcome]}</b></p>`;
}

function openCard(id, s = season()) {
  const at = s.players.findIndex((x) => x.tm_id === id), p = s.players[at];
  state.card = { at, s };
  const photo = DATA.photos[p.tm_id];
  const credit = photo ? `<p class="credit">${L("Фото", "Photo")}: <a href="${esc(photo.page)}" target="_blank" rel="noopener">${esc(photo.author)}</a>, ${esc(photo.license)}, ${L("обрезано", "cropped")}</p>` : "";
  const threat = p.xt === undefined ? "" : `<p class="threat">${L("Угроза (xT), перенос мяча в опасные зоны", "Threat (xT), moving the ball into dangerous areas")}: <b>${p.xt}</b> ${L("из", "out of")} 100</p>`;
  const groups = GROUPS.map((g) => `<span class="${g.cls}">${g.title}</span>`).join("");
  const similar = p.similar.map((x) =>
    `<li><div>${esc(x.name)}<span>${esc(x.club)}, ${L("сезон", "season")} ${esc(x.season)}</span></div><div class="score"><i style="width:${Math.max(0, x.score) * 100}%"></i><b>${num(x.score)}</b></div></li>`).join("");
  $("card").innerHTML = `<div class="card-bar">
      <button type="button" data-step="-1" ${at === 0 ? "disabled" : ""}>← ${L("Выше в списке", "Higher on the list")}</button>
      <button type="button" data-step="1" ${at === s.players.length - 1 ? "disabled" : ""}>${L("Ниже", "Lower")} →</button>
      <button type="button" data-close>${L("Закрыть", "Close")}</button></div>
    <div class="card-head turf">${avatar(p, "huge")}<div>
      <h2 id="card-name">${esc(p.name)}</h2>
      <p>${roleOf(p)?.one || POS[p.pos]}, ${esc(p.club)}, ${p.age} ${years(p.age)}</p>
      <p>${L("Цена на Transfermarkt на дату прогноза", "Transfermarkt value on the forecast date")}: <b>${esc(bandName(p.price_band))}</b>${p.price_date ? `, ${L("выставлена", "set on")} ${day(p.price_date)}` : ""}</p>
      ${placeHtml(p, s)}
      <p><a href="https://www.transfermarkt.com/-/profil/spieler/${p.tm_id}" rel="noopener" target="_blank">${L("Профиль на Transfermarkt", "Transfermarkt profile")}</a></p></div></div>
    <div class="card-body">${credit}
      <h3>${L("Профиль игрока", "Player profile")}</h3>
      <p class="note">${s.experiment ? L("Эксперимент: точность не заявляется. Сравнение только с игроками вторых дивизионов. ", "Experiment: no accuracy is claimed. Compared only with second-division players. ") : ""}${L("Процентили среди", "Percentiles among")} ${peersOf(p)}: ${L("90 значит «лучше, чем 90 из 100»", "90 means “better than 90 out of 100”")}.</p>
      ${radarSvg(p.stats)}<p class="keys">${groups}</p>${threat}
      ${mapsBlock(p, s)}
      <h3>${L("Похожие по стилю", "Similar style")}</h3><ul class="similar">${similar}</ul></div>`;
  openDialog($("card"));
  $("card").scrollTop = 0;
}

function stepCard(step) {
  const { at, s } = state.card, p = s.players[at + step];
  if (p) openCard(p.tm_id, s);
}

/* ---------- Экзамен и журнал ---------- */
/* Разбор верхушки списка: [сезон, что за сезон, игроков в верхних 10%, подешевело у простой, у полной].
   Расчёт в ветке model-top-analysis; простая модель это главный бейзлайн с ростом цены. */
const TOP_DECLINED = [["2019/20", "dev", 33, 9, 6], ["2020/21", "dev", 35, 13, 11], ["2021/22", "dev", 34, 8, 8],
  ["2022/23", "exam", 33, 10, 13], ["2023/24", "exam", 31, 13, 11]];

function whyTop() {
  const bar = (name, n, total, cls) => `<div class="bar ${cls}"><span>${name}</span><div><i style="--w:${n / 15 * 100}%"></i></div><b>${n} ${L("из", "of")} ${total}</b></div>`;
  $("why-bars").innerHTML = TOP_DECLINED.map(([name, kind, total, simple, full]) =>
    `<h4>${L("Сезон", "Season")} ${name}, ${kind === "exam" ? L("экзамен", "exam") : L("разработка", "development")}</h4>${bar(L("Простая модель", "Simple model"), simple, total, "simple")}${bar(L("Полная модель", "Full model"), full, total, "full")}`).join("");
}
function exam() {
  const max = 0.4;
  const bar = (label, value, cls) => `<div class="bar ${cls}"><span>${label}</span><div><i style="--w:${value / max * 100}%"></i></div><b>${num(value)}</b></div>`;
  $("bars").innerHTML = DATA.exam.map((e) => `<h4>${L("Сезон", "Season")} ${esc(e.season)}</h4>${bar(L("Простая", "Simple"), e.base, "")}${bar(L("Полная модель", "Full model"), e.model, "full")}`).join("");

  const groups = [["all_top", L("Все кандидаты", "All candidates"), ""], ["base_top", L("Простая модель", "Simple model"), "simple"], ["model_top", L("Полная модель", "Full model"), "full"]];
  const metrics = [["sum_ratio", L("Во сколько раз выросла суммарная цена", "How many times total value grew"), 2.5, (v) => "×" + num(v)],
    ["doubled", L("Подорожали вдвое и больше", "Doubled or more"), 0.6, (v) => Math.round(v * 100) + "%"],
    ["declined", L("Подешевели", "Fell in value"), 0.6, (v) => Math.round(v * 100) + "%"]];
  $("outcomes").innerHTML = metrics.map(([key, label, top, fmt]) => `<figure class="chart bars"><figcaption>${label}</figcaption>` +
    DATA.exam.map((e) => `<h4>${L("Сезон", "Season")} ${esc(e.season)}</h4>` + groups.map(([group, name, cls]) =>
      `<div class="bar ${cls}"><span>${name}</span><div><i style="--w:${e[group][key] / top * 100}%"></i></div><b>${fmt(e[group][key])}</b></div>`).join("")).join("") + "</figure>").join("");

  const row = (label, t, cls) => `<tr class="${cls}"><th scope="row">${label}</th><td>${L(`в ${num(t.sum_ratio)} раза`, `×${num(t.sum_ratio)}`)}</td><td>${Math.round(t.doubled * 100)}%</td><td>${Math.round(t.declined * 100)}%</td></tr>`;
  $("exam-rows").innerHTML = DATA.exam.map((e) =>
    row(`${esc(e.season)}, ${L("все кандидаты", "all candidates")}`, e.all_top, "") + row(`${esc(e.season)}, ${L("простая модель", "simple model")}`, e.base_top, "") + row(`${esc(e.season)}, ${L("полная модель", "full model")}`, e.model_top, "full")).join("");
}

function journal() {
  $("timeline").innerHTML = timelineSvg(DATA.seasons, (s) => esc(title(s)));
  $("journal-entries").innerHTML = DATA.seasons.map((s) => `<div class="entry"><b>${esc(title(s))}${s.experiment ? L(" (эксперимент)", " (experiment)") : ""}</b>
    <p>${L("Прогноз на", "Forecast as of")} ${day(s.cutoff)}, ${L("записан", "recorded")} ${day(s.made_on)}. ${L("Проверка", "Check")}: ${day(s.check_date)}.</p>
    <p><a href="${esc(s.file)}">${L("Открыть список в репозитории", "Open the list in the repository")}</a></p>
    <details><summary>${L("Контрольная сумма", "Checksum")}</summary><p>${L("Коммит с кодом", "Code commit")}: <code>${esc(s.git_commit.slice(0, 12))}</code></p>
    <p>${L("SHA-256 файла", "File SHA-256")}: <code>${esc(s.sha256)}</code></p></details></div>`).join("");
  $("not-found").textContent = MAIN.map((s) => `${s.not_found} ${L("в сезоне", "in season")} ${s.season}`).join(", ") + L(" (из тех, кто сыграл от 900 минут)", " (among those who played 900 minutes or more)");
  const second = DATA.seasons.find((s) => s.experiment);
  if (second && second.not_found) $("not-found").textContent += L(`; во вторых дивизионах ${second.not_found}, у них нет цены на Transfermarkt за последние 400 дней или не удалось уверенно сопоставить имя`, `; in the second divisions ${second.not_found}, who have no Transfermarkt value in the last 400 days or whose name could not be matched with confidence`);
}

/* Кандидаты без точной роли: называем поимённо, если их немного. */
function noRole() {
  const lists = [...DATA.seasons, ...DATA.past].map((s) => [s, s.players.filter((p) => !p.role)]).filter(([, found]) => found.length);
  if (!lists.length) return $("no-role").remove();
  $("no-role").querySelector("p").textContent = L("У части кандидатов в профиле Transfermarkt нет точной роли. ", "Some candidates have no exact role in their Transfermarkt profile. ") + lists.map(([s, found]) =>
    `${title(s)}: ${found.length > 5 ? found.length : found.map((p) => `${p.name} (${p.club})`).join(", ")}`).join(". ")
    + L(". В остальных списках таких нет. На карте они видны только при выборе «Все роли», а их перцентили посчитаны среди всей позиции.", ". Other lists have none. On the map they appear only under “All roles”, and their percentiles are calculated across the whole position.");
}

function finale() {
  const first = firstCheck()[0];
  $("final-text").textContent = L(`до первой проверки. ${day(first.check_date)} рядом со списком ${first.season} появятся настоящие цены, и станет видно, где модель ошиблась.`,
    `until the first check. On ${day(first.check_date)} real values will appear next to the ${first.season} list, showing where the model was wrong.`);
  const shown = new Map([...DATA.seasons, ...DATA.past].flatMap((s) => s.players).filter((p) => DATA.photos[p.tm_id]).map((p) => [p.tm_id, p.name]));
  $("credits").innerHTML = [...shown].sort((a, b) => a[1].localeCompare(b[1])).map(([id, name]) => {
    const photo = DATA.photos[id];
    return `<li>${esc(name)}: <a href="${esc(photo.page)}" target="_blank" rel="noopener">${esc(photo.author)}</a>, <a href="${esc(photo.license_url || photo.page)}" target="_blank" rel="noopener">${esc(photo.license)}</a></li>`;
  }).join("");
  $("repo").href = DATA.repo;
  $("built").textContent = `${L("Сайт собран", "Site built")} ${day(DATA.built)}.`;
}

/* Маленькая картинка к слову «процентиль»: 100 точек, 90 закрашены. */
function percentileGlyph() {
  $("g-percentile").innerHTML = Array.from({ length: 100 }, (_, i) =>
    `<circle class="${i < 90 ? "shot" : "goal"}" cx="${35 + (i % 10) * 10}" cy="${5 + Math.floor(i / 10) * 8.8}" r="3"/>`).join("");
}

function leagueOptions() {
  const leagues = [...new Set(season().players.map((p) => p.league))].sort();
  $("league").innerHTML = `<option value="">${L("Все лиги", "All leagues")}</option>` + leagues.map((l) => `<option>${esc(l)}</option>`).join("");
}

/* ---------- Живой счётчик ---------- */
/* Число на барабанах: при первом появлении крутится от нуля, дальше меняет только цифры. */
function meter(box, value, digits = 1) {
  const text = String(value).padStart(digits, "0");
  const wheels = box.querySelectorAll(".reel i");
  const state = odometers[box.id] ??= { seen: calm.matches };
  if (wheels.length !== text.length) {
    box.innerHTML = reels(text, calm.matches ? text : 0);
    if (!state.seen) counters.observe(box);
  } else {
    wheels.forEach((wheel, i) => { wheel.dataset.to = text[i]; });
    box.querySelector(".sr").textContent = text;
  }
  if (state.seen) roll(box);
}

/* Дни на первом экране и в подвале берутся из одного расчёта. Экранный диктор сам это не зачитывает. */
function tick() {
  firstCheck().forEach((s, i) => {
    const { d } = timeLeft(s.check_date);
    meter($(`clock-${i}`), d);
    $(`clock-word-${i}`).textContent = days(d);
  });
  const left = timeLeft(firstCheck()[0].check_date);
  $("countdown").hidden = !left.total;
  $("due").hidden = Boolean(left.total);
  if (!left.total) return;
  meter($("final-days"), left.d);
  $("final-days-word").textContent = days(left.d);
  meter($("final-h"), left.h, 2);
  meter($("final-m"), left.m, 2);
  meter($("final-s"), left.s, 2);
}

/* ---------- События ---------- */
/* bar остаётся на своём месте, даже если список выше стал короче или длиннее. */
function showSeason(bar, i, past) {
  const before = bar.getBoundingClientRect().top;
  state.past = past;
  if (i !== undefined) state.season = i;
  if (past !== null) state.lastPast = past;
  // на карте сразу показываем позицию первого места
  state.mapPos = onMap().players[0].pos;
  state.mapRole = "";
  seasonButtons();
  // экзамен меняет только карту, список выше остаётся как был
  if (i === undefined) scatter();
  else {
    leagueOptions();
    reset();
  }
  scrollBy({ top: bar.getBoundingClientRect().top - before, behavior: "instant" });
}

$("seasons").addEventListener("click", (e) => {
  const button = e.target.closest("button");
  if (!button) return;
  const i = Number(button.dataset.i);
  showSeason(e.currentTarget, i, null);
  e.currentTarget.querySelector(`[data-i="${i}"]`).focus({ preventScroll: true });
});
$("map-mode").addEventListener("click", (e) => {
  const button = e.target.closest("button");
  if (!button || (button.dataset.mode === "past") === (state.past !== null)) return;
  showSeason(e.currentTarget, undefined, button.dataset.mode === "past" ? state.lastPast : null);
});
$("map-season").addEventListener("change", (e) => {
  const value = Number(e.target.value);
  if (state.past === null) showSeason(e.target, value, null);
  else showSeason(e.target, undefined, value);
});
// фильтр позиции над списком переключает и карту
$("pos").addEventListener("input", () => { if ($("pos").value) { state.mapPos = $("pos").value; state.mapRole = ""; } });
["q", "league", "pos"].forEach((id) => $(id).addEventListener("input", reset));
$("map-pos").addEventListener("change", (e) => {
  state.mapPos = e.target.value;
  state.mapRole = "";
  scatter();
});
$("map-role").addEventListener("change", (e) => {
  state.mapRole = e.target.value;
  scatter();
});
$("next").addEventListener("click", () => { const from = state.limit; state.limit += STEP; render(from); });
$("all").addEventListener("click", () => { const from = state.limit; state.limit = Infinity; render(from); });
$("collapse").addEventListener("click", () => { reset(); $("list").scrollIntoView(); });
$("to-top").addEventListener("click", () => scrollTo($("count")));
$("to-end").addEventListener("click", () => scrollTo($("rows").lastElementChild, "end"));
$("jump").addEventListener("change", (e) => {
  if (e.target.value !== "") scrollTo($("rows").children[Number(e.target.value)], "center");
});
$("rows").addEventListener("click", (e) => {
  const button = e.target.closest("button");
  if (button) openCard(Number(button.dataset.id));
});
$("spotlight").addEventListener("click", (e) => {
  const button = e.target.closest("button");
  if (button) openCard(Number(button.dataset.id), MAIN[0]);
});
$("maps-row").addEventListener("pointerover", (e) => { if (e.target.dataset.id) link(e.target); });
$("maps-row").addEventListener("pointerout", (e) => { if (e.target.dataset.id) unlink(); });
$("maps-row").addEventListener("click", (e) => { if (e.target.dataset.id) { $("tip").hidden = true; openCard(Number(e.target.dataset.id), onMap()); } });
addEventListener("scroll", () => { $("tip").hidden = true; }, { passive: true });
/* Окно открывается поверх страницы и кладёт запись в историю:
   тогда кнопка «назад» закрывает окно, а место чтения не сбивается. */
function openDialog(dialog) {
  if (dialog.open) return;
  history.scrollRestoration = "manual";
  history.pushState({ dialog: true }, "");
  dialog.showModal();
}

document.querySelectorAll("dialog").forEach((dialog) => {
  dialog.addEventListener("click", (e) => {
    if (e.target === dialog || e.target.closest("[data-close]")) dialog.close();
  });
  // закрыли крестиком, Esc или мимо окна: убираем свою запись из истории
  dialog.addEventListener("close", () => { if (history.state?.dialog) history.back(); });
});
addEventListener("popstate", () => document.querySelectorAll("dialog[open]").forEach((dialog) => dialog.close()));
document.querySelectorAll("[data-open]").forEach((button) => button.addEventListener("click", () => {
  const dialog = $(button.dataset.open);
  openDialog(dialog);
  dialog.scrollTop = 0;
}));

/* Подсказка «?» открывается нажатием (Esc и клик мимо закрывают сам браузер) и встаёт рядом со своим значком. */
document.querySelectorAll(".hint-box").forEach((box) => box.addEventListener("toggle", (e) => {
  if (e.newState !== "open") return;
  const at = document.querySelector(`[popovertarget="${box.id}"]`).getBoundingClientRect();
  box.style.left = `${Math.max(8, Math.min(at.left - 20, document.documentElement.clientWidth - box.offsetWidth - 8))}px`;
  const below = at.bottom + 8;
  box.style.top = `${below + box.offsetHeight > innerHeight ? at.top - box.offsetHeight - 8 : below}px`;
}));
addEventListener("scroll", () => document.querySelectorAll(".hint-box:popover-open").forEach((box) => box.hidePopover()), { passive: true });

$("card").addEventListener("click", (e) => {
  const step = e.target.closest("[data-step]");
  if (step) stepCard(Number(step.dataset.step));
});
$("card").addEventListener("keydown", (e) => {
  if (e.key === "ArrowLeft") stepCard(-1);
  if (e.key === "ArrowRight") stepCard(1);
});

/* Графики оживают, когда до них долистали. */
const seen = new IntersectionObserver((entries) => entries.forEach((entry) => {
  if (entry.isIntersecting) { entry.target.classList.add("in"); seen.unobserve(entry.target); }
}), { threshold: 0.15 });
new IntersectionObserver(([entry]) => { listVisible = entry.isIntersecting; dock(); }).observe($("list"));
new IntersectionObserver(([entry]) => { $("topbar").classList.toggle("shown", !entry.isIntersecting); }).observe($("top"));

/* «Как это работает»: числа и графики на примере первого игрока списка. */
/* Названия групп признаков приходят из data.js по-русски (service/explain.py). */
const FEATURE_EN = {
  "Возраст": "Age", "Цена сейчас": "Current value", "Изменение цены за год": "Value change over a year", "Минуты на поле": "Minutes played",
  "Атака": "Attack", "Работа с мячом": "Work on the ball", "Выигранные верховые мячи": "Aerial duels won", "Оборона": "Defending",
  "Цены одноклубников": "Teammates' values", "Лига": "League", "Позиция": "Position",
  "Опасность ударов (npxG)": "Shot danger (npxG)", "Опасность передач (xAG)": "Pass danger (xAG)", "Отборы": "Tackles",
};
function bars(items, digits) {
  const max = Math.max(...items.map(([, v]) => Math.abs(v)));
  return items.map(([label, v]) => `<li class="${v < 0 ? "down" : "up"}"><span>${esc(L(label, FEATURE_EN[label] || label))}</span>
    <i aria-hidden="true"><i style="--w:${(Math.abs(v) / max * 50).toFixed(1)}%"></i></i>
    <b>${v > 0 ? "+" : v < 0 ? "−" : ""}${num(Math.abs(v), digits)}</b></li>`).join("");
}

function how() {
  const h = DATA.how;
  if (!h) { $("how").hidden = true; return; }
  const entry = DATA.seasons.find((s) => !s.experiment && s.cutoff.startsWith("2026"));
  const count = (n) => n.toLocaleString(L("ru-RU", "en-GB"));
  const label = (year) => `${year - 1}/${String(year).slice(2)}`;
  const [total, found, young, played, final] = h.funnel;
  const values = {
    name: h.name, club: L(`«${h.club}»`, h.club), band: bandName(h.price_band), plain: plain(h.name), lost: `${count(total - found)} ${L(plural(total - found, "полевой игрок", "полевых игрока", "полевых игроков"), "outfield players")}`,
    method: h.method === "name_club" ? L("по имени и клубу", "by name and club") : L("по похожему имени и клубу", "by similar name and club"),
    features: h.features, train_rows: count(h.train_rows),
    train_seasons: L(`с ${label(h.train_seasons[0])} по ${label(h.train_seasons[1])}`, `from ${label(h.train_seasons[0])} to ${label(h.train_seasons[1])}`),
    final, score: num(h.score, 3), start: num(h.start, 3), sum: num(h.score - h.start, 3), made: day(entry.made_on), check: day(entry.check_date),
    clipped: num(h.clipped, 0), age: `${h.age} ${years(h.age)}`, mean_age: num(h.mean_age, 1), age_part: `+${num(h.age_part, 3)}`,
    second: num(h.second, 3), air: num(h.air, 1), air_mean: num(h.air_mean, 1),
  };
  document.querySelectorAll("[data-how]").forEach((el) => { el.textContent = values[el.dataset.how]; });
  $("how-funnel").innerHTML = [[L("Полевые игроки пяти лиг", "Outfield players in the five leagues"), total], [L("Нашлись на Transfermarkt", "Found on Transfermarkt"), found],
    [L("Не старше 25 лет", "Aged 25 or under"), young], [L("От 900 минут", "900 minutes or more"), played], [L("Цена €0,5–10 млн", "Value €0.5–10m"), final]]
    .map(([text, n]) => `<li><span>${text}</span><b>${count(n)}</b><i style="--w:${(n / total * 100).toFixed(1)}%"></i></li>`).join("");
  $("how-stats").innerHTML = bars(Object.entries(h.stats), 1);
  if (h.parts) $("how-contrib").innerHTML = bars(Object.entries(h.parts).sort((a, b) => b[1] - a[1]), 3);
  else $("how-parts").textContent = L("Разбор балла сейчас недоступен: данные изменились после записи списка.", "The score breakdown is unavailable: the data changed after the list was recorded.");
}

// круги шагов идут с равным расстоянием: всем закрытым шагам даём высоту самого высокого
function evenSteps() {
  const steps = [...document.querySelectorAll("#how .how>li")];
  steps.forEach(li => li.style.minHeight = "");
  if (!matchMedia("(min-width:641px)").matches) return;  // на телефоне всё в один столбец
  const height = (li, selector) => li.querySelector(selector).offsetHeight;
  const tallest = Math.max(...steps.map(li => Math.max(height(li, ".how-text") + height(li, "summary") + 10, height(li, ".how-pic"))
    + parseFloat(getComputedStyle(li).paddingBottom)));
  steps.forEach(li => li.style.minHeight = `${Math.ceil(tallest)}px`);
}

// «Подробнее» выезжает и сворачивается плавно. Если в системе включено «меньше движения», браузер открывает сразу.
function slideDetails(details) {
  const summary = details.querySelector("summary"), box = details.querySelector(".how-more");
  const sides = ["height", "paddingTop", "paddingBottom", "marginTop", "borderTopWidth", "borderBottomWidth", "opacity"];
  const snapshot = () => Object.fromEntries(sides.map((side) => [side, getComputedStyle(box)[side]]));
  const folded = Object.fromEntries(sides.map((side) => [side, side === "opacity" ? 0 : "0px"]));
  let running = [], closing = false;
  summary.addEventListener("click", (event) => {
    if (calm.matches) return;
    event.preventDefault();
    const wasOpen = details.open;
    const from = wasOpen ? snapshot() : folded, moved = wasOpen ? getComputedStyle(details).transform : null;
    running.forEach((animation) => animation.cancel());
    closing = wasOpen && !closing;
    // открытая плашка занимает другое место в сетке: кнопку не дёргаем, а плавно ведём от старого места к новому
    const top = () => summary.getBoundingClientRect().top - details.parentElement.getBoundingClientRect().top;
    details.open = false;
    const closedTop = top();
    details.open = true;
    const shift = top() - closedTop;
    const timing = { duration: 350, easing: "cubic-bezier(.2,.7,.2,1)", fill: "forwards" };
    const slide = box.animate([from, closing ? folded : snapshot()], timing);
    const move = details.animate([{ transform: moved ?? `translateY(${-shift}px)` }, { transform: `translateY(${closing ? -shift : 0}px)` }], timing);
    box.style.overflow = "hidden";
    running = [slide, move];
    slide.onfinish = () => {
      if (closing) details.open = false;
      closing = false;
      box.style.overflow = "";
      running.forEach((animation) => animation.cancel());
    };
  });
}

hero();
how();
document.querySelectorAll("#how details").forEach(slideDetails);
evenSteps();
document.fonts.ready.then(evenSteps);
addEventListener("resize", evenSteps);
leagueOptions();
seasonButtons();
render();
exam();
whyTop();
journal();
noRole();
finale();
tick();
setInterval(tick, 1000);
// вкладка вернулась из фона: не ждём следующей секунды
document.addEventListener("visibilitychange", tick);
percentileGlyph();
document.querySelectorAll(".chart, .glossary article").forEach((el) => seen.observe(el));
