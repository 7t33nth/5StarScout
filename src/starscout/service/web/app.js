"use strict";
const DATA = window.DATA;
const POS = { DF: "защитник", MF: "полузащитник", FW: "нападающий" };
const STEP = 10;
const title = (s) => (s.experiment ? `${s.season}, вторые дивизионы` : `Сезон ${s.season}`);
const MAIN = DATA.seasons.filter((s) => !s.experiment);
const $ = (id) => document.getElementById(id);
const state = { season: 0, limit: STEP, card: null, mapPos: "FW", mapRole: "" };
const calm = window.matchMedia("(prefers-reduced-motion: reduce)");

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const plain = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const num = (x, digits = 2) => x.toFixed(digits).replace(".", ",");
const day = (iso) => new Date(iso + "T00:00:00Z").toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).replace(" г.", " года");
const plural = (n, one, few, many) => (n % 10 === 1 && n % 100 !== 11 ? one : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20) ? few : many);
const years = (n) => plural(n, "год", "года", "лет");
const month = (iso) => `${iso.slice(5, 7)}.${iso.slice(0, 4)}`;
const daysLeft = (iso) => Math.ceil((Date.parse(iso) - Date.now()) / 864e5);
const scrollTo = (el, block = "start") => el.scrollIntoView({ behavior: calm.matches ? "auto" : "smooth", block });
const season = () => DATA.seasons[state.season];

/* Фото из Wikimedia Commons или заглушка с инициалами, если свободного снимка нет. */
function avatar(p, cls = "") {
  const initials = p.name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("");
  const photo = DATA.photos[p.tm_id];
  const img = photo ? `<img src="${esc(photo.src)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.remove()">` : "";
  return `<span class="avatar ${cls}" aria-hidden="true"><b>${esc(initials)}</b>${img}</span>`;
}

/* ---------- Шапка ---------- */
function hero() {
  $("clocks").innerHTML = [...MAIN].sort((a, b) => a.check_date.localeCompare(b.check_date)).map((s) => {
    const left = daysLeft(s.check_date);
    return `<li><b class="big" data-count="${Math.max(0, left)}">${Math.max(0, left)}</b>
      <span>${plural(Math.max(0, left), "день", "дня", "дней")} до проверки списка ${esc(s.season)}</span></li>`;
  }).join("");
  // в центре внимания первый в списке: его профиль в процентилях, то есть то, что можно сравнить с другими
  const p = MAIN[0].players[0];
  $("spotlight").innerHTML = `<button type="button" data-id="${p.tm_id}">
    <span class="who">${avatar(p, "large")}<span><span class="big">${esc(p.name)}</span>
      <span>${p.rank}-е место в списке ${esc(MAIN[0].season)}. ${esc(p.club)}, ${p.age} ${years(p.age)}</span></span></span>
    ${radarSvg(p.stats)}<span class="legend">Процентили среди ${roleOf(p)?.peers || "игроков той же позиции"}: чем длиннее сектор, тем выше.</span>
    <span class="keys">${GROUPS.map((g) => `<span class="${g.cls}">${g.title}</span>`).join("")}</span>
    <span class="open">Открыть карточку</span></button>`;
}

function shotSummary(shots) {
  const goals = shots.filter((s) => s[3]).length, xg = shots.reduce((sum, s) => sum + s[2], 0) / 100;
  return `<span><i class="dot goal"></i>${goals} ${plural(goals, "гол", "гола", "голов")}</span>
    <span><i class="dot"></i>${shots.length} ${plural(shots.length, "удар", "удара", "ударов")}</span>
    <span>xG ${num(xg, 1)}</span>`;
}

/* ---------- Список ---------- */
/* Кнопки сезона стоят над списком и над картой, состояние у них общее. */
function seasonButtons() {
  const html = DATA.seasons.map((s, i) =>
    `<button type="button" data-i="${i}" aria-pressed="${i === state.season}">${esc(title(s))}${s.experiment ? " (эксперимент)" : ""}</button>`).join("");
  $("seasons").innerHTML = $("map-seasons").innerHTML = html;
}

function filtered() {
  const q = plain($("q").value.trim()), league = $("league").value, pos = $("pos").value;
  return season().players.filter((p) =>
    (!league || p.league === league) && (!pos || p.pos === pos) && (!q || plain(p.name + " " + p.club).includes(q)));
}

