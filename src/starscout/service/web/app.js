"use strict";
const DATA = window.DATA;
const POS = { DF: "защитник", MF: "полузащитник", FW: "нападающий" };
const GROUPS = {
  "Удар и голевые передачи": { goals: "Голы", npxg: "npxG", assists: "Ассисты", xag: "xAG" },
  "Созидание": { key_passes: "Ключевые пасы", sca: "Действия до удара" },
  "Продвижение мяча": { prog_passes: "Прогрессивные пасы", prog_carries: "Прогрессивные ведения", take_ons_won: "Обводки", touches: "Касания" },
  "Оборона": { tackles: "Отборы", int_blocks: "Перехваты и блоки", recoveries: "Возвраты мяча", aerials_won: "Выигранные верховые" },
};
const SHORT = 25;
const title = (s) => (s.experiment ? `${s.season}, вторые дивизионы` : `Сезон ${s.season}`);
const MAIN = DATA.seasons.filter((s) => !s.experiment);
const $ = (id) => document.getElementById(id);
const state = { season: 0, all: false };

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const plain = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const num = (x, digits = 2) => x.toFixed(digits).replace(".", ",");
const day = (iso) => new Date(iso + "T00:00:00Z").toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).replace(" г.", " года");
const years = (n) => (n % 10 === 1 && n % 100 !== 11 ? "год" : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20) ? "года" : "лет");

const month = (iso) => `${iso.slice(5, 7)}.${iso.slice(0, 4)}`;

function daysLeft(iso) {
  return Math.ceil((Date.parse(iso) - Date.now()) / 864e5);
}

function slips() {
  $("slips").innerHTML = MAIN.map((s) => {
    const left = daysLeft(s.check_date);
    const passed = Math.min(100, Math.max(0, (Date.now() - Date.parse(s.cutoff)) / (Date.parse(s.check_date) - Date.parse(s.cutoff)) * 100));
    return `<li><strong class="big">Сезон ${esc(s.season)}</strong><span>${s.players.length} кандидатов, прогноз на ${day(s.cutoff)}</span>
      <div class="track" aria-hidden="true"><i style="width:${passed}%"></i></div>
      <span>${left > 0 ? `До проверки ${left} дн., она в июле ${s.check_date.slice(0, 4)}` : "Пора проверять"}</span></li>`;
  }).join("");
}

function seasonButtons() {
  $("seasons").innerHTML = DATA.seasons.map((s, i) =>
    `<button type="button" data-i="${i}" aria-pressed="${i === state.season}">${esc(title(s))}${s.experiment ? " (эксперимент)" : ""}</button>`).join("");
}

function filtered() {
  const q = plain($("q").value.trim()), league = $("league").value, pos = $("pos").value;
  return DATA.seasons[state.season].players.filter((p) =>
    (!league || p.league === league) && (!pos || p.pos === pos) && (!q || plain(p.name + " " + p.club).includes(q)));
}

function render() {
  const season = DATA.seasons[state.season], found = filtered();
  const narrowed = $("q").value || $("league").value || $("pos").value;
  const shown = state.all || narrowed ? found : found.slice(0, SHORT);
  $("season-note").textContent = `Прогноз на ${day(season.cutoff)}, записан ${day(season.made_on)}. Жёлтым отмечены верхние 10% списка: ${season.top} игроков.`;
  $("experiment").hidden = !season.experiment;
  $("count").textContent = found.length ? `Показано ${shown.length} из ${found.length}` : "Никого не нашлось. Убери один из фильтров.";
  $("rows").innerHTML = shown.map((p) => `<tr data-id="${p.tm_id}" class="${p.rank <= season.top ? "top" : ""}">
    <td class="rank">${p.rank}</td>
    <td class="who"><button type="button">${esc(p.name)}</button><small>${esc(p.club)}, ${esc(p.league)}</small></td>
    <td>${POS[p.pos]}</td><td>${p.age} ${years(p.age)}</td><td>${esc(p.price_band)}${p.price_date ? `<small>цена от ${month(p.price_date)}</small>` : ""}</td></tr>`).join("");
  $("more").hidden = narrowed || found.length <= SHORT;
  $("more").textContent = state.all ? "Свернуть список" : `Показать все ${found.length}`;
}

function statRow(label, value) {
  return `<div class="stat"><span>${label}</span><div class="track" aria-hidden="true"><i style="width:${value}%"></i></div><b>${value}</b></div>`;
}