function rowHtml(p, top, fresh) {
  return `<li class="${p.rank <= top ? "top" : ""}${fresh >= 0 ? " fresh" : ""}" style="--i:${Math.max(0, fresh)}">
    <button type="button" data-id="${p.tm_id}">
      <span class="rank">${p.rank}</span>${avatar(p)}
      <span class="who"><b>${esc(p.name)}</b><small>${esc(p.club)}, ${esc(p.league)}</small></span>
      <span class="meta">${POS[p.pos]}, ${p.age} ${years(p.age)}</span>
      <span class="price">${esc(p.price_band)}<small>${p.price_date ? `цена от ${month(p.price_date)}` : "на дату прогноза"}</small></span>
    </button></li>`;
}

/* from: с какой строки анимировать появление (уже показанные не мигают) */
function render(from = 0) {
  const s = season(), found = filtered();
  const shown = found.slice(0, state.limit);
  $("season-note").textContent = `Прогноз на ${day(s.cutoff)}, записан ${day(s.made_on)}. Жёлтым отмечены верхние 10% списка, их ${s.top}.`;
  $("experiment").hidden = !s.experiment;
  $("count").textContent = found.length ? `Показано ${shown.length} из ${found.length}` : "Никого не нашлось. Убери один из фильтров.";
  $("rows").innerHTML = shown.map((p, i) => rowHtml(p, s.top, i >= from ? Math.min(i - from, 12) : -1)).join("");
  const rest = found.length - shown.length;
  $("actions").hidden = rest <= 0;
  $("next").textContent = `Ещё ${Math.min(STEP, rest)}`;
  $("all").textContent = `Показать всех ${found.length}`;
  $("jump").innerHTML = '<option value="">К месту</option>' + Array.from({ length: Math.ceil(shown.length / 25) }, (_, i) => {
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
function scatter() {
  const s = season(), active = new Set(filtered().map((p) => p.tm_id)), roles = ROLES[state.mapPos];
  const role = roles[state.mapRole], axes = { ...MAP_AXES[state.mapPos], ...(role?.x && { x: role.x, y: role.y }) };
  const players = s.players.filter((p) => p.pos === state.mapPos && (!state.mapRole || p.role === state.mapRole));
  const ages = s.players.map((p) => p.age), from = Math.min(...ages);
  const range = Array.from({ length: Math.max(...ages) - from + 1 }, (_, i) => from + i);
  const best = players.filter((p) => p.rank <= s.top && p.rank > 1).length, first = players.find((p) => p.rank === 1);
  const who = role ? role.peers : axes.of;
  const unknown = s.players.filter((p) => p.pos === state.mapPos && !p.role).length;
  document.querySelectorAll("#map-pos button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.pos === state.mapPos));
  $("map-role").innerHTML = [["", { name: "Все" }], ...Object.entries(roles)].map(([key, r]) =>
    `<button type="button" data-role="${key}" aria-pressed="${key === state.mapRole}">${r.name}</button>`).join("");
  $("map-count").textContent = `${title(s)}, ${who}: ${players.length}, из них жёлтых ${best}${first ? " и красная точка" : ""}.`
    + (!role && unknown ? ` Без точной роли: ${unknown}.` : "") + (s.experiment ? " Это эксперимент, точность не заявляется." : "");
  const heading = role ? role.title || `${role.name} ${axes.name.toLowerCase()}` : axes.name;
  $("scatter-title").innerHTML = `<b>${heading}: ${axes.x.title.toLowerCase()} и ${axes.y.title.toLowerCase()}</b>`;
  $("scatter-axes").innerHTML = `Вправо: ${axes.x.text}.<br>Вверх: ${axes.y.text}.<br>Это средние перцентили, пунктир 50 это середина среди игроков своей роли.`;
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
  for (const twin of document.querySelectorAll(`#maps-row circle[data-id="${dot.dataset.id}"]`)) {
    const ring = twin.cloneNode();
    ring.setAttribute("class", "hot");
    ring.removeAttribute("data-id");
    ring.removeAttribute("style");
    ring.setAttribute("r", Number(twin.getAttribute("r")) + 6);
    twin.parentNode.append(ring);
  }
}

function showTip(dot) {
  const p = season().players.find((x) => x.tm_id === Number(dot.dataset.id));
  const box = dot.getBoundingClientRect(), tip = $("tip");
  tip.innerHTML = `<b>${p.rank}. ${esc(p.name)}</b><br>${esc(p.club)}${roleOf(p) ? `, ${roleOf(p).one}` : ""}`;
  tip.hidden = false;
  const left = Math.min(Math.max(8, box.left + box.width / 2 - tip.offsetWidth / 2), document.documentElement.clientWidth - tip.offsetWidth - 8);
  tip.style.left = `${left}px`;
  tip.style.top = `${Math.max(8, box.top - tip.offsetHeight - 8)}px`;
}

/* ---------- Карточка игрока ---------- */
function mapsBlock(p, s) {
  const maps = DATA.maps[p.tm_id];
  if (!s.cutoff.startsWith(String(DATA.maps_year))) {
    return `<p class="note">Удары и зоны на поле есть только за сезон ${DATA.maps_year - 1}/${String(DATA.maps_year).slice(2)}. Этот список составлен раньше, поэтому здесь их не показываем.</p>`;
  }
  if (!maps) return '<p class="note">Для этого игрока нет данных об ударах и зонах на поле.</p>';
  const shots = maps.s.length
    ? `${shotSvg(maps.s)}<p class="legend">${shotSummary(maps.s)}</p><p class="note">Чем крупнее круг, тем выше xG удара. Жёлтые круги это голы.</p>`
    : '<p class="note">За сезон ни одного удара.</p>';
  return `<div class="maps"><figure><h3>Удары</h3>${shots}</figure>
    <figure><h3>Где действует на поле</h3>${heatSvg(maps.h)}<p class="note">Атака вправо. Чем краснее клетка, тем чаще игрок там действовал. Матчей: ${maps.m}.</p></figure></div>`;
}

function openCard(id, seasonIndex = state.season) {
  const s = DATA.seasons[seasonIndex], at = s.players.findIndex((x) => x.tm_id === id), p = s.players[at];
  state.card = { at, seasonIndex };
  const photo = DATA.photos[p.tm_id];
  const credit = photo ? `<p class="credit">Фото: <a href="${esc(photo.page)}" target="_blank" rel="noopener">${esc(photo.author)}</a>, ${esc(photo.license)}, обрезано</p>` : "";
  const threat = p.xt === undefined ? "" : `<p class="threat">Угроза (xT), перенос мяча в опасные зоны: <b>${p.xt}</b> из 100</p>`;
  const groups = GROUPS.map((g) => `<span class="${g.cls}">${g.title}</span>`).join("");
  const similar = p.similar.map((x) =>
    `<li><div>${esc(x.name)}<span>${esc(x.club)}, сезон ${esc(x.season)}</span></div><div class="score"><i style="width:${Math.max(0, x.score) * 100}%"></i><b>${num(x.score)}</b></div></li>`).join("");
  $("card").innerHTML = `<div class="card-bar">
      <button type="button" data-step="-1" ${at === 0 ? "disabled" : ""}>← Выше в списке</button>
      <button type="button" data-step="1" ${at === s.players.length - 1 ? "disabled" : ""}>Ниже →</button>
      <button type="button" data-close>Закрыть</button></div>
    <div class="card-head turf">${avatar(p, "huge")}<div>
      <h2 id="card-name">${esc(p.name)}</h2>
      <p>${roleOf(p)?.one || POS[p.pos]}, ${esc(p.club)}, ${p.age} ${years(p.age)}</p>
      <p>Цена на Transfermarkt на дату прогноза: <b>${esc(p.price_band)}</b>${p.price_date ? `, выставлена ${day(p.price_date)}` : ""}</p>
      <p>Место ${p.rank} из ${s.players.length}, ${esc(title(s).toLowerCase())}${p.rank <= s.top ? ", верхние 10%" : ""}</p>
      <p><a href="https://www.transfermarkt.com/-/profil/spieler/${p.tm_id}" rel="noopener" target="_blank">Профиль на Transfermarkt</a></p></div></div>
    <div class="card-body">${credit}
      <h3>Профиль игрока</h3>
      <p class="note">${s.experiment ? "Эксперимент: точность не заявляется. Сравнение только с игроками вторых дивизионов. " : ""}Процентили среди ${roleOf(p)?.peers || "игроков той же позиции"}: 90 значит «лучше, чем 90 из 100».</p>
      ${radarSvg(p.stats)}<p class="keys">${groups}</p>${threat}
      ${mapsBlock(p, s)}
      <h3>Похожие по стилю</h3><ul class="similar">${similar}</ul></div>`;
  if (!$("card").open) $("card").showModal();
  $("card").scrollTop = 0;
}

function stepCard(step) {
  const { at, seasonIndex } = state.card, p = DATA.seasons[seasonIndex].players[at + step];
  if (p) openCard(p.tm_id, seasonIndex);
}

/* ---------- Экзамен и журнал ---------- */
/* Разбор верхушки списка: [сезон, что за сезон, игроков в верхних 10%, подешевело у простой, у полной].
   Расчёт в ветке model-top-analysis; простая модель это главный бейзлайн с ростом цены. */
const TOP_DECLINED = [["2019/20", "разработка", 33, 9, 6], ["2020/21", "разработка", 35, 13, 11], ["2021/22", "разработка", 34, 8, 8],
  ["2022/23", "экзамен", 33, 10, 13], ["2023/24", "экзамен", 31, 13, 11]];

function whyTop() {
  const bar = (name, n, total, cls) => `<div class="bar ${cls}"><span>${name}</span><div><i style="--w:${n / 15 * 100}%"></i></div><b>${n} из ${total}</b></div>`;
  $("why-bars").innerHTML = TOP_DECLINED.map(([name, kind, total, simple, full]) =>
    `<h4>Сезон ${name}, ${kind}</h4>${bar("Простая модель", simple, total, "simple")}${bar("Полная модель", full, total, "full")}`).join("");
}
function exam() {
  const max = 0.4;
  const bar = (label, value, cls) => `<div class="bar ${cls}"><span>${label}</span><div><i style="--w:${value / max * 100}%"></i></div><b>${num(value)}</b></div>`;
  $("bars").innerHTML = DATA.exam.map((e) => `<h4>Сезон ${esc(e.season)}</h4>${bar("Простая", e.base, "")}${bar("Полная модель", e.model, "full")}`).join("");

  const groups = [["all_top", "Все кандидаты", ""], ["base_top", "Простая модель", "simple"], ["model_top", "Полная модель", "full"]];
  const metrics = [["sum_ratio", "Во сколько раз выросла суммарная цена", 2.5, (v) => "×" + num(v)],
    ["doubled", "Подорожали вдвое и больше", 0.6, (v) => Math.round(v * 100) + "%"],
    ["declined", "Подешевели", 0.6, (v) => Math.round(v * 100) + "%"]];
  $("outcomes").innerHTML = metrics.map(([key, label, top, fmt]) => `<figure class="chart bars"><figcaption>${label}</figcaption>` +
    DATA.exam.map((e) => `<h4>Сезон ${esc(e.season)}</h4>` + groups.map(([group, name, cls]) =>
      `<div class="bar ${cls}"><span>${name}</span><div><i style="--w:${e[group][key] / top * 100}%"></i></div><b>${fmt(e[group][key])}</b></div>`).join("")).join("") + "</figure>").join("");

  const row = (label, t, cls) => `<tr class="${cls}"><th scope="row">${label}</th><td>в ${num(t.sum_ratio)} раза</td><td>${Math.round(t.doubled * 100)}%</td><td>${Math.round(t.declined * 100)}%</td></tr>`;
  $("exam-rows").innerHTML = DATA.exam.map((e) =>
    row(`${esc(e.season)}, все кандидаты`, e.all_top, "") + row(`${esc(e.season)}, простая модель`, e.base_top, "") + row(`${esc(e.season)}, полная модель`, e.model_top, "full")).join("");
}

function journal() {
  $("timeline").innerHTML = timelineSvg(DATA.seasons, (s) => esc(title(s)));
  $("journal-entries").innerHTML = DATA.seasons.map((s) => `<div class="entry"><b>${esc(title(s))}${s.experiment ? " (эксперимент)" : ""}</b>
    <p>Прогноз на ${day(s.cutoff)}, записан ${day(s.made_on)}. Проверка: ${day(s.check_date)}.</p>
    <p><a href="${esc(s.file)}">Открыть список в репозитории</a></p>
    <details><summary>Контрольная сумма</summary><p>Коммит с кодом: <code>${esc(s.git_commit.slice(0, 12))}</code></p>
    <p>SHA-256 файла: <code>${esc(s.sha256)}</code></p></details></div>`).join("");
  $("not-found").textContent = MAIN.map((s) => `${s.not_found} в сезоне ${s.season}`).join(", ") + " (из тех, кто сыграл от 900 минут)";
  const second = DATA.seasons.find((s) => s.experiment);
  if (second && second.not_found) $("not-found").textContent += `; во вторых дивизионах ${second.not_found}, у них нет цены на Transfermarkt за последние 400 дней или не удалось уверенно сопоставить имя`;
}

/* Кандидаты без точной роли: называем поимённо, если их немного. */
function noRole() {
  const lists = DATA.seasons.map((s) => [s, s.players.filter((p) => !p.role)]).filter(([, found]) => found.length);
  $("no-role").hidden = !lists.length;
  $("no-role").textContent = "У части кандидатов в профиле Transfermarkt нет точной роли. " + lists.map(([s, found]) =>
    `${title(s)}: ${found.length > 5 ? found.length : found.map((p) => `${p.name} (${p.club})`).join(", ")}`).join(". ")
    + ". В остальных списках таких нет. На карте они видны только во вкладке «Все», а их перцентили посчитаны среди всей позиции.";
}

function finale() {
  const first = [...MAIN].sort((a, b) => a.check_date.localeCompare(b.check_date))[0];
  const left = Math.max(0, daysLeft(first.check_date));
  $("final-days").textContent = left ? `${left} ${plural(left, "день", "дня", "дней")}` : "Пора проверять";
  $("final-text").textContent = `до первой проверки. ${day(first.check_date)} рядом со списком ${first.season} появятся настоящие цены, и станет видно, где модель ошиблась.`;
  const shown = new Map(DATA.seasons.flatMap((s) => s.players).filter((p) => DATA.photos[p.tm_id]).map((p) => [p.tm_id, p.name]));
  $("credits").innerHTML = [...shown].sort((a, b) => a[1].localeCompare(b[1])).map(([id, name]) => {
    const photo = DATA.photos[id];
    return `<li>${esc(name)}: <a href="${esc(photo.page)}" target="_blank" rel="noopener">${esc(photo.author)}</a>, <a href="${esc(photo.license_url || photo.page)}" target="_blank" rel="noopener">${esc(photo.license)}</a></li>`;
  }).join("");
  $("repo").href = DATA.repo;
  $("built").textContent = `Сайт собран ${day(DATA.built)}.`;
}

/* Маленькая картинка к слову «процентиль»: 100 точек, 90 закрашены. */
function percentileGlyph() {
  $("g-percentile").innerHTML = Array.from({ length: 100 }, (_, i) =>
    `<circle class="${i < 90 ? "shot" : "goal"}" cx="${35 + (i % 10) * 10}" cy="${5 + Math.floor(i / 10) * 8.8}" r="3"/>`).join("");
}

function leagueOptions() {
  const leagues = [...new Set(season().players.map((p) => p.league))].sort();
  $("league").innerHTML = '<option value="">Все лиги</option>' + leagues.map((l) => `<option>${esc(l)}</option>`).join("");
}

/* ---------- События ---------- */
function pickSeason(e) {
  const button = e.target.closest("button");
  if (!button) return;
  const bar = e.currentTarget, before = bar.getBoundingClientRect().top;
  state.season = Number(button.dataset.i);
  // на карте сразу показываем позицию первого места, чтобы красная точка была видна
  state.mapPos = season().players[0].pos;
  state.mapRole = "";
  seasonButtons();
  leagueOptions();
  reset();
  // список выше мог стать короче или длиннее: нажатая кнопка остаётся на своём месте
  scrollBy({ top: bar.getBoundingClientRect().top - before, behavior: "instant" });
  bar.querySelector(`[data-i="${state.season}"]`).focus({ preventScroll: true });
}
["seasons", "map-seasons"].forEach((id) => $(id).addEventListener("click", pickSeason));
// фильтр позиции над списком переключает и карту
$("pos").addEventListener("input", () => { if ($("pos").value) { state.mapPos = $("pos").value; state.mapRole = ""; } });
["q", "league", "pos"].forEach((id) => $(id).addEventListener("input", reset));
$("map-pos").addEventListener("click", (e) => {
  const button = e.target.closest("button");
  if (!button) return;
  state.mapPos = button.dataset.pos;
  state.mapRole = "";
  scatter();
});
$("map-role").addEventListener("click", (e) => {
  const button = e.target.closest("button");
  if (!button) return;
  state.mapRole = button.dataset.role;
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
  if (button) openCard(Number(button.dataset.id), DATA.seasons.indexOf(MAIN[0]));
});
$("maps-row").addEventListener("pointerover", (e) => { if (e.target.dataset.id) link(e.target); });
$("maps-row").addEventListener("pointerout", (e) => { if (e.target.dataset.id) unlink(); });
$("maps-row").addEventListener("click", (e) => { if (e.target.dataset.id) { $("tip").hidden = true; openCard(Number(e.target.dataset.id)); } });
addEventListener("scroll", () => { $("tip").hidden = true; }, { passive: true });
$("card").addEventListener("click", (e) => {
  if (e.target === $("card") || e.target.closest("[data-close]")) $("card").close();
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

hero();
leagueOptions();
seasonButtons();
render();
exam();
whyTop();
journal();
noRole();
finale();
percentileGlyph();
document.querySelectorAll(".chart, .glossary article, .steps").forEach((el) => seen.observe(el));