function openCard(id) {
  const season = DATA.seasons[state.season], p = season.players.find((x) => x.tm_id === id);
  const stats = Object.entries(GROUPS).map(([title, axes]) =>
    `<h3>${title}</h3>` + Object.entries(axes).map(([key, label]) => statRow(label, p.stats[key])).join("")).join("");
  const threat = p.xt === undefined ? "" : `<h3>Угроза (xT)</h3>${statRow("Перенос мяча в опасные зоны", p.xt)}`;
  const similar = p.similar.map((s) =>
    `<li><div>${esc(s.name)}<span>${esc(s.club)}, сезон ${esc(s.season)}</span></div><b>${num(s.score)}</b></li>`).join("");
  $("card").innerHTML = `<form method="dialog"><button class="close">Закрыть</button></form>
    <h2 id="card-name">${esc(p.name)}</h2>
    <p>${POS[p.pos]}, ${esc(p.club)}, ${p.age} ${years(p.age)}. Цена на Transfermarkt на дату прогноза: ${esc(p.price_band)}${p.price_date ? `, выставлена ${day(p.price_date)}` : ""}.<br>
    Место ${p.rank} из ${season.players.length} в списке: ${esc(title(season).toLowerCase())}${p.rank <= season.top ? ", верхние 10%" : ""}.<br>
    <a href="https://www.transfermarkt.com/-/profil/spieler/${p.tm_id}" rel="noopener" target="_blank">Профиль на Transfermarkt</a></p>
    <p class="note">${season.experiment ? "Эксперимент: точность не заявляется. Сравнение только с игроками вторых дивизионов. " : ""}Ниже процентили среди игроков той же позиции: 90 значит «лучше, чем 90 из 100».</p>
    ${stats}${threat}<h3>Похожие по стилю</h3><ul class="similar">${similar}</ul>`;
  $("card").showModal();
  $("card").scrollTop = 0;
}

function exam() {
  const max = 0.4;
  const bar = (label, value, cls) => `<div class="bar ${cls}"><span>${label}</span><div><i style="width:${value / max * 100}%"></i></div><b>${num(value)}</b></div>`;
  $("bars").innerHTML = DATA.exam.map((e) => `<h4>Сезон ${esc(e.season)}</h4>${bar("Простая", e.base, "")}${bar("Полная модель", e.model, "full")}`).join("");
  const row = (label, t, cls) => `<tr class="${cls}"><th scope="row">${label}</th><td>в ${num(t.sum_ratio)} раза</td><td>${Math.round(t.doubled * 100)}%</td><td>${Math.round(t.declined * 100)}%</td></tr>`;
  $("exam-rows").innerHTML = DATA.exam.map((e) =>
    row(`${esc(e.season)}, все кандидаты`, e.all_top, "") + row(`${esc(e.season)}, простая модель`, e.base_top, "") + row(`${esc(e.season)}, полная модель`, e.model_top, "full")).join("");
}

function journal() {
  $("journal-entries").innerHTML = DATA.seasons.map((s) => `<div class="entry"><b>${esc(title(s))}${s.experiment ? " (эксперимент)" : ""}</b>
    <p>Прогноз на ${day(s.cutoff)}, записан ${day(s.made_on)}. Проверка: ${day(s.check_date)}.</p>
    <p>Коммит с кодом: <code>${esc(s.git_commit.slice(0, 12))}</code></p>
    <p>SHA-256 файла: <code>${esc(s.sha256)}</code></p>
    <p><a href="${esc(s.file)}">Открыть список в репозитории</a></p></div>`).join("");
  $("not-found").textContent = MAIN.map((s) => `${s.not_found} в сезоне ${s.season}`).join(", ") + " (из тех, кто сыграл от 900 минут)";
  const second = DATA.seasons.find((s) => s.experiment);
  if (second && second.not_found) $("not-found").textContent += `; во вторых дивизионах ${second.not_found}, у них нет цены на Transfermarkt за последние 400 дней или не удалось уверенно сопоставить имя`;
}

$("seasons").addEventListener("click", (e) => {
  const button = e.target.closest("button");
  if (!button) return;
  state.season = Number(button.dataset.i);
  state.all = false;
  seasonButtons();
  leagueOptions();
  render();
});
["q", "league", "pos"].forEach((id) => $(id).addEventListener("input", render));
$("more").addEventListener("click", () => { state.all = !state.all; render(); });
$("rows").addEventListener("click", (e) => {
  const row = e.target.closest("tr");
  if (row) openCard(Number(row.dataset.id));
});
$("card").addEventListener("click", (e) => { if (e.target === $("card")) $("card").close(); });

function leagueOptions() {
  const leagues = [...new Set(DATA.seasons[state.season].players.map((p) => p.league))].sort();
  $("league").innerHTML = '<option value="">Все лиги</option>' + leagues.map((l) => `<option>${esc(l)}</option>`).join("");
}
$("repo").href = DATA.repo;
$("built").textContent = `Сайт собран ${day(DATA.built)}.`;
slips();
leagueOptions();
seasonButtons();
render();
exam();
journal();
